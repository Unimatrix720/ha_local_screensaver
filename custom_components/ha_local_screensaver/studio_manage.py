"""Screensaver Studio 0.9.13: the Management tab. What Configure does, with a permission per section.

- General (View / Save): install name, edit the message templates that ship with the integration, Trash keep days.
- Calendars (View / Save / New / Delete): which calendars the screensavers may use (Save), add an online calendar
  and add rooms from calendars (New; rooms also need Screensavers › New), remove an online calendar (Delete).
- Photos (View / Save / New): photo size and the photo library folder (Save), a new photo folder (New).
- Alarm (View / Save): the alarm panel and the icon for each of its modes.
- Access & Pairing (View / Save): Open or Pairing, pairing from the dashboard, show pairing codes, and a one-use link
  to set the Screensaver User's password.
- Weather (View / Save): the weather every screensaver shows unless it picks its own.
Changes go to the integration's options like Configure's; the few that add or remove entities (access mode, alarm
on or off, new rooms) reload it, and the Studio waits.
"""
from __future__ import annotations

import os
import re

from homeassistant.exceptions import HomeAssistantError
from homeassistant.util import slugify

from . import accounts
from .const import (
    ACCESS_OPEN,
    ACCESS_PAIRING,
    ALARM_ICON_AUTO,
    ALARM_ICONS,
    ALARM_MODES,
    DEFAULT_FOLDER,
    DEFAULT_KEY,
    OPT_ACCESS,
    OPT_ALARM_ICONS,
    OPT_ALARM_PANEL,
    OPT_CALENDARS,
    OPT_DASHBOARD_PAIRING,
    OPT_EDIT_STARTERS,
    OPT_INSTALL_NAME,
    OPT_PHOTO_LIBRARY,
    OPT_PHOTO_SIZE,
    OPT_SCREENSAVERS,
    PHOTO_SIZES,
    UPLOAD_SIZES,
    CLOUD_BACKUP_LIMIT,
)

SECTIONS = ("users", "groups", "general", "calendars", "photos", "alarm", "access", "weather", "logins", "dashboard", "backup",
            "activity", "about")   # users: the page asks u_list
ICON_LABELS = {"automatic": "Automatic", "shield_home": "Shield with house", "shield_lock": "Shield with lock",
               "shield_moon": "Shield with moon", "shield_star": "Shield with star",
               "shield_check": "Shield with check mark", "shield": "Plain shield", "shield_off": "Crossed-out shield"}
MODE_LABELS = {"armed_home": "Armed home", "armed_away": "Armed away", "armed_night": "Armed night",
               "armed_vacation": "Armed vacation", "armed_custom_bypass": "Armed custom", "disarmed": "Disarmed"}


def _need(can: set, p: str) -> None:
    if p not in can:
        raise ValueError("That isn't available for your login.")


def _opts(mgr, **changes) -> None:
    mgr.hass.config_entries.async_update_entry(mgr.entry, options={**mgr.entry.options, **changes})


def _name(hass, ent: str) -> str:
    st = hass.states.get(ent)
    return (st.attributes.get("friendly_name") if st else None) or ent


def _subfolders(root: str, rel: str) -> list[str]:
    from .const import CACHE_FOLDER, LOGO_FOLDER  # noqa: PLC0415
    try:
        with os.scandir(os.path.join(root, rel)) as it:
            return sorted((e.name for e in it if e.is_dir() and not e.name.startswith((".", "@", "#"))
                           and e.name not in (CACHE_FOLDER, LOGO_FOLDER)), key=str.lower)[:500]
    except OSError:
        return []


def _modes(hass, panel: str) -> list[str]:
    st = hass.states.get(panel)
    feats = int(st.attributes.get("supported_features", 0) or 0) if st else 0
    return [m for m, bit in ALARM_MODES if bit is None or not feats or feats & bit]


