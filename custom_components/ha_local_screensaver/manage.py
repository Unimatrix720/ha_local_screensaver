"""Screensaver Management and Dashboard Management devices (0.6.0): the dashboard's Management tab.

Screensaver Management holds what used to be only in Configure (calendars, alarm, photos, access and pairing,
screensavers and tablets) as entities with fixed IDs (select.ha_screensaver_management_access_mode on every install), so one
dashboard fits every install. Dashboard Management (0.6.1 name) holds the switches that show or hide each part of the
Management tab, Tablet access and pairing, and the Sidebar dashboard switch.
"""
from __future__ import annotations

import os
import re

from homeassistant.components.button import ButtonEntity
from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.components.select import SelectEntity
from homeassistant.components.sensor import SensorEntity
from homeassistant.components.switch import SwitchEntity
from homeassistant.components.text import TextEntity, TextMode
from homeassistant.core import callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.event import async_call_later
from homeassistant.util import dt as dt_util

from . import accounts, dashboard, files, sched_entities, schedules
from .const import (ACCESS_OPEN, ACCESS_PAIRING, ALARM_ICON_AUTO, ALARM_ICONS, ALARM_MODES, DASH_KEY,
                    DASH_SWITCHES, DEFAULT_KEY, MANAGE_KEY, NEW_NAME_MAX, OPT_ACCESS, OPT_ALARM_ICONS,
                    OPT_ALARM_PANEL, OPT_CALENDARS, OPT_DASHBOARD_PAIRING, OPT_PHOTO_LIBRARY, OPT_PHOTO_SIZE,
                    OPT_SCREENSAVERS, PHOTO_SIZES, VERSION)
from .entity import ScreensaverEntity
from . import activity, upkeep
from .manager import clean_folder, tablet_key

M = MANAGE_KEY
PICK_ADD = "Pick to add"
PICK_REMOVE = "Pick to remove"
NONE = "None"
CONFIRM_SECONDS = 60
ACCESS_LABELS = {ACCESS_OPEN: "Open", ACCESS_PAIRING: "Pairing"}


def _label(key: str) -> str:
    return key.replace("_", " ").capitalize()


def _note(mgr, page: str, msg: str, by: str | None = None) -> None:
    """Status: the last change made on the Management tab, which page it belongs to (each page shows only its
    own, for a few minutes), and (0.8.1) who made it: the person whose press or pick this is, "" when the
    integration did it by itself."""
    if by is None:
        by = activity.recent_user(mgr)
    mgr.m.update(note=msg, page=page, at=dt_util.utcnow().isoformat(), by=by or "")
    mgr._notify(M)


def _fail(mgr, page: str, msg: str):
    _note(mgr, page, msg)
    raise HomeAssistantError(msg)


def _done(mgr, page: str, msg: str, by: str | None = None) -> None:
    _note(mgr, page, msg, by)


done_note = _done


def _set_options(mgr, **changes) -> None:
    """Change the integration's options (the same ones Configure changes). The integration reloads."""
    mgr.hass.config_entries.async_update_entry(mgr.entry, options={**mgr.entry.options, **changes})


def entities(mgr, platform: str) -> list:
    """The Screensaver Management and Dashboard Management entities for one platform (and Device Schedules')."""
    from . import upkeep_entities  # noqa: PLC0415
    from . import browse  # noqa: PLC0415
    return (_entities(mgr, platform) + sched_entities.entities(mgr, platform) + _checkin_entities(mgr, platform)
            + upkeep_entities.entities(mgr, platform) + browse.entities(mgr, platform))


def _checkin_target(mgr) -> str | None:
    """Devices page (Pairing mode): the picked device. Screensavers page (Open mode): the picked screensaver."""
    if mgr.access == ACCESS_PAIRING:
        tid = _picked_tablet(mgr)
        return tablet_key(tid) if tid else None
    pick = mgr.m.get("checkin_screen")
    return pick if pick in mgr.screensavers else next(iter(mgr.screensavers), None)


def _checkin_entities(mgr, platform: str) -> list:
    if platform == "switch":
        return [CheckinPick(mgr, M, "checkin_alerts", "Device check-in alerts"),
                CheckinPick(mgr, M, "new_checkin_alerts", "New device check-in alerts"),
                ConfirmSwitch(mgr, M, "sched_remove_confirm", "Schedule remove confirm")]
    if platform == "number":
        return [CheckinMinutes(mgr, M, "checkin_after", "Device check-in alert after"),
                CheckinMinutes(mgr, M, "new_checkin_after", "New device check-in alert after")]
    if platform == "select":
        return [CheckinScreen(mgr, M, "checkin_screen", "Check-in screensaver")]
    return []


def _entities(mgr, platform: str) -> list:
    if platform == "select":
        return [CalendarSelect(mgr, M, "calendar_add", "Calendar add", True),
                CalendarSelect(mgr, M, "calendar_remove", "Calendar remove", False),
                RoomSelect(mgr, M, "room_add", "Add room from calendar"),
                AlarmPanelSelect(mgr, M, "alarm_panel", "Alarm panel"),
                AlarmModeSelect(mgr, M, "alarm_mode", "Alarm mode"),
                AlarmIconSelect(mgr, M, "alarm_mode_icon", "Alarm mode icon"),
                OptionSelect(mgr, M, "photo_size", "Photo size"),
                OptionSelect(mgr, M, "access_mode", "Access mode"),
                PairScreensaver(mgr, M, "pairing_screensaver", "Pairing screensaver"),
                RequestSelect(mgr, M, "pairing_request", "Pairing request"),
                TabletSelect(mgr, M, "tablet", "Device"),
                TabletShows(mgr, M, "tablet_screensaver", "Device assigned screensaver"),
                ScreenPick(mgr, M, "rename", "Rename screensaver"),
                ScreenPick(mgr, M, "remove", "Remove screensaver"),
                ReloadPick(mgr, M, "reload", "Screens"),
                OnlinePick(mgr, M, "online_pick", "Online calendar")]
    if platform == "text":
        return [LibraryText(mgr, M, "photo_library", "Photo library"),
                OnlineText(mgr, M, "online_name", "Online calendar name"),
                OnlineText(mgr, M, "online_link", "Online calendar link"),
                MText(mgr, M, "pair_code", "Pairing code"),
                MText(mgr, M, "pair_name", "Pairing device name"),
                MText(mgr, M, "rename_to", "Rename to")]
    if platform == "switch":
        return ([DashSwitch(mgr, DASH_KEY, f, n, i) for f, n, i in DASH_SWITCHES]
                + [DashboardPairing(mgr, DASH_KEY, "access", "Device access and pairing"),
                   ConfirmSwitch(mgr, M, "remove_confirm", "Remove confirm"),
                   ConfirmSwitch(mgr, M, "access_mode_confirm", "Access mode confirm"),
                   ConfirmSwitch(mgr, M, "photo_size_confirm", "Photo size confirm"),
                   ConfirmSwitch(mgr, M, "empty_trash_confirm", "Empty trash confirm")])
    if platform == "number":
        return [TrashKeepDays(mgr, M, "trash_keep_days", "Trash keep days")]
    if platform == "button":
        return [MButton(mgr, M, f, n, i) for f, n, i in BUTTONS] + [
            MButton(mgr, DASH_KEY, "rebuild", "Rebuild dashboard", "mdi:view-dashboard-edit")]
    if platform == "sensor":
        return [ListSensor(mgr, M, f, n, i) for f, n, i in SENSORS] + [DashboardSensor(mgr, M, "dashboard",
                                                                                      "Dashboard")]
    return []


