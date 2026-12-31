"""Device Schedules entities (0.8.0): the Management device's schedule pickers, steps and buttons, and the Fully
Kiosk controls on each paired device. The logic is in schedules.py."""
from __future__ import annotations

from datetime import time as dtime
import logging

from homeassistant.components.button import ButtonEntity
from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.components.select import SelectEntity
from homeassistant.components.sensor import SensorEntity
from homeassistant.components.switch import SwitchEntity
from homeassistant.components.text import TextEntity, TextMode
from homeassistant.components.time import TimeEntity
from homeassistant.exceptions import HomeAssistantError

from .const import ACCESS_PAIRING, TABLET_PREFIX
from .entity import ScreensaverEntity
from .manager import slugify, tablet_key
from .schedules import (AT_TIME, M, MAX_STEPS, NONE, SET, STANDARD, SUNRISE, SUNSET, TABLET, FullyDevice, async_apply,
                        device_label, device_screensaver, fully_devices, schedule_of, sort_steps, step_label,
                        summary)

_LOGGER = logging.getLogger(__name__)


# ---------------- entities (Screensaver Management device) ----------------

def _sched_names(mgr) -> dict[str, str]:
    return {s["name"]: k for k, s in mgr.schedules.items()}


def _edit_id(mgr) -> str:
    return mgr.m.get("sched_edit") if mgr.m.get("sched_edit") in mgr.schedules else next(iter(mgr.schedules))


def _step(mgr) -> tuple[dict, int]:
    sch = mgr.schedules[_edit_id(mgr)]
    i = min(int(mgr.m.get("sched_step", 0) or 0), len(sch["steps"]) - 1)
    return sch["steps"][i], i


def _done(mgr, text: str) -> None:
    from .manage import done_note  # noqa: PLC0415
    done_note(mgr, "schedules", text)


def _fail(mgr, text: str) -> None:
    from .manage import _fail as fail  # noqa: PLC0415
    fail(mgr, "schedules", text)


def _changed(mgr, sid: str | None = None) -> None:
    """A schedule or an assignment changed: save, and its devices get the step running now."""
    mgr._save()
    if sid:
        for dev, s in mgr.sched_assign.items():
            if s == sid:
                mgr.sched_applied.pop(dev, None)
    mgr.hass.async_create_task(async_apply(mgr))
    mgr._notify(M)


class _Sel(ScreensaverEntity, SelectEntity):
    _attr_icon = "mdi:brightness-auto"

    def _opts(self) -> list[str]:
        return []

    @property
    def options(self) -> list[str]:
        return self._opts() or [NONE]

    async def async_select_option(self, option: str) -> None:
        self._pick(option)
        self.mgr._notify(M)


class SchedPick(_Sel):
    """Schedule pickers: the one to edit (and rename / remove, 0.8.1), assign, move from / to, or for new devices."""

    def _opts(self) -> list[str]:
        names = list(_sched_names(self.mgr))
        return names + [NONE] if self.field in ("sched_target", "sched_new") else names

    @property
    def current_option(self) -> str:
        if self.field == "sched_new":
            sid = self.mgr.sched_new
        elif self.field == "sched_edit":
            sid = _edit_id(self.mgr)
        else:
            sid = self.mgr.m.get(self.field)
        if sid == NONE and self.field in ("sched_target", "sched_new"):
            return NONE
        return self.mgr.schedules.get(sid, {}).get("name") or (self._opts() or [NONE])[0]

    def _pick(self, option: str) -> None:
        sid = NONE if option == NONE else _sched_names(self.mgr).get(option)
        if sid is None:
            return
        if self.field == "sched_new":
            self.mgr.sched_new = sid
            self.mgr._save()
        else:
            self.mgr.m[self.field] = sid
            if self.field == "sched_edit":
                self.mgr.m["sched_step"] = 0
                self.mgr.m["sched_remove_confirm"] = False   # Remove acts on this one: confirm again


def _targets(mgr) -> dict[str, list[str]]:
    """Device picker for Assign: each Fully device, and (Pairing mode) every device assigned a screensaver."""
    devs = fully_devices(mgr.hass, mgr)
    out = {device_label(mgr, fd): [fd.id] for fd in devs}
    if mgr.access == ACCESS_PAIRING:
        groups: dict[str, list[str]] = {}
        for fd in devs:
            ss = device_screensaver(mgr, fd)
            if ss:
                groups.setdefault(ss, []).append(fd.id)
        for ss, ids in sorted(groups.items()):
            out[f"All assigned {ss} ({len(ids)})"] = ids
    if devs:
        out[f"All Fully devices ({len(devs)})"] = [fd.id for fd in devs]
    return out


