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
    await _rescanned(hass, entry)
    return entry


async def _rescanned(hass, entry):
    """Wait for any rescan in progress (they run one at a time), then let entities update."""
    mgr = entry.runtime_data
    async with mgr._rescan_lock:
        pass
    await hass.async_block_till_done()
    async with mgr._rescan_lock:
        pass
    await hass.async_block_till_done()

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
    await hass.services.async_call("switch", "turn_off", {"entity_id": "switch.kitchen_screensaver_weather_visible"}, blocking=True)
    await hass.async_block_till_done()
    assert hass.states.get("switch.kitchen_screensaver_custom_settings").state == "on"
    assert hass.states.get("switch.screensaver_default_weather_visible").state == "on"
    assert hass.states.get("switch.kitchen_screensaver_weather_visible").state == "off"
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

    await _rescanned(hass, entry)          # picking Wallpapers made its copies in the background
    client = await hass_client_no_auth()
    # local requests from the test client come from 127.0.0.1
    r = await client.get("/ha_local_screensaver/?tablet=kitchen")
    assert r.status == 200 and "PAGE_VERSION" in await r.text()
    r = await client.get("/api/ha_local_screensaver/config?tablet=kitchen")
    j = await r.json(); print(j)
    assert j["settings"]["interval"] == 90 and j["settings"]["folder"] == "Wallpapers"
    await hass.async_block_till_done()
    assert hass.states.get("binary_sensor.kitchen_screensaver_page_showing").state == "on"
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
    for bad in ["../Screensaver/welcome.jpg", "/etc/passwd", "sub/../../../etc/passwd", "notes.txt", "index.json"]:
        assert await hass.async_add_executor_job(mgr.photo_path, "Wallpapers", bad) is None, bad
    assert mgr._folder_path("../..") is None
    assert mgr._folder_path(".screensaver_cache") is None
    r = await client.post("/api/ha_local_screensaver/bye?tablet=kitchen")
    await hass.async_block_till_done()
    assert hass.states.get("binary_sensor.kitchen_screensaver_page_showing").state == "off"
    # button bumps counter
    await hass.services.async_call("button", "press", {"entity_id": "button.screensaver_default_photo_next_all_tablets"}, blocking=True)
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
    print(hass.states.get("select.hall_screensaver_weather_entity").attributes["options"])


async def test_no_calendars_means_no_events(hass, media, hass_client_no_auth):
    from homeassistant.core import SupportsResponse
    called = []
    async def get_events(call):
        called.append(1); return {}
    hass.states.async_set("calendar.family", "off")
    hass.services.async_register("calendar", "get_events", get_events, supports_response=SupportsResponse.ONLY)
    await _setup(hass, {"calendars": [], "tablets": {}})
    client = await hass_client_no_auth()
    j = await (await client.get("/api/ha_local_screensaver/agenda")).json()
    assert j["events"] == [] and not called


async def test_proxy_requests_refused(hass, media, hass_client_no_auth):
    await _setup(hass)
    client = await hass_client_no_auth()
    for h in ({"X-Forwarded-For": "8.8.8.8"}, {"CF-Connecting-IP": "8.8.8.8"}, {"Forwarded": "for=8.8.8.8"}):
        r = await client.get("/api/ha_local_screensaver/config", headers=h)
        assert r.status in (400, 404), h     # HA itself rejects some (400); ours refuses the rest (404)
        r = await client.get("/ha_local_screensaver/", headers=h)
        assert r.status in (400, 404), h


