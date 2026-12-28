"""Device Schedules (0.8.0): screen brightness through the day for devices running Fully Kiosk Browser.

- A schedule has 1-24 steps. A step's time is Sunrise or Sunset (with minutes before / after) or a clock time, and it
  sets two Fully settings: Screensaver brightness (while the screensaver shows) and Screen brightness ("full").
- Devices are the Fully Kiosk Browser integration's devices, so it works in Open and Pairing mode. Each is on one
  schedule or None (hands off). Devices seen for the first time go on the schedule for new devices.
- Every minute the step running now is worked out for each schedule; when it changes, its devices get the levels.
  Devices showing the screensaver restart it so the new dim level shows at once; devices in use aren't touched.
- There is no screen-off: a touch always wakes the screen.
- Fully checks: a Repair lists screens without a Fully device in HA and Fully devices set up in a way that fights the
  screensaver (playlist not this install's screensaver, screensaver timer 0, Fully's own screen-off timer or sleep
  schedule set, or Fully not reachable).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, time as dtime, timedelta
import logging
from urllib.parse import urlparse

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr, entity_registry as er, issue_registry as ir
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.util import dt as dt_util

from .const import ACCESS_PAIRING, DOMAIN, MANAGE_KEY

_LOGGER = logging.getLogger(__name__)
M = MANAGE_KEY
FULLY = "fully_kiosk"
NONE = "None"
STANDARD = "standard"
MAX_STEPS = 24
SUNRISE, SUNSET, AT_TIME = "Sunrise", "Sunset", "At a time"
ISSUE = "fully_checks"
DEFAULT_SCHEDULES = {STANDARD: {"name": "Standard", "steps": [
    {"at": "sunrise", "offset": 0, "time": "07:00", "saver": 20, "full": 150},
    {"at": "sunset", "offset": 0, "time": "18:00", "saver": 12, "full": 100},
    {"at": "time", "offset": 0, "time": "22:00", "saver": 1, "full": 50}]}}
FULLY_ENTS = (("number", "screensaverBrightness"), ("number", "screenBrightness"), ("number", "timeToScreensaverV2"),
              ("switch", "screensaver"), ("switch", "screenOn"), ("button", "restartApp"), ("button", "loadStartUrl"))


@dataclass
class FullyDevice:
    id: str                     # HA device id
    name: str
    address: str | None
    ents: dict = field(default_factory=dict)       # Fully key -> entity id
    settings: dict = field(default_factory=dict)
    reachable: bool = True


# ---------------- state (kept on the manager, saved with its settings) ----------------

def load(mgr, data: dict) -> None:
    sch = data.get("schedules")
    mgr.schedules = {k: {"name": str(v.get("name", k)), "steps": [dict(s) for s in v.get("steps", [])][:MAX_STEPS]}
                     for k, v in (sch or {}).items() if isinstance(v, dict) and v.get("steps")}
    if not mgr.schedules:
        mgr.schedules = {k: {"name": v["name"], "steps": [dict(s) for s in v["steps"]]}
                         for k, v in DEFAULT_SCHEDULES.items()}
    mgr.sched_assign = {k: str(v) for k, v in data.get("sched_assign", {}).items()}
    mgr.sched_new = data.get("sched_new", STANDARD)
    if mgr.sched_new not in mgr.schedules and mgr.sched_new != NONE:
        mgr.sched_new = STANDARD if STANDARD in mgr.schedules else next(iter(mgr.schedules))
    mgr.sched_applied = {}          # device id -> (saver, full) last written
    mgr.sched_running = {}          # schedule id -> index of the step running now


def save_data(mgr) -> dict:
    return {"schedules": mgr.schedules, "sched_assign": mgr.sched_assign, "sched_new": mgr.sched_new}


# ---------------- Fully devices ----------------

def fully_devices(hass: HomeAssistant) -> list[FullyDevice]:
    dev_reg, ent_reg = dr.async_get(hass), er.async_get(hass)
    out = []
    for fentry in hass.config_entries.async_entries(FULLY):
        coord = getattr(fentry, "runtime_data", None)
        data = getattr(coord, "data", None) or {}
        for dev in dr.async_entries_for_config_entry(dev_reg, fentry.entry_id):
            serial = next((i[1] for i in dev.identifiers if i[0] == FULLY), None)
            if not serial:
                continue
            ents = {k: ent_reg.async_get_entity_id(p, FULLY, f"{serial}-{k}") for p, k in FULLY_ENTS}
            addr = urlparse(dev.configuration_url or "").hostname or fentry.data.get("host")
            out.append(FullyDevice(dev.id, dev.name_by_user or dev.name or serial, addr,
                                   {k: v for k, v in ents.items() if v}, dict(data.get("settings") or {}),
                                   bool(getattr(coord, "last_update_success", False))))
    return sorted(out, key=lambda d: d.name.lower())


def device_label(mgr, fd: FullyDevice) -> str:
    """The paired device's name when one is matched to this Fully device (Pairing mode), else Fully's name."""
    for tid, info in mgr.fully.items():
        if info.get("id") == fd.id and tid in mgr.tablets:
            return mgr.tablets[tid].get("name", fd.name)
    return fd.name


def device_screensaver(mgr, fd: FullyDevice) -> str:
    for tid, info in mgr.fully.items():
        if info.get("id") == fd.id and tid in mgr.tablets:
            return mgr.screen_label(mgr.tablets[tid].get("screensaver", "default"))
    return ""


def schedule_of(mgr, dev_id: str) -> str:
    return mgr.sched_assign.get(dev_id, mgr.sched_new)


# ---------------- steps and time ----------------

def step_label(step: dict) -> str:
    off = int(step.get("offset", 0))
    if step.get("at") in ("sunrise", "sunset"):
        base = SUNRISE if step["at"] == "sunrise" else SUNSET
        return base + (f" {'+' if off > 0 else '−'}{abs(off)} min" if off else "")
    return _clock_label(step.get("time", "12:00"))


def _clock_label(hhmm: str) -> str:
    try:
        h, m = (int(x) for x in str(hhmm).split(":")[:2])
    except ValueError:
        h, m = 12, 0
    return f"{(h % 12) or 12}:{m:02d} {'AM' if h < 12 else 'PM'}"


def step_time(hass: HomeAssistant, step: dict, day) -> datetime:
    """When a step runs on a day (local time)."""
    tz = dt_util.get_default_time_zone()
    if step.get("at") in ("sunrise", "sunset"):
        from homeassistant.helpers.sun import get_astral_event_date  # noqa: PLC0415
        when = get_astral_event_date(hass, step["at"], day)
        if when is not None:
            return dt_util.as_local(when) + timedelta(minutes=int(step.get("offset", 0)))
        step = {**step, "time": "07:00" if step["at"] == "sunrise" else "18:00"}   # polar day / night
    try:
        h, m = (int(x) for x in str(step.get("time", "12:00")).split(":")[:2])
    except ValueError:
        h, m = 12, 0
    return datetime.combine(day, dtime(h, m), tzinfo=tz)


def ordered(hass: HomeAssistant, steps: list[dict], day) -> list[tuple[datetime, int]]:
    return sorted(((step_time(hass, s, day), i) for i, s in enumerate(steps)), key=lambda x: (x[0], x[1]))


def running(hass: HomeAssistant, steps: list[dict], now: datetime | None = None) -> int:
    """Index of the step running now: the last one that has started today, else the last of the day before."""
    now = now or dt_util.now()
    today = ordered(hass, steps, now.date())
    started = [i for t, i in today if t <= now]
    if started:
        return started[-1]
    return ordered(hass, steps, now.date() - timedelta(days=1))[-1][1]


def sort_steps(hass: HomeAssistant, sch: dict) -> None:
    """Keep the steps in today's time order (the edited step stays picked)."""
    day = dt_util.now().date()
    sch["steps"].sort(key=lambda s: step_time(hass, s, day))


