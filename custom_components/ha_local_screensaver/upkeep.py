"""Device Upkeep (0.8.2): page refresh, Refresh now, Uses Fully Kiosk, and the picked device's Fully Kiosk controls.

Refresh = Fully's Load start URL plus a reload of this integration's screensaver page on that device.
- Timed: after each set number of hours with the screensaver showing (a touch stops the screensaver and restarts
  the count, so it never happens while someone's using the device). Per device: Page refresh and Refresh every;
  New Devices has the defaults. Fully devices not matched to a paired device (Open mode) use the defaults.
- After a Home Assistant restart (not an integration reload): every device, 1 minute after start, and devices that
  come online in the 10 minutes after that when they do. Switch: Refresh after HA restart (on).
- Non-Fully devices (Uses Fully Kiosk off, or no Fully device matched): screensaver page reload only, after a
  restart and on their own Refresh every, only with Include non-Fully devices on (off). Refresh now always works.
- Uses Fully Kiosk (per paired device, on): off for a TV, PC or other screen that never runs Fully: no Fully repair,
  no schedule, its Fully controls hidden.
The Fully Kiosk controls on the Devices page act on the picked device's Fully Kiosk Browser device: Screensaver,
Load start URL, Restart app, Screenshot, Screensaver timer, Battery, Motion detection, Screen (status) and, for
admins only, Kiosk Mode (Fully's own setting; never turned on by the integration).
"""
from __future__ import annotations

from datetime import datetime, timedelta
import logging

from homeassistant.core import callback
from homeassistant.helpers.event import (async_call_later, async_track_state_change_event,
                                         async_track_time_interval)
from homeassistant.util import dt as dt_util

from .const import ACCESS_PAIRING, MANAGE_KEY as M, TABLET_PREFIX
from . import schedules

_LOGGER = logging.getLogger(__name__)
RESTART_DELAY = 60                      # seconds after Home Assistant has started
LATE = timedelta(minutes=10)            # devices online later than that after a restart get it when they come
HOURS_MIN, HOURS_MAX, HOURS_DEFAULT = 1, 12, 2


def tablet_key(tid: str) -> str:
    return f"{TABLET_PREFIX}{tid}"


def _now() -> datetime:
    return dt_util.utcnow()


# ---------------- settings ----------------

def load(mgr, data: dict) -> None:
    up = data.get("upkeep") or {}
    mgr.upkeep = {"restart": bool(up.get("restart", True)), "non_fully": bool(up.get("non_fully", False)),
                  "new_on": bool(up.get("new_on", True)),
                  "new_hours": _hours(up.get("new_hours", HOURS_DEFAULT))}
    mgr.refresh = {k: {"on": bool(v.get("on", True)), "hours": _hours(v.get("hours", HOURS_DEFAULT))}
                   for k, v in (data.get("refresh") or {}).items() if isinstance(v, dict)}
    mgr.upkeep_since = {}           # Fully device id -> screensaver showing since
    mgr.upkeep_last = {}            # Fully device id / tablet key -> last refresh
    mgr.upkeep_restart = None       # {"at": first pass, "done": set()} after a Home Assistant restart
    mgr.upkeep_shot = _now()        # Screenshot: when the picture was last marked new


def save_data(mgr) -> dict:
    return {"upkeep": mgr.upkeep, "refresh": mgr.refresh}


def _hours(v) -> int:
    try:
        return max(HOURS_MIN, min(HOURS_MAX, int(v)))
    except (TypeError, ValueError):
        return HOURS_DEFAULT


def setting(mgr, vk: str | None) -> dict:
    """Page refresh for a paired device (tablet key); the New Devices defaults for anything else."""
    rec = mgr.refresh.get(vk) if vk else None
    return rec or {"on": mgr.upkeep["new_on"], "hours": mgr.upkeep["new_hours"]}


def new_device(mgr, vk: str) -> None:
    mgr.refresh[vk] = {"on": mgr.upkeep["new_on"], "hours": mgr.upkeep["new_hours"]}


def tablet_of(mgr, fid: str) -> str | None:
    return next((t for t, i in mgr.fully.items() if i.get("id") == fid and t in mgr.tablets), None)


def uses_fully(mgr, tid: str) -> bool:
    return not mgr.tablets.get(tid, {}).get("no_fully")


def _non_fully_tablets(mgr) -> list[str]:
    if mgr.access != ACCESS_PAIRING:
        return []
    ids = {fd.id for fd in schedules.fully_devices(mgr.hass, mgr)}
    return [t for t in mgr.tablets if not uses_fully(mgr, t) or mgr.fully.get(t, {}).get("id") not in ids]


# ---------------- refresh ----------------

async def refresh_fully(mgr, fd, why: str = "") -> None:
    """Load start URL on a Fully device, and reload the screensaver page on its paired device."""
    if fd.ents.get("loadStartUrl"):
        try:
            await mgr.hass.services.async_call("button", "press", {"entity_id": fd.ents["loadStartUrl"]},
                                               blocking=True)
        except Exception as err:  # noqa: BLE001
            _LOGGER.warning("Device Upkeep couldn't load the start page on %s: %s", fd.name, err)
    tid = tablet_of(mgr, fd.id)
    if tid:
        mgr.bump(tablet_key(tid), "reload")
        mgr.upkeep_last[tablet_key(tid)] = _now()
    mgr.upkeep_last[fd.id] = _now()
    mgr._notify(M)