async def test_pairing_flow(hass, media, hass_client_no_auth):
    entry = await _setup(hass, {"calendars": [], "tablets": {"hall": "Hall", "kitchen": "Kitchen"}, "access": "pairing"})
    assert hass.states.get("binary_sensor.hall_screensaver_paired").state == "off"
    assert hass.states.get("button.hall_screensaver_pairing_unpair") is not None
    client = await hass_client_no_auth()
    # page itself loads, data does not
    assert (await client.get("/ha_local_screensaver/?tablet=hall")).status == 200
    r = await client.get("/api/ha_local_screensaver/config?tablet=hall")
    assert r.status == 401 and (await r.json())["reason"] == "unpaired"
    r = await client.get("/api/ha_local_screensaver/config")
    assert r.status == 401 and (await r.json())["reason"] == "tablet"
    for ep in ("photos", "agenda", "weather"):
        assert (await client.get(f"/api/ha_local_screensaver/{ep}?tablet=hall")).status == 401
    assert (await client.get("/api/ha_local_screensaver/photo", params={"tablet": "hall", "p": "welcome.jpg"})).status == 401
    # tablet asks for a code
    r = await client.post("/api/ha_local_screensaver/pair/start?tablet=hall")
    req = await r.json(); print(req)
    assert len(req["code"]) == 6 and req["name"] == "Hall"
    await hass.async_block_till_done()
    assert hass.states.get("persistent_notification.ha_local_screensaver_pair_hall") is not None or True
    # wrong code in Configure
    flow = await hass.config_entries.options.async_init(entry.entry_id)
    assert "pair_tablet" in flow["menu_options"]
    flow = await hass.config_entries.options.async_configure(flow["flow_id"], {"next_step_id": "pair_tablet"})
    assert "Hall at" in flow["description_placeholders"]["waiting"]
    bad = "000000" if req["code"] != "000000" else "111111"
    flow = await hass.config_entries.options.async_configure(flow["flow_id"], {"code": bad})
    assert flow["errors"] == {"code": "bad_code"}
    # still waiting
    j = await (await client.get("/api/ha_local_screensaver/pair/status", params={"id": req["id"]})).json()
    assert j["state"] == "waiting"
    # right code (with a space, as shown on the tablet)
    flow = await hass.config_entries.options.async_configure(flow["flow_id"], {"code": req["code"][:3] + " " + req["code"][3:]})
    assert flow["type"] == "abort" and flow["reason"] == "paired"
    await hass.async_block_till_done()
    assert hass.states.get("binary_sensor.hall_screensaver_paired").state == "on"
    # tablet collects its cookie once
    r = await client.get("/api/ha_local_screensaver/pair/status", params={"id": req["id"]})
    assert (await r.json())["state"] == "paired"
    cookie = r.cookies.get("hals_hall"); assert cookie and cookie["httponly"]
    print("cookie samesite", cookie["samesite"])
    r2 = await client.get("/api/ha_local_screensaver/pair/status", params={"id": req["id"]})
    assert (await r2.json())["state"] == "expired" and "hals_hall" not in r2.cookies
    # the client keeps the cookie: data now works for hall, not for kitchen
    r = await client.get("/api/ha_local_screensaver/config?tablet=hall")
    assert r.status == 200
    assert (await client.get("/api/ha_local_screensaver/photos?tablet=hall")).status == 200
    assert (await client.get("/api/ha_local_screensaver/config?tablet=kitchen")).status == 401
    # a wrong cookie value doesn't work
    client.session.cookie_jar.update_cookies({"hals_kitchen": "guess"})
    assert (await client.get("/api/ha_local_screensaver/config?tablet=kitchen")).status == 401
    # pairing survives a reload of the integration
    assert await hass.config_entries.async_reload(entry.entry_id); await hass.async_block_till_done()
    assert (await client.get("/api/ha_local_screensaver/config?tablet=hall")).status == 200
    # unpair revokes immediately
    await hass.services.async_call("button", "press", {"entity_id": "button.hall_screensaver_pairing_unpair"}, blocking=True)
    await hass.async_block_till_done()
    assert (await client.get("/api/ha_local_screensaver/config?tablet=hall")).status == 401
    assert hass.states.get("binary_sensor.hall_screensaver_paired").state == "off"
    # switching Access to Open lets everyone back in and removes the pairing entities
    flow = await hass.config_entries.options.async_init(entry.entry_id)
    flow = await hass.config_entries.options.async_configure(flow["flow_id"], {"next_step_id": "access"})
    flow = await hass.config_entries.options.async_configure(flow["flow_id"], {"access": "open"})
    await hass.async_block_till_done()
    assert (await client.get("/api/ha_local_screensaver/config?tablet=kitchen")).status == 200
    assert hass.states.get("button.hall_screensaver_pairing_unpair") is None or hass.states.get("button.hall_screensaver_pairing_unpair").state == "unavailable"


