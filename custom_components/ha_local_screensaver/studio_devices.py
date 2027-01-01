"""Screensaver Studio 0.9.10: who gets which tabs (Users), and the Devices tab.

Access: every HA user gets only the Studio boxes they were given (admins always everything). A user with the
Users box sets others' boxes, gives only boxes they have themselves, and can't change their own (or an admin's).
Devices: see the paired tablets, change what they show and their schedule, Identify, Refresh now. Device setup:
pairing, renaming, check-ins, page refresh, the Fully Kiosk link and addresses, Fully's controls, upkeep and the
new-device defaults. Kiosk Mode stays admins only.
"""
from __future__ import annotations

from ipaddress import ip_address
import re
import time

from homeassistant.helpers import area_registry as ar, device_registry as dr
from homeassistant.util import dt as dt_util, slugify

from .const import DOMAIN
from . import schedules, upkeep
from .upkeep import setting, tablet_key, uses_fully

BOXES = ("screensavers", "templates", "catalog", "devices", "device_setup", "schedules", "users")
LABELS = {"screensavers": "Screensavers", "templates": "Templates", "catalog": "Catalog", "devices": "Devices",
          "device_setup": "Device setup", "schedules": "Schedules", "users": "Users"}
IDENTIFY_SECONDS = 10
AWAKE_MINUTES = 10
ROLE_NAMES = {"Screensaver User": "login", "Screensaver Manager": "login"}


# ---------------- access ----------------

def boxes(mgr, user) -> set[str]:
    if user is None:
        return set()
    if user.is_admin:
        return set(BOXES)
    return {b for b in mgr.studio_access.get(user.id, []) if b in BOXES}


def need(mgr, user, box: str) -> None:
    if box not in boxes(mgr, user):
        raise ValueError("That isn't available for your login.")


async def users_list(mgr, user) -> dict:
    mine = boxes(mgr, user)
    rows = []
    for u in await mgr.hass.auth.async_get_users():
        if u.system_generated or not u.is_active:
            continue
        rows.append({"id": u.id, "name": u.name or "(no name)", "admin": u.is_admin, "self": u.id == user.id,
                     "login": u.name in ROLE_NAMES, "boxes": sorted(boxes(mgr, u), key=BOXES.index)})
    rows.sort(key=lambda r: (not r["admin"], not r["self"], r["name"].lower()))
    return {"users": rows, "boxes": [{"id": b, "label": LABELS[b]} for b in BOXES], "mine": sorted(mine, key=BOXES.index)}


async def users_set(mgr, user, uid: str, box: str, on: bool) -> dict:
    """One box for one user. Only boxes you have; not yourself; not an admin."""
    need(mgr, user, "users")
    if box not in BOXES:
        raise ValueError("Unknown box.")
    if uid == user.id:
        raise ValueError("You can't change your own access.")
    target = await mgr.hass.auth.async_get_user(uid)
    if target is None or target.system_generated:
        raise ValueError("That user is gone.")
    if target.is_admin:
        raise ValueError("Admins always have everything.")
    if box not in boxes(mgr, user):
        raise ValueError("You can give only what you have.")
    cur = set(mgr.studio_access.get(uid, []))
    cur.add(box) if on else cur.discard(box)
    if cur:
        mgr.studio_access[uid] = sorted(cur, key=BOXES.index)
    else:
        mgr.studio_access.pop(uid, None)
    mgr._save()
    return await users_list(mgr, user)


# ---------------- devices ----------------

def _fd(mgr, tid: str):
    return upkeep._fd_of_tablet(mgr, tid)      # noqa: SLF001 - the same lookup the dashboard uses


def _state(mgr, ent: str | None):
    return mgr.hass.states.get(ent) if ent else None


def _onoff(st) -> bool | None:
    return None if not st or st.state not in ("on", "off") else st.state == "on"


def _num(st) -> float | None:
    try:
        return float(st.state) if st else None
    except (TypeError, ValueError):
        return None


def _ago(when) -> str:
    if not when:
        return "never"
    s = int((dt_util.utcnow() - when).total_seconds())
    return f"{s} s ago" if s < 60 else f"{s // 60} min ago" if s < 3600 else (
        f"{s // 3600} h ago" if s < 86400 else f"{s // 86400} d ago")


def _pct(v) -> str:
    try:
        return f"{round(int(v) / 255 * 100)}%"
    except (TypeError, ValueError):
        return "?"