# ---------------- applying ----------------

@callback
def start(mgr) -> None:
    @callback
    def tick(_now=None) -> None:
        mgr.hass.async_create_task(async_apply(mgr))
    mgr._unsubs.append(async_track_time_interval(mgr.hass, tick, timedelta(minutes=1)))
    tick()


async def async_apply(mgr, force: bool = False) -> None:
    """Write each scheduled device's levels when its schedule's running step changed (or force)."""
    hass = mgr.hass
    devs = fully_devices(hass)
    new = False
    for fd in devs:
        if fd.id not in mgr.sched_assign:            # seen for the first time: the schedule for new devices
            mgr.sched_assign[fd.id] = mgr.sched_new
            new = True
    if new:
        mgr._save()
    for sid, sch in mgr.schedules.items():
        mgr.sched_running[sid] = running(hass, sch["steps"])
    for fd in devs:
        sid = schedule_of(mgr, fd.id)
        if sid not in mgr.schedules or not fd.reachable:
            continue
        step = mgr.schedules[sid]["steps"][mgr.sched_running[sid]]
        want = (int(step.get("saver", 0)), int(step.get("full", 0)))
        if not force and mgr.sched_applied.get(fd.id) == want:
            continue
        await _write(hass, fd, want, mgr.sched_applied.get(fd.id))
        mgr.sched_applied[fd.id] = want
    check(mgr, devs)
    mgr._notify(M)