class DevicePick(_Sel):
    _attr_icon = "mdi:tablet-cellphone"

    def _opts(self) -> list[str]:
        return list(_targets(self.mgr))

    @property
    def current_option(self) -> str:
        opts = self._opts()
        return self.mgr.m.get(self.field) if self.mgr.m.get(self.field) in opts else (opts or [NONE])[0]

    def _pick(self, option: str) -> None:
        self.mgr.m[self.field] = option


class StepPick(_Sel):
    """Schedule step: which step of the schedule being edited."""
    _attr_icon = "mdi:format-list-numbered"

    def _opts(self) -> list[str]:
        sch = self.mgr.schedules[_edit_id(self.mgr)]
        return [f"{i + 1}: {step_label(s)}" for i, s in enumerate(sch["steps"])]

    @property
    def current_option(self) -> str:
        return self._opts()[_step(self.mgr)[1]]

    def _pick(self, option: str) -> None:
        self.mgr.m["sched_step"] = max(0, int(option.split(":")[0]) - 1)


class StepAt(_Sel):
    """Step time: Sunrise, Sunset or At a time."""
    _attr_icon = "mdi:weather-sunset"

    def _opts(self) -> list[str]:
        return [SUNRISE, SUNSET, AT_TIME]

    @property
    def current_option(self) -> str:
        return {"sunrise": SUNRISE, "sunset": SUNSET}.get(_step(self.mgr)[0].get("at"), AT_TIME)

    def _pick(self, option: str) -> None:
        step, _i = _step(self.mgr)
        step["at"] = {SUNRISE: "sunrise", SUNSET: "sunset"}.get(option, "time")
        _resort(self.mgr, step)


def _resort(mgr, step: dict) -> None:
    sid = _edit_id(mgr)
    sort_steps(mgr.hass, mgr.schedules[sid])
    mgr.m["sched_step"] = next(i for i, s in enumerate(mgr.schedules[sid]["steps"]) if s is step)
    _changed(mgr, sid)


class StepNumber(ScreensaverEntity, NumberEntity):
    """Step screensaver brightness / full brightness (0-255) / minutes before or after sunrise and sunset."""
    _attr_mode = NumberMode.SLIDER

    def __init__(self, mgr, key, field, name, lo, hi, step, icon) -> None:
        super().__init__(mgr, key, field, name)
        self._attr_native_min_value, self._attr_native_max_value, self._attr_native_step = lo, hi, step
        self._attr_icon = icon
        if field == "sched_offset":
            self._attr_mode = NumberMode.BOX
            self._attr_native_unit_of_measurement = "min"

    @property
    def native_value(self) -> float:
        return float(_step(self.mgr)[0].get({"sched_saver": "saver", "sched_full": "full",
                                             "sched_offset": "offset"}[self.field], 0))

    async def async_set_native_value(self, value: float) -> None:
        if self.field == "sched_full":                               # 0.8.3: admins only
            from . import accounts  # noqa: PLC0415
            if not accounts.is_admin(self.mgr, self._context):
                _fail(self.mgr, "Only an admin can change full brightness.")
        step, _i = _step(self.mgr)
        step[{"sched_saver": "saver", "sched_full": "full", "sched_offset": "offset"}[self.field]] = int(value)
        if self.field == "sched_offset":
            _resort(self.mgr, step)
        else:
            _changed(self.mgr, _edit_id(self.mgr))


class StepClock(ScreensaverEntity, TimeEntity):
    """Step clock time (for At a time steps)."""
    _attr_icon = "mdi:clock-outline"

    @property
    def native_value(self) -> dtime | None:
        try:
            h, m = (int(x) for x in str(_step(self.mgr)[0].get("time", "12:00")).split(":")[:2])
            return dtime(h, m)
        except ValueError:
            return dtime(12, 0)

    async def async_set_value(self, value: dtime) -> None:
        step, _i = _step(self.mgr)
        step["time"] = f"{value.hour:02d}:{value.minute:02d}"
        step["at"] = "time"
        _resort(self.mgr, step)