def _schedule(mgr, fid: str | None) -> dict | None:
    if not fid:
        return None
    sid = schedules.schedule_of(mgr, fid)
    sch = mgr.schedules.get(sid)
    if not sch:
        return {"id": "None", "name": "None", "steps": []}
    full = schedules.full_of(mgr, sid)
    return {"id": sid, "name": sch["name"], "steps": [
        f"{schedules.step_label(s)} · screensaver {_pct(s.get('saver'))}" + (
            f" · full {_pct(s.get('full'))}" if full else "") for s in sch["steps"]]}


def _area(mgr, tid: str, fd) -> str:
    dev_reg, area_reg = dr.async_get(mgr.hass), ar.async_get(mgr.hass)
    for dev in (dev_reg.async_get_device(identifiers={(DOMAIN, tablet_key(tid))}),
                dev_reg.async_get(fd.id) if fd else None):
        if dev and dev.area_id and (a := area_reg.async_get_area(dev.area_id)):
            return a.name
    return ""


def _device(mgr, tid: str, setup: bool, admin: bool) -> dict:
    rec, vk = mgr.tablets[tid], tablet_key(tid)
    st = mgr.status.get(vk, {})
    fd = _fd(mgr, tid)
    last = st.get("last_seen")
    recent = bool(last and (dt_util.utcnow() - last).total_seconds() < AWAKE_MINUTES * 60)
    status = "showing" if st.get("showing") else "awake" if (fd and fd.reachable) or recent else "offline"
    w, h, dpr = mgr.screen_size(vk)
    key = mgr.screen_for_tablet(tid)
    out = {
        "id": tid, "name": rec.get("name", tid), "screensaver": key, "screensaver_name": mgr.screen_label(key),
        "status": status, "last_seen": _ago(last), "address": mgr.tablet_address(tid), "area": _area(mgr, tid, fd),
        "fully": fd.name if fd else None, "uses_fully": uses_fully(mgr, tid),
        "schedule": _schedule(mgr, fd.id if fd else None), "paired": (rec.get("paired_at") or "")[:10],
        "size": {"w": w, "h": h, "dpr": dpr, "override": rec.get("screen_override")},
        "checkin": {"on": mgr.checkin_on(vk), "minutes": mgr.offline_minutes(vk)},
        "refresh": setting(mgr, vk),
    }
    if setup:
        addrs = [a for a in [rec.get("address") or rec.get("ip")] if a]
        out["addrs"] = [{"address": a, "own": True} for a in addrs] + [
            {"address": a, "own": False} for a in rec.get("addrs", []) if a not in addrs]
        out["fully_pin"] = rec.get("fully_pin") or ""
        if fd:
            e = fd.ents
            bat, plug = _state(mgr, e.get("batteryLevel")), _state(mgr, e.get("plugged"))
            out["controls"] = {
                "reachable": fd.reachable, "screen": _onoff(_state(mgr, e.get("screenOn"))),
                "battery": int(_num(bat)) if _num(bat) is not None else None, "charging": _onoff(plug),
                "screensaver": _onoff(_state(mgr, e.get("screensaver"))),
                "timer": _num(_state(mgr, e.get("timeToScreensaverV2"))),
                "motion": _onoff(_state(mgr, e.get("motion-detection"))),
                "kiosk": _onoff(_state(mgr, e.get("kioskMode"))) if admin else None,
                "shot": e.get("screenshot") if fd.reachable else None, "device_id": fd.id}
    return out


def devices_list(mgr, user) -> dict:
    b = boxes(mgr, user)
    setup = "device_setup" in b
    fds = schedules.fully_devices(mgr.hass, mgr)
    out = {
        "devices": [_device(mgr, t, setup, user.is_admin) for t in mgr.tablets],
        "screensavers": [{"key": k, "name": mgr.screen_label(k)} for k in mgr.screen_keys()],
        "schedules": [{"id": k, "name": s["name"]} for k, s in mgr.schedules.items()],
        "setup": setup, "admin": user.is_admin, "pairing": mgr.access == "pairing",
    }
    if setup:
        now = time.monotonic()
        out["requests"] = [{"id": pid, "code": r["code"], "ip": r["ip"],
                            "ago": f"{max(0, int((now - r.get('first', r.get('created', now))) // 60))} min ago"}
                           for pid, r in mgr.pending.items() if r["secret"] is None]
        out["fully_devices"] = [{"id": fd.id, "name": fd.name, "address": fd.address} for fd in fds]
        up = mgr.upkeep
        out["all"] = {"restart": up["restart"], "non_fully": up["non_fully"], "new_refresh": up["new_on"],
                      "new_hours": up["new_hours"], "new_checkin": mgr.new_checkin_on(),
                      "new_minutes": mgr.new_checkin_minutes(), "new_schedule": mgr.sched_new}
    return out


