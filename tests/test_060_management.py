"""0.6.0: Screensaver Management and Dashboards devices, the built-in read-only dashboard."""
import pytest
from homeassistant.setup import async_setup_component
from homeassistant.helpers import issue_registry as ir
from tests.test_screensaver import _setup, _call, media  # noqa: F401,F811

DOMAIN = "ha_local_screensaver"
M = "ha_screensaver_management"


async def test_060_fixed_ids_and_dashboard(hass, media, hass_client_no_auth):
    assert await async_setup_component(hass, "lovelace", {})
    entry = await _setup(hass, {"calendars": [], "screensavers": {"lobby": "Lobby"}, "install_name": "Unimatrix"})
    from homeassistant.components.frontend import DATA_PANELS
    from homeassistant.components.lovelace.const import LOVELACE_DATA
    for eid in ("switch.ha_screensaver_dashboard_sidebar_dashboard", "switch.ha_screensaver_dashboard_calendars",
                "switch.ha_screensaver_dashboard_device_access_and_pairing", "switch.ha_screensaver_dashboard_remove_device",
                "switch.ha_screensaver_dashboard_remove_screensaver", f"select.{M}_screens", f"button.{M}_page_reload", f"select.{M}_access_mode", f"select.{M}_calendar_add",
                f"select.{M}_alarm_panel", f"select.{M}_photo_size", f"text.{M}_photo_library",
                f"switch.{M}_nightly_rescan", f"time.{M}_nightly_rescan_time", f"button.{M}_photo_rescan",
                f"button.{M}_photo_cache_rebuild", f"sensor.{M}_photo_cache", f"sensor.{M}_devices",
                f"sensor.{M}_screensavers", f"button.{M}_remove_screensaver", f"switch.{M}_remove_confirm",
                f"sensor.{M}_dashboard", f"sensor.{M}_status", f"button.{M}_pair_device", f"text.{M}_pairing_code"):
        assert hass.states.get(eid) is not None, eid
    ent = er_get(hass, "switch.ha_screensaver_dashboard_photos")
    assert ent.entity_category == "config"
    # the dashboard is in the sidebar, read-only from our file
    assert "screensaver-dashboard" in hass.data[DATA_PANELS]
    assert hass.data[LOVELACE_DATA].dashboards["screensaver-dashboard"].mode == "yaml"
    cfg = await hass.data[LOVELACE_DATA].dashboards["screensaver-dashboard"].async_load(False)
    assert cfg["views"][0]["path"] == "message-templates"
    assert hass.states.get(f"sensor.{M}_dashboard").state == "Loaded"
    client = await hass_client_no_auth()
    r = await client.get("/api/ha_local_screensaver/dashboard.yaml")
    assert r.status == 200 and (await r.text()).lstrip().startswith("#")
    # Sidebar dashboard off: gone; on again: back
    await _call(hass, "switch", "turn_off", "switch.ha_screensaver_dashboard_sidebar_dashboard")
    assert "screensaver-dashboard" not in hass.data[DATA_PANELS]
    assert hass.states.get(f"sensor.{M}_dashboard").state == "Off"
    await _call(hass, "switch", "turn_on", "switch.ha_screensaver_dashboard_sidebar_dashboard")
    assert "screensaver-dashboard" in hass.data[DATA_PANELS]
    # a reload keeps it (replaces our own)
    await hass.config_entries.async_reload(entry.entry_id); await hass.async_block_till_done()
    assert hass.states.get(f"sensor.{M}_dashboard").state == "Loaded"


def er_get(hass, eid):
    from homeassistant.helpers import entity_registry as er
    return er.async_get(hass).async_get(eid)


async def test_060_dashboard_fails_safely(hass, media):
    """No dashboards loaded (or HA changed them): the integration still runs, a Repair says so."""
    entry = await _setup(hass, {"calendars": [], "screensavers": {}})
    assert entry.state.value == "loaded"
    assert hass.states.get(f"sensor.{M}_dashboard").state == "Failed"
    issue = ir.async_get(hass).async_get_issue(DOMAIN, "dashboard_failed")
    assert issue and "dashboard.yaml" in issue.translation_placeholders["link"]
    await _call(hass, "switch", "turn_off", "switch.ha_screensaver_dashboard_sidebar_dashboard")
    assert ir.async_get(hass).async_get_issue(DOMAIN, "dashboard_failed") is None


