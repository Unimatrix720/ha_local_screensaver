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
)

SECTIONS = ("general", "calendars", "photos", "alarm", "access", "weather")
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
        out["photos"] = {"size": mgr.photo_size, "sizes": list(PHOTO_SIZES), "library": lib, "browse": here,
                         "subfolders": await hass.async_add_executor_job(_subfolders, root, here) if root else [],
                         "folders": list(mgr.folders)[:200]}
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
    return out


async def api(mgr, can: set, cmd: str, msg: dict) -> dict:
    sec, f, v, data = msg.get("key") or "", msg.get("field") or "", msg.get("value"), msg.get("data") or {}
    if cmd == "m_list":
        return await listing(mgr, can, msg.get("value") if isinstance(msg.get("value"), str) else None)
    if sec not in SECTIONS:
        raise ValueError("Unknown section.")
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
            if f == "size":
                if v not in PHOTO_SIZES:
                    raise ValueError("Pick 1080p, 1440p or 4K.")
                _opts(mgr, **{OPT_PHOTO_SIZE: v})
                note = f"Photo size is {v}. The copies are being remade (the originals are never touched)."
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
            mgr.start_rescan()
            note = f"Made the folder {base}/{name}. Upload photos to it in the Catalog › Photos."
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
