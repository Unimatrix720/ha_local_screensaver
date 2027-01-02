"""Screensaver Studio 0.9.10 / 0.9.11: who gets what (Users), and the Devices tab.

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

AREAS = ("screensavers", "templates", "catalog", "devices", "schedules", "users", "groups", "calendar_use",
         "general", "calendars", "photos", "alarm", "access", "weather",       # 0.9.13: Management's sections
         "logins", "dashboard", "backup", "activity", "about")                 # 0.9.14
MANAGEMENT = ("users", "general", "calendars", "photos", "alarm", "access", "weather", "logins", "dashboard",
              "backup", "activity", "about")   # 0.9.14: Users is in Management
LABELS = {"screensavers": "Screensavers", "templates": "Templates", "catalog": "Catalog", "devices": "Devices",
          "schedules": "Schedules", "users": "Users", "general": "General", "calendars": "Calendars",
          "photos": "Photos", "alarm": "Alarm", "access": "Access & Pairing", "weather": "Weather",
          "logins": "Logins & Kiosk Mode", "dashboard": "Dashboard", "backup": "Backup", "activity": "Activity",
          "about": "About", "groups": "Permission groups", "calendar_use": "Calendars"}
LEVELS = ("view", "save", "new", "delete", "setup")
LEVEL_LABELS = {"view": "View", "save": "Save", "new": "New", "delete": "Delete", "setup": "Setup"}
# What each area offers (0.9.12: every area has all four; Users has no Setup)
AREA_LEVELS = {"screensavers": ("view", "save", "new", "delete"), "templates": ("view", "save", "new", "delete"),
               "catalog": ("view", "save", "new", "delete"), "devices": ("view", "save", "new", "delete", "setup"),
               "schedules": ("view", "save", "new", "delete"), "users": ("view", "save", "new", "delete"),
               "general": ("view", "save"), "calendars": ("view", "save", "new", "delete"),
               "photos": ("view", "save", "new"), "alarm": ("view", "save"), "access": ("view", "save"),
               "weather": ("view", "save"), "logins": ("view", "save", "new", "delete"), "dashboard": ("view", "save"),
               "backup": ("view", "save", "new"), "activity": ("view",), "about": ("view",),
               "groups": ("view", "save", "new", "delete"), "calendar_use": ("view",)}   # 0.10.0
NEEDS = {"view": (), "save": ("view",), "new": ("view", "save"), "delete": ("view", "save"), "setup": ("view", "save")}
ALL = tuple(f"{a}.{lv}" for a in AREAS for lv in AREA_LEVELS[a])
BOXES = AREAS + ("device_setup", "management")   # the page's tabs (management: any Management section)
IDENTIFY_SECONDS = 10
AWAKE_MINUTES = 10
ROLE_NAMES = {"Screensaver User": "login", "Screensaver Manager": "login"}


# ---------------- access (0.9.11: View / Save / New / Delete, + Setup for Devices) ----------------

def _close(perms) -> set[str]:
    """With what each one needs (Delete → Save → View), and only ones that exist."""
    out = set()
    for p in perms:
        area, _, lv = str(p).partition(".")
        if area in AREA_LEVELS and lv in AREA_LEVELS[area]:
            out |= {p, *(f"{area}.{n}" for n in NEEDS[lv])}
    return out


def _dependents(p: str) -> set[str]:
    area, _, lv = p.partition(".")
    return {p} | {f"{area}.{o}" for o in AREA_LEVELS.get(area, ()) if lv in NEEDS[o]}


def migrate_boxes(access: dict) -> dict:
    """0.9.10's boxes → 0.9.11's permissions: nobody gains or loses anything they could do."""
    full = ("view", "save", "new", "delete")
    conv = {"screensavers": [f"screensavers.{x}" for x in full], "templates": [f"templates.{x}" for x in full],
            "catalog": [f"catalog.{x}" for x in full], "devices": ["devices.view", "devices.save"],
            "device_setup": [f"devices.{x}" for x in (*full, "setup")], "schedules": ["schedules.view"],
            "users": ["users.view", "users.save"]}
    out = {}
    for uid, boxes_ in (access or {}).items():
        if any("." in str(b) for b in boxes_):          # already permissions
            perms = _close(boxes_)
        else:
            perms = _close(p for b in boxes_ for p in conv.get(b, []))
        if perms:
            out[uid] = sorted(perms, key=ALL.index)
    return out


def perms(mgr, user) -> set[str]:
    """0.10.0: what this login's permission groups give (admins: everything)."""
    from . import access  # noqa: PLC0415
    return _close(access.perms(mgr, user))


