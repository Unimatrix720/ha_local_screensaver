"""Screensaver Studio 0.9.11: the Schedules tab.

View: the schedules, a day's timeline, their devices and how their levels are doing. Save: change steps, days,
levels, the name and screen brightness mode; add devices to a schedule or take them off; Send levels now.
New: make a schedule. Delete: remove one (not Standard), and the All schedules settings.
A schedule is edited on the page and sent whole with Save; adding and taking off devices happens right away.
"""
from __future__ import annotations

from datetime import timedelta
import re

from homeassistant.helpers import area_registry as ar, device_registry as dr
from homeassistant.util import dt as dt_util, slugify

from . import schedules as sc

AT = ("sunrise", "sunset", "time")


def _area(mgr, fd) -> str:
    dev = dr.async_get(mgr.hass).async_get(fd.id)
    if dev and dev.area_id and (a := ar.async_get(mgr.hass).async_get_area(dev.area_id)):
        return a.name
    return ""


def _status(mgr, fd, sid: str) -> str:
    if not fd.reachable:
        return "offline"
    if sid not in mgr.schedules:
        return "hands off"
    return {"stuck": "didn't stick", "sending": "sending"}.get(sc.level_state(mgr, fd.id), "in step")


def _minute(t) -> int:
    return t.hour * 60 + t.minute


def _day(offset: int):
    return dt_util.now().date() + timedelta(days=offset)


def _step_out(mgr, s: dict) -> dict:
    return {"at": s.get("at", "time"), "offset": int(s.get("offset", 0)), "time": str(s.get("time", "12:00")),
            "saver": int(s.get("saver", 0)), "full": int(s.get("full", 0)), "days": sc.step_days(s),
            "label": sc.step_label(s), "days_label": sc.days_label(s)}


def _detail(mgr, sid: str) -> dict:
    hass, sch = mgr.hass, mgr.schedules[sid]
    now = dt_util.now()
    days = []
    for off in range(7):                                    # today and the 6 days after: each weekday once
        d = _day(off)
        sun = {k: _minute(sc.step_time(hass, {"at": k, "offset": 0}, d)) for k in ("sunrise", "sunset")}
        days.append({"weekday": d.weekday(), "today": off == 0, **sun})
    devs = []
    for fd in sc.fully_devices(hass, mgr):
        if sc.schedule_of(mgr, fd.id) == sid:
            devs.append({"id": fd.id, "name": sc.device_label(mgr, fd), "status": _status(mgr, fd, sid),
                         "area": _area(mgr, fd)})
    order = {"didn't stick": 0, "offline": 1, "sending": 2, "in step": 3}
    devs.sort(key=lambda d: (order.get(d["status"], 4), d["name"].lower()))
    return {"id": sid, "name": sch["name"], "full_mode": sch.get("full_mode", sc.TABLET),
            "steps": [_step_out(mgr, s) for s in sch["steps"]], "running": sc.running(hass, sch["steps"], now),
            "now": now.hour * 60 + now.minute, "days": days, "devices": devs, "standard": sid == sc.STANDARD}


USER: list = [None]          # 0.10.0: the login the current command is for (set by api)


def _seen(mgr) -> list[str]:
    from . import access  # noqa: PLC0415
    u = USER[0]
    return [k for k in mgr.schedules if u is None or access.covers(mgr, u, "schedules", k)]


def _fully_ok(mgr) -> set[str] | None:
    """Fully Kiosk devices of tablets this login covers (None = all)."""
    from . import access  # noqa: PLC0415
    from .upkeep import _fd_of_tablet  # noqa: PLC0415
    u = USER[0]
    if u is None or access.scope(mgr, u, "tablets", "save") is None:
        return None
    return {fd.id for t in access.only(mgr, u, "tablets", list(mgr.tablets), "save") if (fd := _fd_of_tablet(mgr, t))}


def _eligible(mgr) -> list[str]:
    from . import access  # noqa: PLC0415
    return access.eligible(mgr, USER[0], "schedules") if USER[0] is not None else []


