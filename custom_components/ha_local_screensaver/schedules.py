"""Device Schedules (0.8.0): screen brightness through the day for devices running Fully Kiosk Browser.

- A schedule has 1-24 steps. A step's time is Sunrise or Sunset (with minutes before / after) or a clock time, and it
  sets two Fully settings: Screensaver brightness (while the screensaver shows) and Screen brightness ("full").
- Devices are the Fully Kiosk Browser integration's devices, so it works in Open and Pairing mode. Each is on one
  schedule or None (hands off). Devices seen for the first time go on the schedule for new devices.
- Every minute the step running now is worked out for each schedule; when it changes, its devices get the levels.
  Devices showing the screensaver restart it so the new dim level shows at once; devices in use aren't touched.
- There is no screen-off: a touch always wakes the screen.
- Keep levels in step (0.8.1, on by default): after any send a device settles for 2 minutes (Fully can take ~30 s to
  answer and HA polls it every ~30 s), then its levels are compared with the step's. A mismatch is sent once more;
  after a second miss the device shows "didn't stick" until the next step or Send levels now. Devices whose levels
  match are never written to. The comparison also runs 30 s after a device comes back online, and every 5 minutes.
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
SETTLE = timedelta(minutes=2)       # after a send: wait before comparing
BACK = timedelta(seconds=30)        # after a device comes back online
CHECK = timedelta(minutes=5)        # regular comparison
TRIES = 2                           # sends per step before "didn't stick"
TABLET, SET = "tablet", "set"          # 0.8.2 Full brightness mode: leave screen brightness to the tablet / set it
OLD_STANDARD = [                    # Standard as shipped in 0.8.0 / 0.8.1: switches to Full = Tablet on upgrade
    {"at": "sunrise", "offset": 0, "time": "07:00", "saver": 20, "full": 150},
    {"at": "sunset", "offset": 0, "time": "18:00", "saver": 12, "full": 100},
    {"at": "time", "offset": 0, "time": "22:00", "saver": 1, "full": 50}]
DEFAULT_SCHEDULES = {STANDARD: {"name": "Standard", "full_mode": TABLET, "steps": [
    {"at": "sunrise", "offset": 0, "time": "07:00", "saver": 20, "full": 150},
    {"at": "sunset", "offset": 0, "time": "18:00", "saver": 12, "full": 100},
    {"at": "time", "offset": 0, "time": "22:00", "saver": 1, "full": 50}]}}
FULLY_ENTS = (("number", "screensaverBrightness"), ("number", "screenBrightness"), ("number", "timeToScreensaverV2"),
              ("switch", "screensaver"), ("switch", "screenOn"), ("button", "restartApp"), ("button", "loadStartUrl"),
              ("switch", "motion-detection"), ("sensor", "batteryLevel"), ("binary_sensor", "plugged"),
              ("binary_sensor", "kioskMode"), ("image", "screenshot"))


@dataclass
class FullyDevice:
    id: str                     # HA device id
    name: str
    address: str | None
    ents: dict = field(default_factory=dict)       # Fully key -> entity id
    settings: dict = field(default_factory=dict)
    reachable: bool = True
    entry_id: str | None = None


# ---------------- state (kept on the manager, saved with its settings) ----------------

def load(mgr, data: dict) -> None:
    sch = data.get("schedules")
    mgr.schedules = {k: {"name": str(v.get("name", k)), "full_mode": v.get("full_mode") or _old_mode(k, v),
                         "steps": [dict(s) for s in v.get("steps", [])][:MAX_STEPS]}
                     for k, v in (sch or {}).items() if isinstance(v, dict) and v.get("steps")}
    if not mgr.schedules:
        mgr.schedules = {k: {"name": v["name"], "full_mode": v["full_mode"], "steps": [dict(s) for s in v["steps"]]}
                         for k, v in DEFAULT_SCHEDULES.items()}
    if not data.get("full_083"):
        # 0.8.3, once: every schedule leaves screen brightness to the tablet. Setting it turns Samsung's Adaptive
        # brightness off for good, so Set by schedule is now an admin's deliberate choice.
        for v in mgr.schedules.values():
            v["full_mode"] = TABLET
    mgr.sched_assign = {k: str(v) for k, v in data.get("sched_assign", {}).items()}
    mgr.sched_new = data.get("sched_new", STANDARD)
    mgr.sched_keep = bool(data.get("sched_keep", True))     # 0.8.1 Keep levels in step
    if mgr.sched_new not in mgr.schedules and mgr.sched_new != NONE:
        mgr.sched_new = STANDARD if STANDARD in mgr.schedules else next(iter(mgr.schedules))
    # device id -> (saver, full) last written. 0.9.14: kept across reloads (pairing, a new screensaver, …), so a
    # reload doesn't re-send every device's levels and knock the screensavers that are showing off.
    hass = getattr(mgr, "hass", None)
    mgr.sched_applied = hass.data.setdefault(f"{DOMAIN}_sched_applied", {}) if hass else {}
    mgr.sched_running = {}          # schedule id -> index of the step running now
    mgr.sched_pending = {}          # device id -> {"want", "at", "tries"}: sent, settling / being checked
    mgr.sched_stuck = {}            # device id -> (saver, full) wanted that didn't stick
    mgr.sched_down = {}             # device id -> None while unreachable, then the time it came back
    mgr.sched_checked = None        # last regular comparison


def _old_mode(sid: str, sch: dict) -> str:
    """Upgrade to 0.8.2: an unchanged Standard leaves screen brightness to the tablet; every other schedule keeps
    setting it, as before (0.8.3 then switches every schedule to Tablet once)."""
    return TABLET if sid == STANDARD and sch.get("steps") == OLD_STANDARD else SET


def full_of(mgr, sid: str) -> bool:
    """True when this schedule sets screen brightness (Full brightness mode: Set by schedule)."""
    return mgr.schedules.get(sid, {}).get("full_mode", SET) == SET


def save_data(mgr) -> dict:
    return {"full_083": True, "schedules": mgr.schedules, "sched_assign": mgr.sched_assign, "sched_new": mgr.sched_new,
            "sched_keep": mgr.sched_keep}


# ---------------- Fully devices ----------------

def ignored(mgr) -> tuple[set, set]:
    """0.8.2: paired devices with Uses Fully Kiosk off: their Fully device ids and addresses (left alone)."""
    tids = [t for t, r in mgr.tablets.items() if r.get("no_fully")] if mgr.access == ACCESS_PAIRING else []
    return ({mgr.fully.get(t, {}).get("id") for t in tids} - {None},
            {mgr.tablet_address(t) for t in tids} - {None})


def _ents_cache(hass: HomeAssistant) -> dict:
    """0.8.5: Fully entity IDs per device, looked up once (entity registry lookups were most of the cost of every
    dashboard update). Emptied whenever the entity or device registry changes."""
    data = hass.data.setdefault(f"{DOMAIN}_fully_ents", {})
    if "unsub" not in data:
        @callback
        def clear(_event) -> None:
            data["ents"].clear()
        data["ents"] = {}
        data["unsub"] = [hass.bus.async_listen(er.EVENT_ENTITY_REGISTRY_UPDATED, clear),
                         hass.bus.async_listen(dr.EVENT_DEVICE_REGISTRY_UPDATED, clear)]
    return data["ents"]


def fully_devices(hass: HomeAssistant, mgr=None) -> list[FullyDevice]:
    """Every Fully Kiosk Browser device in Home Assistant; with mgr, without the ones set not to use Fully."""
    dev_reg, ent_reg = dr.async_get(hass), er.async_get(hass)
    cache = _ents_cache(hass)
    out = []
    for fentry in hass.config_entries.async_entries(FULLY):
        coord = getattr(fentry, "runtime_data", None)
        data = getattr(coord, "data", None) or {}
        for dev in dr.async_entries_for_config_entry(dev_reg, fentry.entry_id):
            serial = next((i[1] for i in dev.identifiers if i[0] == FULLY), None)
            if not serial:
                continue
            ents = cache.get((fentry.entry_id, dev.id, serial))
            if ents is None:
                ents = {k: v for p, k in FULLY_ENTS if (v := ent_reg.async_get_entity_id(p, FULLY, f"{serial}-{k}"))}
                cache[(fentry.entry_id, dev.id, serial)] = ents
            addr = urlparse(dev.configuration_url or "").hostname or fentry.data.get("host")
            out.append(FullyDevice(dev.id, dev.name_by_user or dev.name or serial, addr, dict(ents),
                                   data.get("settings") or {},     # read only: not copied (0.8.5)
                                   bool(getattr(coord, "last_update_success", False)), fentry.entry_id))
    if mgr is not None:
        ids, addrs = ignored(mgr)
        out = [fd for fd in out if fd.id not in ids and fd.address not in addrs]
    return sorted(out, key=lambda d: d.name.lower())


def coordinator(hass: HomeAssistant, fd: FullyDevice):
    entry = hass.config_entries.async_get_entry(fd.entry_id) if fd.entry_id else None
    return getattr(entry, "runtime_data", None)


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


DAY_NAMES = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


def step_days(step: dict) -> list[int]:
    """0.9.11: the weekdays a step runs on (0 = Monday). Missing or empty = every day."""
    days = sorted({int(d) for d in step.get("days") or [] if str(d).isdigit() and 0 <= int(d) <= 6})
    return days or list(range(7))


def days_label(step: dict) -> str:
    d = step_days(step)
    if len(d) == 7:
        return "every day"
    if d == [0, 1, 2, 3, 4]:
        return "weekdays"
    if d == [5, 6]:
        return "weekends"
    if len(d) >= 3 and d == list(range(d[0], d[-1] + 1)):
        return f"{DAY_NAMES[d[0]]}–{DAY_NAMES[d[-1]]}"
    return ", ".join(DAY_NAMES[x] for x in d)


def ordered(hass: HomeAssistant, steps: list[dict], day) -> list[tuple[datetime, int]]:
    """The steps that run on this day, in time order."""
    wd = day.weekday()
    return sorted(((step_time(hass, s, day), i) for i, s in enumerate(steps) if wd in step_days(s)),
                  key=lambda x: (x[0], x[1]))


def carried(hass: HomeAssistant, steps: list[dict], day) -> int:
    """The step a day starts with: the last one of the nearest day before that has steps."""
    for back in range(1, 8):
        if o := ordered(hass, steps, day - timedelta(days=back)):
            return o[-1][1]
    return 0


def running(hass: HomeAssistant, steps: list[dict], now: datetime | None = None) -> int:
    """Index of the step running now: the last one that has started today, else the last of the day before
    (0.9.11: of the nearest day before with steps)."""
    now = now or dt_util.now()
    started = [i for t, i in ordered(hass, steps, now.date()) if t <= now]
    return started[-1] if started else carried(hass, steps, now.date())


def day_plan(hass: HomeAssistant, steps: list[dict], day) -> list[dict]:
    """0.9.11 for the Studio's timeline: [{"at": minute of the day, "i": step}], starting at 0 with the step the
    day carries over."""
    out = [{"at": 0, "i": carried(hass, steps, day)}]
    for t, i in ordered(hass, steps, day):
        m = t.hour * 60 + t.minute
        if m == 0:
            out[0]["i"] = i
        else:
            out.append({"at": m, "i": i})
    return out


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


def _now() -> datetime:
    return dt_util.utcnow()


def levels(hass: HomeAssistant, fd: FullyDevice) -> tuple[int, int | None] | None:
    """The device's Screensaver brightness and Screen brightness as Home Assistant last read them. Screen
    brightness is None when Fully's setting is empty (the tablet's own brightness, 0.8.2)."""
    st = hass.states.get(fd.ents.get("screensaverBrightness", "")) if fd.ents.get("screensaverBrightness") else None
    try:
        saver = int(float(st.state))
    except (AttributeError, TypeError, ValueError):
        return None
    if fd.settings and fd.settings.get("screenBrightness") == "":
        return saver, None
    st = hass.states.get(fd.ents.get("screenBrightness", "")) if fd.ents.get("screenBrightness") else None
    try:
        return saver, int(float(st.state))
    except (AttributeError, TypeError, ValueError):
        return None


def _status(mgr, text: str) -> None:
    from .manage import done_note  # noqa: PLC0415
    done_note(mgr, "schedules", text, by="")


async def async_apply(mgr, force: bool = False, only: str | None = None) -> None:
    """Write each scheduled device's levels when its schedule's running step changed (or force), and keep levels
    in step (0.8.1)."""
    hass = mgr.hass
    now = _now()
    devs = fully_devices(hass, mgr)
    new = False
    for fd in devs:
        if fd.id not in mgr.sched_assign:            # seen for the first time: the schedule for new devices
            mgr.sched_assign[fd.id] = mgr.sched_new
            new = True
    if new:
        mgr._save()
    for sid, sch in mgr.schedules.items():
        mgr.sched_running[sid] = running(hass, sch["steps"])
    regular = mgr.sched_checked is None or now - mgr.sched_checked >= CHECK
    if regular:
        mgr.sched_checked = now
    for fd in devs:
        if not fd.reachable:
            mgr.sched_down[fd.id] = None
            continue
        if fd.id in mgr.sched_down and mgr.sched_down[fd.id] is None:
            mgr.sched_down[fd.id] = now                # back online: compare once it has settled
        sid = schedule_of(mgr, fd.id)
        if sid not in mgr.schedules:
            mgr.sched_pending.pop(fd.id, None)
            mgr.sched_stuck.pop(fd.id, None)
            continue
        step = mgr.schedules[sid]["steps"][mgr.sched_running[sid]]
        want = (int(step.get("saver", 0)), int(step.get("full", 0)) if full_of(mgr, sid) else None)
        forced = force and only in (None, sid)
        if not forced and fd.id not in mgr.sched_applied and levels(hass, fd) == want:
            mgr.sched_applied[fd.id] = want              # 0.9.14: it already has these levels: nothing to send
        if forced or mgr.sched_applied.get(fd.id) != want:
            await _write(hass, fd, want, mgr.sched_applied.get(fd.id))
            mgr.sched_applied[fd.id] = want
            mgr.sched_stuck.pop(fd.id, None)
            mgr.sched_pending[fd.id] = {"want": want, "at": now, "tries": 1}
            continue
        if mgr.sched_keep:
            await _keep(mgr, fd, want, now, regular)
    if not mgr.sched_keep:
        mgr.sched_pending.clear()
        mgr.sched_stuck.clear()
    check(mgr, devs)
    mgr._notify(M)


async def _keep(mgr, fd: FullyDevice, want: tuple[int, int], now: datetime, regular: bool) -> None:
    """Keep levels in step: compare once settled; send only when they don't match."""
    pend = mgr.sched_pending.get(fd.id)
    if pend and (pend["want"] != want or now - pend["at"] < SETTLE):
        return                                       # still settling
    back = mgr.sched_down.get(fd.id)
    if back is not None and now - back < BACK:
        return                                       # just came back: its readings may be old
    due = bool(pend) or back is not None or regular
    if not due:
        return
    mgr.sched_down.pop(fd.id, None)
    if fd.id in mgr.sched_stuck and not pend:
        return                                       # didn't stick: left alone until the next step
    read = levels(mgr.hass, fd)
    if read is None:
        return
    label = device_label(mgr, fd)
    if read == want:
        if pend and pend.get("fix"):
            _status(mgr, f"{label} levels confirmed ({lv(want)}).")
        mgr.sched_pending.pop(fd.id, None)
        mgr.sched_stuck.pop(fd.id, None)
        return
    tries = pend["tries"] if pend else 0
    if tries >= TRIES:
        mgr.sched_pending.pop(fd.id, None)
        mgr.sched_stuck[fd.id] = want
        _status(mgr, f"⚠️ {label} levels didn't stick: it has {lv(read)}, the schedule wants {lv(want)}. "
                     "Check Fully on that device.")
        return
    await _write(mgr.hass, fd, want, read)
    mgr.sched_pending[fd.id] = {"want": want, "at": now, "tries": tries + 1, "fix": True}
    _status(mgr, f"Sending levels to {label} (was {lv(read)}, now {lv(want)})…")