def can(mgr, user, p: str) -> bool:
    return p in perms(mgr, user)


def need(mgr, user, p: str) -> None:
    if not can(mgr, user, p):
        raise ValueError("That isn't available for your login.")


def boxes(mgr, user) -> set[str]:
    """The tabs this login sees (an area with View) and device_setup (Devices › Setup)."""
    mine = perms(mgr, user)
    out = {a for a in AREAS if f"{a}.view" in mine}
    if "devices.setup" in mine:
        out.add("device_setup")
    if any(f"{m}.view" in mine for m in (*MANAGEMENT, "groups")):
        out.add("management")
    return out


def _summary(p: set[str]) -> str:
    parts = []
    for a in AREAS:
        lv = [LEVEL_LABELS[x] for x in AREA_LEVELS[a] if f"{a}.{x}" in p]
        if lv:
            parts.append(f"{LABELS[a]}: " + " · ".join(lv))
    return " · ".join(parts) if parts else "No Studio"


def _username(u) -> str:
    for cred in u.credentials:
        if cred.auth_provider_type == "homeassistant":
            return cred.data.get("username", "")
    return ""


async def users_list(mgr, user) -> dict:
    """0.10.0 Users: the people this login can see (everyone with Permission groups at All; else the members of
    the groups they can see), each with their groups and what those give."""
    from . import access  # noqa: PLC0415
    await access._refresh_admins(mgr)                    # noqa: SLF001
    mine = perms(mgr, user)
    seen = access.people_scope(mgr, user)
    manageable = [gid for gid in mgr.groups if access.covers(mgr, user, "groups", gid, "save")
                  and access.within(mgr, user, mgr.groups[gid])]
    rows = []
    for u in await mgr.hass.auth.async_get_users():
        if u.system_generated or not u.is_active or (seen is not None and u.id not in seen):
            continue
        p = perms(mgr, u)
        gs = access.groups_of(mgr, u.id)
        rows.append({"id": u.id, "name": u.name or "(no name)", "admin": u.is_admin, "self": u.id == user.id,
                     "login": u.name in ROLE_NAMES, "made": u.id in mgr.studio_made, "local_only": u.local_only,
                     "username": _username(u), "perms": sorted(p, key=ALL.index),
                     "groups": [{"id": g, "name": mgr.groups[g]["name"], "can_change": g in manageable
                                 and u.id != user.id and not u.is_admin} for g in gs],
                     "what": [] if u.is_admin else access.what_they_can(mgr, u.id),
                     "studio_only": access.studio_only(mgr, u.id),
                     "dashboards": _dash_names(mgr, u.id),                          # 0.10.0b5
                     "summary": "Everything" if u.is_admin else (f"{len(gs)} group{'s' if len(gs) != 1 else ''}"
                                                                 if gs else "No Studio")})
    rows.sort(key=lambda r: (not r["admin"], not r["self"], r["name"].lower()))
    return {"users": rows, "mine": sorted(mine, key=ALL.index),
            "groups": [{"id": g, "name": mgr.groups[g]["name"]} for g in
                       sorted(manageable, key=lambda x: mgr.groups[x]["name"].lower())],
            "new_needs_group": not user.is_admin}


async def _target(mgr, user, uid: str):
    if uid == user.id:
        raise ValueError("You can't change your own access.")
    target = await mgr.hass.auth.async_get_user(uid)
    if target is None or target.system_generated:
        raise ValueError("That user is gone.")
    if target.is_admin:
        raise ValueError("Admins always have everything.")
    return target