async def test_060_management_actions(hass, media):
    hass.states.async_set("calendar.ballroom", "off", {"friendly_name": "Ballroom"})
    hass.states.async_set("calendar.gallery", "off", {"friendly_name": "Gallery"})
    hass.states.async_set("alarm_control_panel.house", "disarmed", {"friendly_name": "House", "supported_features": 3})
    entry = await _setup(hass, {"calendars": [], "screensavers": {"lobby": "Lobby", "hall": "Hall"},
                                "access": "pairing"})
    # calendars
    await _call(hass, "select", "select_option", f"select.{M}_calendar_add", option="Ballroom")
    assert entry.options["calendars"] == ["calendar.ballroom"]
    assert hass.states.get(f"sensor.{M}_calendars").state == "1"
    await _call(hass, "select", "select_option", f"select.{M}_add_room_from_calendar", option="Gallery")
    assert entry.options["screensavers"]["gallery"] == "Gallery" and "calendar.gallery" in entry.options["calendars"]
    await _call(hass, "select", "select_option", f"select.{M}_calendar_remove", option="Ballroom")
    assert entry.options["calendars"] == ["calendar.gallery"]
    # alarm: panel, then an icon for Armed away
    await _call(hass, "select", "select_option", f"select.{M}_alarm_panel", option="House")
    assert entry.options["alarm_panel"] == "alarm_control_panel.house"
    assert "Armed away" in hass.states.get(f"select.{M}_alarm_mode").attributes["options"]
    await _call(hass, "select", "select_option", f"select.{M}_alarm_mode", option="Armed away")
    await _call(hass, "select", "select_option", f"select.{M}_alarm_mode_icon", option="Shield lock")
    assert entry.options["alarm_icons"]["alarm_control_panel.house"] == {"armed_away": "shield_lock"}
    assert hass.states.get(f"select.{M}_alarm_mode_icon").state == "Shield lock"
    # photos
    with pytest.raises(Exception, match="no folder"):
        await _call(hass, "text", "set_value", f"text.{M}_photo_library", value="/media/Nope")
    await _call(hass, "text", "set_value", f"text.{M}_photo_library", value="/media/Wallpapers")
    assert entry.options["photo_library"] == "Wallpapers"
    await _call(hass, "select", "select_option", f"select.{M}_photo_size", option="1080p")
    assert entry.options.get("photo_size", "4K") == "4K"                     # picked, not applied yet
    with pytest.raises(Exception, match="Photo size confirm"):
        await _call(hass, "button", "press", f"button.{M}_photo_size_apply")
    await _call(hass, "switch", "turn_on", f"switch.{M}_photo_size_confirm")
    await _call(hass, "button", "press", f"button.{M}_photo_size_apply")
    assert entry.options["photo_size"] == "1080p"
    # pairing: a request, deny it; another, pair it from Management
    mgr = entry.runtime_data
    mgr.pair_start("192.168.1.50")
    await hass.async_block_till_done()
    assert hass.states.get(f"sensor.{M}_pairing_requests").state == "1"
    await _call(hass, "button", "press", f"button.{M}_pairing_deny")
    assert hass.states.get(f"sensor.{M}_pairing_requests").state == "0"
    req = mgr.pair_start("192.168.1.51")
    with pytest.raises(Exception, match="turned off"):
        await _call(hass, "button", "press", f"button.{M}_pair_device")
    await _call(hass, "switch", "turn_on", "switch.ha_screensaver_dashboard_device_access_and_pairing")
    mgr = entry.runtime_data
    await _call(hass, "text", "set_value", f"text.{M}_pairing_code", value=req["code"])
    await _call(hass, "text", "set_value", f"text.{M}_pairing_device_name", value="Lobby Door")
    await _call(hass, "select", "select_option", f"select.{M}_pairing_screensaver", option="Lobby")
    await _call(hass, "button", "press", f"button.{M}_pair_device")
    await hass.async_block_till_done()
    mgr = entry.runtime_data
    assert mgr.tablets["lobby_door"]["screensaver"] == "lobby"
    assert "Paired Tablet Lobby Door" in hass.states.get(f"sensor.{M}_status").state
    t = hass.states.get(f"sensor.{M}_devices")
    assert t.state == "1" and t.attributes["tablets"][0]["screensaver"] == "Lobby"
    await _call(hass, "select", "select_option", f"select.{M}_device_assigned_screensaver", option="Hall")
    assert mgr.tablets["lobby_door"]["screensaver"] == "hall"
    # rename
    await _call(hass, "select", "select_option", f"select.{M}_rename_screensaver", option="Hall")
    await _call(hass, "text", "set_value", f"text.{M}_rename_to", value="Lobby")
    with pytest.raises(Exception, match="already"):
        await _call(hass, "button", "press", f"button.{M}_rename_screensaver")
    await _call(hass, "text", "set_value", f"text.{M}_rename_to", value="Main Hall")
    await _call(hass, "button", "press", f"button.{M}_rename_screensaver")
    assert entry.options["screensavers"]["hall"] == "Main Hall"
    # remove needs the confirm switch
    await _call(hass, "select", "select_option", f"select.{M}_remove_screensaver", option="Main Hall")
    assert hass.states.get(f"sensor.{M}_screensavers").attributes["remove_tablets"] == 1
    with pytest.raises(Exception, match="Remove confirm"):
        await _call(hass, "button", "press", f"button.{M}_remove_screensaver")
    await _call(hass, "switch", "turn_on", f"switch.{M}_remove_confirm")
    await _call(hass, "button", "press", f"button.{M}_remove_screensaver")
    mgr = entry.runtime_data
    assert "hall" not in entry.options["screensavers"] and mgr.tablets["lobby_door"]["screensaver"] == "default"
    assert hass.states.get(f"switch.{M}_remove_confirm").state == "off"
    # access back to Open
    await _call(hass, "select", "select_option", f"select.{M}_access_mode", option="Open")
    assert entry.options["access"] == "pairing"
    assert hass.states.get(f"sensor.{M}_pairing_requests").attributes["access_pending"] == "Open"
    await _call(hass, "switch", "turn_on", f"switch.{M}_access_mode_confirm")
    await _call(hass, "button", "press", f"button.{M}_access_mode_apply")
    assert entry.options["access"] == "open"