def lv(levels_: tuple) -> str:
    return f"{levels_[0]} / {'Tablet' if levels_[1] is None else levels_[1]}"


def level_state(mgr, dev_id: str) -> str:
    """For the tables: "sending" while settling, "stuck" when the levels didn't stick, else ""."""
    if dev_id in mgr.sched_stuck:
        return "stuck"
    return "sending" if dev_id in mgr.sched_pending and mgr.sched_keep else ""


async def _write(hass: HomeAssistant, fd: FullyDevice, want: tuple[int, int], had) -> None:
    saver, full = want
    real = levels(hass, fd)                          # 0.9.14: what the tablet really has, before writing
    prev = real[0] if real else (had[0] if had else None)
    try:
        if fd.ents.get("screensaverBrightness"):
            await hass.services.async_call("number", "set_value", {"entity_id": fd.ents["screensaverBrightness"],
                                                                   "value": saver}, blocking=True)
        if full is not None and fd.ents.get("screenBrightness"):
            await hass.services.async_call("number", "set_value", {"entity_id": fd.ents["screenBrightness"],
                                                                   "value": full}, blocking=True)
        elif full is None and fd.settings.get("screenBrightness") != "":
            coord = coordinator(hass, fd)                # Full = Tablet: empty = the tablet's own brightness
            if coord:
                await coord.fully.setConfigurationString("screenBrightness", "")
                await coord.async_request_refresh()
        sw = fd.ents.get("screensaver")
        st = hass.states.get(sw) if sw else None
        if st and st.state == "on" and prev is not None and prev != saver:
            # showing: turn it off once and Fully starts it again at the new level (0.8.2: no second command to
            # race Fully's delay; meanwhile the screen is at the tablet's own brightness)
            await hass.services.async_call("switch", "turn_off", {"entity_id": sw}, blocking=True)
    except Exception as err:  # noqa: BLE001
        _LOGGER.warning("Device Schedules couldn't set %s: %s", fd.name, err)