async def users_group(mgr, user, uid: str, gid: str, on: bool) -> dict:
    """Add a person to a group / take them out (only groups you can change; not yourself or an admin)."""
    from . import access  # noqa: PLC0415
    need(mgr, user, "users.save")
    await _target(mgr, user, uid)
    await access.api(mgr, user, "g_member", {"key": gid, "data": {"user": uid, "on": on}})
    return await users_list(mgr, user)


def _dash_names(mgr, uid: str):
    """0.10.0b5: the dashboards a Studio only person keeps: None = all, [] = none (the Studio full screen)."""
    from . import access  # noqa: PLC0415
    have = access.dashboards_of(mgr, uid)
    if have is None:
        return None
    names = dict(access.dashboards(mgr.hass))
    return sorted((names.get(p, p) for p in have), key=str.lower)


async def users_groups(mgr, user, uid: str, want: list) -> dict:
    """0.10.0b2 Save on the Users page: their groups become these. Only groups you can change may be added or
    dropped; groups you can't change stay as they are."""
    from . import access  # noqa: PLC0415
    need(mgr, user, "users.save")
    await _target(mgr, user, uid)
    if uid == user.id:
        raise ValueError("You can't change your own groups.")
    want = {str(g) for g in want or [] if str(g) in mgr.groups}
    have = set(access.groups_of(mgr, uid))
    for gid in want ^ have:
        g = mgr.groups[gid]
        if not (access.covers(mgr, user, "groups", gid, "save") and access.within(mgr, user, g)):
            raise ValueError(f"You can't change {g['name']}.")
    for gid in want - have:
        mgr.groups[gid]["members"].append(uid)
    for gid in have - want:
        mgr.groups[gid]["members"].remove(uid)
    mgr._save()
    return await users_list(mgr, user)


async def users_remove(mgr, user, uid: str) -> dict:
    """Delete from the Studio: out of every group. Only if you can change every group they're in."""
    from . import access  # noqa: PLC0415
    need(mgr, user, "users.delete")
    await _target(mgr, user, uid)
    gs = access.groups_of(mgr, uid)
    for gid in gs:
        g = mgr.groups[gid]
        if not (access.covers(mgr, user, "groups", gid, "save") and access.within(mgr, user, g)):
            raise ValueError(f"They're also in {g['name']}, which you can't change. Ask an admin.")
    for gid in gs:
        mgr.groups[gid]["members"].remove(uid)
    mgr._save()
    return await users_list(mgr, user)


async def users_new(mgr, user, data: dict) -> dict:
    """+ New user: a regular (not admin) Home Assistant login, put into the permission groups picked."""
    from homeassistant.auth.const import GROUP_ID_USER  # noqa: PLC0415
    from . import accounts  # noqa: PLC0415
    from . import access  # noqa: PLC0415
    need(mgr, user, "users.new")
    hass = mgr.hass
    # 0.10.0: a new login goes into groups you can change (at least one unless you're an admin)
    picked = [str(g) for g in dict.fromkeys(data.get("groups") or [])]
    for gid in picked:
        g = mgr.groups.get(gid)
        if g is None or not access.covers(mgr, user, "groups", gid, "save") or not access.within(mgr, user, g):
            raise ValueError("Pick groups you can change.")
    if not picked and not user.is_admin:
        raise ValueError("Pick at least one group for them.")
    name = re.sub(r"\s+", " ", str(data.get("name") or "")).strip()
    username = str(data.get("username") or "").strip()
    pw, again = str(data.get("password") or ""), str(data.get("again") or "")
    if not name:
        raise ValueError("Type a display name.")
    if not re.fullmatch(r"[A-Za-z0-9._-]{2,40}", username):
        raise ValueError("Type a username: 2-40 letters, numbers, dots, dashes or underscores.")
    if err := accounts.check_password(pw, again):
        raise ValueError(f"Passwords need at least {accounts.MIN_PASSWORD} characters." if err == "password_short"
                         else "The two passwords don't match.")
    try:
        provider = accounts._provider(hass)                 # noqa: SLF001
    except accounts.AccountError as err:
        raise ValueError(str(err)) from None
    if provider.data is None:
        await provider.async_initialize()
    norm = provider.data.normalize_username(username)
    if any(provider.data.normalize_username(u["username"]) == norm for u in provider.data.users):
        raise ValueError(f"Home Assistant already has a login named {username}.")
    new = await hass.auth.async_create_user(name, group_ids=[GROUP_ID_USER],
                                             local_only=bool(data.get("local_only", True)))
    try:
        await provider.async_add_auth(username, pw)
        creds = await provider.async_get_or_create_credentials({"username": username})
        await hass.auth.async_link_user(new, creds)
    except Exception as err:
        await hass.auth.async_remove_user(new)
        raise ValueError(f"{name} couldn't be made: {err}") from None
    mgr.studio_made.append(new.id)
    for gid in picked:                                   # 0.10.0: straight into the groups picked
        mgr.groups[gid]["members"].append(new.id)
    mgr._save()
    return {**await users_list(mgr, user), "made": new.id}