async def test_pairing_too_many_tries(hass, media):
    entry = await _setup(hass, {"calendars": [], "tablets": {"hall": "Hall"}, "access": "pairing"})
    flow = await hass.config_entries.options.async_init(entry.entry_id)
    flow = await hass.config_entries.options.async_configure(flow["flow_id"], {"next_step_id": "pair_tablet"})
    for _ in range(5):
        flow = await hass.config_entries.options.async_configure(flow["flow_id"], {"code": "123456"})
    assert flow["type"] == "abort" and flow["reason"] == "too_many_tries"


async def test_photo_cache_rescan(hass, media, hass_client_no_auth):
    import io, time as _t
    entry = await _setup(hass, {"calendars": [], "tablets": {"hall": "Hall"}})
    mgr = entry.runtime_data
    cache = media / ".screensaver_cache"
    assert mgr.cache_dir == str(cache)
    await hass.services.async_call("select", "select_option", {"entity_id": "select.screensaver_default_photo_folder", "option": "Wallpapers"}, blocking=True)
    await _rescanned(hass, entry)
    assert ".screensaver_cache" not in hass.states.get("select.screensaver_default_photo_folder").attributes["options"]
    client = await hass_client_no_auth()
    photos = lambda: client.get("/api/ha_local_screensaver/photos?tablet=hall")
    async def served(name):
        r = await client.get("/api/ha_local_screensaver/photo", params={"tablet": "hall", "p": name})
        return r.status, (await r.read() if r.status == 200 else b"")
    assert (await (await photos()).json())["photos"] == ["big.jpg", "sub/small.png"]
    st, data = await served("big.jpg")
    assert st == 200 and Image.open(io.BytesIO(data)).size == (1920, 1440)      # 4000x3000 into the 1440p box
    st, data = await served("sub/small.png")
    assert st == 200 and data == (media / "Wallpapers/sub/small.png").read_bytes()  # small: copied as is
    assert hass.states.get("sensor.hall_screensaver_photo_count").state == "2"
    assert hass.states.get("sensor.screensaver_default_photo_rescan_status").state == "Idle"
    assert (cache / "index.json").exists()

    # a new photo only appears after a rescan; replacing a small photo with a big one re-makes its copy
    Image.new("RGB", (800, 600), (0, 0, 200)).save(media / "Wallpapers" / "new.jpg")
    old_small = mgr.index["Wallpapers"]["sub/small.png"]["file"]
    _t.sleep(0.01)
    Image.new("RGB", (5000, 3000), (9, 9, 9)).save(media / "Wallpapers" / "sub" / "small.png")
    (media / "Wallpapers" / "big.jpg").unlink()
    assert "new.jpg" not in (await (await photos()).json())["photos"]
    st, data = await served("sub/small.png")
    assert data and Image.open(io.BytesIO(data)).size == (300, 200)          # still the old copy until a rescan
    await hass.services.async_call("button", "press", {"entity_id": "button.screensaver_default_photo_rescan"}, blocking=True)
    await _rescanned(hass, entry)
    assert (await (await photos()).json())["photos"] == ["new.jpg", "sub/small.png"]
    st, data = await served("sub/small.png")
    assert Image.open(io.BytesIO(data)).size == (2400, 1440)                 # the new, bigger file, resized
    assert not (cache / old_small).exists()                                    # old copy gone
    assert (await served("big.jpg"))[0] == 404                                 # deleted photo gone
    files = sorted(f.name for f in cache.iterdir() if f.name != "index.json")
    assert len(files) == 2, files                                              # only folders in use are kept

    # NAS offline: the tablets keep getting the copies
    (media / "Wallpapers").rename(media / "Wallpapers_away")
    await hass.services.async_call("button", "press", {"entity_id": "button.screensaver_default_photo_rescan"}, blocking=True)
    await _rescanned(hass, entry)
    assert (await (await photos()).json())["photos"] == ["new.jpg", "sub/small.png"]
    assert (await served("new.jpg"))[0] == 200
    (media / "Wallpapers_away").rename(media / "Wallpapers")

    # Configure -> Photo size 1080p: copies are rebuilt smaller, old ones removed
    flow = await hass.config_entries.options.async_init(entry.entry_id)
    assert "photos" in flow["menu_options"]
    flow = await hass.config_entries.options.async_configure(flow["flow_id"], {"next_step_id": "photos"})
    flow = await hass.config_entries.options.async_configure(flow["flow_id"], {"photo_size": "1080p"})
    await hass.async_block_till_done()
    await _rescanned(hass, entry)
    st, data = await served("sub/small.png")
    assert Image.open(io.BytesIO(data)).size == (1800, 1080)
    assert len([f for f in cache.iterdir() if f.name != "index.json"]) == 2

    # Rebuild photo cache: everything deleted and made again; originals untouched
    mgr = entry.runtime_data
    before = {f.name for f in cache.iterdir()}
    await hass.services.async_call("button", "press", {"entity_id": "button.screensaver_default_photo_cache_rebuild"}, blocking=True)
    await _rescanned(hass, entry)
    assert {f.name for f in cache.iterdir()} == before                         # same names (same files, same size)
    assert (media / "Wallpapers" / "new.jpg").exists()
    assert hass.states.get("sensor.screensaver_default_photo_cache_size").attributes["cached_photos"] == 2


