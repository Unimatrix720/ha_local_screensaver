"""0.7.0: Screensaver User / Manager logins, tabs by login, Kiosk Mode, Change password link."""
import re

from homeassistant.helpers import issue_registry as ir
from homeassistant.setup import async_setup_component

from tests.test_screensaver import _setup, _call, media  # noqa: F401,F811

DOMAIN = "ha_local_screensaver"


async def _users_step(hass, entry, data):
    flow = await hass.config_entries.options.async_init(entry.entry_id)
    flow = await hass.config_entries.options.async_configure(flow["flow_id"], {"next_step_id": "users"})
    assert flow["step_id"] == "users"
    return await hass.config_entries.options.async_configure(flow["flow_id"], data)


async def _board(hass):
    from homeassistant.components.lovelace.const import LOVELACE_DATA
    return await hass.data[LOVELACE_DATA].dashboards["screensaver-dashboard"].async_load(True)


def _vis(cfg, path):
    v = next(v for v in cfg["views"] if v["path"] == path)
    return {x["user"] for x in v.get("visible", [])}


async def test_070_logins_tabs_kiosk(hass, media, hass_admin_user, local_auth):
    from homeassistant.auth.providers import homeassistant as auth_ha
    assert await async_setup_component(hass, "lovelace", {})
    entry = await _setup(hass, {"calendars": [], "screensavers": {}})
    mgr = entry.runtime_data
    base = await _board(hass)
    assert all("visible" not in v for v in base["views"] if v["path"] != "management-dashboard")   # no logins: as shipped
    assert "kiosk_mode" not in base
    assert hass_admin_user.id in _vis(base, "management-dashboard")                    # 0.8.1: admins only
    # wrong passwords: the form comes back
    r = await _users_step(hass, entry, {"user_login": True, "user_password": "short", "user_password_again": "short",
                                        "manager_login": False, "local_only": True})
    assert r["type"] == "form" and r["errors"] == {"user_password": "password_short"}
    r = await _users_step(hass, entry, {"user_login": True, "user_password": "lobby-pass-1",
                                        "user_password_again": "lobby-pass-2", "manager_login": False})
    assert r["errors"] == {"user_password": "password_mismatch"}
    # make both
    r = await _users_step(hass, entry, {"user_login": True, "user_password": "lobby-pass-1",
                                        "user_password_again": "lobby-pass-1", "manager_login": True,
                                        "manager_password": "manage-pass-1", "manager_password_again": "manage-pass-1",
                                        "local_only": True})
    assert r["type"] == "create_entry"
    await hass.async_block_till_done()
    user = await hass.auth.async_get_user(mgr.accounts["user"]["id"])
    manager = await hass.auth.async_get_user(mgr.accounts["manager"]["id"])
    assert (user.name, user.is_admin, user.local_only) == ("Screensaver User", False, True)
    assert manager.name == "Screensaver Manager" and not manager.is_admin
    prov = auth_ha.async_get_provider(hass)
    await prov.async_validate_login("screensaver_user", "lobby-pass-1")
    await prov.async_validate_login("screensaver_manager", "manage-pass-1")
    assert hass.states.get("sensor.ha_screensaver_management_logins").attributes["user"] == "Ready (home network only)"
    # tabs by login
    cfg = await _board(hass)
    assert {user.id, manager.id, hass_admin_user.id} <= _vis(cfg, "screensavers")
    assert {user.id, manager.id} <= _vis(cfg, "message-templates")
    assert manager.id in _vis(cfg, "management") and user.id not in _vis(cfg, "management")
    assert hass_admin_user.id in _vis(cfg, "management-access")
    assert manager.id not in _vis(cfg, "management-dashboard") and hass_admin_user.id in _vis(cfg, "management-dashboard")
    tile = next(c for s in next(v for v in cfg["views"] if v["path"] == "management")["sections"] for c in s["cards"]
                if (c.get("tap_action") or {}).get("navigation_path") == "management-dashboard")
    assert tile["visibility"][-1]["condition"] == "user" and manager.id not in tile["visibility"][-1]["users"]
    sign = next(v for v in cfg["views"] if v["path"] == "screensavers")["sections"][-1]
    assert sign["visibility"][0]["users"] == [user.id, manager.id]
    assert sign["cards"][0]["tap_action"] == {"action": "url", "url_path": "/api/ha_local_screensaver/signout"}
    assert "kiosk_mode" not in cfg
    from homeassistant.components.lovelace.const import LOVELACE_DATA
    js = await hass.data[LOVELACE_DATA].dashboards["screensaver-dashboard"].async_json(False)
    from homeassistant.helpers.json import json_bytes
    assert user.id.encode() in json_bytes({"c": js})                              # what the frontend gets
    # Kiosk Mode integration on without Kiosk Mode installed: a Repair, and the dashboard gets the kiosk part
    await _call(hass, "switch", "turn_on", "switch.ha_screensaver_dashboard_kiosk_mode_integration")
    await hass.async_block_till_done()
    assert ir.async_get(hass).async_get_issue(DOMAIN, "kiosk_missing")
    cfg = await _board(hass)
    ks = {tuple(s["users"]): s for s in cfg["kiosk_mode"]["user_settings"]}
    assert ks[("Screensaver User",)]["hide_sidebar"] == \
        '{{ is_state("switch.ha_screensaver_dashboard_kiosk_mode_enabled", "on") }}'
    assert "manager_sidebar" in ks[("Screensaver Manager",)]["hide_sidebar"]
    assert hass.states.get("switch.ha_screensaver_dashboard_kiosk_mode_enabled").state == "on"
    assert hass.states.get("switch.ha_screensaver_dashboard_manager_sidebar").state == "off"
    # installed (HACS folder): Rebuild dashboard clears the Repair
    from unittest.mock import patch
    with patch("custom_components.ha_local_screensaver.accounts.async_kiosk_installed", return_value=True):
        await _call(hass, "button", "press", "button.ha_screensaver_dashboard_rebuild_dashboard")
        await hass.async_block_till_done()
    assert not ir.async_get(hass).async_get_issue(DOMAIN, "kiosk_missing")
    # renamed in Settings: Kiosk Mode follows the new name
    await hass.auth.async_update_user(user, name="Lobby Tablet")
    await hass.async_block_till_done()
    cfg = await _board(hass)
    assert ["Lobby Tablet"] in [s["users"] for s in cfg["kiosk_mode"]["user_settings"]]
    # turning one off needs the confirm tick
    r = await _users_step(hass, entry, {"user_login": True, "manager_login": False, "local_only": True})
    assert r["errors"] == {"remove_confirm": "confirm_remove"}
    r = await _users_step(hass, entry, {"user_login": True, "manager_login": False, "local_only": False,
                                        "remove_confirm": True})
    assert r["type"] == "create_entry"
    assert await hass.auth.async_get_user(manager.id) is None and "manager" not in mgr.accounts
    assert (await hass.auth.async_get_user(user.id)).local_only is False
    # deleted in Settings › People: a Repair
    await hass.auth.async_remove_user(await hass.auth.async_get_user(user.id))
    await hass.async_block_till_done()
    assert ir.async_get(hass).async_get_issue(DOMAIN, "account_deleted_user")
    assert mgr.accounts == {}
    assert "visible" not in (await _board(hass))["views"][0]