async def test_060_confirm_turns_off(hass, media):
    from datetime import timedelta
    from homeassistant.util import dt as dt_util
    from pytest_homeassistant_custom_component.common import async_fire_time_changed
    await _setup(hass, {"calendars": [], "screensavers": {"lobby": "Lobby"}})
    await _call(hass, "switch", "turn_on", f"switch.{M}_remove_confirm")
    assert hass.states.get(f"switch.{M}_remove_confirm").state == "on"
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=61))
    await hass.async_block_till_done()
    assert hass.states.get(f"switch.{M}_remove_confirm").state == "off"


async def test_060_dashboard_entities_exist(hass, media):
    """Every entity the shipped dashboard uses exists on a fully set-up install (named, Pairing, an alarm panel)."""
    import re
    from custom_components.ha_local_screensaver.dashboard import yaml_path
    hass.states.async_set("alarm_control_panel.house", "disarmed", {"friendly_name": "House"})
    await _setup(hass, {"calendars": [], "screensavers": {"lobby": "Lobby"}, "install_name": "Unimatrix",
                        "access": "pairing", "dashboard_pairing": True, "alarm_panel": "alarm_control_panel.house"})
    text = open(yaml_path()).read()
    ids = set(re.findall(r"\b(?:select|switch|sensor|button|text|number|light|datetime|time|binary_sensor)\."
                         r"[a-z0-9_]+", text)) - {"button.press", "number.set_value"}
    missing = sorted(e for e in ids if hass.states.get(e) is None)
    assert not missing, missing