# ---------------- Dashboard Management device ----------------
class CheckinPick(ScreensaverEntity, SwitchEntity):
    """Device check-in alerts (the picked device; Open mode: the picked screensaver) / New device check-in alerts."""
    _attr_icon = "mdi:bell-ring-outline"

    @property
    def is_on(self) -> bool:
        if self.field == "new_checkin_alerts":
            return self.mgr.new_checkin_on()
        t = _checkin_target(self.mgr)
        return bool(t and self.mgr.checkin_on(t))

    async def _set(self, on: bool) -> None:
        if self.field == "new_checkin_alerts":
            self.mgr.set_new_checkin(on=on)
            return
        t = _checkin_target(self.mgr)
        if not t:
            raise HomeAssistantError("There's no device to set.")
        self.mgr.set_checkin(t, on)

    async def async_turn_on(self, **kwargs) -> None:
        await self._set(True)

    async def async_turn_off(self, **kwargs) -> None:
        await self._set(False)


class CheckinMinutes(ScreensaverEntity, NumberEntity):
    """Device check-in alert after / New device check-in alert after (minutes)."""
    _attr_icon = "mdi:timer-alert-outline"
    _attr_native_min_value, _attr_native_max_value, _attr_native_step = 5, 1440, 5
    _attr_native_unit_of_measurement = "min"
    _attr_mode = NumberMode.BOX

    @property
    def native_value(self) -> float | None:
        if self.field == "new_checkin_after":
            return self.mgr.new_checkin_minutes()
        t = _checkin_target(self.mgr)
        return self.mgr.offline_minutes(t) if t else None

    async def async_set_native_value(self, value: float) -> None:
        if self.field == "new_checkin_after":
            self.mgr.set_new_checkin(minutes=max(5, int(value)))
            return
        t = _checkin_target(self.mgr)
        if not t:
            raise HomeAssistantError("There's no device to set.")
        self.mgr.set_offline(t, max(5, int(value)))


class CheckinScreen(ScreensaverEntity, SelectEntity):
    """Check-in screensaver (Open mode): whose check-in alerts the Screensavers page sets."""
    _attr_icon = "mdi:monitor-dashboard"

    def _names(self) -> dict[str, str]:
        return {n: k for k, n in sorted(self.mgr.screensavers.items(), key=lambda x: x[1].lower())}

    @property
    def options(self) -> list[str]:
        return list(self._names()) or [NONE]

    @property
    def current_option(self) -> str:
        t = _checkin_target(self.mgr) if self.mgr.access != ACCESS_PAIRING else None
        return self.mgr.screensavers.get(t, NONE) if t else (self.options[0])

    async def async_select_option(self, option: str) -> None:
        self.mgr.m["checkin_screen"] = self._names().get(option, "")
        self.mgr._notify(M)


class DashSwitch(ScreensaverEntity, SwitchEntity):
    """Dashboard Management: show or hide one part of the Management tab (for everyone who opens the dashboard), or
    the built-in Screensaver dashboard in the sidebar."""

    def __init__(self, mgr, key, field, name, icon) -> None:
        super().__init__(mgr, key, field, name)
        self._attr_icon = icon

    @property
    def is_on(self) -> bool:
        return bool(self.mgr.dash.get(self.field))

    async def _set(self, on: bool) -> None:
        self.mgr.dash[self.field] = on
        self.mgr._save()
        if self.field == "sidebar":
            dashboard.async_apply(self.mgr.hass, self.mgr)
        if self.field == "kiosk_mode":                # adds or takes away the kiosk_mode part of the dashboard
            await accounts.async_check_kiosk(self.mgr)
            accounts.async_changed(self.mgr)
        self.mgr._notify(DASH_KEY)

    async def async_turn_on(self, **kwargs) -> None:
        await self._set(True)

    async def async_turn_off(self, **kwargs) -> None:
        await self._set(False)


class DashboardSensor(ScreensaverEntity, SensorEntity):
    """Dashboard: Loaded, Off or Failed, with the link to the paste-ready YAML file."""
    _attr_icon = "mdi:view-dashboard"

    @property
    def native_value(self) -> str:
        return self.mgr.dash_state["state"]

    @property
    def extra_state_attributes(self) -> dict:
        return {"version": VERSION, "yaml_link": dashboard.YAML_LINK, "error": self.mgr.dash_state["error"] or None,
                "sidebar_path": "/screensaver-dashboard"}


# ---------------- selects ----------------
class _MSelect(ScreensaverEntity, SelectEntity):
    _attr_icon = "mdi:form-dropdown"

    def _choices(self) -> list[str]:
        return []

    @property
    def options(self) -> list[str]:
        return self._choices()

    async def async_select_option(self, option: str) -> None:
        self._pick(option)
        self.async_write_ha_state()

    def _pick(self, option: str) -> None:
        raise NotImplementedError


class CalendarSelect(_MSelect):
    """Calendar add / remove: the calendars the screensavers can use (Configure > Calendars), one at a time."""
    _attr_icon = "mdi:calendar-plus"

    def __init__(self, mgr, key, field, name, add) -> None:
        super().__init__(mgr, key, field, name)
        self.add = add
        if not add:
            self._attr_icon = "mdi:calendar-remove"

    def _pool(self) -> dict[str, str]:
        pool = self.mgr.calendars
        cals = [c for c in self.mgr.hass.states.async_entity_ids("calendar") if c not in pool] if self.add else pool
        return self.mgr.calendar_labels(sorted(cals))

    def _choices(self) -> list[str]:
        return [PICK_ADD if self.add else PICK_REMOVE, *self._pool()]

    @property
    def current_option(self) -> str:
        return PICK_ADD if self.add else PICK_REMOVE

    def _pick(self, option: str) -> None:
        cal = self._pool().get(option)
        if not cal:
            return
        cals = self.mgr.calendars
        cals = [*cals, cal] if self.add else [c for c in cals if c != cal]
        _done(self.mgr, "calendars", f"{'Added' if self.add else 'Removed'} calendar {option}.")
        _set_options(self.mgr, **{OPT_CALENDARS: cals})