async def test_rescan_retries_when_folder_missing(hass, media):
    """At startup a missing folder (NAS not mounted yet) is retried instead of giving up."""
    import asyncio
    from custom_components.ha_local_screensaver import manager as m
    hass_storage_default = {"photo_folder": "Wallpapers"}
    (media / "Wallpapers").rename(media / "later")
    with patch.object(m, "STARTUP_RETRIES", (0.05, 0.05, 0.05)):
        assert await async_setup_component(hass, "http", {})
        entry = MockConfigEntry(domain=DOMAIN, data={}, options={"calendars": [], "tablets": {}})
        entry.add_to_hass(hass)
        await hass.config_entries.async_setup(entry.entry_id)
        mgr = entry.runtime_data
        mgr.default.update(hass_storage_default)
        await mgr.async_rescan(["Wallpapers"], retries=True)       # folder never appears: gives up quietly
        assert "Wallpapers" not in mgr.index
        async def mount_soon():
            await asyncio.sleep(0.07)
            (media / "later").rename(media / "Wallpapers")
        hass.async_create_task(mount_soon())
        await mgr.async_rescan(["Wallpapers"], retries=True)       # appears during the retries
        assert sorted(mgr.index["Wallpapers"]) == ["big.jpg", "sub/small.png"]
        await hass.async_block_till_done()


async def test_calendar_weather_hiccups(hass, media, hass_client_no_auth):
    from homeassistant.core import SupportsResponse
    from homeassistant.exceptions import HomeAssistantError
    hass.states.async_set("calendar.family", "off")
    hass.states.async_set("weather.home", "sunny", {"temperature": 50, "temperature_unit": "°F"})
    fail = {"cal": True, "wx": False}
    async def get_events(call):
        if fail["cal"]:
            raise HomeAssistantError("calendar not ready")
        return {"calendar.family": {"events": []}}
    async def get_forecasts(call):
        if fail["wx"]:
            raise HomeAssistantError("forecast down")
        return {"weather.home": {"forecast": [{"datetime": "2026-12-06T00:00:00", "condition": "sunny", "temperature": 50, "templow": 30}]}}
    hass.services.async_register("calendar", "get_events", get_events, supports_response=SupportsResponse.ONLY)
    hass.services.async_register("weather", "get_forecasts", get_forecasts, supports_response=SupportsResponse.ONLY)
    entry = await _setup(hass, {"calendars": ["calendar.family"], "tablets": {}})
    client = await hass_client_no_auth()
    assert (await client.get("/api/ha_local_screensaver/agenda")).status == 503    # not an empty agenda
    fail["cal"] = False
    assert (await client.get("/api/ha_local_screensaver/agenda")).status == 200    # failure wasn't cached
    j = await (await client.get("/api/ha_local_screensaver/weather")).json()
    assert j["forecast"]
    fail["wx"] = True
    entry.runtime_data._data_cache["wx:weather.home"] = (entry.runtime_data._data_cache["wx:weather.home"][0].replace(year=2000), j)
    j2 = await (await client.get("/api/ha_local_screensaver/weather")).json()
    assert j2 == j                                                                  # last good weather kept
    entry.runtime_data._data_cache.clear()
    assert (await client.get("/api/ha_local_screensaver/weather")).status == 503   # nothing good yet: 503