async def listing(mgr, can: set, browse: str | None = None) -> dict:
    hass, o = mgr.hass, mgr.entry.options
    lv = {s: {p.split(".")[1]: True for p in can if p.startswith(s + ".")} for s in SECTIONS}
    out: dict = {"sections": [s for s in SECTIONS if lv[s].get("view")], "can": lv}
    if lv["general"].get("view"):
        out["general"] = {"install_name": o.get(OPT_INSTALL_NAME, ""), "edit_starters": bool(o.get(OPT_EDIT_STARTERS, True)),
                          "trash_days": int(mgr.install.get("trash_keep_days", 30))}
    if lv["calendars"].get("view"):
        pool = set(mgr.calendars)
        online = mgr.online_calendars()
        out["calendars"] = {
            "all": sorted(({"id": c, "name": _name(hass, c), "on": c in pool} for c in hass.states.async_entity_ids("calendar")),
                          key=lambda x: x["name"].lower()),
            "online": [{"id": e, "name": mgr.online[e]["name"], "entity": ent} for e, ent in online.items()],
            "rooms_ok": "screensavers.new" in can}
    if lv["photos"].get("view"):
        lib = mgr.photo_library
        root = mgr._media_root()
        here = browse if browse is not None else lib
        exists = bool(root) and await hass.async_add_executor_job(os.path.isdir, os.path.join(root or "", here))
        here = here if exists else ""
        out["photos"] = {"library": lib, "browse": here,
                         "subfolders": await hass.async_add_executor_job(_subfolders, root, here) if root else [],
                         "folders": list(mgr.folders)[:200], **await photo_upkeep(mgr)}
    if lv["alarm"].get("view"):
        panel = mgr.alarm_panel
        icons = (o.get(OPT_ALARM_ICONS) or {}).get(panel, {})
        out["alarm"] = {"panel": panel, "panels": [{"id": e, "name": _name(hass, e)}
                                                   for e in sorted(hass.states.async_entity_ids("alarm_control_panel"))],
                        "modes": [{"id": m, "name": MODE_LABELS.get(m, m), "icon": icons.get(m, ALARM_ICON_AUTO)}
                                  for m in (_modes(hass, panel) if panel else [])],
                        "icons": [{"id": i, "name": ICON_LABELS.get(i, i)} for i in [ALARM_ICON_AUTO, *ALARM_ICONS]]}
    if lv["access"].get("view"):
        from .manage import show_codes  # noqa: PLC0415
        user = await accounts.async_user(mgr, "user")
        out["access"] = {"mode": mgr.access, "dashboard_pairing": bool(o.get(OPT_DASHBOARD_PAIRING)),
                         "show_codes": show_codes(mgr), "user_login": user is not None,
                         "password_link": accounts.password_link(mgr)}
    if lv["weather"].get("view"):
        own = [mgr.screen_label(k) for k in mgr.screensavers if "weather_entity" in (mgr.screens.get(k) or {})]
        out["weather"] = {"default": mgr.get(DEFAULT_KEY, "weather_entity") or "",
                          "choices": [{"id": e, "name": _name(hass, e)} for e in mgr.weather_choices()], "own": own}
    out.update(await listing2(mgr, can, lv))
    return out


USER: list = [None]          # 0.10.0: the login the current command is for


async def api(mgr, can: set, cmd: str, msg: dict, user=None) -> dict:
    USER[0] = user
    try:
        return await _api(mgr, can, cmd, msg)
    finally:
        USER[0] = None