async def test_061_reload_status_page_and_upgrade_ids(hass, media):
    """Screens + Page reload / Photo next; Status says which page; 0.6.0's Dashboards IDs move to the new ones."""
    from homeassistant.helpers import entity_registry as er
    from pytest_homeassistant_custom_component.common import MockConfigEntry
    from homeassistant.setup import async_setup_component
    assert await async_setup_component(hass, "http", {})
    entry = MockConfigEntry(domain=DOMAIN, data={}, options={"calendars": [], "screensavers": {"lobby": "Lobby"},
                            "access": "pairing", "dashboard_pairing": True}, title="HA Local Screensaver")
    entry.add_to_hass(hass)
    reg = er.async_get(hass)
    reg.async_get_or_create("switch", DOMAIN, "@dashboards_calendars", config_entry=entry,
                            suggested_object_id="dashboards_management_calendars")
    reg.async_get_or_create("switch", DOMAIN, "@dashboards_access", config_entry=entry,
                            suggested_object_id="dashboards_management_access_and_pairing")
    reg.async_get_or_create("switch", DOMAIN, "@manage_dashboard_pairing", config_entry=entry,
                            suggested_object_id="management_dashboard_pairing")
    assert await hass.config_entries.async_setup(entry.entry_id); await hass.async_block_till_done()
    assert reg.async_get("switch.ha_screensaver_dashboard_calendars") is not None
    assert hass.states.get("switch.ha_screensaver_dashboard_device_access_and_pairing").state == "on"
    assert reg.async_get("switch.ha_screensaver_management_dashboard_pairing") is None
    assert reg.async_get("switch.dashboards_management_calendars") is None
    mgr = entry.runtime_data
    assert hass.states.get(f"select.{M}_screens").attributes["options"] == ["All screens", "Lobby"]
    await _call(hass, "select", "select_option", f"select.{M}_screens", option="Lobby")
    await _call(hass, "button", "press", f"button.{M}_page_reload")
    assert mgr.counters["lobby"]["reload"] == 1
    st = hass.states.get(f"sensor.{M}_status")
    assert st.state == "Reloading Lobby." and st.attributes["page"] == "screens" and st.attributes["at"]
    await _call(hass, "select", "select_option", f"select.{M}_screens", option="All screens")
    await _call(hass, "button", "press", f"button.{M}_photo_next")
    assert mgr.counters["default"]["next"] == 1
    await _call(hass, "button", "press", f"button.{M}_photo_rescan")
    assert hass.states.get(f"sensor.{M}_status").attributes["page"] == "photos"
    # Tablet access and pairing off: no dashboard pairing anywhere
    await _call(hass, "switch", "turn_off", "switch.ha_screensaver_dashboard_device_access_and_pairing")
    assert entry.options["dashboard_pairing"] is False and not entry.runtime_data.dashboard_pairing
    names = [d.name for d in __import__("homeassistant.helpers.device_registry", fromlist=["x"]).async_get(hass).devices.values()]
    assert "Dashboard Management" in names