async def test_070_change_password_link(hass, media, hass_client_no_auth, local_auth):
    from homeassistant.auth.providers import homeassistant as auth_ha
    from homeassistant.exceptions import HomeAssistantError
    entry = await _setup(hass, {"calendars": [], "screensavers": {}})
    mgr = entry.runtime_data
    client = await hass_client_no_auth()
    try:
        await _call(hass, "button", "press", "button.ha_screensaver_management_change_screensaver_user_password")
        raise AssertionError("should fail without the login")
    except HomeAssistantError:
        pass
    r = await _users_step(hass, entry, {"user_login": True, "user_password": "lobby-pass-1",
                                        "user_password_again": "lobby-pass-1", "manager_login": False})
    assert r["type"] == "create_entry", r["description_placeholders"]
    user = await hass.auth.async_get_user(mgr.accounts["user"]["id"])
    client_id = "http://localhost/"
    token = await hass.auth.async_create_refresh_token(user, client_id)
    await _call(hass, "button", "press", "button.ha_screensaver_management_change_screensaver_user_password")
    await hass.async_block_till_done()
    link = hass.states.get("sensor.ha_screensaver_management_logins").attributes["password_link"]
    assert link.startswith("/api/ha_local_screensaver/password?token=")
    page = await (await client.get(link)).text()
    form = re.search(r'const F="([^"]+)"', page).group(1)
    assert "expired" in await (await client.get(link)).text()                     # works once
    r = await client.post("/api/ha_local_screensaver/password", json={"form": form, "password": "new-pass-12",
                                                                      "again": "new-pass-13", "sign_out": True})
    assert r.status == 400                                                          # mismatch: try again
    r = await client.post("/api/ha_local_screensaver/password", json={"form": form, "password": "new-pass-12",
                                                                      "again": "new-pass-12", "sign_out": True})
    assert r.status == 200
    await auth_ha.async_get_provider(hass).async_validate_login("screensaver_user", "new-pass-12")
    assert hass.auth.async_get_refresh_token(token.id) is None                     # signed out everywhere
    r = await client.post("/api/ha_local_screensaver/password", json={"form": form, "password": "x" * 9,
                                                                      "again": "x" * 9})
    assert r.status == 404                                                          # the page is used up