async def _api(mgr, can: set, cmd: str, msg: dict) -> dict:
    sec, f, v, data = msg.get("key") or "", msg.get("field") or "", msg.get("value"), msg.get("data") or {}
    if cmd == "m_list":
        return await listing(mgr, can, msg.get("value") if isinstance(msg.get("value"), str) else None)
    if sec not in SECTIONS or sec == "users":
        raise ValueError("Unknown section.")
    if (r2 := await api2(mgr, can, cmd, sec, msg)) is not None:
        if "file" in r2 or "contents" in r2:
            return r2
        return {**await listing(mgr, can), "note": r2.get("note", ""), "reload": r2.get("reload", False)}
    note, reload = "", False
    o = mgr.entry.options
    if cmd == "m_set":
        _need(can, f"{sec}.save")
        if sec == "general":
            if f == "install_name":
                name = re.sub(r"\s+", " ", str(v or "")).strip()[:40]
                if name == o.get(OPT_INSTALL_NAME, ""):
                    return await listing(mgr, can)
                _opts(mgr, **{OPT_INSTALL_NAME: name})
                reload = True
                note = "Install name saved."
            elif f == "edit_starters":
                _opts(mgr, **{OPT_EDIT_STARTERS: bool(v)})
            elif f == "trash_days":
                mgr.install["trash_keep_days"] = max(7, min(90, int(v)))
                mgr._save()
            else:
                raise ValueError("Unknown setting.")
        elif sec == "calendars":
            if f != "use":
                raise ValueError("Unknown setting.")
            cal, on = str(data.get("id") or ""), bool(data.get("on"))
            if cal not in mgr.hass.states.async_entity_ids("calendar"):
                raise ValueError("That calendar is gone.")
            pool = [c for c in mgr.calendars if c != cal] + ([cal] if on else [])
            _opts(mgr, **{OPT_CALENDARS: pool})
        elif sec == "photos":
            if f == "size":                                 # 0.9.19: the one copy size (long side)
                if v not in PHOTO_SIZES:
                    raise ValueError("Pick 1080p, 1440p or 4K.")
                if v != mgr.photo_size:
                    _opts(mgr, **{OPT_PHOTO_SIZE: v})
                    note = f"Photo size is {v}. The copies are being remade (your photos aren't touched)."
            elif f == "nightly":                            # 0.9.17: photo upkeep
                mgr.set_install("nightly_rescan", bool(v))
            elif f == "nightly_time":
                if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", str(v or "")):
                    raise ValueError("Pick a time like 03:00.")
                mgr.set_install("nightly_rescan_time", str(v))
            elif f == "upload_size":
                if v not in UPLOAD_SIZES:
                    raise ValueError("Pick 4K, 8K or Full size.")
                mgr.set_install("upload_size", v)
                note = f"New uploads are kept at {v}" + (" (as they are)." if v == "Full size" else ".") + \
                    " Photos already uploaded stay as they are."
            elif f == "keep_originals":
                mgr.set_install("keep_originals", bool(v))
                note = ("Uploaded originals are kept too, in a hidden .originals folder next to the photos (not shown "
                        "on screens). They take a lot more room.") if v else "Uploaded originals aren't kept."
            elif f == "library":
                from .manager import clean_folder  # noqa: PLC0415
                folder = clean_folder(str(v or ""))
                root = mgr._media_root()
                if not folder or not root or not await mgr.hass.async_add_executor_job(
                        os.path.isdir, os.path.join(root, folder)):
                    raise ValueError("That folder isn't in the media folder.")
                _opts(mgr, **{OPT_PHOTO_LIBRARY: folder})
                note = f"Photo library is /media/{folder}. Its folders are being read."
            else:
                raise ValueError("Unknown setting.")
        elif sec == "alarm":
            if f == "panel":
                panel = str(v or "")
                if panel and panel not in mgr.hass.states.async_entity_ids("alarm_control_panel"):
                    raise ValueError("That alarm panel is gone.")
                reload = bool(panel) != bool(mgr.alarm_panel)
                _opts(mgr, **{OPT_ALARM_PANEL: panel})
            elif f == "icon":
                panel = mgr.alarm_panel
                mode, icon = str(data.get("mode") or ""), str(data.get("icon") or ALARM_ICON_AUTO)
                if not panel or mode not in _modes(mgr.hass, panel) or icon not in (ALARM_ICON_AUTO, *ALARM_ICONS):
                    raise ValueError("Pick a mode and an icon.")
                icons = {k: dict(x) for k, x in (o.get(OPT_ALARM_ICONS) or {}).items()}
                mine = icons.setdefault(panel, {})
                mine.pop(mode, None) if icon == ALARM_ICON_AUTO else mine.__setitem__(mode, icon)
                if not mine:
                    icons.pop(panel)
                _opts(mgr, **{OPT_ALARM_ICONS: icons})
            else:
                raise ValueError("Unknown setting.")
        elif sec == "access":
            if f == "mode":
                if v not in (ACCESS_OPEN, ACCESS_PAIRING):
                    raise ValueError("Pick Open or Pairing.")
                if v != mgr.access:
                    _opts(mgr, **{OPT_ACCESS: v})
                    reload = True
                    note = "Access is Pairing: each tablet is approved once (Devices)." if v == ACCESS_PAIRING else \
                        "Access is Open: any device on the home network can show a screensaver."
            elif f == "dashboard_pairing":
                _opts(mgr, **{OPT_DASHBOARD_PAIRING: bool(v)})
            elif f == "show_codes":
                mgr.dash["show_codes"] = bool(v)
                mgr._save()
                mgr._notify_all()
            else:
                raise ValueError("Unknown setting.")
        elif sec == "weather":
            if f != "default":
                raise ValueError("Unknown setting.")
            if v and v not in mgr.weather_choices():
                raise ValueError("That weather entity is gone.")
            mgr.set(DEFAULT_KEY, "weather_entity", v or "")
            note = "Weather saved. Screensavers that picked their own keep theirs."
        return {**await listing(mgr, can), "note": note, "reload": reload}
    if cmd == "m_act":
        act = msg.get("value")
        if sec == "calendars" and act == "online_add":
            _need(can, "calendars.new")
            from .manage import add_online  # noqa: PLC0415
            mgr.m.update(online_name=str(data.get("name") or ""), online_link=str(data.get("link") or ""))
            try:
                await add_online(mgr, True)
            except HomeAssistantError as err:
                raise ValueError(str(err)) from None
            note = f"Added online calendar {data.get('name')}. Pick it on each screensaver that should show it."
        elif sec == "calendars" and act == "online_remove":
            _need(can, "calendars.delete")
            from .manage import remove_online  # noqa: PLC0415
            if data.get("id") not in mgr.online:
                raise ValueError("That online calendar is gone.")
            mgr.m["online_pick"] = data["id"]
            try:
                await remove_online(mgr, True)
            except HomeAssistantError as err:
                raise ValueError(str(err)) from None
            note = "Online calendar removed."
        elif sec == "calendars" and act == "rooms":
            _need(can, "calendars.new")
            _need(can, "screensavers.new")
            cals = [c for c in dict.fromkeys(data.get("ids") or []) if c in mgr.hass.states.async_entity_ids("calendar")]
            if not cals:
                raise ValueError("Pick calendars first.")
            added, skipped = mgr.add_rooms(cals)
            _opts(mgr, **{OPT_CALENDARS: list(dict.fromkeys([*mgr.calendars, *cals])),
                          OPT_SCREENSAVERS: {**mgr.screensavers, **mgr.new_rooms}})
            reload = bool(added)
            note = (f"Added {', '.join(added)}." if added else "Nothing added.") + (
                f" Skipped (already a screensaver with that name): {', '.join(skipped)}." if skipped else "")
        elif sec == "photos" and act == "folder":
            _need(can, "photos.new")
            name = re.sub(r"\s+", " ", str(data.get("name") or "")).strip()
            if not slugify(name) or re.search(r'[\\/:*?"<>|]', name) or name.startswith("."):
                raise ValueError("Type a folder name (letters, numbers, spaces).")
            root, base = mgr._media_root(), str(data.get("in") or mgr.photo_library or DEFAULT_FOLDER)
            path = os.path.join(root or "", base, name)
            if not root or os.path.commonpath([os.path.realpath(path), os.path.realpath(root)]) != os.path.realpath(root):
                raise ValueError("That folder can't be made there.")
            if await mgr.hass.async_add_executor_job(os.path.exists, path):
                raise ValueError(f"There's already a folder called {name}.")
            await mgr.hass.async_add_executor_job(os.makedirs, path)
            if USER[0] is not None:                         # 0.10.0: into the groups picked
                from . import access  # noqa: PLC0415
                access.add_new(mgr, USER[0], "folders", f"{base}/{name}", data.get("groups"))
            mgr.start_rescan()
            note = f"Made the folder {base}/{name}. Upload photos to it in the Catalog › Photos."
        elif sec == "photos" and act == "rescan":           # 0.9.17: photo upkeep
            _need(can, "photos.save")
            mgr.start_rescan()
            note = "Rescanning the photo folders. New photos show up as their copies are made."
        elif sec == "photos" and act == "rebuild":
            _need(can, "photos.save")
            await mgr.async_rebuild_cache()
            note = "Rebuilding the copies. Screens may show fewer photos until it's done (your photos aren't touched)."
        elif sec == "access" and act == "password_link":
            _need(can, "access.save")
            if not await accounts.async_user(mgr, "user"):
                raise ValueError("The Screensaver User login isn't set up.")
            accounts.new_password_link(mgr)
            note = "Link made: open it within 5 minutes to set the Screensaver User's password."
        else:
            raise ValueError("Unknown action.")
        return {**await listing(mgr, can), "note": note, "reload": reload}
    raise ValueError(f"Unknown command {cmd}")