def listing(mgr, can: set, sid: str | None) -> dict:
    counts: dict[str, int] = {}
    devs = sc.fully_devices(mgr.hass, mgr)
    for fd in devs:
        k = sc.schedule_of(mgr, fd.id)
        counts[k] = counts.get(k, 0) + 1
    seen = _seen(mgr)
    sid = sid if sid in seen else (seen[0] if seen else None)
    return {"schedules": [{"id": k, "name": mgr.schedules[k]["name"], "devices": counts.get(k, 0)} for k in seen],
            "schedule": _detail(mgr, sid) if sid else None,
            "groups_new": [{"id": g, "name": mgr.groups[g]["name"]} for g in _eligible(mgr)], "keep": mgr.sched_keep, "new_schedule": mgr.sched_new,
            "fully": sc.FULLY_ON(mgr), "none_devices": counts.get(sc.NONE, 0),
            "can": {p.split(".")[1]: True for p in can if p.startswith("schedules.")}}


def _clean_steps(data: list) -> list[dict]:
    if not isinstance(data, list) or not data:
        raise ValueError("A schedule keeps at least one step.")
    if len(data) > sc.MAX_STEPS:
        raise ValueError(f"A schedule can have up to {sc.MAX_STEPS} steps.")
    out = []
    for n, s in enumerate(data, 1):
        if not isinstance(s, dict) or s.get("at") not in AT:
            raise ValueError(f"Step {n}: pick Sunrise, Sunset or At a time.")
        t = str(s.get("time") or "12:00")
        if not re.fullmatch(r"([01]?\d|2[0-3]):[0-5]\d", t):
            raise ValueError(f"Step {n}: type a time like 8:00 AM.")
        try:
            off, saver, full = int(s.get("offset", 0)), int(s.get("saver", 0)), int(s.get("full", 0))
        except (TypeError, ValueError):
            raise ValueError(f"Step {n}: levels are numbers from 0 to 255.") from None
        days = sorted({int(d) for d in s.get("days") or [] if isinstance(d, int) and 0 <= d <= 6})
        if not days:
            raise ValueError(f"Step {n}: pick at least one day.")
        step = {"at": s["at"], "offset": max(-240, min(240, off)) if s["at"] != "time" else 0,
                "time": f"{int(t.split(':')[0]):02d}:{t.split(':')[1]}",
                "saver": max(0, min(255, saver)), "full": max(0, min(255, full))}
        if len(days) < 7:
            step["days"] = days
        out.append(step)
    return out


def _name_ok(mgr, name: str, sid: str | None) -> str:
    name = re.sub(r"\s+", " ", str(name or "")).strip()
    if not name:
        raise ValueError("Type a name for the schedule.")
    if name.lower() == sc.NONE.lower():
        raise ValueError("A schedule can't be called None.")
    if any(s["name"].lower() == name.lower() and k != sid for k, s in mgr.schedules.items()):
        raise ValueError(f"There's already a schedule called {name}.")
    return name


def _changed(mgr, sid: str | None = None, force: bool = False) -> None:
    mgr._save()
    if sid:
        for dev, s in mgr.sched_assign.items():
            if s == sid:
                mgr.sched_applied.pop(dev, None)
    mgr.hass.async_create_task(sc.async_apply(mgr, force=force, only=sid))
    mgr._notify(sc.M)


def _need(can: set, lv: str) -> None:
    if f"schedules.{lv}" not in can:
        raise ValueError("That isn't available for your login.")


def _sid(mgr, msg, level: str = "view") -> str:
    sid = msg.get("key") or ""
    if sid not in mgr.schedules:
        raise ValueError("That schedule is gone.")
    if USER[0] is not None:
        from . import access  # noqa: PLC0415
        access.need(mgr, USER[0], "schedules", sid, level)
    return sid


async def api(mgr, user, can: set, cmd: str, msg: dict) -> dict:
    USER[0] = user
    try:
        return await _api(mgr, user, can, cmd, msg)
    finally:
        USER[0] = None