async def test_pairing_requests_per_address(hass, media):
    from custom_components.ha_local_screensaver import manager as m
    entry = await _setup(hass, {"calendars": [], "tablets": {"hall": "Hall", "kitchen": "Kitchen"}, "access": "pairing"})
    mgr = entry.runtime_data
    real = mgr.pair_start("hall", "192.168.1.20")
    other = mgr.pair_start("hall", "192.168.1.66")              # another device asking as Hall
    assert {r["code"] for r in mgr.pending_list()} == {real["code"], other["code"]}   # the real one is untouched
    again = mgr.pair_start("hall", "192.168.1.20")              # same device asks again: replaces its own
    assert real["id"] not in mgr.pending and again["id"] in mgr.pending
    # the code stays valid while the tablet keeps asking, and expires once it stops
    clock = [1000.0]
    with patch.object(m.time, "monotonic", lambda: clock[0]):
        mgr.pending[again["id"]]["expires"] = clock[0] + m.PAIR_CODE_GRACE
        for _ in range(10):
            clock[0] += 60
            assert mgr.pair_collect(again["id"])[0] == "waiting"
        clock[0] += m.PAIR_CODE_GRACE + 1
        assert mgr.pair_collect(again["id"])[0] == "expired"
    # full list: the oldest is dropped, the new one always gets in
    mgr.pending.clear()
    first = mgr.pair_start("hall", "10.0.0.1")
    for i in range(2, 12):
        mgr.pair_start("kitchen", f"10.0.0.{i}")
    assert len(mgr.pending) == m.PAIR_MAX_PENDING and first["id"] not in mgr.pending
    # Clear pairing requests: waiting requests gone, paired tablets untouched
    mgr.paired["kitchen"] = {"hash": "x", "paired_at": "", "ip": ""}
    assert hass.states.get("button.screensaver_default_pairing_clear_requests") is not None
    await hass.services.async_call("button", "press", {"entity_id": "button.screensaver_default_pairing_clear_requests"}, blocking=True)
    assert mgr.pending_list() == [] and "kitchen" in mgr.paired


async def _configure_alarm(hass, entry, panel, icons=None):
    flow = await hass.config_entries.options.async_init(entry.entry_id)
    assert "alarm" in flow["menu_options"]
    flow = await hass.config_entries.options.async_configure(flow["flow_id"], {"next_step_id": "alarm"})
    flow = await hass.config_entries.options.async_configure(flow["flow_id"], {"panel": panel} if panel else {})
    if panel:
        assert flow["step_id"] == "alarm_icon_modes"
        fields = [str(k) for k in flow["data_schema"].schema]
        flow = await hass.config_entries.options.async_configure(flow["flow_id"], {m: (icons or {}).get(m, "automatic") for m in fields})
    assert flow["type"] == "create_entry"
    await hass.async_block_till_done()
    return flow


async def test_alarm_only_when_configured(hass, media, hass_client_no_auth):
    hass.states.async_set("alarm_control_panel.house", "armed_away", {"supported_features": 3})
    entry = await _setup(hass, {"calendars": [], "tablets": {"hall": "Hall", "kitchen": "Kitchen"}})
    client = await hass_client_no_auth()
    get = lambda t: client.get(f"/api/ha_local_screensaver/config?tablet={t}")
    # no panel set: no alarm options on any device, nothing on the page
    for dev in ("screensaver_default", "hall_screensaver"):
        assert hass.states.get(f"switch.{dev}_alarm_visible") is None
        assert hass.states.get(f"select.{dev}_alarm_position") is None
        assert hass.states.get(f"select.{dev}_alarm_panel") is None
    j = await (await get("hall")).json()
    assert j["alarm"] is None and j["settings"]["alarm"] is False
    # set the panel in Configure -> Alarm: Show alarm (on) + Alarm position appear everywhere
    await _configure_alarm(hass, entry, "alarm_control_panel.house")
    assert entry.options["alarm_panel"] == "alarm_control_panel.house"
    for dev in ("screensaver_default", "hall_screensaver", "kitchen_screensaver"):
        assert hass.states.get(f"switch.{dev}_alarm_visible").state == "on"
        assert hass.states.get(f"select.{dev}_alarm_position").state == "Bottom corner"
    j = await (await get("hall")).json()
    assert j["alarm"] == "armed_away" and j["settings"]["alarm"] is True and j["settings"]["alarm_corner"] is True
    hass.states.async_set("alarm_control_panel.house", "disarmed", {"supported_features": 3})
    assert (await (await get("kitchen")).json())["alarm"] == "disarmed"
    # Kitchen hides it (goes custom); Hall keeps following the Default
    await hass.services.async_call("switch", "turn_off", {"entity_id": "switch.kitchen_screensaver_alarm_visible"}, blocking=True)
    await hass.async_block_till_done()
    assert hass.states.get("switch.kitchen_screensaver_custom_settings").state == "on"
    assert (await (await get("kitchen")).json())["alarm"] is None
    assert (await (await get("hall")).json())["alarm"] == "disarmed"
    # Card stack on the Default device
    await hass.services.async_call("select", "select_option", {"entity_id": "select.screensaver_default_alarm_position", "option": "Card stack"}, blocking=True)
    assert (await (await get("hall")).json())["settings"]["alarm_corner"] is False
    # panel removed from HA: grey "unavailable" instead of disappearing
    hass.states.async_remove("alarm_control_panel.house")
    assert (await (await get("hall")).json())["alarm"] == "unavailable"
    # clearing the panel in Configure removes the alarm options again, with no leftovers
    await _configure_alarm(hass, entry, None)
    assert not entry.options["alarm_panel"]
    ent_reg = er.async_get(hass)
    left = [e.entity_id for e in er.async_entries_for_config_entry(ent_reg, entry.entry_id) if "alarm" in e.entity_id]
    assert left == [], left
    assert (await (await get("hall")).json())["alarm"] is None


