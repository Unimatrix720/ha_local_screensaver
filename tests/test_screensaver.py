import os, shutil
from unittest.mock import patch
import pytest
from PIL import Image
from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component
from homeassistant.helpers import entity_registry as er, device_registry as dr
from pytest_homeassistant_custom_component.common import MockConfigEntry

DOMAIN = "ha_local_screensaver"

@pytest.fixture
def media(tmp_path, hass):
    root = tmp_path / "media"
    (root / "Wallpapers" / "sub").mkdir(parents=True)
    Image.new("RGB", (4000, 3000), (200, 100, 50)).save(root / "Wallpapers" / "big.jpg")
    Image.new("RGB", (300, 200), (10, 100, 50)).save(root / "Wallpapers" / "sub" / "small.png")
    (root / "Wallpapers" / "notes.txt").write_text("x")
    hass.config.media_dirs = {"local": str(root)}
    return root

async def _setup(hass, options=None):
    assert await async_setup_component(hass, "http", {})
    entry = MockConfigEntry(domain=DOMAIN, data={}, options=options or {"calendars": [], "tablets": {"kitchen": "Kitchen"}}, title="HA Local Screensaver")
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry

async def test_setup_entities_and_override(hass: HomeAssistant, media, hass_client_no_auth):
    entry = await _setup(hass)
    # default folder created with demo photo
    assert (media / "Screensaver" / "welcome.jpg").exists()
    ids = sorted(hass.states.async_entity_ids())
    print("\n".join(ids))
    assert hass.states.get("select.screensaver_default_card_side").state == "Right"
    assert hass.states.get("select.kitchen_screensaver_card_side").state == "Right"
    assert hass.states.get("switch.kitchen_screensaver_custom_settings").state == "off"
    # change default -> kitchen follows
    await hass.services.async_call("select", "select_option", {"entity_id": "select.screensaver_default_card_side", "option": "Left"}, blocking=True)
    await hass.async_block_till_done()
    assert hass.states.get("select.kitchen_screensaver_card_side").state == "Left"
    # change kitchen -> becomes custom, default unchanged
    await hass.services.async_call("switch", "turn_off", {"entity_id": "switch.kitchen_screensaver_show_weather"}, blocking=True)
    await hass.async_block_till_done()
    assert hass.states.get("switch.kitchen_screensaver_custom_settings").state == "on"
    assert hass.states.get("switch.screensaver_default_show_weather").state == "on"
    assert hass.states.get("switch.kitchen_screensaver_show_weather").state == "off"
    # default change no longer affects kitchen side
    await hass.services.async_call("select", "select_option", {"entity_id": "select.screensaver_default_card_side", "option": "Right"}, blocking=True)
    await hass.async_block_till_done()
    assert hass.states.get("select.kitchen_screensaver_card_side").state == "Left"
    # folder select + number
    await hass.services.async_call("select", "select_option", {"entity_id": "select.screensaver_default_photo_folder", "option": "Wallpapers"}, blocking=True)
    await hass.services.async_call("number", "set_value", {"entity_id": "number.screensaver_default_photo_interval", "value": 90}, blocking=True)
    await hass.async_block_till_done()
    # custom off -> follows default again
    await hass.services.async_call("switch", "turn_off", {"entity_id": "switch.kitchen_screensaver_custom_settings"}, blocking=True)
    await hass.async_block_till_done()
    assert hass.states.get("select.kitchen_screensaver_card_side").state == "Right"

    client = await hass_client_no_auth()
    # local requests from the test client come from 127.0.0.1
    r = await client.get("/ha_local_screensaver/?tablet=kitchen")
    assert r.status == 200 and "PAGE_VERSION" in await r.text()
    r = await client.get("/api/ha_local_screensaver/config?tablet=kitchen")
    j = await r.json(); print(j)
    assert j["settings"]["interval"] == 90 and j["settings"]["folder"] == "Wallpapers"
    await hass.async_block_till_done()
    assert hass.states.get("binary_sensor.kitchen_screensaver_showing").state == "on"
    r = await client.get("/api/ha_local_screensaver/photos?tablet=kitchen")
    photos = (await r.json())["photos"]; print(photos)
    assert sorted(photos) == ["big.jpg", "sub/small.png"]
    r = await client.get("/api/ha_local_screensaver/photo", params={"tablet": "kitchen", "p": "big.jpg"})
    assert r.status == 200
    data = await r.read()
    import io
    im = Image.open(io.BytesIO(data)); print("served", im.size, len(data))
    assert im.size[1] <= 1440
    r = await client.get("/api/ha_local_screensaver/photo", params={"p": "../Screensaver/welcome.jpg"})
    assert r.status in (400, 404)
    r = await client.get("/api/ha_local_screensaver/photo", params={"p": "/etc/passwd"})
    assert r.status in (400, 404)
    mgr = entry.runtime_data
    for bad in ["../Screensaver/welcome.jpg", "/etc/passwd", "sub/../../../etc/passwd", "notes.txt"]:
        assert await hass.async_add_executor_job(mgr.photo_file, "Wallpapers", bad) is None, bad
    assert mgr._folder_path("../..") is None
    r = await client.post("/api/ha_local_screensaver/bye?tablet=kitchen")
    await hass.async_block_till_done()
    assert hass.states.get("binary_sensor.kitchen_screensaver_showing").state == "off"
    # button bumps counter
    await hass.services.async_call("button", "press", {"entity_id": "button.screensaver_default_next_photo_all_tablets"}, blocking=True)
    r = await client.get("/api/ha_local_screensaver/config?tablet=kitchen"); j = await r.json()
    assert j["next"] == 1
    # weather/agenda endpoints don't crash with nothing configured
    r = await client.get("/api/ha_local_screensaver/weather"); assert r.status == 200
    r = await client.get("/api/ha_local_screensaver/agenda"); assert r.status == 200
    # non-local is refused
    with patch("custom_components.ha_local_screensaver.views.is_local", return_value=False):
        r = await client.get("/api/ha_local_screensaver/config")
        assert r.status == 404
        r = await client.get("/ha_local_screensaver/")
        assert r.status == 404
    with patch("custom_components.ha_local_screensaver.views.is_cloud_connection", return_value=True):
        r = await client.get("/api/ha_local_screensaver/config")
        assert r.status == 404