async def test_062_live_changes_and_rename_ids(hass, media):
    """Calendars, photo size, dashboard pairing and renames apply without a restart; a rename moves the entity IDs."""
    hass.states.async_set("calendar.ballroom", "off", {"friendly_name": "Ballroom"})
    entry = await _setup(hass, {"calendars": [], "screensavers": {"hall": "Hall"}, "access": "pairing"})
    mgr = entry.runtime_data
    await _call(hass, "select", "select_option", f"select.{M}_calendar_add", option="Ballroom")
    assert entry.runtime_data is mgr and mgr.known_calendars == ["calendar.ballroom"]
    assert "Ballroom" in hass.states.get("select.ha_screensaver_screensaver_hall_calendar_show_remove").attributes["options"]
    assert hass.states.get("button.ha_screensaver_editor_pair_device").state == "unavailable"
    await _call(hass, "switch", "turn_on", "switch.ha_screensaver_dashboard_device_access_and_pairing")
    assert entry.runtime_data is mgr and hass.states.get("button.ha_screensaver_editor_pair_device").state != "unavailable"
    await _call(hass, "select", "select_option", f"select.{M}_rename_screensaver", option="Hall")
    await _call(hass, "text", "set_value", f"text.{M}_rename_to", value="Main Hall")
    await _call(hass, "button", "press", f"button.{M}_rename_screensaver")
    assert entry.runtime_data is mgr
    assert hass.states.get("select.ha_screensaver_screensaver_hall_background") is None
    st = hass.states.get("select.ha_screensaver_screensaver_main_hall_background")
    assert st is not None and st.attributes["friendly_name"].startswith("Screensaver Main Hall")
    await _call(hass, "select", "select_option", f"select.{M}_photo_size", option="1080p")
    await _call(hass, "switch", "turn_on", f"switch.{M}_photo_size_confirm")
    await _call(hass, "button", "press", f"button.{M}_photo_size_apply")
    assert entry.runtime_data is mgr and mgr.photo_size == "1080p"
    # Access mode still restarts (tablet devices come and go)
    await _call(hass, "select", "select_option", f"select.{M}_access_mode", option="Open")
    await _call(hass, "switch", "turn_on", f"switch.{M}_access_mode_confirm")
    await _call(hass, "button", "press", f"button.{M}_access_mode_apply")
    assert entry.runtime_data is not mgr


async def test_063_remove_cleans_up(hass, media):
    """Deleting the integration removes its settings, pairings and photo cache, and keeps the user's own files."""
    import os
    entry = await _setup(hass, {"calendars": [], "screensavers": {"lobby": "Lobby"}, "access": "pairing"})
    mgr = entry.runtime_data
    mgr._save(); mgr._save_pairing()
    from pytest_homeassistant_custom_component.common import async_fire_time_changed
    from homeassistant.util import dt as dt_util
    from datetime import timedelta
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=5)); await hass.async_block_till_done()
    cache = mgr.cache_dir
    assert os.path.isdir(cache) and os.listdir(cache)
    assert await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    assert not os.path.exists(cache)
    assert os.path.isfile(media / "Wallpapers" / "big.jpg")                     # the user's photos stay
    assert os.path.isdir(media / "Screensaver Images")
    from homeassistant.helpers.storage import Store
    assert await Store(hass, 1, "ha_local_screensaver.settings").async_load() is None
    # a new install starts fresh and works (views still registered)
    entry2 = await _setup(hass, {"calendars": [], "screensavers": {}})
    assert entry2.state.value == "loaded" and entry2.runtime_data.screensavers == {}


async def test_064_show_pairing_codes(hass, media):
    """Show pairing codes (on by default): address + code listed, picking a request fills its code; off hides codes."""
    entry = await _setup(hass, {"calendars": [], "screensavers": {"lobby": "Lobby"}, "access": "pairing",
                                "dashboard_pairing": True})
    mgr = entry.runtime_data
    req = mgr.pair_start("192.168.10.41")
    await hass.async_block_till_done()
    st = hass.states.get(f"sensor.{M}_pairing_requests")
    assert st.attributes["requests"][0] == {"address": "192.168.10.41", "code": req["code"], "waiting": "just now"}
    opt = hass.states.get(f"select.{M}_pairing_request").attributes["options"][0]
    assert opt == f"192.168.10.41 · {req['code']} · just now"
    await _call(hass, "select", "select_option", f"select.{M}_pairing_request", option=opt)
    assert hass.states.get(f"text.{M}_pairing_code").state == req["code"]
    await _call(hass, "text", "set_value", f"text.{M}_pairing_device_name", value="Lobby Door")
    await _call(hass, "button", "press", f"button.{M}_pair_device")
    await hass.async_block_till_done()
    assert "lobby_door" in entry.runtime_data.tablets
    # off: no codes anywhere on the Management device
    await _call(hass, "switch", "turn_off", "switch.ha_screensaver_dashboard_show_pairing_codes")
    mgr = entry.runtime_data
    req = mgr.pair_start("192.168.10.42")
    await hass.async_block_till_done()
    st = hass.states.get(f"sensor.{M}_pairing_requests")
    assert st.attributes["show_codes"] is False and req["code"] not in str(st.attributes["waiting"])
    # (0.7.1: the code stays in `requests`; the dashboard shows it only to admins)
    assert req["code"] not in str(hass.states.get(f"select.{M}_pairing_request").attributes)