# ---------------- 0.9.14: Logins & Kiosk Mode, Dashboard, Backup, Activity, About ----------------
SECTIONS2 = ("logins", "dashboard", "backup", "activity", "about")
DASH_SHOWN = ("sidebar", "calendars", "alarm", "photos", "screens", "remove_screensaver", "remove_tablet",
              "online_calendars", "devices", "device_schedules")
KIOSK = ("kiosk_mode", "kiosk_enabled", "manager_sidebar")
ACTIVITY_MAX = 300


def log(mgr, who: str, what: str) -> None:
    """Activity: who changed what in the Studio, newest first (kept with the settings, the last 300)."""
    from homeassistant.util import dt as dt_util  # noqa: PLC0415
    if not hasattr(mgr, "activity_log"):
        mgr.activity_log = []
    mgr.activity_log.insert(0, {"at": dt_util.utcnow().isoformat(), "by": who or "Someone", "what": what})
    del mgr.activity_log[ACTIVITY_MAX:]
    mgr._save()


async def listing2(mgr, can: set, lv: dict) -> dict:
    from .const import DASH_SWITCHES, VERSION  # noqa: PLC0415
    out: dict = {}
    if lv["logins"].get("view"):
        logins = []
        for role, (name, uname) in accounts.ROLES.items():
            u = await accounts.async_user(mgr, role)
            logins.append({"role": role, "name": name, "username": uname, "ready": bool(u),
                           "active": bool(u and u.is_active), "local_only": bool(u and u.local_only)})
        out["logins"] = {"logins": logins, "local_only": bool(mgr.install.get("accounts_local_only", True)),
                         "kiosk": {k: bool(mgr.dash.get(k)) for k in KIOSK}, "kiosk_installed": bool(mgr.kiosk_installed)}
    if lv["dashboard"].get("view"):
        names = {f: n for f, n, _i in DASH_SWITCHES}
        out["dashboard"] = {"switches": [{"id": f, "name": names[f], "on": bool(mgr.dash.get(f))} for f in DASH_SHOWN]}
    if lv["backup"].get("view"):
        out["backup"] = {"screensavers": [{"id": k, "name": mgr.screen_label(k)} for k in mgr.screen_keys()],
                         "templates": [{"id": k, "name": t["name"]} for k, t in sorted(mgr.templates.items(),
                                                                                    key=lambda x: x[1]["name"].lower())],
                         "schedules": [{"id": k, "name": v["name"]} for k, v in mgr.schedules.items()]}
    if lv["activity"].get("view"):
        out["activity"] = {"log": list(getattr(mgr, "activity_log", []))[:ACTIVITY_MAX]}
    if lv["about"].get("view"):
        out["about"] = {"version": VERSION, "entry_id": mgr.entry.entry_id, "screensavers": len(mgr.screen_keys()),
                        "tablets": len(mgr.tablets), "templates": len(mgr.templates), "schedules": len(mgr.schedules),
                        "access": mgr.access, "releases": "https://github.com/Unimatrix720/ha_local_screensaver/releases"}
    return out