class RoomSelect(_MSelect):
    """Add room from calendar: a screensaver named after the calendar, showing just it (like Configure > Add
    rooms from calendars)."""
    _attr_icon = "mdi:door-open"

    def _pool(self) -> dict[str, str]:
        return self.mgr.calendar_labels(sorted(self.mgr.hass.states.async_entity_ids("calendar")))

    def _choices(self) -> list[str]:
        return [PICK_ADD, *self._pool()]

    @property
    def current_option(self) -> str:
        return PICK_ADD

    def _pick(self, option: str) -> None:
        cal = self._pool().get(option)
        if not cal:
            return
        mgr = self.mgr
        added, skipped = mgr.add_rooms([cal])
        if not added:
            _fail(mgr, "calendars", f"There is already a screensaver named {', '.join(skipped) or option}.")
        _done(mgr, "calendars", f"Added screensaver {added[0]}, showing calendar {option}.")
        _set_options(mgr, **{OPT_CALENDARS: list(dict.fromkeys([*mgr.calendars, cal])),
                             OPT_SCREENSAVERS: {**mgr.screensavers, **mgr.new_rooms}})


class AlarmPanelSelect(_MSelect):
    """Alarm panel for the whole install (None = no alarm anywhere)."""
    _attr_icon = "mdi:shield-home"

    def _pool(self) -> dict[str, str]:
        out = {}
        for ent in sorted(self.mgr.hass.states.async_entity_ids("alarm_control_panel")):
            st = self.mgr.hass.states.get(ent)
            name = (st.attributes.get("friendly_name") if st else None) or ent
            out[name if name not in out else f"{name} ({ent})"] = ent
        return out

    def _choices(self) -> list[str]:
        pool = self._pool()
        cur = self.mgr.alarm_panel
        if cur and cur not in pool.values():
            pool[cur] = cur                                    # set but gone: still shown so it can be changed
        return [NONE, *pool]

    @property
    def current_option(self) -> str:
        cur = self.mgr.alarm_panel
        return next((n for n, e in self._pool().items() if e == cur), cur or NONE)

    def _pick(self, option: str) -> None:
        panel = "" if option == NONE else self._pool().get(option, option)
        if panel == self.mgr.alarm_panel:
            return
        _done(self.mgr, "alarm", f"Alarm panel: {option}.")
        _set_options(self.mgr, **{OPT_ALARM_PANEL: panel})


def _panel_modes(mgr) -> list[str]:
    panel = mgr.alarm_panel
    st = mgr.hass.states.get(panel) if panel else None
    feats = int(st.attributes.get("supported_features", 0) or 0) if st else 0
    return [m for m, bit in ALARM_MODES if bit is None or not feats or feats & bit] if panel else []


class AlarmModeSelect(_MSelect):
    """Alarm mode: which of the panel's modes Alarm mode icon changes."""
    _attr_icon = "mdi:shield-sync"

    @property
    def available(self) -> bool:
        return bool(self.mgr.alarm_panel)

    def _choices(self) -> list[str]:
        return [_label(m) for m in _panel_modes(self.mgr)] or [NONE]

    @property
    def current_option(self) -> str:
        modes = _panel_modes(self.mgr)
        mode = self.mgr.m.get("alarm_mode") if self.mgr.m.get("alarm_mode") in modes else (modes[0] if modes else "")
        return _label(mode) if mode else NONE

    def _pick(self, option: str) -> None:
        self.mgr.m["alarm_mode"] = next((m for m in _panel_modes(self.mgr) if _label(m) == option), "")
        self.mgr._notify(M)


class AlarmIconSelect(_MSelect):
    """Alarm mode icon: the icon the screens show for the mode picked in Alarm mode (Automatic = the usual one)."""
    _attr_icon = "mdi:shield-star"

    @property
    def available(self) -> bool:
        return bool(self.mgr.alarm_panel)

    def _mode(self) -> str:
        modes = _panel_modes(self.mgr)
        return self.mgr.m.get("alarm_mode") if self.mgr.m.get("alarm_mode") in modes else (modes[0] if modes else "")

    def _choices(self) -> list[str]:
        return [_label(ALARM_ICON_AUTO), *(_label(i) for i in ALARM_ICONS)]

    @property
    def current_option(self) -> str:
        icons = self.mgr.entry.options.get(OPT_ALARM_ICONS, {}).get(self.mgr.alarm_panel, {})
        return _label(icons.get(self._mode(), ALARM_ICON_AUTO))

    def _pick(self, option: str) -> None:
        mode, panel = self._mode(), self.mgr.alarm_panel
        if not mode:
            return
        icon = next((i for i in [ALARM_ICON_AUTO, *ALARM_ICONS] if _label(i) == option), ALARM_ICON_AUTO)
        all_icons = {k: dict(v) for k, v in self.mgr.entry.options.get(OPT_ALARM_ICONS, {}).items()}
        mine = all_icons.setdefault(panel, {})
        if icon == ALARM_ICON_AUTO:
            mine.pop(mode, None)
        else:
            mine[mode] = icon
        if not mine:
            all_icons.pop(panel, None)
        _done(self.mgr, "alarm", f"{_label(mode)} shows the {option.lower()} icon.")
        _set_options(self.mgr, **{OPT_ALARM_ICONS: all_icons})


class OptionSelect(_MSelect):
    """Photo size (whole install; changing it rebuilds the photo copies) and Access mode (Open or Pairing). 0.6.2:
    picking only sets what to change to; the change happens with its confirm switch on and its Apply button."""

    def __init__(self, mgr, key, field, name) -> None:
        super().__init__(mgr, key, field, name)
        self._attr_icon = "mdi:image-size-select-large" if field == "photo_size" else "mdi:lock"

    def _choices(self) -> list[str]:
        return list(PHOTO_SIZES) if self.field == "photo_size" else list(ACCESS_LABELS.values())

    @property
    def current_option(self) -> str:
        return pending(self.mgr, self.field) or now_value(self.mgr, self.field)

    def _pick(self, option: str) -> None:
        self.mgr.m[self.field + "_new"] = "" if option == now_value(self.mgr, self.field) else option
        self.mgr.m[self.field + "_confirm"] = False         # a new pick needs a new confirmation
        self.mgr._notify(M)