class SchedText(ScreensaverEntity, TextEntity):
    """Schedule name (0.8.1, one box): Create makes a schedule with it, Rename renames the picked one to it."""
    _attr_mode = TextMode.TEXT
    _attr_native_max = 40
    _attr_icon = "mdi:form-textbox"

    @property
    def native_value(self) -> str:
        return self.mgr.m.get(self.field, "")

    async def async_set_value(self, value: str) -> None:
        self.mgr.m[self.field] = value.strip()
        self.mgr._notify(M)


class SchedButton(ScreensaverEntity, ButtonEntity):
    def __init__(self, mgr, key, field, name, icon) -> None:
        super().__init__(mgr, key, field, name)
        self._attr_icon = icon

    async def async_press(self) -> None:
        await press(self.mgr, self.field)


async def press(mgr, f: str) -> None:
    m = mgr.m
    if f == "sched_add":
        name = (m.get("sched_name") or "").strip()
        if not name:
            _fail(mgr, "Type a name for the new schedule in Schedule name first.")
        if name.lower() in (n.lower() for n in _sched_names(mgr)) or name.lower() == NONE.lower():
            _fail(mgr, f"There's already a schedule called {name}.")
        sid = slugify(name) or "schedule"
        while sid in mgr.schedules:
            sid += "_2"
        mgr.schedules[sid] = {"name": name, "full_mode": TABLET,          # 0.8.2: the tablet's own brightness
                              "steps": [{"at": "time", "offset": 0, "time": "12:00", "saver": 20, "full": 150}]}
        m.update(sched_name="", sched_edit=sid, sched_step=0, sched_remove_confirm=False)
        _changed(mgr)
        _done(mgr, f"{name} created with one step at 12:00 PM (screensaver 20; full brightness: the tablet's own). "
                   "It's picked, ready to edit.")
    elif f == "sched_rename":
        sid, name = _edit_id(mgr), (m.get("sched_name") or "").strip()
        if not name:
            _fail(mgr, "Type the new name in Schedule name first.")
        if name.lower() == NONE.lower():
            _fail(mgr, "A schedule can't be called None.")
        if any(n.lower() == name.lower() and k != sid for n, k in _sched_names(mgr).items()):
            _fail(mgr, f"There's already a schedule called {name}.")
        old = mgr.schedules[sid]["name"]
        mgr.schedules[sid]["name"] = name
        m["sched_name"] = ""
        _changed(mgr)
        _done(mgr, f"Renamed {old} to {name}.")
    elif f == "sched_remove_go":
        sid = _edit_id(mgr)                          # 0.8.1: the schedule picked at the top
        if sid == STANDARD:
            _fail(mgr, "Standard can't be removed (rename it instead).")
        if not m.get("sched_remove_confirm"):
            _fail(mgr, "Turn on the confirm switch first.")
        to = mgr.sched_new if mgr.sched_new not in (sid, NONE) else STANDARD
        moved = [d for d, s in mgr.sched_assign.items() if s == sid]
        for d in moved:
            mgr.sched_assign[d] = to
            mgr.sched_applied.pop(d, None)
        name = mgr.schedules.pop(sid)["name"]
        if mgr.sched_new == sid:
            mgr.sched_new = STANDARD
        m.update(sched_remove_confirm=False, sched_step=0)
        _changed(mgr)
        _done(mgr, f"Removed {name}. {len(moved)} device{'s' if len(moved) != 1 else ''} moved to "
                   f"{mgr.schedules[to]['name']}.")
    elif f == "sched_step_add":
        sid = _edit_id(mgr)
        steps = mgr.schedules[sid]["steps"]
        if len(steps) >= MAX_STEPS:
            _fail(mgr, f"A schedule can have up to {MAX_STEPS} steps.")
        step = {"at": "time", "offset": 0, "time": "12:00", "saver": 20, "full": 150}
        steps.append(step)
        _resort(mgr, step)
        _done(mgr, f"Step added at 12:00 PM ({len(steps)} steps). Change its time and levels below.")
    elif f == "sched_step_remove":
        sid = _edit_id(mgr)
        steps = mgr.schedules[sid]["steps"]
        if len(steps) <= 1:
            _fail(mgr, "A schedule keeps at least one step.")
        step, i = _step(mgr)
        steps.pop(i)
        m["sched_step"] = max(0, i - 1)
        _changed(mgr, sid)
        _done(mgr, f"Removed step {i + 1} ({step_label(step)}).")
    elif f == "sched_assign_go":
        targets = _targets(mgr)
        pick = m.get("sched_device") if m.get("sched_device") in targets else next(iter(targets), None)
        sid = m.get("sched_target") if m.get("sched_target") in (*mgr.schedules, NONE) else next(iter(mgr.schedules))
        if not pick:
            _fail(mgr, "No Fully Kiosk devices: set them up in the Fully Kiosk Browser integration first.")
        for d in targets[pick]:
            mgr.sched_assign[d] = sid
            mgr.sched_applied.pop(d, None)
        _changed(mgr)
        name = NONE if sid == NONE else mgr.schedules[sid]["name"]
        _done(mgr, f"{pick}: now on {name}." + ("" if sid == NONE else " Levels set to the step running now."))
    elif f == "sched_move_go":
        src, dst = m.get("sched_from"), m.get("sched_to")
        names = mgr.schedules
        src = src if src in names else next(iter(names))
        dst = dst if dst in names else next(iter(names))
        if src == dst:
            _fail(mgr, "Pick two different schedules.")
        moved = [d for d, s in mgr.sched_assign.items() if s == src]
        for d in moved:
            mgr.sched_assign[d] = dst
            mgr.sched_applied.pop(d, None)
        _changed(mgr)
        _done(mgr, f"Moved {len(moved)} device{'s' if len(moved) != 1 else ''} from {names[src]['name']} to "
                   f"{names[dst]['name']}.")
    elif f == "sched_apply":
        await async_apply(mgr, force=True)
        _done(mgr, "Levels sent to every scheduled device." + (
            " Keep levels in step checks them in 2 minutes." if mgr.sched_keep else ""))