async def _write(hass: HomeAssistant, fd: FullyDevice, want: tuple[int, int], had) -> None:
    saver, full = want
    try:
        for key, val in (("screensaverBrightness", saver), ("screenBrightness", full)):
            if fd.ents.get(key):
                await hass.services.async_call("number", "set_value", {"entity_id": fd.ents[key], "value": val},
                                               blocking=True)
        sw = fd.ents.get("screensaver")
        st = hass.states.get(sw) if sw else None
        if st and st.state == "on" and (not had or had[0] != saver):     # showing: restart it at the new level
            await hass.services.async_call("switch", "turn_off", {"entity_id": sw}, blocking=True)
            await hass.services.async_call("switch", "turn_on", {"entity_id": sw}, blocking=True)
    except Exception as err:  # noqa: BLE001
        _LOGGER.warning("Device Schedules couldn't set %s: %s", fd.name, err)


# ---------------- Fully checks ----------------

@callback
def check(mgr, devs: list[FullyDevice] | None = None) -> None:
    devs = fully_devices(mgr.hass) if devs is None else devs
    lines = []
    by_addr = {fd.address: fd for fd in devs if fd.address}
    seen = {}
    if mgr.access == ACCESS_PAIRING:
        seen = {mgr.tablet_address(t): mgr.tablets[t].get("name", t) for t in mgr.tablets if mgr.tablet_address(t)}
    else:
        for key in mgr.screensavers:
            for addr in (mgr.status.get(key, {}).get("addresses") or []):
                seen.setdefault(addr, f"A screen showing {mgr.screen_label(key)}")
    for addr, name in sorted(seen.items()):
        if devs is not None and addr not in by_addr and FULLY_ON(mgr):
            lines.append(f"- {name} ({addr}): no Fully Kiosk Browser device in Home Assistant, so its brightness "
                         "can't be scheduled")
    for fd in devs:
        if schedule_of(mgr, fd.id) == NONE and fd.address not in seen:
            continue                                 # not ours: no checks
        s, label = fd.settings, device_label(mgr, fd)
        if not fd.reachable:
            lines.append(f"- {label}: Home Assistant can't reach Fully (tablet off, or Remote Admin off)")
            continue
        if s:
            if "/ha_local_screensaver" not in str(s.get("screensaverPlaylist", "")) and \
                    "/ha_local_screensaver" not in str(s.get("screensaverWallpaperURL", "")):
                lines.append(f"- {label}: Fully's screensaver playlist isn't this install's screensaver address")
            if str(s.get("timeToScreensaverV2", "")) in ("0", ""):
                lines.append(f"- {label}: Fully's screensaver timer is 0, so the screensaver never starts")
            if str(s.get("timeToScreenOffV2", "0")) not in ("0", ""):
                lines.append(f"- {label}: Fully's screen-off timer is set; the screen would need the power button")
            if str(s.get("sleepSchedule", "")).strip():
                lines.append(f"- {label}: Fully's sleep schedule is set; the screen would need the power button")
    text = "\n".join(lines) or None
    if text == getattr(mgr, "_fully_issue", ""):
        return
    mgr._fully_issue = text
    if text is None:
        ir.async_delete_issue(mgr.hass, DOMAIN, ISSUE)
    else:
        ir.async_create_issue(mgr.hass, DOMAIN, ISSUE, is_fixable=False, severity=ir.IssueSeverity.WARNING,
                              translation_key=ISSUE, translation_placeholders={"lines": text})