async def api2(mgr, can: set, cmd: str, sec: str, msg: dict) -> dict | None:
    """The 0.9.14 sections; None when it isn't one of them."""
    if sec not in SECTIONS2:
        return None
    f, v, data, act = msg.get("field") or "", msg.get("value"), msg.get("data") or {}, msg.get("value")
    note = ""
    if sec == "logins":
        role = str(data.get("role") or "")
        if cmd == "m_set":
            _need(can, "logins.save")
            if f == "local_only":
                await accounts.async_set_local_only(mgr, bool(v))
            elif f in KIOSK:
                mgr.dash[f] = bool(v)
                mgr._save()
                if f == "kiosk_mode":
                    await accounts.async_check_kiosk(mgr)
                accounts.async_changed(mgr)
                mgr._notify_all()
            elif f == "password":
                if role not in accounts.ROLES:
                    raise ValueError("Pick a login.")
                if err := accounts.check_password(data.get("password"), data.get("again")):
                    raise ValueError(f"Passwords need at least {accounts.MIN_PASSWORD} characters."
                                     if err == "password_short" else "The two passwords don't match.")
                try:
                    await accounts.async_set_password(mgr, role, data["password"], bool(data.get("sign_out", True)))
                except accounts.AccountError as err:
                    raise ValueError(str(err)) from None
                note = f"{accounts.ROLES[role][0]}'s password changed."
            else:
                raise ValueError("Unknown setting.")
        elif cmd == "m_act" and act == "create":
            _need(can, "logins.new")
            if role not in accounts.ROLES:
                raise ValueError("Pick a login.")
            if err := accounts.check_password(data.get("password"), data.get("again")):
                raise ValueError(f"Passwords need at least {accounts.MIN_PASSWORD} characters."
                                 if err == "password_short" else "The two passwords don't match.")
            try:
                await accounts.async_create(mgr, role, data["password"], bool(mgr.install.get("accounts_local_only", True)))
            except accounts.AccountError as err:
                raise ValueError(str(err)) from None
            note = f"{accounts.ROLES[role][0]} is set up (username {accounts.ROLES[role][1]})."
        elif cmd == "m_act" and act == "remove":
            _need(can, "logins.delete")
            if role not in accounts.ROLES:
                raise ValueError("Pick a login.")
            await accounts.async_remove(mgr, role)
            note = f"{accounts.ROLES[role][0]} was deleted (and signed out everywhere)."
        else:
            raise ValueError("Unknown action.")
    elif sec == "dashboard":
        _need(can, "dashboard.save")
        if cmd != "m_set" or f not in DASH_SHOWN:
            raise ValueError("Unknown setting.")
        mgr.dash[f] = bool(v)
        mgr._save()
        if f == "sidebar":
            from . import dashboard  # noqa: PLC0415
            dashboard.async_apply(mgr.hass, mgr)
        accounts.async_changed(mgr)
        mgr._notify_all()
    elif sec == "backup":
        if cmd == "m_act" and act == "export":
            _need(can, "backup.save")
            return {"file": await _backup_file(mgr, data)}
        if cmd == "m_act" and act in ("peek", "import"):
            _need(can, "backup.new")
            return await _backup_import(mgr, can, data, act == "import")
        raise ValueError("Unknown action.")
    else:
        raise ValueError("Nothing to change here.")
    return {"note": note}