async def _api(mgr, user, can: set, cmd: str, msg: dict) -> dict:
    from . import access  # noqa: PLC0415
    data = msg.get("data") or {}
    if cmd == "s_list":
        return listing(mgr, can, msg.get("key"))
    if cmd == "s_devices":                          # for Add devices…: every Fully Kiosk device
        sid = _sid(mgr, msg)
        out = []
        ok = _fully_ok(mgr)
        for fd in sc.fully_devices(mgr.hass, mgr):
            if ok is not None and fd.id not in ok:
                continue
            cur = sc.schedule_of(mgr, fd.id)
            out.append({"id": fd.id, "name": sc.device_label(mgr, fd), "area": _area(mgr, fd),
                        "screensaver": sc.device_screensaver(mgr, fd) or "—",
                        "schedule": mgr.schedules[cur]["name"] if cur in mgr.schedules else "None",
                        "here": cur == sid})
        return {"devices": out}
    if cmd == "s_save":
        _need(can, "save")
        sid = _sid(mgr, msg, "save")
        sch = mgr.schedules[sid]
        steps = _clean_steps(data.get("steps"))
        name = _name_ok(mgr, data.get("name", sch["name"]), sid)
        mode = data.get("full_mode", sch.get("full_mode"))
        if mode not in (sc.TABLET, sc.SET):
            raise ValueError("Pick how screen brightness is set.")
        sch.update(name=name, full_mode=mode, steps=steps)
        sc.sort_steps(mgr.hass, sch)
        _changed(mgr, sid)
        return {**listing(mgr, can, sid), "note": f"{name} saved. Its devices get the step running now."}
    if cmd == "s_assign":                           # add devices (data.ids) / take one off (value "off")
        _need(can, "save")
        sid = _sid(mgr, msg, "save")
        ids = [str(x) for x in data.get("ids") or []]
        known = {fd.id for fd in sc.fully_devices(mgr.hass, mgr)}
        if (ok := _fully_ok(mgr)) is not None:
            known &= ok
        if not ids or not set(ids) <= known:
            raise ValueError("Pick devices first.")
        to = sc.NONE if msg.get("value") == "off" else sid
        for d in ids:
            mgr.sched_assign[d] = to
            mgr.sched_applied.pop(d, None)
        _changed(mgr)
        n = len(ids)
        return {**listing(mgr, can, sid), "note": (f"{n} device{'s' if n != 1 else ''} added to "
                f"{mgr.schedules[sid]['name']}." if to == sid else "Taken off the schedule (hands off now).")}
    if cmd == "s_send":
        _need(can, "save")
        sid = _sid(mgr, msg, "save")
        await sc.async_apply(mgr, force=True, only=sid)
        return {**listing(mgr, can, sid), "note": f"Levels sent to {mgr.schedules[sid]['name']}'s devices." + (
            " Keep levels in step checks them in 2 minutes." if mgr.sched_keep else "")}
    if cmd == "s_new":
        _need(can, "new")
        name = _name_ok(mgr, data.get("name"), None)
        sid = slugify(name) or "schedule"
        while sid in mgr.schedules:
            sid += "_2"
        src = mgr.schedules.get(data.get("copy_of") or "")
        if src is not None:
            access.need(mgr, user, "schedules", data["copy_of"])
        access.check_new(mgr, user, "schedules", data.get("groups"))
        mgr.schedules[sid] = {"name": name, "full_mode": src.get("full_mode", sc.TABLET) if src else sc.TABLET,
                              "steps": [dict(s) for s in src["steps"]] if src else
                              [{"at": "time", "offset": 0, "time": "12:00", "saver": 20, "full": 150}]}
        access.add_new(mgr, user, "schedules", sid, data.get("groups"))
        _changed(mgr)
        return {**listing(mgr, can, sid), "note": f"{name} made."}
    if cmd == "s_delete":
        _need(can, "delete")
        sid = _sid(mgr, msg, "delete")
        if sid == sc.STANDARD:
            raise ValueError("Standard can't be deleted (rename it instead).")
        to = mgr.sched_new if mgr.sched_new not in (sid, sc.NONE) else sc.STANDARD
        moved = [d for d, s in mgr.sched_assign.items() if s == sid]
        for d in moved:
            mgr.sched_assign[d] = to
            mgr.sched_applied.pop(d, None)
        name = mgr.schedules.pop(sid)["name"]
        access.forget(mgr, "schedules", sid)
        if mgr.sched_new == sid:
            mgr.sched_new = sc.STANDARD
        _changed(mgr)
        return {**listing(mgr, can, to), "note": f"Deleted {name}. {len(moved)} device{'s' if len(moved) != 1 else ''}"
                f" moved to {mgr.schedules[to]['name']}."}
    if cmd == "s_all":
        _need(can, "delete")
        if access.scope(mgr, user, "schedules", "delete") is not None:
            raise ValueError("All schedules settings need every schedule (a group with Schedules: All).")
        f, v = msg.get("field"), msg.get("value")
        if f == "keep":
            mgr.sched_keep = bool(v)
        elif f == "new_schedule":
            if v != sc.NONE and v not in mgr.schedules:
                raise ValueError("That schedule is gone.")
            mgr.sched_new = v
        else:
            raise ValueError("Unknown setting.")
        _changed(mgr)
        return listing(mgr, can, msg.get("key"))
    raise ValueError(f"Unknown command {cmd}")
