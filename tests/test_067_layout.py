"""0.6.7: Bottom left / right corners (upgrade from Bottom corner / Bottom of cards), Clock date, Clock size,
Above photo, Message card always."""
from tests.test_screensaver import _setup, _call, media  # noqa: F401
from custom_components.ha_local_screensaver import transfer
from custom_components.ha_local_screensaver.const import SCHEMA

API = "/api/ha_local_screensaver/config"


async def test_067_upgrade_corners(hass, media, hass_storage):
    hass_storage["ha_local_screensaver.settings"] = {"version": 1, "minor_version": 1, "key": "ha_local_screensaver.settings",
        "data": {"schema": SCHEMA, "layout": 7, "default": {"card_side": "Right", "controls_position": "Bottom of cards",
                                          "alarm_position": "Bottom corner", "logo_position": "Bottom of cards"},
                 "screens": {"lobby": {"card_side": "Left"}, "hall": {"controls_position": "Bottom corner"}}}}
    entry = await _setup(hass, {"calendars": [], "screensavers": {"lobby": "Lobby", "hall": "Hall"}})
    mgr = entry.runtime_data
    d = mgr.default
    # 0.6.8: numbered from the corner (Room Controls, Alarm, Logo)
    assert (d["controls_position"], d["alarm_position"], d["logo_position"]) == \
        ("Bottom right 1", "Bottom left 1", "Bottom right 2")             # cards right: photo left
    # Lobby has its cards on the left: everything mirrors, so it gets its own values
    assert mgr.overrides("lobby") == {"card_side": "Left", "controls_position": "Bottom left 1",
                                      "alarm_position": "Bottom right 1", "logo_position": "Bottom left 2"}
    assert mgr.overrides("hall") == {"controls_position": "Bottom left 1", "alarm_position": "Bottom left 2",
                                     "logo_position": "Bottom right 1"}
    assert hass.states.get("select.ha_screensaver_screensaver_lobby_bottom_left_1").state == "Room Controls"


async def test_067_page_fields(hass, media, hass_client_no_auth):
    entry = await _setup(hass, {"calendars": [], "screensavers": {}})
    client = await hass_client_no_auth()
    s = (await (await client.get(API)).json())["settings"]
    assert s["clock_date"] is True and s["clock_size"] == 1 and s["clock_above"] is False and s["message_always"] is False
    await _call(hass, "switch", "turn_off", "switch.ha_screensaver_default_clock_date")
    await _call(hass, "number", "set_value", "number.ha_screensaver_default_clock_size", value=150)
    await _call(hass, "select", "select_option", "select.ha_screensaver_default_clock_position", option="Above photo")
    await _call(hass, "switch", "turn_on", "switch.ha_screensaver_default_message_card_always")
    await _call(hass, "select", "select_option", "select.ha_screensaver_default_bottom_right_1", option="Room Controls")
    s = (await (await client.get(API)).json())["settings"]
    assert s["clock_date"] is False and s["clock_size"] == 1.5 and s["clock_above"] is True and s["clock_over_photo"] is True
    assert s["message_always"] is True and s["controls_corner"] == "right"
    assert entry.runtime_data.default["clock_size"] == 150


def test_067_old_files_import_corners():
    out = transfer.clean_settings({"card_side": "Left", "controls_position": "Bottom of cards",
                                   "alarm_position": "Bottom corner", "clock_date": False, "clock_size": 300})
    assert out["controls_position"] == "Bottom left 1" and out["alarm_position"] == "Bottom right 1"
    assert out["clock_date"] is False and out["clock_size"] == 200