async def test_072_sign_out_page(hass, media, hass_client_no_auth):
    await _setup(hass, {"calendars": [], "screensavers": {}})
    client = await hass_client_no_auth()
    r = await client.get("/api/ha_local_screensaver/signout")
    page = await r.text()
    assert r.status == 200 and "/auth/revoke" in page and 'removeItem("hassTokens")' in page
    assert "opener.location.replace" in page and r.headers["Cache-Control"].startswith("no-store")


async def test_070_remove_integration_deletes_logins(hass, media, local_auth):
    entry = await _setup(hass, {"calendars": [], "screensavers": {}})
    mgr = entry.runtime_data
    await _users_step(hass, entry, {"user_login": True, "user_password": "lobby-pass-1",
                                    "user_password_again": "lobby-pass-1", "manager_login": True,
                                    "manager_password": "manage-pass-1", "manager_password_again": "manage-pass-1"})
    ids = [mgr.accounts[r]["id"] for r in ("user", "manager")]
    mgr._save()
    assert await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    for uid in ids:
        assert await hass.auth.async_get_user(uid) is None
    from homeassistant.components import persistent_notification
    assert "ha_local_screensaver_logins" in persistent_notification._async_get_or_create_notifications(hass)


async def test_071_admins_see_and_do_all(hass, media, hass_admin_user, local_auth):
    """0.7.1: the Dashboard Management switches only limit non-admins."""
    from homeassistant.core import Context
    from homeassistant.exceptions import HomeAssistantError
    assert await async_setup_component(hass, "lovelace", {})
    entry = await _setup(hass, {"calendars": [], "screensavers": {}})
    mgr = entry.runtime_data
    await hass.async_block_till_done()
    cfg = await _board(hass)                                          # no logins: the admin conditions are there too
    acc = next(v for v in cfg["views"] if v["path"] == "management-access")
    txt = str(cfg)
    assert "'condition': 'or'" in txt and hass_admin_user.id in txt
    codes = [c for s in acc["sections"] for c in s["cards"] if "show_codes" in str(c.get("content", ""))]
    assert codes and all(f'user in ["{hass_admin_user.name}"' in c["content"] for c in codes)
    # Online calendars off: a non-admin is stopped, an admin isn't stopped by the switch
    from homeassistant.auth.const import GROUP_ID_USER
    lobby = await hass.auth.async_create_user("Lobby", group_ids=[GROUP_ID_USER])
    await _call(hass, "switch", "turn_off", "switch.ha_screensaver_dashboard_online_calendars")
    try:
        await hass.services.async_call("button", "press", {"entity_id": "button.ha_screensaver_management_add_online_calendar"},
                                       blocking=True, context=Context(user_id=lobby.id))
        raise AssertionError("non-admin should be stopped")
    except HomeAssistantError as err:
        assert "turned off" in str(err)
    try:
        await hass.services.async_call("button", "press", {"entity_id": "button.ha_screensaver_management_add_online_calendar"},
                                       blocking=True, context=Context(user_id=hass_admin_user.id))
    except HomeAssistantError as err:
        assert "turned off" not in str(err)                       # (stops later: no name typed)
    assert mgr.admin_ids >= {hass_admin_user.id}