# ---------------- Fully checks ----------------

@callback
def check(mgr, devs: list[FullyDevice] | None = None) -> None:
    devs = fully_devices(mgr.hass, mgr) if devs is None else devs
    lines = []
    by_addr = {fd.address: fd for fd in devs if fd.address}
    seen = {}
    if mgr.access == ACCESS_PAIRING:
        seen = {mgr.tablet_address(t): mgr.tablets[t].get("name", t) for t in mgr.tablets
                if mgr.tablet_address(t) and not mgr.tablets[t].get("no_fully")}      # 0.8.2: not by choice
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

def _lv(mgr, sid: str, step: dict) -> str:
    return f"{step['saver']} / {step['full']}" if full_of(mgr, sid) else f"{step['saver']}"


def summary(mgr) -> dict:
    hass = mgr.hass
    devs = fully_devices(hass, mgr)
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
                     "full_tablet": bool(app and sid in mgr.schedules and app[1] is None),
                     "status": "unreachable" if not fd.reachable else
                     ("showing" if sw and sw.state == "on" else "in use"), "schedulable": True,
                     "levels": level_state(mgr, fd.id) if sid in mgr.schedules else ""})
    if mgr.access == ACCESS_PAIRING:
        for tid, rec in mgr.tablets.items():
            if mgr.fully.get(tid, {}).get("id") not in ids:
                rows.append({"name": rec.get("name", tid), "address": mgr.tablet_address(tid), "schedule": None,
                             "saver": None, "full": None, "full_tablet": False,
                             "status": "no Fully (by choice)" if rec.get("no_fully") else "no Fully Kiosk",
                             "schedulable": False, "levels": "", "no_fully": bool(rec.get("no_fully"))})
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
                           "new": k == mgr.sched_new, "full": "Set" if full_of(mgr, k) else "Tablet"}
                          for k, s in mgr.schedules.items()],
            "full_tablet": not full_of(mgr, edit),
            "editing": sch["name"],
            "steps": [{"n": i + 1, "label": step_label(s) + ("" if len(step_days(s)) == 7 else f" ({days_label(s)})"),
                       "saver": s["saver"], "full": s["full"],
                       "today": _clock_label(step_time(hass, s, now.date()).strftime("%H:%M")),
                       "running": i == run} for i, s in enumerate(sch["steps"])],
            "now": f"Step {run + 1} ({step_label(sch['steps'][run])}): {_lv(mgr, edit, sch['steps'][run])}",
            "next": (f"{_clock_label(nxt[0].strftime('%H:%M'))} → {_lv(mgr, edit, sch['steps'][nxt[1]])}")
                    if nxt else "tomorrow",
            "fully_set_up": FULLY_ON(mgr), "keep": mgr.sched_keep, "removable": edit != STANDARD}