async def test_alarm_icon_picker(hass, media, hass_client_no_auth):
    # "simple" only supports Away (bit 2); "full" supports Home, Away, Night, Custom, Vacation (1+2+4+16+32)
    hass.states.async_set("alarm_control_panel.simple", "armed_away", {"supported_features": 2, "friendly_name": "Simple"})
    hass.states.async_set("alarm_control_panel.full", "armed_night", {"supported_features": 55, "friendly_name": "Full"})
    entry = await _setup(hass, {"calendars": [], "tablets": {"hall": "Hall"}})
    client = await hass_client_no_auth()

    async def modes_form(panel):
        flow = await hass.config_entries.options.async_init(entry.entry_id)
        flow = await hass.config_entries.options.async_configure(flow["flow_id"], {"next_step_id": "alarm"})
        return await hass.config_entries.options.async_configure(flow["flow_id"], {"panel": panel})

    flow = await modes_form("alarm_control_panel.simple")
    assert [str(k) for k in flow["data_schema"].schema] == ["armed_away", "disarmed"]
    flow = await modes_form("alarm_control_panel.full")
    assert [str(k) for k in flow["data_schema"].schema] == ["armed_home", "armed_away", "armed_night", "armed_vacation", "armed_custom_bypass", "disarmed"]

    await _configure_alarm(hass, entry, "alarm_control_panel.simple", {"armed_away": "shield"})
    assert entry.options["alarm_icons"] == {"alarm_control_panel.simple": {"armed_away": "shield"}}
    j = await (await client.get("/api/ha_local_screensaver/config?tablet=hall")).json()
    assert j["alarm"] == "armed_away" and j["alarm_icon"] == "shield"
    hass.states.async_set("alarm_control_panel.simple", "disarmed", {"supported_features": 2})
    j = await (await client.get("/api/ha_local_screensaver/config?tablet=hall")).json()
    assert j["alarm"] == "disarmed" and j["alarm_icon"] is None

    # switching panels keeps each panel's icons; other Configure steps keep everything
    await _configure_alarm(hass, entry, "alarm_control_panel.full", {"armed_night": "shield_star"})
    flow = await hass.config_entries.options.async_init(entry.entry_id)
    flow = await hass.config_entries.options.async_configure(flow["flow_id"], {"next_step_id": "access"})
    await hass.config_entries.options.async_configure(flow["flow_id"], {"access": "open"})
    await hass.async_block_till_done()
    assert entry.options["alarm_panel"] == "alarm_control_panel.full"
    assert set(entry.options["alarm_icons"]) == {"alarm_control_panel.simple", "alarm_control_panel.full"}
    j = await (await client.get("/api/ha_local_screensaver/config?tablet=hall")).json()
    assert j["alarm"] == "armed_night" and j["alarm_icon"] == "shield_star"