def device_view(mgr, user, key: str, token: str | None) -> dict:
    """A look-only session showing a screensaver as saved (the Devices tab's preview frame)."""
    if key not in mgr.screen_keys():
        raise ValueError("That screensaver is gone.")
    s = mgr.studio.open(user, key, token, look_only=True)
    return {"token": s.token}


def _tid(mgr, msg) -> str:
    tid = msg.get("key") or ""
    if tid not in mgr.tablets:
        raise ValueError("That device is gone.")
    return tid


async def device_set(mgr, user, msg: dict) -> None:
    """One device setting (right away, like the dashboard). key = device (or "all"), field, value."""
    f, v = msg.get("field"), msg.get("value")
    if msg.get("key") == "all":
        need(mgr, user, "device_setup")
        up = mgr.upkeep
        if f in ("restart", "non_fully"):
            up[f] = bool(v)
        elif f == "new_refresh":
            up["new_on"] = bool(v)
        elif f == "new_hours":
            up["new_hours"] = upkeep._hours(v)             # noqa: SLF001
        elif f == "new_checkin":
            mgr.set_new_checkin(on=bool(v))
        elif f == "new_minutes":
            mgr.set_new_checkin(minutes=max(5, int(v)))
        elif f == "new_schedule":
            if v not in mgr.schedules:
                raise ValueError("That schedule is gone.")
            mgr.sched_new = v
        else:
            raise ValueError("Unknown setting.")
        mgr._save()
        mgr._notify(upkeep.M)
        return
    tid = _tid(mgr, msg)
    rec, vk = mgr.tablets[tid], tablet_key(tid)
    if f == "screensaver":
        need(mgr, user, "devices")
        if v not in mgr.screen_keys():
            raise ValueError("That screensaver is gone.")
        mgr.set_tablet_screensaver(tid, v)
        return
    if f == "schedule":
        need(mgr, user, "devices")
        fd = _fd(mgr, tid)
        if not fd:
            raise ValueError("Schedules need a Fully Kiosk device.")
        if v != "None" and v not in mgr.schedules:
            raise ValueError("That schedule is gone.")
        mgr.sched_assign[fd.id] = v
        mgr.sched_applied.pop(fd.id, None)
        mgr._save()
        schedules.check(mgr)
        return
    need(mgr, user, "device_setup")
    if f == "name":
        name = re.sub(r"\s+", " ", str(v or "")).strip()
        if not slugify(name):
            raise ValueError("Type a name (letters or numbers).")
        rec["name"] = name
        mgr._save_pairing()
        dev_reg = dr.async_get(mgr.hass)
        if dev := dev_reg.async_get_device(identifiers={(DOMAIN, vk)}):
            dev_reg.async_update_device(dev.id, name=name)
        mgr._notify(vk)
    elif f == "uses_fully":
        rec.pop("no_fully", None) if v else rec.__setitem__("no_fully", True)
        mgr._save_pairing()
        schedules.check(mgr)
    elif f == "checkin":
        mgr.set_checkin(vk, bool(v))
    elif f == "checkin_minutes":
        mgr.set_offline(vk, max(5, int(v)))
    elif f == "refresh":
        mgr.refresh[vk] = dict(setting(mgr, vk), on=bool(v))
        mgr._save()
    elif f == "refresh_hours":
        mgr.refresh[vk] = dict(setting(mgr, vk), hours=upkeep._hours(v))   # noqa: SLF001
        mgr._save()
    elif f == "size":
        if v in (None, "", "reported"):
            mgr.set_screen_override(vk, None, None)
        else:
            m = re.fullmatch(r"\s*(\d+)\s*[x×]\s*(\d+)\s*", str(v))
            if not m:
                raise ValueError("Type a size like 1920x1200.")
            mgr.set_screen_override(vk, int(m[1]), int(m[2]))
    elif f == "fully_pin":
        if v and v not in {fd.id for fd in schedules.fully_devices(mgr.hass, mgr)}:
            raise ValueError("That Fully Kiosk device is gone.")
        rec.pop("fully_pin", None) if not v else rec.__setitem__("fully_pin", v)
        mgr._save_pairing()
        mgr.link_fully()
    elif f in ("add_address", "remove_address"):
        a = str(v or "").strip()
        try:
            ip_address(a)
        except ValueError:
            raise ValueError("Type an IP address like 192.168.1.50.") from None
        extra = [x for x in rec.get("addrs", []) if x != a]
        if f == "add_address":
            extra.append(a)
        rec["addrs"] = extra
        mgr._save_pairing()
        mgr.link_fully()
    elif f in ("fully_screensaver", "fully_motion", "fully_timer", "fully_kiosk"):
        fd = _fd(mgr, tid)
        if not fd:
            raise ValueError("This device has no Fully Kiosk device.")
        hass = mgr.hass
        if f == "fully_kiosk":
            if not user.is_admin:
                raise ValueError("Only an admin can change Kiosk Mode.")
            coord = schedules.coordinator(hass, fd)
            if not coord:
                raise ValueError("Fully Kiosk Browser isn't loaded for that device.")
            await coord.fully.setConfigurationBool("kioskMode", bool(v))
            await coord.async_request_refresh()
        elif f == "fully_timer":
            ent = fd.ents.get("timeToScreensaverV2")
            if not ent:
                raise ValueError("Fully doesn't offer the screensaver timer here.")
            await hass.services.async_call("number", "set_value", {"entity_id": ent, "value": int(v)}, blocking=True)
        else:
            ent = fd.ents.get("screensaver" if f == "fully_screensaver" else "motion-detection")
            if not ent:
                raise ValueError("Fully doesn't offer that switch here.")
            await hass.services.async_call("switch", "turn_on" if v else "turn_off", {"entity_id": ent},
                                           blocking=True)
    else:
        raise ValueError("Unknown setting.")
    mgr._notify(upkeep.M)