ICS = """BEGIN:VCALENDAR
VERSION:2.0
PRODID:-//Test//EN
BEGIN:VEVENT
UID:1@test
DTSTAMP:20261201T000000Z
DTSTART:20261228T150000Z
DTEND:20261228T160000Z
SUMMARY:Staff meeting
END:VEVENT
END:VCALENDAR
"""


async def test_065_online_calendars(hass, media):
    """Add online calendar sets up Remote Calendar and adds it to the list without a restart; bad links say why;
    the link is never shown; Remove deletes it; the switch turns it off."""
    import respx, httpx
    entry = await _setup(hass, {"calendars": [], "screensavers": {"lobby": "Lobby"}})
    mgr = entry.runtime_data
    with respx.mock(assert_all_called=False) as rx:
        rx.get("https://calendar.example.com/good.ics").mock(return_value=httpx.Response(200, text=ICS))
        rx.get("https://calendar.example.com/bad.ics").mock(return_value=httpx.Response(200, text="<html>nope</html>"))
        rx.get("https://calendar.example.com/private.ics").mock(return_value=httpx.Response(403))
        await _call(hass, "text", "set_value", f"text.{M}_online_calendar_name", value="Church")
        await _call(hass, "text", "set_value", f"text.{M}_online_calendar_link",
                    value="https://calendar.example.com/bad.ics")
        assert "example" not in hass.states.get(f"text.{M}_online_calendar_link").state      # never shown
        with pytest.raises(Exception, match="isn't a calendar feed"):
            await _call(hass, "button", "press", f"button.{M}_add_online_calendar")
        await _call(hass, "text", "set_value", f"text.{M}_online_calendar_link",
                    value="https://calendar.example.com/private.ics")
        with pytest.raises(Exception, match="needs a sign-in"):
            await _call(hass, "button", "press", f"button.{M}_add_online_calendar")
        await _call(hass, "text", "set_value", f"text.{M}_online_calendar_link",
                    value="webcal://calendar.example.com/good.ics")
        await _call(hass, "button", "press", f"button.{M}_add_online_calendar")
        await hass.async_block_till_done()
    assert entry.runtime_data is mgr
    assert entry.options["calendars"] == ["calendar.church"]
    st = hass.states.get(f"sensor.{M}_status")
    assert st.state.startswith("Added online calendar Church") and "example" not in st.state
    assert hass.states.get(f"sensor.{M}_calendars").attributes["online"] == ["Church"]
    assert hass.states.get(f"text.{M}_online_calendar_link").state == ""
    # Remove
    await _call(hass, "select", "select_option", f"select.{M}_online_calendar", option="Church")
    await _call(hass, "button", "press", f"button.{M}_remove_online_calendar")
    await hass.async_block_till_done()
    assert entry.options["calendars"] == [] and not hass.config_entries.async_entries("remote_calendar")
    # switch off: refused
    await _call(hass, "switch", "turn_off", "switch.ha_screensaver_dashboard_online_calendars")
    from homeassistant.auth.const import GROUP_ID_USER
    from homeassistant.core import Context
    await hass.auth.async_create_user("Owner")                  # (the first user made is the owner, an admin)
    lobby = await hass.auth.async_create_user("Lobby", group_ids=[GROUP_ID_USER])
    await hass.async_block_till_done()
    with pytest.raises(Exception, match="turned off"):                      # 0.7.1: non-admins only
        await hass.services.async_call("button", "press", {"entity_id": f"button.{M}_add_online_calendar"},
                                       blocking=True, context=Context(user_id=lobby.id))