async def _backup_file(mgr, pick: dict) -> dict:
    """One file: the picked screensavers (with their templates and pictures), templates (with theirs), schedules
    and Management settings. Tablets and logins stay behind (they belong to one install)."""
    import json  # noqa: PLC0415
    from homeassistant.util import dt as dt_util  # noqa: PLC0415
    from .const import VERSION  # noqa: PLC0415
    keys = [k for k in pick.get("screensavers") or [] if k in mgr.screen_keys()]
    tids = [t for t in pick.get("templates") or [] if t in mgr.templates]
    sids = [s for s in pick.get("schedules") or [] if s in mgr.schedules]
    out = {"kind": "ha_local_screensaver_backup", "version": VERSION, "made": dt_util.now().isoformat(),
           "screensavers": [await mgr.async_export_screensaver(k) for k in keys],
           "templates": (await mgr.async_export(mgr.export_items(tids))) if tids else None,
           "schedules": {s: mgr.schedules[s] for s in sids}}
    if pick.get("settings"):
        o = mgr.entry.options
        out["settings"] = {"photo_size": mgr.photo_size, "upload_size": mgr.install.get("upload_size", "4K"),
                           "keep_originals": bool(mgr.install.get("keep_originals")), "edit_starters": bool(o.get(OPT_EDIT_STARTERS, True)),
                           "trash_days": int(mgr.install.get("trash_keep_days", 30)),
                           "weather": mgr.get(DEFAULT_KEY, "weather_entity") or "",
                           "dash": {k: bool(mgr.dash.get(k)) for k in DASH_SHOWN}}
    name = f"Screensaver backup {dt_util.now().strftime('%Y-%m-%d')}.json"
    return {"name": name, "text": json.dumps(out, indent=1)}