class SchedSensor(ScreensaverEntity, SensorEntity):
    """Device schedules: "3 schedules · 10 devices". Attributes: devices, schedules, steps of the one being edited,
    now / next."""
    _attr_icon = "mdi:brightness-auto"
    _unrecorded_attributes = frozenset({"devices", "schedules", "steps", "now", "next"})   # 0.8.5: dashboard only

    @property
    def native_value(self) -> str:
        n = len([d for d in fully_devices(self.mgr.hass, self.mgr) if schedule_of(self.mgr, d.id) in self.mgr.schedules])
        s = len(self.mgr.schedules)
        return f"{s} schedule{'s' if s != 1 else ''} · {n} device{'s' if n != 1 else ''}"

    @property
    def extra_state_attributes(self) -> dict:
        try:
            return summary(self.mgr)
        except Exception as err:  # noqa: BLE001
            _LOGGER.debug("Device schedules summary: %s", err)
            return {}


class KeepSwitch(ScreensaverEntity, SwitchEntity):
    """Keep levels in step (0.8.1): send levels only when a device's don't match the step (after it comes back
    online, and every 5 minutes), with a 2-minute wait after each send. Off: only at step changes and Send levels
    now."""
    _attr_icon = "mdi:sync"

    @property
    def is_on(self) -> bool:
        return self.mgr.sched_keep

    async def _set(self, on: bool) -> None:
        self.mgr.sched_keep = on
        self.mgr._save()
        _done(self.mgr, "Keep levels in step is " + ("on: levels that don't match are sent again."
                                                    if on else "off: levels are sent only at each step."))
        self.mgr.hass.async_create_task(async_apply(self.mgr))

    async def async_turn_on(self, **kwargs) -> None:
        await self._set(True)

    async def async_turn_off(self, **kwargs) -> None:
        await self._set(False)


NOT_SCHEDULABLE = "Not schedulable"


def _picked_fully(mgr) -> str | None:
    """Devices page (0.8.1): the Fully Kiosk device matched to the picked paired device, if any."""
    from .manage import _picked_tablet  # noqa: PLC0415
    tid = _picked_tablet(mgr)
    fid = mgr.fully.get(tid, {}).get("id") if tid else None
    return fid if fid and any(fd.id == fid for fd in fully_devices(mgr.hass, mgr)) else None