async def test_options_flow_add_remove(hass, media):
    entry = await _setup(hass, {"calendars": [], "tablets": {}})
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] == "menu"
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"next_step_id": "add_tablet"})
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"name": "Master Bedroom"})
    assert result["type"] == "create_entry"
    await hass.async_block_till_done()
    assert hass.states.get("select.master_bedroom_screensaver_card_side") is not None
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"next_step_id": "remove_tablet"})
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"tablet": "master_bedroom"})
    await hass.async_block_till_done()
    devs = dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)
    assert all((DOMAIN, "master_bedroom") not in d.identifiers for d in devs)

async def test_config_flow(hass, media):
    assert await async_setup_component(hass, "http", {})
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    assert result["type"] == "form"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"calendars": []})
    assert result["type"] == "create_entry"

async def test_agenda_weather_mocked(hass, media, hass_client_no_auth):
    from homeassistant.core import SupportsResponse
    from homeassistant.util import dt as dt_util
    from datetime import timedelta
    now = dt_util.now()
    hass.states.async_set("calendar.family", "off", {"friendly_name": "Family"})
    hass.states.async_set("weather.home", "partlycloudy", {"temperature": 41, "temperature_unit": "°F", "friendly_name": "Home"})
    calls = []
    async def get_events(call):
        calls.append(call.data)
        return {e: {"events": [
            {"summary": "Piano <b>lesson</b>", "start": (now + timedelta(hours=2)).isoformat(), "end": (now + timedelta(hours=3)).isoformat()},
            {"summary": "No school", "start": (now + timedelta(days=1)).date().isoformat(), "end": (now + timedelta(days=2)).date().isoformat()},
        ]} for e in ([call.data["entity_id"]] if isinstance(call.data["entity_id"], str) else call.data["entity_id"])}
    async def get_forecasts(call):
        return {e: {"forecast": [{"datetime": now.isoformat(), "condition": "sunny", "temperature": 50, "templow": 30}]} for e in ([call.data["entity_id"]] if isinstance(call.data["entity_id"], str) else call.data["entity_id"])}
    hass.services.async_register("calendar", "get_events", get_events, supports_response=SupportsResponse.ONLY)
    hass.services.async_register("weather", "get_forecasts", get_forecasts, supports_response=SupportsResponse.ONLY)
    entry = await _setup(hass, {"calendars": ["calendar.family"], "tablets": {"hall": "Hall"}})
    client = await hass_client_no_auth()
    r = await client.get("/api/ha_local_screensaver/agenda?tablet=hall"); j = await r.json(); print(j)
    assert r.status == 200 and len(j["events"]) == 2
    assert any(e["all_day"] for e in j["events"])
    r = await client.get("/api/ha_local_screensaver/weather?tablet=hall"); j = await r.json(); print(j)
    assert r.status == 200 and j["state"] == "partlycloudy" and j["forecast"]
    print(hass.states.get("select.hall_screensaver_weather").attributes["options"])
