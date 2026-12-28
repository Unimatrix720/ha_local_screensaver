"""0.6.8: Card layout (Card 1-5, Bottom left / right 1-3) with upgrade, the Clock picker, Clear sample messages."""
from tests.test_screensaver import _setup, _call, st, media  # noqa: F401
from custom_components.ha_local_screensaver import layout, transfer
from custom_components.ha_local_screensaver.const import SCHEMA

API = "/api/ha_local_screensaver/config"


async def test_068_upgrade_from_067(hass, media, hass_storage):
    """0.6.7 corners (side by side: Controls, Alarm, Logo from the corner) and card numbers with ties / 6-7."""
    hass_storage["ha_local_screensaver.settings"] = {"version": 1, "minor_version": 1, "key": "ha_local_screensaver.settings",
        "data": {"schema": SCHEMA, "layout": 8,
                 "default": {"logo_position": "Bottom right corner", "controls_position": "Bottom right corner",
                             "weather_position": "1", "calendar_position": "1", "message_position": "7"},
                 "screens": {"lobby": {"alarm_position": "Bottom right corner", "clock_position": "6"}}}}
    entry = await _setup(hass, {"calendars": [], "screensavers": {"lobby": "Lobby"}})
    mgr = entry.runtime_data
    d = mgr.positions("default")
    assert (d["weather"], d["calendar"], d["message"]) == ("1", "2", "3")          # ties: the old order
    assert (d["controls"], d["logo"], d["alarm"]) == ("Bottom right 1", "Bottom right 2", "Bottom left 1")
    lob = mgr.positions("lobby")
    assert (lob["controls"], lob["alarm"], lob["logo"]) == ("Bottom right 1", "Bottom right 2", "Bottom right 3")
    assert (lob["clock"], lob["message"]) == ("3", "4")                              # same order as before
    assert mgr.overrides("lobby") == {"alarm_position": "Bottom right 2", "clock_position": "3",
                                      "logo_position": "Bottom right 3", "message_position": "4"}
    # second start: nothing moves again
    await hass.config_entries.async_reload(entry.entry_id); await hass.async_block_till_done()
    assert entry.runtime_data.positions("lobby") == lob


async def test_068_editor_slots_and_corner_order(hass, media, hass_client_no_auth):
    entry = await _setup(hass, {"calendars": [], "screensavers": {"lobby": "Lobby"}})
    mgr = entry.runtime_data
    client = await hass_client_no_auth()
    E = "ha_screensaver_editor"
    await _call(hass, "select", "select_option", f"select.{E}_screensaver", option="Lobby")
    await _call(hass, "select", "select_option", f"select.{E}_bottom_left_1", option="Logo")
    await _call(hass, "select", "select_option", f"select.{E}_bottom_left_2", option="Room Controls")
    assert st(hass, f"sensor.{E}_card_layout").state == "3 cards · 2 corners"
    assert st(hass, f"sensor.{E}_card_layout").attributes["logo"] == "Bottom left 1"
    assert mgr.positions("lobby")["logo"] == "Not shown"                             # nothing until Save
    await _call(hass, "button", "press", f"button.{E}_save")
    s = (await (await client.get(API + "?screensaver=lobby")).json())["settings"]
    assert s["corners"] == {"left": ["logo", "controls"], "right": []}
    assert s["logo"] == {"show": False}                                              # no logo picture yet


async def test_068_no_alarm_panel_keeps_alarm_place(hass, media):
    """Without an alarm panel the alarm's place isn't lost when something takes its spot."""
    entry = await _setup(hass, {"calendars": [], "screensavers": {}})
    mgr = entry.runtime_data
    assert mgr.positions("default")["alarm"] == "Bottom left 1"
    assert st(hass, "select.ha_screensaver_default_bottom_left_1").state == "None"      # not shown without a panel
    await _call(hass, "select", "select_option", "select.ha_screensaver_default_bottom_left_1", option="Room Controls")
    assert mgr.positions("default")["alarm"] == "Bottom left 2"


async def test_068_clear_samples_and_free_card(hass, media):
    entry = await _setup(hass, {"calendars": [], "screensavers": {}})
    mgr = entry.runtime_data
    await _call(hass, "text", "set_value", "text.ha_screensaver_editor_sample_1_title", value="Welcome")
    await _call(hass, "text", "set_value", "text.ha_screensaver_editor_sample_2_content", value="Dinner at 6")
    assert mgr.sample_messages()
    await _call(hass, "button", "press", "button.ha_screensaver_editor_clear_sample_messages")
    assert mgr.sample_messages() is None
    assert st(hass, "text.ha_screensaver_editor_sample_1_title").state == ""
    assert mgr.free_card("default") == "4"


def test_068_tidy_and_import():
    assert layout.tidy({"clock": "Over photo", "weather": "3", "calendar": "3", "message": "9", "logo": "2",
                        "alarm": "Not shown", "controls": "Bottom left corner"}) == {
        "clock": "Over photo", "weather": "2", "calendar": "3", "message": "4", "logo": "1", "alarm": "Not shown",
        "controls": "Bottom left 1"}
    out = transfer.clean_settings({"card_side": "Right", "logo_position": "Bottom right corner",
                                   "controls_position": "Bottom right corner", "weather_position": "6"})
    assert (out["controls_position"], out["logo_position"], out["weather_position"]) == \
        ("Bottom right 1", "Bottom right 2", "1")
    assert transfer.clean_settings({"logo_position": "Bottom left 3"})["logo_position"] == "Bottom left 1"