def now_value(mgr, field: str) -> str:
    return mgr.photo_size if field == "photo_size" else ACCESS_LABELS[mgr.access]


def pending(mgr, field: str) -> str:
    """The Access mode / Photo size picked but not applied yet ("" = none)."""
    new = mgr.m.get(field + "_new") or ""
    return "" if new == now_value(mgr, field) else new


def _screen_names(mgr) -> dict[str, str]:
    """{shown name: key} for the Default and every screensaver."""
    return {mgr.screen_label(k): k for k in mgr.screen_keys()}


class PairScreensaver(_MSelect):
    """Pairing screensaver: what a tablet paired here shows."""
    _attr_icon = "mdi:monitor-dashboard"

    def _choices(self) -> list[str]:
        return list(_screen_names(self.mgr))

    @property
    def current_option(self) -> str:
        return self.mgr.screen_label(self.mgr.pair_form.get("screensaver") or DEFAULT_KEY)

    def _pick(self, option: str) -> None:
        self.mgr.pair_form["screensaver"] = _screen_names(self.mgr).get(option, DEFAULT_KEY)
        self.mgr._notify(M)


def _waiting(mgr) -> list[tuple[str, dict, str]]:
    """(request id, request, how long it's waited) for the tablets waiting to pair, oldest first."""
    import time  # noqa: PLC0415
    now = time.monotonic()
    out = []
    for pid, r in sorted(((p, r) for p, r in mgr.pending.items() if r["secret"] is None),
                         key=lambda x: x[1]["created"]):
        mins = int((now - r.get("first", r["created"])) // 60)
        out.append((pid, r, "just now" if mins < 1 else f"{mins} min ago"))
    return out


def show_codes(mgr) -> bool:
    """Show pairing codes (Dashboard Management, 0.6.4): the waiting tablets' codes are on the dashboard, and
    picking a request fills in its code (pair by address, off site or with a stack of tablets)."""
    return bool(mgr.dash.get("show_codes", True))


def _requests(mgr) -> dict[str, str]:
    """{label: request id}: "192.168.1.41 · 482913 · 2 min ago" (the code only with Show pairing codes on)."""
    codes = show_codes(mgr)
    return {" · ".join([r["ip"], *([r["code"]] if codes else []), age]): pid for pid, r, age in _waiting(mgr)}


class RequestSelect(_MSelect):
    """Pairing request: the waiting tablet Pairing deny throws away."""
    _attr_icon = "mdi:cellphone-key"

    def _choices(self) -> list[str]:
        return list(_requests(self.mgr)) or [NONE]

    @property
    def current_option(self) -> str:
        reqs = _requests(self.mgr)
        return next((n for n, p in reqs.items() if p == self.mgr.m.get("request")), next(iter(reqs), NONE))

    def _pick(self, option: str) -> None:
        pid = _requests(self.mgr).get(option, "")
        self.mgr.m["request"] = pid
        req = self.mgr.pending.get(pid)
        if req and (show_codes(self.mgr) or accounts.is_admin(self.mgr, self._context)):   # 0.7.1: admins too
            self.mgr.pair_form["code"] = req["code"]         # Pair tablet uses this request's code
        self.mgr._notify(M)


def _tablets(mgr) -> dict[str, str]:
    return {rec.get("name", tid): tid for tid, rec in sorted(mgr.tablets.items(), key=lambda x: x[1].get("name", ""))}


def _picked_tablet(mgr) -> str:
    tabs = _tablets(mgr)
    return mgr.m.get("tablet") if mgr.m.get("tablet") in tabs.values() else next(iter(tabs.values()), "")


class TabletSelect(_MSelect):
    """Tablet: the paired tablet Tablet screensaver and Tablet unpair act on."""
    _attr_icon = "mdi:tablet"

    def _choices(self) -> list[str]:
        return list(_tablets(self.mgr)) or [NONE]

    @property
    def current_option(self) -> str:
        tid = _picked_tablet(self.mgr)
        return self.mgr.tablets[tid].get("name", tid) if tid else NONE

    def _pick(self, option: str) -> None:
        self.mgr.m["tablet"] = _tablets(self.mgr).get(option, "")
        self.mgr._notify(M)


class TabletShows(_MSelect):
    """Tablet screensaver: what the picked tablet shows (changes right away)."""
    _attr_icon = "mdi:monitor-dashboard"

    @property
    def available(self) -> bool:
        return bool(_picked_tablet(self.mgr))

    def _choices(self) -> list[str]:
        return list(_screen_names(self.mgr))

    @property
    def current_option(self) -> str | None:
        tid = _picked_tablet(self.mgr)
        return self.mgr.screen_label(self.mgr.screen_for_tablet(tid)) if tid else None

    def _pick(self, option: str) -> None:
        tid = _picked_tablet(self.mgr)
        key = _screen_names(self.mgr).get(option)
        if tid and key:
            self.mgr.set_tablet_screensaver(tid, key)
            _done(self.mgr, "screens", f"Device {self.mgr.tablets[tid].get('name', tid)} is assigned {option}.")


class ScreenPick(_MSelect):
    """Rename screensaver / Remove screensaver: which screensaver (not the Default)."""
    _attr_icon = "mdi:monitor-dashboard"

    def _names(self) -> dict[str, str]:
        return {n: k for k, n in sorted(self.mgr.screensavers.items(), key=lambda x: x[1].lower())}

    def _choices(self) -> list[str]:
        return list(self._names()) or [NONE]

    @property
    def current_option(self) -> str:
        names = self._names()
        return next((n for n, k in names.items() if k == self.mgr.m.get(self.field)), next(iter(names), NONE))

    def _pick(self, option: str) -> None:
        self.mgr.m[self.field] = self._names().get(option, "")
        if self.field == "remove":
            self.mgr.m["confirm"] = False                  # a new pick needs a new confirmation
        self.mgr._notify(M)


ALL_SCREENS = "All screens"


def _reload_targets(mgr) -> dict[str, str]:
    """{label: device key} for Screens: every screen, each screensaver (its screens), each paired tablet."""
    out = {ALL_SCREENS: DEFAULT_KEY}
    out.update({n: k for k, n in sorted(mgr.screensavers.items(), key=lambda x: x[1].lower())})
    if mgr.access == ACCESS_PAIRING:
        out.update({f"Device {n}": tablet_key(t) for n, t in _tablets(mgr).items()})
    return out


def picked_reload(mgr) -> tuple[str, str]:
    targets = _reload_targets(mgr)
    label = next((n for n, k in targets.items() if k == mgr.m.get("reload")), ALL_SCREENS)
    return targets[label], label.lower() if label == ALL_SCREENS else label


class ReloadPick(_MSelect):
    """Screens: what Page reload and Photo next act on (All screens, a screensaver's screens, or one tablet)."""
    _attr_icon = "mdi:monitor-multiple"

    def _choices(self) -> list[str]:
        return list(_reload_targets(self.mgr))

    @property
    def current_option(self) -> str:
        targets = _reload_targets(self.mgr)
        return next((n for n, k in targets.items() if k == self.mgr.m.get("reload")), ALL_SCREENS)

    def _pick(self, option: str) -> None:
        self.mgr.m["reload"] = _reload_targets(self.mgr).get(option, DEFAULT_KEY)
        self.mgr._notify(M)


def picked_screen(mgr, field: str) -> str:
    names = {k for k in mgr.screensavers}
    if mgr.m.get(field) in names:
        return mgr.m[field]
    return min(names, key=lambda k: mgr.screensavers[k].lower()) if names else ""


# ---------------- texts ----------------
class MText(ScreensaverEntity, TextEntity):
    """Pairing code / Pairing tablet name (the same form as the Screensaver Editor's), Rename to."""
    _attr_native_max = 64

    def __init__(self, mgr, key, field, name) -> None:
        super().__init__(mgr, key, field, name)
        self._attr_icon = {"pair_code": "mdi:numeric", "pair_name": "mdi:rename-outline"}.get(field, "mdi:rename")

    @property
    def native_value(self) -> str:
        if self.field == "pair_code":
            return self.mgr.pair_form.get("code", "")
        if self.field == "pair_name":
            return self.mgr.pair_form.get("name", "")
        return self.mgr.m.get("rename_to", "")

    async def async_set_value(self, value: str) -> None:
        value = (value or "").strip()
        if self.field == "pair_code":
            self.mgr.pair_form["code"] = value
        elif self.field == "pair_name":
            self.mgr.pair_form["name"] = value
        else:
            self.mgr.m["rename_to"] = value[:NEW_NAME_MAX]
        self.mgr._notify(M)


class LibraryText(ScreensaverEntity, TextEntity):
    """Photo library: the folder in /media whose subfolders the Photo folder lists offer (Wallpapers, or
    /media/Wallpapers). It has to exist."""
    _attr_icon = "mdi:folder-image"
    _attr_native_max = 255

    @property
    def native_value(self) -> str:
        return self.mgr.photo_library

    async def async_set_value(self, value: str) -> None:
        folder = clean_folder(value)
        if not folder:
            _fail(self.mgr, "photos", "Type a folder in the media folder, like Wallpapers or /media/Wallpapers.")
        root = self.mgr._media_root()
        ok = bool(root) and await self.mgr.hass.async_add_executor_job(os.path.isdir, os.path.join(root, folder))
        if not ok:
            _fail(self.mgr, "photos", f"There's no folder /media/{folder}. Make it first, then type it again.")
        if folder != self.mgr.photo_library:
            _done(self.mgr, "photos", f"Photo library: /media/{folder}.")
            _set_options(self.mgr, **{OPT_PHOTO_LIBRARY: folder})


# ---------------- switches ----------------
class DashboardPairing(ScreensaverEntity, SwitchEntity):
    """Tablet access and pairing (Dashboard Management): shows the Access & Pairing page and lets tablets be paired
    from the dashboard (Pairing mode only). The same setting as Configure > Access > Allow dashboard pairing."""
    _attr_icon = "mdi:lock"

    @property
    def is_on(self) -> bool:
        return bool(self.mgr.entry.options.get(OPT_DASHBOARD_PAIRING))

    async def async_turn_on(self, **kwargs) -> None:
        _done(self.mgr, "access", "Pairing from the dashboard is on.")
        _set_options(self.mgr, **{OPT_DASHBOARD_PAIRING: True})

    async def async_turn_off(self, **kwargs) -> None:
        _done(self.mgr, "access", "Pairing from the dashboard is off.")
        _set_options(self.mgr, **{OPT_DASHBOARD_PAIRING: False})


class ConfirmSwitch(ScreensaverEntity, SwitchEntity):
    """Remove confirm / Access mode confirm / Photo size confirm: its button only works while this is on. It turns
    off by itself after a minute."""
    _attr_icon = "mdi:alert"
    _unsub = None

    @property
    def _flag(self) -> str:
        return "confirm" if self.field == "remove_confirm" else self.field

    @property
    def is_on(self) -> bool:
        return bool(self.mgr.m.get(self._flag))

    async def async_turn_on(self, **kwargs) -> None:
        self.mgr.m[self._flag] = True
        if self._unsub:
            self._unsub()

        @callback
        def off(_now) -> None:
            self._unsub = None
            self.mgr.m[self._flag] = False
            self.mgr._notify(M)

        self._unsub = async_call_later(self.mgr.hass, CONFIRM_SECONDS, off)
        self.async_on_remove(lambda: self._unsub() if self._unsub else None)
        self.mgr._notify(M)

    async def async_turn_off(self, **kwargs) -> None:
        self.mgr.m[self._flag] = False
        self.mgr._notify(M)


# ---------------- buttons ----------------
BUTTONS = [("open_manage", "Open manage catalog", "mdi:folder-open"),
           ("empty_trash", "Empty trash", "mdi:delete-empty"),
           ("online_add", "Add online calendar", "mdi:calendar-plus"),
           ("online_remove", "Remove online calendar", "mdi:calendar-remove"),
           ("page_reload", "Page reload", "mdi:refresh"),
           ("photo_next", "Photo next", "mdi:skip-next"),
           ("photo_rescan", "Photo rescan", "mdi:folder-refresh"),
           ("photo_cache_rebuild", "Photo cache rebuild", "mdi:database-refresh"),
           ("pair_tablet", "Pair device", "mdi:link-variant-plus"),
           ("pair_deny", "Pairing deny", "mdi:close-circle"),
           ("pair_clear", "Pairing clear requests", "mdi:playlist-remove"),
           ("tablet_unpair", "Remove device", "mdi:link-off"),
           ("access_apply", "Access mode apply", "mdi:lock-check"),
           ("size_apply", "Photo size apply", "mdi:image-size-select-large"),
           ("rename_go", "Rename screensaver", "mdi:rename"),
           ("remove_go", "Remove screensaver", "mdi:delete"),
           ("change_password", "Change Screensaver User password", "mdi:form-textbox-password")]


class MButton(ScreensaverEntity, ButtonEntity):

    def __init__(self, mgr, key, field, name, icon) -> None:
        super().__init__(mgr, key, field, name)
        self._attr_icon = icon

    async def async_press(self) -> None:  # noqa: C901
        mgr, f = self.mgr, self.field
        if f == "rebuild":
            await accounts.async_check_kiosk(mgr)
            accounts.async_changed(mgr)
            return
        if f == "change_password":
            if not mgr.accounts.get("user"):
                _fail(mgr, "access", "Screensaver User isn't set up (Settings › Devices & services › HA Local "
                      "Screensaver › Configure › Users).")
            accounts.new_password_link(mgr)
            _done(mgr, "access", "A Change password link is ready below. Open it within 5 minutes; it works once.")
        elif f == "open_manage":
            files.new_link(mgr)
            _done(mgr, "files", "A new Manage catalog link is ready below. Open it within 5 minutes; it works once.")
        elif f == "empty_trash":
            if not mgr.m.get("empty_trash_confirm"):
                _fail(mgr, "files", "Turn on Empty trash confirm first (it turns off by itself after a minute).")
            mgr.m["empty_trash_confirm"] = False
            n = await files.async_purge(mgr)
            _done(mgr, "files", f"Emptied the trash: {n} file{'s' if n != 1 else ''} deleted for good.")
        elif f == "online_add":
            await add_online(mgr, accounts.is_admin(mgr, self._context))
        elif f == "online_remove":
            await remove_online(mgr, accounts.is_admin(mgr, self._context))
        elif f in ("page_reload", "photo_next"):
            key, label = picked_reload(mgr)
            mgr.bump(key, "reload" if f == "page_reload" else "next")
            _done(mgr, "screens", f"{'Reloading' if f == 'page_reload' else 'Next photo on'} {label}.")
        elif f == "photo_rescan":
            mgr.start_rescan()
            _done(mgr, "photos", "Rescanning the photo folders.")
        elif f == "photo_cache_rebuild":
            mgr.hass.async_create_task(mgr.async_rebuild_cache())
            _done(mgr, "photos", "Rebuilding the photo cache: every copy is made again.")
        elif f == "pair_tablet":
            if mgr.access != ACCESS_PAIRING:
                _fail(mgr, "access", "Access is Open: there's nothing to pair. Change Access mode to Pairing first.")
            try:
                note = mgr.dashboard_pair()
            except ValueError as err:
                _fail(mgr, "access", str(err))
            _done(mgr, "access", note)
        elif f == "pair_deny":
            reqs = _requests(mgr)
            pid = mgr.m.get("request") if mgr.m.get("request") in reqs.values() else next(iter(reqs.values()), "")
            if not pid:
                _fail(mgr, "access", "No device is waiting to pair.")
            ip = mgr.pending.pop(pid, {}).get("ip", "")
            mgr.m["request"] = ""
            mgr.check_pair_waiting()
            mgr._drop_expired()
            _done(mgr, "access", f"Denied the screen at {ip}. It can ask again.")
        elif f == "pair_clear":
            mgr.clear_pairing_requests()
            _done(mgr, "access", "Cleared every waiting pairing request.")
        elif f == "tablet_unpair":
            tid = _picked_tablet(mgr)
            if not tid:
                _fail(mgr, "screens", "There are no paired devices.")
            name = mgr.tablets[tid].get("name", tid)
            mgr.m["tablet"] = ""
            _done(mgr, "screens", f"Removed Device {name}. It asks to pair again next time it opens.")
            mgr.unpair(tid)
        elif f in ("access_apply", "size_apply"):
            self._apply("access_mode" if f == "access_apply" else "photo_size")
        elif f == "rename_go":
            self._rename()
        elif f == "remove_go":
            self._remove()

    def _apply(self, field: str) -> None:
        mgr = self.mgr
        page = "access" if field == "access_mode" else "photos"
        new = pending(mgr, field)
        label = "Access mode" if field == "access_mode" else "Photo size"
        if not new:
            _fail(mgr, page, f"Pick a different {label.lower()} first (it's {now_value(mgr, field)} now).")
        if not mgr.m.get(field + "_confirm"):
            _fail(mgr, page, f"Turn on {label} confirm first (it turns off by itself after a minute).")
        mgr.m.update({field + "_new": "", field + "_confirm": False})
        if field == "photo_size":
            _done(mgr, page, f"Photo size {new}: every photo copy is being made again.")
            _set_options(mgr, **{OPT_PHOTO_SIZE: new})
        else:
            mode = next(k for k, v in ACCESS_LABELS.items() if v == new)
            _done(mgr, page, f"Access: {new}." + (" Every screen now asks to pair." if mode == ACCESS_PAIRING
                                                  else " Every screen on the network can show a screensaver."))
            _set_options(mgr, **{OPT_ACCESS: mode})

    def _rename(self) -> None:
        mgr = self.mgr
        slug = picked_screen(mgr, "rename")
        if not slug:
            _fail(mgr, "screens", "There are no screensavers to rename (the Default keeps its name).")
        try:
            name = mgr.check_rename(slug, mgr.m.get("rename_to", ""))
        except ValueError as err:
            _fail(mgr, "screens", str(err))
        old = mgr.screensavers[slug]
        mgr.m["rename_to"] = ""
        _done(mgr, "screens", f"Renamed {old} to {name}. Its devices keep it.")
        mgr.rename_screensaver(slug, name)

    def _remove(self) -> None:
        mgr = self.mgr
        slug = picked_screen(mgr, "remove")
        if not slug:
            _fail(mgr, "screens", "There are no screensavers to remove (the Default can't be removed).")
        if not mgr.m.get("confirm"):
            _fail(mgr, "screens", "Turn on Remove confirm first (it turns off by itself after a minute).")
        name = mgr.screensavers[slug]
        moved = sum(1 for r in mgr.tablets.values() if r.get("screensaver") == slug)
        mgr.m.update(confirm=False, remove="")
        mgr.remove_screensaver_data(slug)
        opts = dict(mgr.screensavers)
        opts.pop(slug, None)
        _done(mgr, "screens", f"Removed screensaver {name}." + (f" {moved} tablet{'s' if moved != 1 else ''} now show the "
                                                      "Default." if moved else ""))
        _set_options(mgr, **{OPT_SCREENSAVERS: opts})


# ---------------- sensors ----------------
SENSORS = [("calendars", "Calendars", "mdi:calendar-multiple"),
           ("photo_folders", "Photo folders", "mdi:folder-image"),
           ("photo_cache", "Photo cache", "mdi:database"),
           ("pairing_requests", "Pairing requests", "mdi:cellphone-key"),
           ("tablets", "Devices", "mdi:tablet-cellphone"),
           ("screensavers", "Screensavers", "mdi:monitor-dashboard"),
           ("status", "Status", "mdi:information-outline"),
           ("files", "Files", "mdi:folder-image"),
           ("accounts", "Logins", "mdi:account-key")]


class ListSensor(ScreensaverEntity, SensorEntity):
    """Counts and lists for the Management tab, and Status (the last thing done there)."""
    # who is editing changes often; 0.8.5: the tables (devices, screensavers, folders, calendars, requests) are only
    # for the dashboard: kept out of history so the database doesn't grow with every check-in
    _unrecorded_attributes = frozenset({"activity", "tablets", "screensavers", "folders", "calendars", "requests",
                                        "online", "upkeep", "logins", "users"})

    def __init__(self, mgr, key, field, name, icon) -> None:
        super().__init__(mgr, key, field, name)
        self._attr_icon = icon

    @property
    def native_value(self):  # noqa: C901
        mgr, f = self.mgr, self.field
        if f == "calendars":
            return len(mgr.calendars)
        if f == "photo_folders":
            return len(mgr.folders_in_use())
        if f == "photo_cache":
            return mgr.rescan["state"]
        if f == "pairing_requests":
            return len(_requests(mgr))
        if f == "tablets":
            return len(mgr.tablets)
        if f == "screensavers":
            return len(mgr.screen_keys())
        if f == "files":
            return len(mgr.trash)
        if f == "accounts":
            return len([1 for v in mgr.account_status.values() if v.startswith("Ready")])
        return (mgr.m.get("note") or "Ready")[:255]

    @property
    def extra_state_attributes(self) -> dict:  # noqa: C901
        mgr, f = self.mgr, self.field
        if f == "status":
            return {"page": mgr.m.get("page") or None, "at": mgr.m.get("at"), "by": mgr.m.get("by") or None,
                    "activity": activity.attribute(mgr)}
        if f == "accounts":
            lk = accounts.password_link(mgr)
            until = mgr.pw_link.get("until_utc") if lk else None
            st = mgr.account_status
            return {"user": st.get("user", "Not set up"), "manager": st.get("manager", "Not set up"),
                    "password_link": lk,
                    "link_until": dt_util.utc_from_timestamp(until).isoformat() if until else None,
                    "kiosk_mode": bool(mgr.dash.get("kiosk_mode")), "kiosk_installed": mgr.kiosk_installed}
        if f == "files":
            lk = files.link(mgr)
            until = mgr.manage_link.get("until_utc") if lk else None
            return {"link": lk, "link_until": dt_util.utc_from_timestamp(until).isoformat() if until else None,
                    "trash": len(mgr.trash), "keep_days": int(mgr.install.get("trash_keep_days", 30))}
        if f == "calendars":
            return {"calendars": list(mgr.calendar_labels(mgr.calendars)),
                    "online": [mgr.online[e]["name"] for e in mgr.online_calendars()],
                    "online_allowed": bool(mgr.dash.get("online_calendars", True))}
        if f == "photo_folders":
            return {"folders": {"/media/" + fo: len(mgr.index.get(fo, {})) for fo in mgr.folders_in_use()},
                    "photo_library": "/media/" + mgr.photo_library, "photo_size": mgr.photo_size,
                    "photo_size_pending": pending(mgr, "photo_size") or None,
                    "unreadable": sorted(mgr.unreadable)}
        if f == "photo_cache":
            r = mgr.rescan
            return {"cached_photos": mgr.cache_files, "size_mb": round(mgr.cache_bytes / 1_000_000, 1),
                    "done": r["done"], "total": r["total"],
                    "last_rescan": r["last"].isoformat() if r["last"] else None,
                    "nightly_rescan": bool(mgr.install.get("nightly_rescan")),
                    "nightly_rescan_time": mgr.install.get("nightly_rescan_time", "03:00")}
        if f == "pairing_requests":
            codes = show_codes(mgr)
            return {"waiting": list(_requests(mgr)), "access": ACCESS_LABELS[mgr.access],
                    # 0.7.1: the code is always here; the dashboard shows it to admins, and to everyone with
                    # Show pairing codes on (the code is on the tablet's own screen anyway)
                    "requests": [{"address": r["ip"], "code": r["code"], "waiting": age}
                                 for _pid, r, age in _waiting(mgr)],
                    "show_codes": codes,
                    "access_pending": pending(mgr, "access_mode") or None,
                    "dashboard_pairing": mgr.dashboard_pairing}
        if f == "tablets":
            rows = []
            for name, tid in _tablets(mgr).items():
                st = mgr.status.get(tablet_key(tid), {})
                vk = tablet_key(tid)
                fid = mgr.fully.get(tid, {}).get("id")
                no_fully = bool(mgr.tablets[tid].get("no_fully"))
                sid = schedules.schedule_of(mgr, fid) if fid else None
                rows.append({"name": name, "screensaver": mgr.screen_label(mgr.screen_for_tablet(tid)),
                             "address": mgr.tablet_address(tid), "showing": bool(st.get("showing")),
                             "last_seen": st["last_seen"].isoformat() if st.get("last_seen") else None,
                             # 0.8.0: check-in and schedule
                             "checkin": mgr.checkin_on(vk), "alert_after": mgr.offline_minutes(vk),
                             "late": vk in mgr.late(), "fully": bool(fid) and not no_fully,
                             "no_fully": no_fully,
                             "schedule": "No Fully (by choice)" if no_fully else
                             ((mgr.schedules[sid]["name"] if sid in mgr.schedules else "None")
                              if fid else "Not schedulable"),
                             # 0.8.2 Device Upkeep
                             "refresh": upkeep.label(mgr, vk, bool(fid) and not no_fully)})
            ptid = _picked_tablet(mgr)
            return {"tablets": rows, "late": len([r for r in rows if r["late"]]),
                    "picked": mgr.tablets.get(ptid, {}).get("name"),
                    # 0.8.2: what the Devices page shows for the picked device
                    "picked_fully": bool(upkeep.picked_fd(mgr)),
                    "picked_no_fully": bool(mgr.tablets.get(ptid, {}).get("no_fully")),
                    "picked_matched": bool(ptid and mgr.fully.get(ptid, {}).get("id")),
                    "upkeep": dict(mgr.upkeep)}
        if f == "screensavers":
            count = {}
            for rec in mgr.tablets.values():
                count[rec.get("screensaver")] = count.get(rec.get("screensaver"), 0) + 1
            rows = [{"name": mgr.screen_label(k), "tablets": count.get(k, 0)} for k in mgr.screen_keys()]
            rm = picked_screen(mgr, "remove")
            return {"screensavers": rows, "remove_tablets": count.get(rm, 0) if rm else 0,
                    "remove_name": mgr.screensavers.get(rm, "")}
        return {}


# ---------------- online calendars (0.6.5) ----------------
ONLINE_ERRORS = {
    "forbidden": "That link needs a sign-in, so it can't be read. For Google use the calendar's Secret address in "
                 "iCal format (its settings › Integrate calendar).",
    "timeout_connect": "That link didn't answer in time. Check it and try again.",
    "cannot_connect": "Couldn't reach that link. Check it (it should start with https:// or webcal://) and try again.",
    "invalid_ics_file": "That link isn't a calendar feed (.ics) Home Assistant can read.",
}


class OnlineText(ScreensaverEntity, TextEntity):
    """Online calendar name / link (Management › Calendars): then Add online calendar. The link is like a password:
    it's never shown (the box shows dots), never in Status, and cleared once it's added."""
    _attr_native_max = 1024

    def __init__(self, mgr, key, field, name) -> None:
        super().__init__(mgr, key, field, name)
        self._attr_icon = "mdi:link-variant" if field == "online_link" else "mdi:calendar-edit"
        if field == "online_link":
            self._attr_mode = TextMode.PASSWORD

    @property
    def native_value(self) -> str:
        val = self.mgr.m.get(self.field, "")
        return ("•" * 8 if val else "") if self.field == "online_link" else val

    async def async_set_value(self, value: str) -> None:
        value = (value or "").strip()
        if self.field == "online_link" and value and set(value) == {"•"}:
            return                                          # the dots shown back: keep the link typed before
        self.mgr.m[self.field] = value[:NEW_NAME_MAX] if self.field == "online_name" else value
        self.mgr._notify(M)


def _online_names(mgr) -> dict[str, str]:
    return {mgr.online[e]["name"]: e for e in mgr.online_calendars()}


class OnlinePick(_MSelect):
    """Online calendar: which online calendar Remove online calendar deletes."""
    _attr_icon = "mdi:calendar-cloud"

    def _choices(self) -> list[str]:
        return list(_online_names(self.mgr)) or [NONE]

    @property
    def current_option(self) -> str:
        names = _online_names(self.mgr)
        return next((n for n, e in names.items() if e == self.mgr.m.get("online_pick")), next(iter(names), NONE))

    def _pick(self, option: str) -> None:
        self.mgr.m["online_pick"] = _online_names(self.mgr).get(option, "")
        self.mgr._notify(M)


async def add_online(mgr, admin: bool = False) -> None:
    """Add online calendar: sets up Home Assistant's Remote Calendar for the link (like Settings › Add integration ›
    Remote Calendar), then adds the new calendar to the screensavers' list (no restart)."""
    import asyncio  # noqa: PLC0415
    hass, page = mgr.hass, "calendars"
    if not admin and not mgr.dash.get("online_calendars", True):     # 0.7.1: admins can always
        _fail(mgr, page, "Adding online calendars is turned off (Online calendars on the Dashboard Management device).")
    name = re.sub(r"\s+", " ", mgr.m.get("online_name", "")).strip()
    link = mgr.m.get("online_link", "").strip()
    if not name:
        _fail(mgr, page, "Type a name for it in Online calendar name first.")
    if not link:
        _fail(mgr, page, "Paste the calendar's link in Online calendar link first.")
    if not re.match(r"^(https?|webcal)://", link, re.I):
        _fail(mgr, page, "That doesn't look like a calendar link: it should start with https:// or webcal://.")
    try:
        r = await hass.config_entries.flow.async_init("remote_calendar", context={"source": "user"})
        data = {"calendar_name": name, "url": link}
        schema = r.get("data_schema")
        if schema is not None and any(str(k) == "verify_ssl" for k in schema.schema):
            data["verify_ssl"] = True
        r = await hass.config_entries.flow.async_configure(r["flow_id"], data)
    except Exception as err:  # noqa: BLE001 - Remote Calendar missing or changed
        _fail(mgr, page, f"Couldn't add it: {str(err) or type(err).__name__}.")
    if r["type"] == "abort":
        _fail(mgr, page, f"There's already an online calendar named {name} or with that link.")
    if r["type"] != "create_entry":
        code = (r.get("errors") or {}).get("base", "")
        try:
            hass.config_entries.flow.async_abort(r["flow_id"])
        except Exception:  # noqa: BLE001
            pass
        _fail(mgr, page, ONLINE_ERRORS.get(code, "Couldn't add that calendar."))
    entry_id = r["result"].entry_id
    mgr.online[entry_id] = {"name": name}
    mgr.m.update(online_name="", online_link="")
    mgr._save()
    ent = ""
    for _ in range(20):                                     # its calendar entity appears once it has loaded
        ent = mgr.online_calendars().get(entry_id, "")
        if ent:
            break
        await asyncio.sleep(0.5)
    if ent:
        _done(mgr, page, f"Added online calendar {name}. Pick it on each screensaver that should show it.")
        if ent not in mgr.calendars:
            _set_options(mgr, **{OPT_CALENDARS: [*mgr.calendars, ent]})
    else:
        _done(mgr, page, f"Added online calendar {name}. It joins the list once Home Assistant has read it "
                         "(Add a calendar).")


async def remove_online(mgr, admin: bool = False) -> None:
    hass, page = mgr.hass, "calendars"
    if not admin and not mgr.dash.get("online_calendars", True):
        _fail(mgr, page, "Online calendars are turned off on the Dashboard Management device.")
    names = _online_names(mgr)
    entry_id = mgr.m.get("online_pick") if mgr.m.get("online_pick") in names.values() else next(iter(names.values()), "")
    if not entry_id:
        _fail(mgr, page, "There are no online calendars added here.")
    name = mgr.online[entry_id]["name"]
    ent = mgr.online_calendars().get(entry_id, "")
    mgr.online.pop(entry_id, None)
    mgr.m["online_pick"] = ""
    mgr._save()
    if ent in mgr.calendars:
        _set_options(mgr, **{OPT_CALENDARS: [c for c in mgr.calendars if c != ent]})
    await hass.config_entries.async_remove(entry_id)
    _done(mgr, page, f"Removed online calendar {name}.")


class TrashKeepDays(ScreensaverEntity, NumberEntity):
    """Trash keep days: anything in Trash longer than this is deleted for good (checked every few hours)."""
    _attr_icon = "mdi:delete-clock"
    _attr_native_min_value = 7
    _attr_native_max_value = 90
    _attr_native_step = 1
    _attr_native_unit_of_measurement = "d"
    _attr_mode = NumberMode.BOX

    @property
    def native_value(self) -> float:
        return int(self.mgr.install.get("trash_keep_days", 30))

    async def async_set_native_value(self, value: float) -> None:
        self.mgr.install["trash_keep_days"] = int(value)
        self.mgr._save()
        self.mgr._notify(M)
        await self.mgr._trash_tick()