async def _backup_import(mgr, can: set, data: dict, do: bool) -> dict:
    import json  # noqa: PLC0415
    from . import transfer  # noqa: PLC0415
    from .studio_library import _free_name  # noqa: PLC0415
    try:
        b = json.loads(data.get("text") or "")
    except ValueError:
        raise ValueError("That isn't a backup file.") from None
    if not isinstance(b, dict) or b.get("kind") != "ha_local_screensaver_backup":
        raise ValueError("That isn't a backup file (Management › Backup › Export makes one).")
    ss = [x for x in b.get("screensavers") or [] if isinstance(x, dict)]
    tpl = b.get("templates") or None
    sch = {k: v for k, v in (b.get("schedules") or {}).items() if isinstance(v, dict) and v.get("steps")}
    contents = {"screensavers": [x.get("name", "?") for x in ss],
                "templates": [t.get("name", "?") for t in (tpl or {}).get("templates", [])],
                "schedules": [v.get("name", k) for k, v in sch.items()], "settings": bool(b.get("settings")),
                "version": b.get("version", "")}
    if not do:
        return {"contents": contents}
    pick = data.get("pick") or {}
    notes, reload_needed = [], False
    want = lambda kind, n: n in (pick.get(kind) if pick.get(kind) is not None else range(10 ** 6))  # noqa: E731
    if tpl and "templates.new" in can:
        t_pick = [i for i in range(len(contents["templates"])) if want("templates", i)]
        if t_pick:
            try:
                parsed = transfer.parse(json.dumps(tpl))
            except transfer.TransferError as err:
                raise ValueError(str(err)) from None
            if "catalog.new" not in can:
                parsed["images"] = {}
            notes.append("Templates: " + ", ".join(await mgr.async_import(parsed, t_pick)))
    new_screens = {}
    if "screensavers.new" in can:
        for i, x in enumerate(ss):
            if not want("screensavers", i):
                continue
            try:
                parsed = transfer.parse_screensaver(json.dumps(x))
            except transfer.TransferError as err:
                notes.append(f"{x.get('name', '?')}: {err}")
                continue
            if "catalog.new" not in can:
                parsed["images"], parsed["logo"] = {}, None
            if "templates.new" not in can:
                parsed["template"] = None
            name, slug = mgr.check_new_name(_free_name(mgr, parsed.get("name") or "Imported"))
            mgr.screens[slug] = {}
            await mgr.async_import_screensaver(parsed, slug, into_editor=False)
            new_screens[slug] = name
        if new_screens:
            notes.append("Screensavers: " + ", ".join(new_screens.values()))
    if "schedules.new" in can:
        added = []
        for i, (k, v) in enumerate(sch.items()):
            if not want("schedules", i):
                continue
            name = str(v.get("name") or k)
            taken = {s["name"].lower() for s in mgr.schedules.values()}
            base, n = name, 2
            while name.lower() in taken:
                name, n = f"{base} ({n})", n + 1
            sid = slugify(name) or "schedule"
            while sid in mgr.schedules:
                sid += "_2"
            mgr.schedules[sid] = {"name": name, "full_mode": v.get("full_mode", "tablet"),
                                  "steps": [dict(s) for s in v["steps"]][:24]}
            added.append(name)
        if added:
            notes.append("Schedules: " + ", ".join(added))
    st = b.get("settings") if pick.get("settings", True) else None
    if isinstance(st, dict) and "backup.new" in can:
        changes = {}
        if "general.save" in can:
            mgr.install["trash_keep_days"] = max(7, min(90, int(st.get("trash_days", 30))))
            changes[OPT_EDIT_STARTERS] = bool(st.get("edit_starters", True))
        if "photos.save" in can and st.get("photo_size") in PHOTO_SIZES:
            changes[OPT_PHOTO_SIZE] = st["photo_size"]
        if "photos.save" in can:                              # 0.9.17
            if st.get("upload_size") in UPLOAD_SIZES:
                mgr.install["upload_size"] = st["upload_size"]
            if "keep_originals" in st:
                mgr.install["keep_originals"] = bool(st["keep_originals"])
        if "weather.save" in can and st.get("weather") and st["weather"] in mgr.weather_choices():
            mgr.set(DEFAULT_KEY, "weather_entity", st["weather"])
        if "dashboard.save" in can:
            for k, val in (st.get("dash") or {}).items():
                if k in DASH_SHOWN:
                    mgr.dash[k] = bool(val)
        notes.append("Settings")
        if changes:
            _opts(mgr, **changes)
    mgr._save()
    if new_screens:
        _opts(mgr, **{OPT_SCREENSAVERS: {**mgr.screensavers, **new_screens}})
        reload_needed = True
    return {"note": "Imported. " + " · ".join(notes) if notes else "Nothing was imported.", "reload": reload_needed}