async def users_login(mgr, user, uid: str, data: dict) -> dict:
    """A Studio-made login: display name, home network only, reset password. Others are changed in HA."""
    from . import accounts  # noqa: PLC0415
    need(mgr, user, "users.save")
    target = await _target(mgr, user, uid)
    if uid not in mgr.studio_made:
        raise ValueError("Only logins made in the Studio can be changed here (Settings › People for the rest).")
    hass = mgr.hass
    if "name" in data:
        name = re.sub(r"\s+", " ", str(data.get("name") or "")).strip()
        if not name:
            raise ValueError("Type a display name.")
        await hass.auth.async_update_user(target, name=name)
    if "local_only" in data:
        await hass.auth.async_update_user(target, local_only=bool(data["local_only"]))
    if "password" in data:
        pw, again = str(data.get("password") or ""), str(data.get("again") or "")
        if err := accounts.check_password(pw, again):
            raise ValueError(f"Passwords need at least {accounts.MIN_PASSWORD} characters." if err == "password_short"
                             else "The two passwords don't match.")
        uname = _username(target)
        if not uname:
            raise ValueError("That login has no username and password.")
        await accounts._provider(hass).async_change_password(uname, pw)    # noqa: SLF001
        for token in list(target.refresh_tokens.values()):
            hass.auth.async_remove_refresh_token(token)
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
    from . import access  # noqa: PLC0415
    setup = can(mgr, user, "devices.setup")
    all_tablets = access.scope(mgr, user, "tablets", "setup") is None    # 0.10.0: All devices needs every tablet
    fds = schedules.fully_devices(mgr.hass, mgr)
    out = {
        "devices": [_device(mgr, t, setup and access.covers(mgr, user, "tablets", t, "setup"), user.is_admin)
                    for t in access.only(mgr, user, "tablets", list(mgr.tablets))],
        "screensavers": [{"key": k, "name": mgr.screen_label(k)} for k in access.only(mgr, user, "screensavers", mgr.screen_keys())],
        "schedules": [{"id": k, "name": s["name"]} for k, s in mgr.schedules.items() if access.covers(mgr, user, "schedules", k)],
        "setup": setup and all_tablets, "admin": user.is_admin, "pairing": mgr.access == "pairing",
        "groups_new": [{"id": g, "name": mgr.groups[g]["name"]} for g in access.eligible(mgr, user, "tablets")],
        "can": {p.split(".")[1]: True for p in perms(mgr, user) if p.startswith("devices.")},
    }
    if can(mgr, user, "devices.new"):
        now = time.monotonic()
        out["requests"] = [{"id": pid, "code": r["code"], "ip": r["ip"], "fully": mgr.fully_at(r["ip"]),
                            "ago": f"{max(0, int((now - r.get('first', r.get('created', now))) // 60))} min ago"}
                           for pid, r in mgr.pending.items() if r["secret"] is None]
    if setup and all_tablets:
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
    from . import access  # noqa: PLC0415
    access.need(mgr, user, "screensavers", key)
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
    from . import access  # noqa: PLC0415
    if msg.get("key") == "all":
        need(mgr, user, "devices.setup")
        if access.scope(mgr, user, "tablets", "setup") is not None:
            raise ValueError("All devices needs every tablet (a group with Tablets: All).")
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
    access.need(mgr, user, "tablets", tid, "save" if f in ("screensaver", "schedule") else "setup")
    if f == "screensaver":
        need(mgr, user, "devices.save")
        if v not in mgr.screen_keys():
            raise ValueError("That screensaver is gone.")
        access.need(mgr, user, "screensavers", v)
        mgr.set_tablet_screensaver(tid, v)
        return
    if f == "schedule":
        need(mgr, user, "devices.save")
        fd = _fd(mgr, tid)
        if not fd:
            raise ValueError("Schedules need a Fully Kiosk device.")
        if v != "None" and v not in mgr.schedules:
            raise ValueError("That schedule is gone.")
        if v != "None":
            access.need(mgr, user, "schedules", v)
        mgr.sched_assign[fd.id] = v
        mgr.sched_applied.pop(fd.id, None)
        mgr._save()
        schedules.check(mgr)
        return
    need(mgr, user, "devices.setup")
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
        need(mgr, user, "devices.new")
        req = mgr.pending.get(msg.get("key") or "")
        name = re.sub(r"\s+", " ", str(msg.get("name") or "")).strip()
        if not req or req["secret"] is not None:
            raise ValueError("That tablet stopped waiting. Ask it to show its code again.")
        if not slugify(name):
            raise ValueError("Type a name for the tablet.")
        if slugify(name) in mgr.tablets:
            raise ValueError(f"There is already a tablet named {mgr.tablets[slugify(name)]['name']}.")
        scr = msg.get("field") or "default"
        from . import access  # noqa: PLC0415
        access.need(mgr, user, "screensavers", scr)     # 0.10.0: a screensaver its groups cover
        if not mgr.approve(req["code"], name, scr):
            raise ValueError("That tablet stopped waiting. Ask it to show its code again.")
        access.add_new(mgr, user, "tablets", slugify(name), msg.get("groups"))   # into the approver's groups
        mgr.hass.config_entries.async_schedule_reload(mgr.entry.entry_id)    # adds its device
        return f"Paired {name}. It starts its screensaver in a few seconds."
    if act == "deny":
        need(mgr, user, "devices.new")
        mgr.pending.pop(msg.get("key") or "", None)
        return "Request turned down."
    tid = _tid(mgr, msg)
    name = mgr.tablets[tid].get("name", tid)
    from . import access  # noqa: PLC0415
    access.need(mgr, user, "tablets", tid, {"unpair": "delete", "load_start": "setup", "restart": "setup"}.get(act, "save"))
    if act == "identify":
        need(mgr, user, "devices.save")
        mgr.identify[tablet_key(tid)] = (name, time.monotonic() + IDENTIFY_SECONDS + 5)
        return f"{name} shows its name for {IDENTIFY_SECONDS} seconds (on the screensaver page)."
    if act == "refresh":
        need(mgr, user, "devices.save")
        return f"{name}: {await upkeep.refresh_now(mgr, tid)}."
    if act == "unpair":
        need(mgr, user, "devices.delete")
        mgr.unpair(tid)
        access.forget(mgr, "tablets", tid)
        return f"{name} unpaired."
    need(mgr, user, "devices.setup")
    if act in ("load_start", "restart"):
        fd = _fd(mgr, tid)
        ent = fd.ents.get("loadStartUrl" if act == "load_start" else "restartApp") if fd else None
        if not ent:
            raise ValueError("This device has no Fully Kiosk device.")
        await mgr.hass.services.async_call("button", "press", {"entity_id": ent}, blocking=True)
        return f"{name}: {'start page loaded' if act == 'load_start' else 'Fully Kiosk restarting'}."
    raise ValueError("Unknown action.")