def FULLY_ON(mgr) -> bool:  # noqa: N802
    """Only flag screens without Fully once the Fully Kiosk Browser integration is in use on this install."""
    return bool(mgr.hass.config_entries.async_entries(FULLY))


# ---------------- what the dashboard shows ----------------

def summary(mgr) -> dict:
    hass = mgr.hass
    devs = fully_devices(hass)
    ids = {fd.id for fd in devs}
    rows = []
    for fd in devs:
        sid = schedule_of(mgr, fd.id)
        app = mgr.sched_applied.get(fd.id)
        sw = hass.states.get(fd.ents.get("screensaver", "")) if fd.ents.get("screensaver") else None
        rows.append({"name": device_label(mgr, fd), "address": fd.address,
                     "schedule": mgr.schedules[sid]["name"] if sid in mgr.schedules else NONE,
                     "saver": app[0] if app and sid in mgr.schedules else None,
                     "full": app[1] if app and sid in mgr.schedules else None,
                     "status": "unreachable" if not fd.reachable else
                     ("showing" if sw and sw.state == "on" else "in use"), "schedulable": True})
    if mgr.access == ACCESS_PAIRING:
        for tid, rec in mgr.tablets.items():
            if mgr.fully.get(tid, {}).get("id") not in ids:
                rows.append({"name": rec.get("name", tid), "address": mgr.tablet_address(tid), "schedule": None,
                             "saver": None, "full": None, "status": "no Fully Kiosk", "schedulable": False})
    edit = mgr.m.get("sched_edit") if mgr.m.get("sched_edit") in mgr.schedules else next(iter(mgr.schedules))
    sch = mgr.schedules[edit]
    now = dt_util.now()
    run = running(hass, sch["steps"], now)
    today = ordered(hass, sch["steps"], now.date())
    nxt = next(((t, i) for t, i in today if t > now), None)
    count = {}
    for fd in devs:
        count[schedule_of(mgr, fd.id)] = count.get(schedule_of(mgr, fd.id), 0) + 1
    return {"devices": rows,
            "schedules": [{"name": s["name"], "devices": count.get(k, 0), "steps": len(s["steps"]),
                           "new": k == mgr.sched_new} for k, s in mgr.schedules.items()],
            "editing": sch["name"],
            "steps": [{"n": i + 1, "label": step_label(s), "saver": s["saver"], "full": s["full"],
                       "today": _clock_label(step_time(hass, s, now.date()).strftime("%H:%M")),
                       "running": i == run} for i, s in enumerate(sch["steps"])],
            "now": f"Step {run + 1} ({step_label(sch['steps'][run])}): {sch['steps'][run]['saver']} / "
                   f"{sch['steps'][run]['full']}",
            "next": (f"{_clock_label(nxt[0].strftime('%H:%M'))} → {sch['steps'][nxt[1]]['saver']} / "
                     f"{sch['steps'][nxt[1]]['full']}") if nxt else "tomorrow",
            "fully_set_up": FULLY_ON(mgr)}