# ---------------- 0.9.17: photo upkeep (Management › Photos) ----------------
def _folder_bytes(paths: list[str]) -> int:
    total = 0
    for p in paths:
        try:
            total += os.path.getsize(p)
        except OSError:
            pass
    return total


async def photo_upkeep(mgr) -> dict:
    """Rescan, nightly rescan, copies, photo counts, upload settings and the storage line."""
    import shutil  # noqa: PLC0415
    from .manager import heic_ok  # noqa: PLC0415
    hass, root, lib = mgr.hass, mgr._media_root(), mgr.photo_library
    # 0.9.20: each folder with its photo count and the screensavers showing it (also via the board's photo fallback)
    users: dict[str, list[str]] = {}
    for k in mgr.screen_keys():
        bg = mgr.get(k, "background")
        if bg == "Photos" or (bg == "Message board" and mgr.get(k, "board_empty") == "Photos"):
            users.setdefault(mgr.get(k, "photo_folder") or "", []).append(mgr.screen_label(k))
    names = sorted({*mgr.index, *mgr.folders, *(f for f in users if f)}, key=str.lower)
    if (u := USER[0]) is not None and not u.is_admin:        # 0.10.0: only folders its groups cover
        from . import access  # noqa: PLC0415
        names = [f for f in names if access.covers(mgr, u, "folders", f)]
    counts = [{"folder": f, "photos": len(mgr.index[f]) if f in mgr.index else None, "used_by": users.get(f, [])}
              for f in names]
    mine = [f for f in mgr.index if f == lib or f.startswith(lib + "/")] if lib else []
    paths = [os.path.join(root or "", f, rel) for f in mine for rel in mgr.index[f]]
    photos_bytes = await hass.async_add_executor_job(_folder_bytes, paths) if root else 0
    try:
        free = (await hass.async_add_executor_job(shutil.disk_usage, root or mgr.cache_dir)).free
    except OSError:
        free = None
    r = mgr.rescan
    return {
        "rescan": {"state": r.get("state", "Idle"), "done": r.get("done", 0), "total": r.get("total", 0),
                   "last": r["last"].isoformat() if r.get("last") else None},
        "nightly": bool(mgr.install.get("nightly_rescan", True)),
        "nightly_time": str(mgr.install.get("nightly_rescan_time", "03:00"))[:5],
        "upload_size": mgr.install.get("upload_size", "4K"), "upload_sizes": list(UPLOAD_SIZES),
        "keep_originals": bool(mgr.install.get("keep_originals")), "heic": heic_ok(),
        "copies": {"bytes": mgr.cache_bytes, "files": mgr.cache_files, "direct": mgr.direct_files},   # 0.10.0b4: + served as they are
        "size": mgr.photo_size, "sizes": list(PHOTO_SIZES),     # 0.9.19: one copy size again
        "counts": counts[:200],
        # in a backup with Media: the library's photos (the copies aren't backed up: they're remade)
        "storage": {"photos": photos_bytes, "free": free, "cloud_limit": CLOUD_BACKUP_LIMIT,
                    "near_limit": photos_bytes > CLOUD_BACKUP_LIMIT * 0.8},
    }