class DeviceSchedule(_Sel):
    """Device schedule (Devices page, 0.8.1): the picked device's schedule; "Not schedulable" without Fully."""

    def _opts(self) -> list[str]:
        if not _picked_fully(self.mgr):
            return [NOT_SCHEDULABLE]
        return list(_sched_names(self.mgr)) + [NONE]

    @property
    def current_option(self) -> str:
        fid = _picked_fully(self.mgr)
        if not fid:
            return NOT_SCHEDULABLE
        sid = schedule_of(self.mgr, fid)
        return NONE if sid not in self.mgr.schedules else self.mgr.schedules[sid]["name"]

    def _pick(self, option: str) -> None:
        fid = _picked_fully(self.mgr)
        sid = NONE if option == NONE else _sched_names(self.mgr).get(option)
        if not fid or sid is None:
            return
        self.mgr.sched_assign[fid] = sid
        self.mgr.sched_applied.pop(fid, None)
        _changed(self.mgr)
        from .manage import done_note  # noqa: PLC0415
        from .manage import _picked_tablet  # noqa: PLC0415
        tid = _picked_tablet(self.mgr)
        done_note(self.mgr, "devices", f"{self.mgr.tablets.get(tid, {}).get('name', 'The device')} is on {option}.")


FULL_MODES = {TABLET: "Tablet", SET: "Set by schedule"}


class FullMode(_Sel):
    """Full brightness mode (0.8.2) of the schedule picked at the top: Tablet leaves screen brightness to the
    tablet (its own setting or Adaptive brightness; Fully's Screen Brightness is cleared), Set by schedule sets it
    at each step."""
    _attr_icon = "mdi:brightness-7"

    def _opts(self) -> list[str]:
        return list(FULL_MODES.values())

    @property
    def current_option(self) -> str:
        return FULL_MODES[self.mgr.schedules[_edit_id(self.mgr)].get("full_mode", SET)]

    async def async_select_option(self, option: str) -> None:
        from . import accounts  # noqa: PLC0415
        if not accounts.is_admin(self.mgr, self._context):          # 0.8.3: admins only
            _fail(self.mgr, "Only an admin can change Full Brightness Mode.")
        await super().async_select_option(option)

    def _pick(self, option: str) -> None:
        mgr = self.mgr
        mode = next((k for k, v in FULL_MODES.items() if v == option), None)
        sid = _edit_id(mgr)
        if not mode or mgr.schedules[sid].get("full_mode") == mode:
            return
        mgr.schedules[sid]["full_mode"] = mode
        _changed(mgr, sid)
        name = mgr.schedules[sid]["name"]
        if mode == SET:
            _done(mgr, f"{name}: screen brightness is set by the schedule's steps. On Samsung tablets this turns "
                       "Adaptive brightness off, and going back to Tablet won't turn it back on.")
            return
        devs = sorted(device_label(mgr, fd) for fd in fully_devices(mgr.hass, mgr) if schedule_of(mgr, fd.id) == sid)
        _done(mgr, f"{name}: screen brightness is left to each tablet." + (
            f" Turn Adaptive brightness back on by hand (Settings › Display) on: {', '.join(devs)}." if devs else ""))


def entities(mgr, platform: str) -> list:
    if platform == "select":
        return [SchedPick(mgr, M, "sched_edit", "Schedule"),
                SchedPick(mgr, M, "sched_target", "Assign schedule"),
                SchedPick(mgr, M, "sched_from", "Move from schedule"),
                SchedPick(mgr, M, "sched_to", "Move to schedule"),
                SchedPick(mgr, M, "sched_new", "Schedule for new devices"),
                DevicePick(mgr, M, "sched_device", "Schedule devices"),
                StepPick(mgr, M, "sched_step", "Schedule step"),
                StepAt(mgr, M, "sched_at", "Step time"),
                DeviceSchedule(mgr, M, "device_schedule", "Device schedule"),
                FullMode(mgr, M, "sched_full_mode", "Full brightness mode")]
    if platform == "number":
        return [StepNumber(mgr, M, "sched_saver", "Step screensaver brightness", 0, 255, 1, "mdi:brightness-4"),
                StepNumber(mgr, M, "sched_full", "Step full brightness", 0, 255, 1, "mdi:brightness-7"),
                StepNumber(mgr, M, "sched_offset", "Step minutes before or after", -240, 240, 5, "mdi:timer-sand")]
    if platform == "time":
        return [StepClock(mgr, M, "sched_clock", "Step clock time")]
    if platform == "text":
        return [SchedText(mgr, M, "sched_name", "Schedule name")]
    if platform == "switch":
        return [KeepSwitch(mgr, M, "sched_keep", "Keep levels in step")]
    if platform == "button":
        return [SchedButton(mgr, M, f, n, i) for f, n, i in (
            ("sched_add", "Add schedule", "mdi:plus"), ("sched_rename", "Rename schedule", "mdi:rename-box"),
            ("sched_remove_go", "Remove schedule", "mdi:delete"), ("sched_step_add", "Add step", "mdi:plus"),
            ("sched_step_remove", "Remove step", "mdi:delete"), ("sched_assign_go", "Assign", "mdi:check-bold"),
            ("sched_move_go", "Move all", "mdi:arrow-right-bold"),
            ("sched_apply", "Send levels now", "mdi:send"))]
    if platform == "sensor":
        return [SchedSensor(mgr, M, "device_schedules", "Device schedules")]
    return []


