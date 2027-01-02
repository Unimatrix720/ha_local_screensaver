"""The built-in read-only Screensaver dashboard (0.6.0).

The integration ships the dashboard as a YAML file (dashboard/screensaver_dashboard.yaml) and shows it in the
sidebar at /screensaver-dashboard. It's read-only: every update of the integration brings the latest version.

Adding a sidebar panel is a normal Home Assistant feature. Telling the dashboard system to read our YAML file uses
a small piece of Home Assistant's dashboard code that isn't an official API, so everything here is fail-safe: if
it ever stops working, the integration and the screensavers keep running, a Repair says so (with the link to the
YAML file to paste into a normal dashboard), and the Dashboard sensor shows Failed.
"""
from __future__ import annotations

import logging
import os

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import issue_registry as ir

from .const import DASH_FILE, DASH_TITLE, DASH_URL, DOMAIN, MANAGE_KEY

_LOGGER = logging.getLogger(__name__)
ISSUE = "dashboard_failed"
RETIRING = "dashboard_retiring"            # 0.9.17: the old dashboard goes away in 0.10 (the Studio replaces it)
YAML_LINK = "/api/ha_local_screensaver/dashboard.yaml"


def yaml_path() -> str:
    return os.path.join(os.path.dirname(__file__), DASH_FILE)


@callback
def async_apply(hass: HomeAssistant, mgr) -> None:
    """Show or hide the sidebar dashboard to match the Dashboard Management device's Sidebar dashboard switch."""
    _apply(hass, mgr)
    mgr._notify(MANAGE_KEY)                                               # the Dashboard sensor


def _apply(hass: HomeAssistant, mgr) -> None:
    if mgr.dash.get("sidebar"):
        ir.async_create_issue(hass, DOMAIN, RETIRING, is_fixable=False, severity=ir.IssueSeverity.WARNING,
                              translation_key=RETIRING, translation_placeholders={"studio": "/screensaver-studio"})
    else:
        ir.async_delete_issue(hass, DOMAIN, RETIRING)
    if not mgr.dash.get("sidebar"):
        async_remove(hass)
        mgr.dash_state = {"state": "Off", "error": ""}
        ir.async_delete_issue(hass, DOMAIN, ISSUE)
        return
    try:
        _register(hass, mgr)
    except Exception as err:  # noqa: BLE001 - anything at all: the integration must keep running
        msg = str(err) or type(err).__name__
        _LOGGER.warning("The Screensaver dashboard couldn't be added to the sidebar: %s", msg)
        mgr.dash_state = {"state": "Failed", "error": msg}
        ir.async_create_issue(
            hass, DOMAIN, ISSUE, is_fixable=False, severity=ir.IssueSeverity.WARNING,
            translation_key=ISSUE, translation_placeholders={"error": msg, "link": YAML_LINK})
        return
    mgr.dash_state = {"state": "Loaded", "error": ""}
    ir.async_delete_issue(hass, DOMAIN, ISSUE)


async def async_built(mgr, cfg: dict) -> dict:
    """The shipped dashboard made for this install (0.7.0): tabs by login and Kiosk Mode (accounts.build)."""
    from . import accounts  # noqa: PLC0415
    return accounts.build(cfg, await accounts.async_info(mgr))


def _register(hass: HomeAssistant, mgr) -> None:
    from homeassistant.components import frontend                       # noqa: PLC0415
    from homeassistant.components.lovelace import dashboard as ll_dash  # noqa: PLC0415
    from homeassistant.components.lovelace.const import LOVELACE_DATA   # noqa: PLC0415

    data = hass.data.get(LOVELACE_DATA)
    if data is None:
        raise RuntimeError("Home Assistant's dashboards aren't loaded")
    if not os.path.isfile(yaml_path()):
        raise RuntimeError("the dashboard file is missing from the integration")
    existing = data.dashboards.get(DASH_URL)
    if existing is not None and not getattr(existing, "_ha_local_screensaver", False):
        raise RuntimeError(f"another dashboard already uses the address /{DASH_URL}")
    conf = {"mode": "yaml", "filename": yaml_path(), "title": DASH_TITLE, "icon": "mdi:monitor-dashboard",
            "show_in_sidebar": True, "require_admin": False}
    from homeassistant.helpers.json import json_bytes, json_fragment  # noqa: PLC0415

    class Board(ll_dash.LovelaceYAML):
        """Reads the shipped file, then makes it for this install (who sees which tab, Kiosk Mode)."""

        async def async_load(self, force: bool) -> dict:
            return await async_built(mgr, await super().async_load(force))

        async def async_json(self, force: bool):
            return json_fragment(json_bytes(await self.async_load(force)))

    board = Board(hass, DASH_URL, conf)
    board._ha_local_screensaver = True                                   # ours: safe to replace on reload
    data.dashboards[DASH_URL] = board
    frontend.async_register_built_in_panel(
        hass, "lovelace", sidebar_title=DASH_TITLE, sidebar_icon="mdi:monitor-dashboard",
        frontend_url_path=DASH_URL, config={"mode": "yaml"}, require_admin=False, update=True)


@callback
def async_remove(hass: HomeAssistant) -> None:
    """Take the sidebar dashboard away (Sidebar dashboard off, or the integration unloads). Never raises."""
    try:
        from homeassistant.components import frontend                     # noqa: PLC0415
        from homeassistant.components.lovelace.const import LOVELACE_DATA  # noqa: PLC0415

        data = hass.data.get(LOVELACE_DATA)
        board = data.dashboards.get(DASH_URL) if data else None
        if board is not None and getattr(board, "_ha_local_screensaver", False):
            data.dashboards.pop(DASH_URL, None)
            frontend.async_remove_panel(hass, DASH_URL, warn_if_unknown=False)
    except Exception as err:  # noqa: BLE001
        _LOGGER.debug("Removing the Screensaver dashboard: %s", err)