async def device_act(mgr, user, msg: dict) -> str:
    """identify / refresh (Devices); approve / deny / unpair / load_start / restart (Device setup)."""
    act = msg.get("value")
    if act == "approve":
        need(mgr, user, "device_setup")
        req = mgr.pending.get(msg.get("key") or "")
        name = re.sub(r"\s+", " ", str(msg.get("name") or "")).strip()
        if not req or req["secret"] is not None:
            raise ValueError("That tablet stopped waiting. Ask it to show its code again.")
        if not slugify(name):
            raise ValueError("Type a name for the tablet.")
        if slugify(name) in mgr.tablets:
            raise ValueError(f"There is already a tablet named {mgr.tablets[slugify(name)]['name']}.")
        scr = msg.get("field") or "default"
        if not mgr.approve(req["code"], name, scr):
            raise ValueError("That tablet stopped waiting. Ask it to show its code again.")
        mgr.hass.config_entries.async_schedule_reload(mgr.entry.entry_id)    # adds its device
        return f"Paired {name}. It starts its screensaver in a few seconds."
    if act == "deny":
        need(mgr, user, "device_setup")
        mgr.pending.pop(msg.get("key") or "", None)
        return "Request turned down."
    tid = _tid(mgr, msg)
    name = mgr.tablets[tid].get("name", tid)
    if act == "identify":
        need(mgr, user, "devices")
        mgr.identify[tablet_key(tid)] = (name, time.monotonic() + IDENTIFY_SECONDS + 5)
        return f"{name} shows its name for {IDENTIFY_SECONDS} seconds (on the screensaver page)."
    if act == "refresh":
        need(mgr, user, "devices")
        return f"{name}: {await upkeep.refresh_now(mgr, tid)}."
    need(mgr, user, "device_setup")
    if act == "unpair":
        mgr.unpair(tid)
        return f"{name} unpaired."
    if act in ("load_start", "restart"):
        fd = _fd(mgr, tid)
        ent = fd.ents.get("loadStartUrl" if act == "load_start" else "restartApp") if fd else None
        if not ent:
            raise ValueError("This device has no Fully Kiosk device.")
        await mgr.hass.services.async_call("button", "press", {"entity_id": ent}, blocking=True)
        return f"{name}: {'start page loaded' if act == 'load_start' else 'Fully Kiosk restarting'}."
    raise ValueError("Unknown action.")