# ---------------- Fully controls on each paired device ----------------

def _fully_of(mgr, key: str) -> FullyDevice | None:
    tid = key[len(TABLET_PREFIX):]
    fid = mgr.fully.get(tid, {}).get("id")
    return next((fd for fd in fully_devices(mgr.hass, mgr) if fd.id == fid), None) if fid else None


FULLY_BUTTONS = (("fully_restart", "Restart Fully", "mdi:restart", "button", "press", "restartApp"),
                 ("fully_start_url", "Load start URL", "mdi:home-import-outline", "button", "press", "loadStartUrl"),
                 ("fully_screen_on", "Screen on", "mdi:monitor", "switch", "turn_on", "screenOn"),
                 ("fully_saver_start", "Start screensaver", "mdi:play", "switch", "turn_on", "screensaver"),
                 ("fully_saver_stop", "Stop screensaver", "mdi:stop", "switch", "turn_off", "screensaver"))


class FullyButton(ScreensaverEntity, ButtonEntity):
    """A Fully Kiosk control on the device (it uses the matched Fully Kiosk Browser device)."""

    def __init__(self, mgr, key, spec) -> None:
        super().__init__(mgr, key, spec[0], spec[1])
        self._attr_icon, self._spec = spec[2], spec

    @property
    def available(self) -> bool:
        fd = _fully_of(self.mgr, self.key)
        return bool(fd and fd.ents.get(self._spec[5]))

    async def async_press(self) -> None:
        fd = _fully_of(self.mgr, self.key)
        ent = fd.ents.get(self._spec[5]) if fd else None
        if not ent:
            raise HomeAssistantError("No Fully Kiosk Browser device is matched to this device.")
        await self.mgr.hass.services.async_call(self._spec[3], self._spec[4], {"entity_id": ent}, blocking=True)


class FullySaverTimer(ScreensaverEntity, NumberEntity):
    """Screensaver timer: Fully's seconds of no touch before the screensaver starts."""
    _attr_icon = "mdi:timer-outline"
    _attr_native_min_value, _attr_native_max_value, _attr_native_step = 10, 3600, 5
    _attr_native_unit_of_measurement = "s"
    _attr_mode = NumberMode.BOX

    def _ent(self) -> str | None:
        fd = _fully_of(self.mgr, self.key)
        return fd.ents.get("timeToScreensaverV2") if fd else None

    @property
    def available(self) -> bool:
        return bool(self._ent())

    @property
    def native_value(self) -> float | None:
        st = self.mgr.hass.states.get(self._ent() or "")
        try:
            return float(st.state) if st else None
        except ValueError:
            return None

    async def async_set_native_value(self, value: float) -> None:
        ent = self._ent()
        if not ent:
            raise HomeAssistantError("No Fully Kiosk Browser device is matched to this device.")
        await self.mgr.hass.services.async_call("number", "set_value", {"entity_id": ent, "value": int(value)},
                                                blocking=True)


def device_entities(mgr, platform: str) -> list:
    keys = [tablet_key(t) for t in mgr.tablets] if mgr.access == ACCESS_PAIRING else []
    if platform == "button":
        return [FullyButton(mgr, k, spec) for k in keys for spec in FULLY_BUTTONS]
    if platform == "number":
        return [FullySaverTimer(mgr, k, "fully_saver_timer", "Screensaver timer") for k in keys]
    return []