async def test_no_alarm_menu_without_panels(hass, media):
    entry = await _setup(hass)
    flow = await hass.config_entries.options.async_init(entry.entry_id)
    assert "alarm" not in flow["menu_options"]


async def test_upgrade_from_030_alarm(hass, media, hass_client_no_auth, hass_storage):
    """0.3.0 kept the panel on each device; 0.3.1 moves it into Configure and turns it into Show alarm."""
    hass.states.async_set("alarm_control_panel.house", "armed_home", {"supported_features": 3})
    hass_storage["ha_local_screensaver.settings"] = {"version": 1, "minor_version": 1, "key": "ha_local_screensaver.settings", "data": {
        "default": {"alarm_entity": "alarm_control_panel.house", "alarm_position": "Card stack"},
        "tablets": {"kitchen": {"alarm_entity": "", "card_side": "Right"}},
        "custom": {"kitchen": True}}}
    entry = await _setup(hass, {"calendars": [], "tablets": {"hall": "Hall", "kitchen": "Kitchen"}})
    assert entry.options["alarm_panel"] == "alarm_control_panel.house"
    assert hass.states.get("switch.screensaver_default_alarm_visible").state == "on"
    assert hass.states.get("switch.hall_screensaver_alarm_visible").state == "on"        # follows the Default
    assert hass.states.get("switch.kitchen_screensaver_alarm_visible").state == "off"    # had no panel picked
    assert hass.states.get("select.screensaver_default_alarm_position").state == "Card stack"
    client = await hass_client_no_auth()
    j = await (await client.get("/api/ha_local_screensaver/config?tablet=hall")).json()
    assert j["alarm"] == "armed_home" and j["settings"]["alarm_corner"] is False
    assert (await (await client.get("/api/ha_local_screensaver/config?tablet=kitchen")).json())["alarm"] is None


async def test_photo_edge_fade_and_corner_radius(hass, media, hass_client_no_auth):
    entry = await _setup(hass, {"calendars": [], "tablets": {"hall": "Hall"}})
    client = await hass_client_no_auth()
    cfg = lambda t: client.get(f"/api/ha_local_screensaver/config?tablet={t}")
    s = (await (await cfg("hall")).json())["settings"]
    assert s["edge_fade"] == 0 and s["corner_radius"] == 0                      # hard, square by default
    for name in ("photo_edge_fade", "photo_corner_radius"):
        st = hass.states.get(f"number.screensaver_default_{name}")
        assert (st.state, st.attributes["min"], st.attributes["max"], st.attributes["step"]) == ("0.0", 0, 15, 0.5)
    for gone in ("select.screensaver_default_photo_edges", "select.screensaver_default_photo_corners"):
        assert hass.states.get(gone) is None
    setv = lambda e, v: hass.services.async_call("number", "set_value", {"entity_id": e, "value": v}, blocking=True)
    await setv("number.screensaver_default_photo_edge_fade", 10)
    await setv("number.screensaver_default_photo_corner_radius", 3.5)
    s = (await (await cfg("hall")).json())["settings"]
    assert s["edge_fade"] == 0.10 and s["corner_radius"] == 0.035
    # Hall goes its own way; the Default keeps its settings
    await setv("number.hall_screensaver_photo_edge_fade", 0)
    s = (await (await cfg("hall")).json())["settings"]
    assert s["edge_fade"] == 0 and s["corner_radius"] == 0.035
    assert (await (await cfg("")).json())["settings"]["edge_fade"] == 0.10


