"""Screensaver Studio 0.10.0b4: Studio only.

Members of a permission group with Studio only on (and in no group without it; admins never) get the Studio as
their Home Assistant home page, and every other sidebar item hidden but the dashboards their groups give them
(0.10.0b5). With no dashboards the Studio also turns on Home Assistant's built-in kiosk state in their browser (no
sidebar, no menu button), and gives them Change my password and Sign out itself. Changes they make to their home page
or sidebar are put back (snap back). Both are saved in the person's own frontend
settings (the same ones Home Assistant uses when someone sets their default dashboard or edits their sidebar), so
they apply on every device they sign in on, and their open pages update straight away.

This only tidies Home Assistant for them; it isn't a lock. Home Assistant can't stop a regular user opening a page by
its address.

What was changed is remembered per person ("applied"): the home page they had before and the sidebar items the
Studio hid. Turning it off (or taking them out of the group) puts back exactly that and nothing else; items they
had hidden themselves stay hidden.
"""
from __future__ import annotations

import asyncio
import logging

from homeassistant.core import Event, callback

from . import access

_LOGGER = logging.getLogger(__name__)
PANEL = "screensaver-studio"            # studio.PANEL_URL (not imported: studio imports the manager)
NEVER_HIDE = {PANEL}


def load(mgr, data: dict) -> None:
    raw = data.get("studio_only_applied") or {}
    mgr.so_applied = {str(u): {"home": v.get("home"), "had_home": bool(v.get("had_home")),
                               "hid": [str(x) for x in v.get("hid") or []]}
                      for u, v in raw.items() if isinstance(v, dict)}


def save_data(mgr) -> dict:
    return {"studio_only_applied": getattr(mgr, "so_applied", {})}


def _sidebar_panels(hass) -> list[str]:
    """Every item the sidebar can show (dashboards and panels with a sidebar title), but the Studio."""
    from homeassistant.components import frontend  # noqa: PLC0415
    panels = hass.data.get(frontend.DATA_PANELS, {})
    return sorted(p for p, v in panels.items() if getattr(v, "sidebar_title", None) and p not in NEVER_HIDE)


async def _store(hass, uid: str):
    from homeassistant.components.frontend.storage import async_user_store  # noqa: PLC0415
    return await async_user_store(hass, uid)


async def sync(mgr) -> None:
    """Make everyone's home page and sidebar match their groups. Only writes what actually has to change."""
    lock = mgr.__dict__.setdefault("_so_lock", asyncio.Lock())
    async with lock:
        hass = mgr.hass
        if not hasattr(mgr, "so_applied"):
            mgr.so_applied = {}
        users = {u.id: u for u in await hass.auth.async_get_users() if not u.system_generated}
        panels = _sidebar_panels(hass)
        want = {uid for uid in users if not users[uid].is_admin and users[uid].is_active and access.studio_only(mgr, uid)}
        changed = False
        for uid in sorted(want | set(mgr.so_applied)):
            try:
                store = await _store(hass, uid)
            except Exception as err:  # noqa: BLE001 - a broken settings file mustn't stop the rest
                _LOGGER.warning("Couldn't update Studio only for a user: %s", err)
                continue
            core = dict(store.data.get("core") or {})
            side = dict(store.data.get("sidebar") or {})
            hidden = list(side.get("hiddenPanels") or [])
            rec = mgr.so_applied.get(uid)
            if uid in want:
                if rec is None:
                    rec = mgr.so_applied[uid] = {"home": core.get("default_panel"), "had_home": "default_panel" in core, "hid": []}
                    changed = True
                if core.get("default_panel") != PANEL:
                    core["default_panel"] = PANEL
                    await store.async_set_item("core", core)
                keep = access.dashboards_of(mgr, uid)      # 0.10.0b5: the dashboards their groups give (None = all)
                hide = [] if keep is None else [p for p in panels if p not in keep]
                add = [p for p in hide if p not in hidden]
                back = [p for p in rec["hid"] if p not in hide and p in hidden]     # given to them since
                if add or back or PANEL in hidden:
                    rec["hid"] = sorted((set(rec["hid"]) - set(back)) | set(add))
                    side["hiddenPanels"] = [p for p in hidden if p != PANEL and p not in back] + add
                    await store.async_set_item("sidebar", side)
                    changed = True
                _watch(mgr, uid, store)
            else:                                        # turned off, out of the group, made admin or removed
                if uid in users:
                    if core.get("default_panel") == PANEL:
                        if rec.get("had_home") and rec.get("home"):
                            core["default_panel"] = rec["home"]
                        else:
                            core.pop("default_panel", None)
                        await store.async_set_item("core", core)
                    if any(p in hidden for p in rec["hid"]):
                        side["hiddenPanels"] = [p for p in hidden if p not in rec["hid"]]
                        await store.async_set_item("sidebar", side)
                mgr.so_applied.pop(uid, None)
                _unwatch(mgr, uid)
                changed = True
        if changed:
            mgr._save_quiet()


def _watch(mgr, uid: str, store) -> None:
    """0.10.0b5 snap back: if a Studio only person changes their home page or sidebar (Profile › Appearance), it's
    put back within a second or so. Our own writes come through here too; the sync then finds nothing to do."""
    subs = mgr.__dict__.setdefault("_so_watch", {})
    if uid in subs:
        return

    @callback
    def changed() -> None:
        schedule(mgr)
    subs[uid] = [store.async_subscribe("core", changed), store.async_subscribe("sidebar", changed)]


def _unwatch(mgr, uid: str) -> None:
    for unsub in mgr.__dict__.get("_so_watch", {}).pop(uid, []):
        try:
            unsub()
        except ValueError:
            pass


@callback
def schedule(mgr) -> None:
    """Groups changed (or a panel came or went): sync shortly, once, in the background."""
    if getattr(mgr, "_so_handle", None):
        mgr._so_handle.cancel()

    def run() -> None:
        mgr._so_handle = None
        mgr.entry.async_create_background_task(mgr.hass, sync(mgr), "ha_local_screensaver studio only")
    mgr._so_handle = mgr.hass.loop.call_later(1.0, run)


@callback
def start(mgr) -> None:
    """At startup and whenever dashboards or panels change (a new dashboard gets hidden too)."""
    @callback
    def panels_changed(_event: Event) -> None:
        schedule(mgr)
    mgr._unsubs.append(mgr.hass.bus.async_listen("panels_updated", panels_changed))

    def cancel() -> None:
        if getattr(mgr, "_so_handle", None):
            mgr._so_handle.cancel()
            mgr._so_handle = None
        for uid in list(mgr.__dict__.get("_so_watch", {})):
            _unwatch(mgr, uid)
    mgr._unsubs.append(cancel)
    schedule(mgr)



async def restore_all(hass, applied: dict) -> None:
    """The integration is being removed: put back everyone's home page and the sidebar items it hid."""
    for uid, rec in (applied or {}).items():
        try:
            store = await _store(hass, uid)
            core = dict(store.data.get("core") or {})
            if core.get("default_panel") == PANEL:
                if rec.get("had_home") and rec.get("home"):
                    core["default_panel"] = rec["home"]
                else:
                    core.pop("default_panel", None)
                await store.async_set_item("core", core)
            side = dict(store.data.get("sidebar") or {})
            hid = set(rec.get("hid") or [])
            if hid & set(side.get("hiddenPanels") or []):
                side["hiddenPanels"] = [p for p in side.get("hiddenPanels") or [] if p not in hid]
                await store.async_set_item("sidebar", side)
        except Exception as err:  # noqa: BLE001
            _LOGGER.warning("Couldn't put back a user's home page and sidebar: %s", err)