def reload_page(mgr, tid: str) -> None:
    mgr.bump(tablet_key(tid), "reload")
    mgr.upkeep_last[tablet_key(tid)] = _now()
    mgr._notify(M)


def _fd_of_tablet(mgr, tid: str):
    if not uses_fully(mgr, tid):
        return None
    fid = mgr.fully.get(tid, {}).get("id")
    return next((fd for fd in schedules.fully_devices(mgr.hass, mgr) if fd.id == fid), None) if fid else None


async def refresh_now(mgr, tid: str) -> str:
    fd = _fd_of_tablet(mgr, tid)
    if fd and fd.reachable:
        await refresh_fully(mgr, fd)
        return "start page and screensaver reloaded"
    reload_page(mgr, tid)
    return "screensaver reloaded" + ("" if not fd else " (Fully isn't reachable right now)")


async def async_tick(mgr) -> None:
    now = _now()
    hass = mgr.hass
    devs = schedules.fully_devices(hass, mgr)
    mgr.upkeep_shot = now
    rs = mgr.upkeep_restart
    if rs and now >= rs["at"]:
        for fd in devs:
            if fd.reachable and fd.id not in rs["done"]:
                rs["done"].add(fd.id)
                await refresh_fully(mgr, fd, "restart")
        if mgr.upkeep["non_fully"] and not rs.get("pages"):
            rs["pages"] = True
            for tid in _non_fully_tablets(mgr):
                reload_page(mgr, tid)
        if not rs.get("noted"):
            rs["noted"] = True
            _status(mgr, f"Start page loaded on {len(rs['done'])} device{'s' if len(rs['done']) != 1 else ''} "
                         "after the Home Assistant restart.")
        if now - rs["at"] > LATE:
            mgr.upkeep_restart = None
    for fd in devs:
        sw = hass.states.get(fd.ents.get("screensaver", "")) if fd.ents.get("screensaver") else None
        if not fd.reachable or not sw or sw.state != "on":
            mgr.upkeep_since.pop(fd.id, None)
            continue
        since = mgr.upkeep_since.setdefault(fd.id, now)
        tid = tablet_of(mgr, fd.id)
        st = setting(mgr, tablet_key(tid) if tid else None)
        if st["on"] and now - since >= timedelta(hours=st["hours"]):
            mgr.upkeep_since[fd.id] = now
            await refresh_fully(mgr, fd)
    if mgr.upkeep["non_fully"]:
        for tid in _non_fully_tablets(mgr):
            vk = tablet_key(tid)
            st = setting(mgr, vk)
            last = mgr.upkeep_last.setdefault(vk, now)
            if st["on"] and now - last >= timedelta(hours=st["hours"]):
                reload_page(mgr, tid)
    mgr._notify(M)


def _status(mgr, text: str) -> None:
    from .manage import done_note  # noqa: PLC0415
    done_note(mgr, "devices", text, by="")


def start(mgr, restarted: bool) -> None:
    """Every minute; restarted: Home Assistant itself just started (not an integration reload)."""
    @callback
    def tick(_now=None) -> None:
        mgr.hass.async_create_task(async_tick(mgr))
    mgr._unsubs.append(async_track_time_interval(mgr.hass, tick, timedelta(minutes=1)))
    if restarted and mgr.upkeep["restart"]:
        mgr.upkeep_restart = {"at": _now() + timedelta(seconds=RESTART_DELAY), "done": set()}
        mgr._unsubs.append(async_call_later(mgr.hass, RESTART_DELAY + 1, tick))

    # The picked device's Fully entities: its controls on the Devices page follow them. 0.8.5: only those entities
    # are watched (it used to look at every state change in Home Assistant), re-picked when the Management device
    # updates (a new pick, a device added) and every minute.
    watch = {"ents": frozenset(), "unsub": None}

    @callback
    def changed(_event) -> None:
        mgr._notify(M)

    @callback
    def follow(_now=None) -> None:
        ents = frozenset(_picked_ents(mgr))
        if ents == watch["ents"]:
            return
        if watch["unsub"]:
            watch["unsub"]()
            watch["unsub"] = None
        watch["ents"] = ents
        if ents:
            watch["unsub"] = async_track_state_change_event(mgr.hass, list(ents), changed)

    @callback
    def stop() -> None:
        if watch["unsub"]:
            watch["unsub"]()
            watch["unsub"] = None
    mgr._unsubs += [mgr.async_add_listener(M, follow), async_track_time_interval(mgr.hass, follow, timedelta(minutes=1)),
                    stop]
    follow()


def _picked_ents(mgr) -> set:
    fd = picked_fd(mgr)
    return set(fd.ents.values()) if fd else set()


def picked_fd(mgr):
    from .manage import _picked_tablet  # noqa: PLC0415
    tid = _picked_tablet(mgr) if mgr.access == ACCESS_PAIRING else None
    return _fd_of_tablet(mgr, tid) if tid else None


def label(mgr, vk: str, fully: bool) -> str:
    """The Devices table's Refresh column."""
    st = setting(mgr, vk)
    last = mgr.upkeep_last.get(vk)
    at = f" · {dt_util.as_local(last).strftime('%-I:%M %p')}" if last else ""
    if not fully and not mgr.upkeep["non_fully"]:
        return "Refresh now only"
    if not st["on"]:
        return "🔕 Off" + at
    return f"Every {st['hours']} h{at}"