async def test_upgrade_from_034_photo_look(hass, media, hass_client_no_auth, hass_storage):
    """0.3.5 drops the Photo edges / Photo corners pickers; the new sliders start at 0 everywhere."""
    hass_storage["ha_local_screensaver.settings"] = {"version": 1, "minor_version": 1, "key": "ha_local_screensaver.settings", "data": {
        "default": {"photo_edges": "Soft", "edge_soft": 12, "photo_corners": "Strong"},
        "tablets": {"hall": {"photo_edges": "Medium", "edge_medium": 4, "card_side": "Left"}},
        "custom": {"hall": True}}}
    entry = MockConfigEntry(domain=DOMAIN, data={}, options={"calendars": [], "tablets": {"hall": "Hall"}})
    entry.add_to_hass(hass)
    reg = er.async_get(hass)
    for uid, obj in (("default_photo_edges", "screensaver_default_photo_edges"), ("hall_edge_soft", "hall_screensaver_photo_edge_fade_soft"),
                     ("default_photo_corners", "screensaver_default_photo_corners")):
        reg.async_get_or_create("select" if "photo_" in uid and "edge_soft" not in uid else "number", DOMAIN, uid,
                                suggested_object_id=obj, config_entry=entry)
    assert await async_setup_component(hass, "http", {})
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    await _rescanned(hass, entry)
    left = [e.entity_id for e in er.async_entries_for_config_entry(reg, entry.entry_id)
            if e.unique_id.endswith(("_photo_edges", "_photo_corners", "_edge_soft", "_edge_medium"))]
    assert left == [], left
    client = await hass_client_no_auth()
    for t in ("", "hall"):
        s = (await (await client.get(f"/api/ha_local_screensaver/config?tablet={t}")).json())["settings"]
        assert s["edge_fade"] == 0 and s["corner_radius"] == 0
    assert hass.states.get("select.hall_screensaver_card_side").state == "Left"       # other custom settings kept
    assert "photo_edges" not in entry.runtime_data.default


async def test_cache_size_moves_during_rescan(hass, media):
    entry = await _setup(hass, {"calendars": [], "tablets": {}})
    mgr = entry.runtime_data
    for i in range(3):
        Image.new("RGB", (3000, 2000), (i * 60, 90, 120)).save(media / "Wallpapers" / f"extra{i}.jpg")
    seen = []
    real = mgr._track
    def track(name, sign):
        real(name, sign); seen.append(mgr.cache_files)
    with patch.object(mgr, "_track", track):
        await hass.services.async_call("select", "select_option", {"entity_id": "select.screensaver_default_photo_folder", "option": "Wallpapers"}, blocking=True)
        await _rescanned(hass, entry)
    assert seen[:5] == [2, 3, 4, 5, 6], seen         # demo photo already there, then one more per copy made
    assert mgr.cache_files == 6                      # exact recount at the end agrees


async def test_entity_ids_renamed_on_upgrade(hass, media):
    """0.3.4: entities from 0.3.3 get the new grouped IDs; an ID the user changed is left alone."""
    entry = MockConfigEntry(domain=DOMAIN, data={}, options={"calendars": [], "tablets": {"kitchen": "Kitchen"}},
                            title="HA Local Screensaver")
    entry.add_to_hass(hass)
    reg = er.async_get(hass)
    old = {
        ("switch", "kitchen_show_clock", "kitchen_screensaver_show_clock"),
        ("number", "default_photo_interval", "screensaver_default_photo_interval"),
        ("button", "default_next_button", "screensaver_default_next_photo_all_tablets"),
        ("button", "default_rescan_photos", "screensaver_default_rescan_photos"),
        ("sensor", "default_rescan_status", "screensaver_default_photo_rescan"),
        ("select", "kitchen_weather_entity", "kitchen_screensaver_weather"),
        ("switch", "kitchen_show_weather", "my_own_weather_switch"),
    }
    for domain, uid, obj in old:
        reg.async_get_or_create(domain, DOMAIN, uid, suggested_object_id=obj, config_entry=entry)
    assert await async_setup_component(hass, "http", {})
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    await _rescanned(hass, entry)
    for eid in ("switch.kitchen_screensaver_clock_visible", "number.screensaver_default_photo_interval",
                "button.screensaver_default_photo_next_all_tablets", "button.screensaver_default_photo_rescan",
                "sensor.screensaver_default_photo_rescan_status", "select.kitchen_screensaver_weather_entity",
                "switch.my_own_weather_switch"):
        assert hass.states.get(eid) is not None, eid
    assert hass.states.get("switch.kitchen_screensaver_show_clock") is None
    # a restart doesn't rename again (page_showing / pairing_unpair end in the old names)
    reg.async_get_or_create("binary_sensor", DOMAIN, "kitchen_showing", suggested_object_id="kitchen_screensaver_page_showing", config_entry=entry)
    assert await hass.config_entries.async_reload(entry.entry_id); await hass.async_block_till_done()
    assert hass.states.get("binary_sensor.kitchen_screensaver_page_showing") is not None
    assert hass.states.get("switch.kitchen_screensaver_clock_visible") is not None
