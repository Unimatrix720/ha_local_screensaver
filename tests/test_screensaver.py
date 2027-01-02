import os, shutil
from unittest.mock import patch
import pytest
from PIL import Image
from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component
from homeassistant.helpers import entity_registry as er, device_registry as dr
from datetime import timedelta
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed

DOMAIN = "ha_local_screensaver"

@pytest.fixture
def media(tmp_path, hass):
    root = tmp_path / "media"
    (root / "Wallpapers" / "sub").mkdir(parents=True)
    Image.new("RGB", (4000, 3000), (200, 100, 50)).save(root / "Wallpapers" / "big.jpg")
    Image.new("RGB", (300, 200), (10, 100, 50)).save(root / "Wallpapers" / "sub" / "small.png")
    (root / "Wallpapers" / "notes.txt").write_text("x")
    hass.config.media_dirs = {"local": str(root)}
    (tmp_path / "config").mkdir()
    hass.config.config_dir = str(tmp_path / "config")     # 0.9.17: the copies live in <config>/.cache, one per test
    return root

async def _classic(hass, entry):
    """0.9.14: Configure opens on 'use the Studio'; its old menu is one step in (All settings)."""
    flow = await hass.config_entries.options.async_init(entry.entry_id)
    assert flow["menu_options"] == ["studio", "classic"]
    return await hass.config_entries.options.async_configure(flow["flow_id"], {"next_step_id": "classic"})


async def _setup(hass, options=None):
    assert await async_setup_component(hass, "http", {})
    entry = MockConfigEntry(domain=DOMAIN, data={}, options=options or {"calendars": [], "screensavers": {"kitchen": "Kitchen"}}, title="HA Local Screensaver")
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    await _rescanned(hass, entry)
    return entry


async def _enable_pickers(hass, entry):
    """0.8.5: each screensaver's own header / footer pickers start off; these tests use them."""
    ent_reg = er.async_get(hass)
    for e in er.async_entries_for_config_entry(ent_reg, entry.entry_id):
        if e.disabled_by and e.unique_id.endswith(("_header_file", "_footer_file")):
            ent_reg.async_update_entity(e.entity_id, disabled_by=None)
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    await _rescanned(hass, entry)
    return entry.runtime_data


async def _rescanned(hass, entry):
    """Wait for any rescan in progress (they run one at a time), then let entities update."""
    mgr = entry.runtime_data
    async with mgr._rescan_lock:
        pass
    await hass.async_block_till_done()
    async with mgr._rescan_lock:
        pass
    await hass.async_block_till_done()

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
    entry = await _setup(hass, {"calendars": ["calendar.family"], "screensavers": {"hall": "Hall"}})
    client = await hass_client_no_auth()
    r = await client.get("/api/ha_local_screensaver/agenda?tablet=hall"); j = await r.json(); print(j)
    assert r.status == 200 and len(j["events"]) == 2
    assert any(e["all_day"] for e in j["events"])
    r = await client.get("/api/ha_local_screensaver/weather?tablet=hall"); j = await r.json(); print(j)
    assert r.status == 200 and j["state"] == "partlycloudy" and j["forecast"]
    print(hass.states.get("select.ha_screensaver_screensaver_hall_weather_source").attributes["options"])


async def test_no_calendars_means_no_events(hass, media, hass_client_no_auth):
    from homeassistant.core import SupportsResponse
    called = []
    async def get_events(call):
        called.append(1); return {}
    hass.states.async_set("calendar.family", "off")
    hass.services.async_register("calendar", "get_events", get_events, supports_response=SupportsResponse.ONLY)
    await _setup(hass, {"calendars": [], "screensavers": {}})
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


async def test_photo_cache_rescan(hass, media, hass_client_no_auth):
    import io, time as _t
    entry = await _setup(hass, {"calendars": [], "screensavers": {"hall": "Hall"}})
    mgr = entry.runtime_data
    cache = __import__("pathlib").Path(hass.config.path(".cache", "ha_local_screensaver"))   # 0.9.17: not in backups
    assert mgr.cache_dir == str(cache)
    await hass.services.async_call("text", "set_value", {"entity_id": "text.ha_screensaver_default_photo_folder_path", "value": "Wallpapers"}, blocking=True)
    await _rescanned(hass, entry)
    assert ".screensaver_cache" not in hass.states.get("select.ha_screensaver_default_photo_folder").attributes["options"]
    client = await hass_client_no_auth()
    photos = lambda: client.get("/api/ha_local_screensaver/photos?tablet=hall")
    async def served(name):
        r = await client.get("/api/ha_local_screensaver/photo", params={"tablet": "hall", "p": name})
        return r.status, (await r.read() if r.status == 200 else b"")
    assert (await (await photos()).json())["photos"] == ["big.jpg", "sub/small.png"]
    st, data = await served("big.jpg")
    assert st == 200 and Image.open(io.BytesIO(data)).size == (3840, 2880)      # 4000x3000: long side down to 4K (default)
    st, data = await served("sub/small.png")
    assert st == 200 and data == (media / "Wallpapers/sub/small.png").read_bytes()  # small: served as it is (0.10.0b4: from its folder)
    assert mgr.index["Wallpapers"]["sub/small.png"].get("direct")
    assert hass.states.get("sensor.ha_screensaver_screensaver_hall_photo_count").state == "2"
    assert hass.states.get("sensor.ha_screensaver_default_photo_rescan_status").state == "Idle"
    assert (cache / "index.json").exists()

    # a new photo only appears after a rescan; replacing a small photo with a big one gets it a copy
    Image.new("RGB", (800, 600), (0, 0, 200)).save(media / "Wallpapers" / "new.jpg")
    _t.sleep(0.01)
    Image.new("RGB", (5000, 3000), (9, 9, 9)).save(media / "Wallpapers" / "sub" / "small.png")
    (media / "Wallpapers" / "big.jpg").unlink()
    assert "new.jpg" not in (await (await photos()).json())["photos"]
    st, data = await served("sub/small.png")
    # 0.10.0b4: served from its folder, so the new file shows straight away, and that folder is rescanned now
    assert data and Image.open(io.BytesIO(data)).size == (5000, 3000)
    await hass.services.async_call("button", "press", {"entity_id": "button.ha_screensaver_default_photo_rescan"}, blocking=True)
    await _rescanned(hass, entry)
    assert (await (await photos()).json())["photos"] == ["new.jpg", "sub/small.png"]
    st, data = await served("sub/small.png")
    assert Image.open(io.BytesIO(data)).size == (3840, 2304)                 # the new, bigger file, resized
    assert (await served("big.jpg"))[0] == 404                                 # deleted photo gone
    files = sorted(f.name for f in cache.iterdir() if f.name != "index.json" and not f.name.startswith("logo_"))
    assert len(files) == 1, files                  # only folders in use are kept (new.jpg fits: served from its folder)

    # folder gone (NAS offline): the tablets keep getting the copies. 0.10.0b4: a photo served from its own folder
    # can't be while the folder is away (real network shares always get copies, so this only happens on the box)
    (media / "Wallpapers").rename(media / "Wallpapers_away")
    await hass.services.async_call("button", "press", {"entity_id": "button.ha_screensaver_default_photo_rescan"}, blocking=True)
    await _rescanned(hass, entry)
    assert (await (await photos()).json())["photos"] == ["new.jpg", "sub/small.png"]
    assert (await served("sub/small.png"))[0] == 200 and (await served("new.jpg"))[0] == 404
    (media / "Wallpapers_away").rename(media / "Wallpapers")

    # Configure -> Photo size 1080p: copies are rebuilt smaller, old ones removed
    flow = await _classic(hass, entry)
    assert "photos" in flow["menu_options"]
    flow = await hass.config_entries.options.async_configure(flow["flow_id"], {"next_step_id": "photos"})
    flow = await hass.config_entries.options.async_configure(flow["flow_id"], {"photo_size": "1080p"})
    await hass.async_block_till_done()
    await _rescanned(hass, entry)
    st, data = await served("sub/small.png")
    assert Image.open(io.BytesIO(data)).size == (1920, 1152)                 # 1080p = 1920 px long side
    assert len([f for f in cache.iterdir() if f.name != "index.json" and not f.name.startswith("logo_")]) == 1   # (new.jpg fits)

    # Rebuild photo cache: everything deleted and made again; originals untouched
    mgr = entry.runtime_data
    before = {f.name for f in cache.iterdir()}
    await hass.services.async_call("button", "press", {"entity_id": "button.ha_screensaver_default_photo_cache_rebuild"}, blocking=True)
    await _rescanned(hass, entry)
    assert {f.name for f in cache.iterdir()} == before                         # same names (same files, same size)
    assert (media / "Wallpapers" / "new.jpg").exists()
    assert hass.states.get("sensor.ha_screensaver_default_photo_cache_size").attributes["cached_photos"] == 1   # (0.10.0b4: new.jpg fits: no copy)


async def test_rescan_retries_when_folder_missing(hass, media):
    """At startup a missing folder (NAS not mounted yet) is retried instead of giving up."""
    import asyncio
    from custom_components.ha_local_screensaver import manager as m
    hass_storage_default = {"photo_folder": "Wallpapers"}
    (media / "Wallpapers").rename(media / "later")
    with patch.object(m, "STARTUP_RETRIES", (0.05, 0.05, 0.05)):
        assert await async_setup_component(hass, "http", {})
        entry = MockConfigEntry(domain=DOMAIN, data={}, options={"calendars": [], "screensavers": {}})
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
    entry = await _setup(hass, {"calendars": ["calendar.family"], "screensavers": {}})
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


async def _configure_alarm(hass, entry, panel, icons=None):
    flow = await _classic(hass, entry)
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
    entry = await _setup(hass, {"calendars": [], "screensavers": {"hall": "Hall", "kitchen": "Kitchen"}})
    client = await hass_client_no_auth()
    get = lambda t: client.get(f"/api/ha_local_screensaver/config?tablet={t}")
    # no panel set: no alarm options on any device, nothing on the page
    for dev in ("ha_screensaver_default", "ha_screensaver_screensaver_hall"):
        assert "Alarm" not in hass.states.get(f"select.{dev}_bottom_left_1").attributes["options"]
        assert hass.states.get(f"select.{dev}_bottom_left_1").state == "None"
        assert hass.states.get(f"select.{dev}_alarm_panel") is None
    j = await (await get("hall")).json()
    assert j["alarm"] is None and j["settings"]["alarm"] is False
    # set the panel in Configure -> Alarm: Show alarm (on) + Alarm position appear everywhere
    await _configure_alarm(hass, entry, "alarm_control_panel.house")
    assert entry.options["alarm_panel"] == "alarm_control_panel.house"
    for dev in ("ha_screensaver_default", "ha_screensaver_screensaver_hall", "ha_screensaver_screensaver_kitchen"):
        assert hass.states.get(f"select.{dev}_bottom_left_1").state == "Alarm"
        assert hass.states.get(f"sensor.{dev}_card_layout").attributes["alarm"] == "Bottom left 1"
    j = await (await get("hall")).json()
    assert j["alarm"] == "armed_away" and j["settings"]["alarm"] is True and j["settings"]["alarm_corner"] == "left"
    hass.states.async_set("alarm_control_panel.house", "disarmed", {"supported_features": 3})
    assert (await (await get("kitchen")).json())["alarm"] == "disarmed"
    # Kitchen hides it (goes custom); Hall keeps following the Default
    await hass.services.async_call("select", "select_option", {"entity_id": "select.ha_screensaver_screensaver_kitchen_bottom_left_1", "option": "None"}, blocking=True)
    await hass.async_block_till_done()
    assert entry.runtime_data.overrides("kitchen") == {"alarm_position": "Not shown"}
    assert (await (await get("kitchen")).json())["alarm"] is None
    assert (await (await get("hall")).json())["alarm"] == "disarmed"
    # Card stack on the Default device
    await hass.services.async_call("select", "select_option", {"entity_id": "select.ha_screensaver_default_card_4", "option": "Alarm"}, blocking=True)
    assert (await (await get("hall")).json())["settings"]["alarm_corner"] == ""
    # panel removed from HA: grey "unavailable" instead of disappearing
    hass.states.async_remove("alarm_control_panel.house")
    assert (await (await get("hall")).json())["alarm"] == "unavailable"
    # clearing the panel in Configure removes the alarm options again, with no leftovers
    await _configure_alarm(hass, entry, None)
    assert not entry.options["alarm_panel"]
    ent_reg = er.async_get(hass)
    left = [e.entity_id for e in er.async_entries_for_config_entry(ent_reg, entry.entry_id) if "alarm" in e.entity_id
            and not e.entity_id.split(".")[1].startswith(("ha_screensaver_management_", "ha_screensaver_dashboard_"))]   # 0.6.0: always there
    assert left == [], left
    assert (await (await get("hall")).json())["alarm"] is None


async def test_alarm_icon_picker(hass, media, hass_client_no_auth):
    # "simple" only supports Away (bit 2); "full" supports Home, Away, Night, Custom, Vacation (1+2+4+16+32)
    hass.states.async_set("alarm_control_panel.simple", "armed_away", {"supported_features": 2, "friendly_name": "Simple"})
    hass.states.async_set("alarm_control_panel.full", "armed_night", {"supported_features": 55, "friendly_name": "Full"})
    entry = await _setup(hass, {"calendars": [], "screensavers": {"hall": "Hall"}})
    client = await hass_client_no_auth()

    async def modes_form(panel):
        flow = await _classic(hass, entry)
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
    flow = await _classic(hass, entry)
    flow = await hass.config_entries.options.async_configure(flow["flow_id"], {"next_step_id": "access"})
    await hass.config_entries.options.async_configure(flow["flow_id"], {"access": "open"})
    await hass.async_block_till_done()
    assert entry.options["alarm_panel"] == "alarm_control_panel.full"
    assert set(entry.options["alarm_icons"]) == {"alarm_control_panel.simple", "alarm_control_panel.full"}
    j = await (await client.get("/api/ha_local_screensaver/config?tablet=hall")).json()
    assert j["alarm"] == "armed_night" and j["alarm_icon"] == "shield_star"


async def test_no_alarm_menu_without_panels(hass, media):
    entry = await _setup(hass)
    flow = await _classic(hass, entry)
    assert "alarm" not in flow["menu_options"]


async def test_photo_edge_fade_and_corner_radius(hass, media, hass_client_no_auth):
    entry = await _setup(hass, {"calendars": [], "screensavers": {"hall": "Hall"}})
    client = await hass_client_no_auth()
    cfg = lambda t: client.get(f"/api/ha_local_screensaver/config?tablet={t}")
    s = (await (await cfg("hall")).json())["settings"]
    assert s["edge_fade"] == 0.02 and s["corner_radius"] == 0.035               # new defaults: 2 % fade, 3.5 % corners
    for name, val in (("photo_edge_fade", "2.0"), ("photo_corner_radius", "3.5")):
        st = hass.states.get(f"number.ha_screensaver_default_{name}")
        assert (st.state, st.attributes["min"], st.attributes["max"], st.attributes["step"]) == (val, 0, 15, 0.5)
    for gone in ("select.ha_screensaver_default_photo_edges", "select.ha_screensaver_default_photo_corners"):
        assert hass.states.get(gone) is None
    setv = lambda e, v: hass.services.async_call("number", "set_value", {"entity_id": e, "value": v}, blocking=True)
    await setv("number.ha_screensaver_default_photo_edge_fade", 10)
    await setv("number.ha_screensaver_default_photo_corner_radius", 3.5)
    s = (await (await cfg("hall")).json())["settings"]
    assert s["edge_fade"] == 0.10 and s["corner_radius"] == 0.035
    # Hall goes its own way; the Default keeps its settings
    await setv("number.ha_screensaver_screensaver_hall_photo_edge_fade", 0)
    s = (await (await cfg("hall")).json())["settings"]
    assert s["edge_fade"] == 0 and s["corner_radius"] == 0.035
    assert (await (await cfg("")).json())["settings"]["edge_fade"] == 0.10


async def test_cache_size_moves_during_rescan(hass, media):
    entry = await _setup(hass, {"calendars": [], "screensavers": {}})
    mgr = entry.runtime_data
    for i in range(3):
        Image.new("RGB", (5000, 2000), (i * 60, 90, 120)).save(media / "Wallpapers" / f"extra{i}.jpg")   # (bigger than 4K: copies)
    seen = []
    real = mgr._track
    def track(name, sign):
        real(name, sign); seen.append(mgr.cache_files)
    with patch.object(mgr, "_track", track):
        await hass.services.async_call("text", "set_value", {"entity_id": "text.ha_screensaver_default_photo_folder_path", "value": "Wallpapers"}, blocking=True)
        await _rescanned(hass, entry)
    # 0.10.0b4: photos that already fit are served from their folder, so only the big ones count: one more per copy
    assert seen[:4] == [1, 2, 3, 4], seen
    assert mgr.cache_files == 4 and mgr.direct_files >= 1   # exact recount at the end agrees




# ---------------------------------------------------------------- 0.4.0 ----------------------------------------------------------------
import hashlib, io
from homeassistant.helpers import issue_registry as ir

st = lambda hass, eid: hass.states.get(eid)


async def _call(hass, domain, service, eid, **data):
    await hass.services.async_call(domain, service, {"entity_id": eid, **data}, blocking=True)
    await hass.async_block_till_done()


async def test_config_flow(hass, media):
    assert await async_setup_component(hass, "http", {})
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    assert result["type"] == "form"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"install_name": " Plot AV Office ", "calendars": []})
    assert result["type"] == "create_entry"
    assert result["options"]["install_name"] == "Plot AV Office" and result["options"]["screensavers"] == {}
    await hass.async_block_till_done()
    assert st(hass, "select.ha_screensaver_default_card_side").state == "Right"


async def test_device_names_and_per_setting_following(hass, media, hass_client_no_auth):
    entry = await _setup(hass, {"calendars": [], "screensavers": {"kitchen": "Kitchen"}, "install_name": "Unimatrix"})
    names = sorted(d.name for d in dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id))
    assert names == ["Dashboard Management Unimatrix", "Default Screensaver Unimatrix", "Message Templates Unimatrix",
                     "Screensaver Editor Unimatrix", "Screensaver Kitchen", "Screensaver Management Unimatrix"]
    D, K = "ha_screensaver_default", "ha_screensaver_screensaver_kitchen"
    assert st(hass, f"switch.{K}_custom_settings") is None                      # gone in 0.4.0
    resets = lambda: sorted(e for e in hass.states.async_entity_ids("button") if e.endswith("_reset") or "reset_all" in e)
    assert resets() == []                                                       # nothing changed: no reset buttons
    # Default change: Kitchen follows
    await _call(hass, "select", "select_option", f"select.{D}_card_side", option="Left")
    assert st(hass, f"select.{K}_card_side").state == "Left"
    # change one setting on Kitchen: only that one is its own
    await _call(hass, "select", "select_option", f"select.{K}_weather_style", option="Forecast")
    assert entry.runtime_data.overrides("kitchen") == {"weather_card": "Forecast"}
    assert resets() == [f"button.{K}_reset_all_to_default", f"button.{K}_weather_style_reset"]
    await _call(hass, "select", "select_option", f"select.{D}_card_side", option="Right")
    assert st(hass, f"select.{K}_card_side").state == "Right"                   # everything else still follows
    assert st(hass, f"select.{D}_weather_style").state == "Current and forecast"
    # setting it back to the Default's value just follows again
    await _call(hass, "number", "set_value", f"number.{K}_photo_interval", value=90)
    await _call(hass, "number", "set_value", f"number.{K}_photo_interval", value=60)
    assert "photo_interval" not in entry.runtime_data.overrides("kitchen")
    # reset one, then reset all
    await _call(hass, "number", "set_value", f"number.{K}_card_width", value=40)
    assert f"button.{K}_card_width_reset" in resets()
    await _call(hass, "button", "press", f"button.{K}_weather_style_reset")
    assert st(hass, f"select.{K}_weather_style").state == "Current and forecast"
    assert resets() == [f"button.{K}_card_width_reset", f"button.{K}_reset_all_to_default"]
    await _call(hass, "button", "press", f"button.{K}_reset_all_to_default")
    assert resets() == [] and entry.runtime_data.overrides("kitchen") == {}
    assert not [e for e in er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id) if "reset" in e.entity_id and "editor" not in e.entity_id]
    # the reset action, for automations
    await _call(hass, "number", "set_value", f"number.{K}_card_width", value=44)
    dev = dr.async_get(hass).async_get_device(identifiers={(DOMAIN, "kitchen")})
    await hass.services.async_call(DOMAIN, "reset", {"device_id": dev.id, "setting": "card_width"}, blocking=True)
    await hass.async_block_till_done()
    assert st(hass, f"number.{K}_card_width").state == "32.0" and resets() == []
    # Open mode: the address picks the screensaver; Page showing lives on the screensaver device
    client = await hass_client_no_auth()
    r = await client.get("/ha_local_screensaver/?screensaver=kitchen")
    assert r.status == 200 and "PAGE_VERSION" in await r.text()
    j = await (await client.get("/api/ha_local_screensaver/config?screensaver=kitchen")).json()
    assert j["screensaver"] == "kitchen"
    await hass.async_block_till_done()
    assert st(hass, f"binary_sensor.{K}_page_showing").state == "on"
    await client.post("/api/ha_local_screensaver/bye?screensaver=kitchen"); await hass.async_block_till_done()
    assert st(hass, f"binary_sensor.{K}_page_showing").state == "off"
    # Photo next: the Default's acts everywhere, Kitchen's only on Kitchen
    await _call(hass, "button", "press", f"button.{D}_photo_next_all_devices")
    await _call(hass, "button", "press", f"button.{K}_photo_next")
    assert (await (await client.get("/api/ha_local_screensaver/config?tablet=kitchen")).json())["next"] == 2
    assert (await (await client.get("/api/ha_local_screensaver/config")).json())["next"] == 1
    # Configure: add / remove screensaver
    flow = await _classic(hass, entry)
    assert flow["menu_options"][:7] == ["install_name", "calendars", "screensaver_calendars", "photos", "photo_library",
                                        "access", "add_screensaver"]
    flow = await hass.config_entries.options.async_configure(flow["flow_id"], {"next_step_id": "add_screensaver"})
    flow = await hass.config_entries.options.async_configure(flow["flow_id"], {"name": "Breakout 1"})
    await hass.async_block_till_done()
    assert st(hass, "select.ha_screensaver_screensaver_breakout_1_card_side") is not None
    flow = await _classic(hass, entry)
    flow = await hass.config_entries.options.async_configure(flow["flow_id"], {"next_step_id": "remove_screensaver"})
    await hass.config_entries.options.async_configure(flow["flow_id"], {"screensaver": "breakout_1"})
    await hass.async_block_till_done()
    devs = dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)
    assert all((DOMAIN, "breakout_1") not in d.identifiers for d in devs)
    # Install name changes the Default's device name
    flow = await _classic(hass, entry)
    flow = await hass.config_entries.options.async_configure(flow["flow_id"], {"next_step_id": "install_name"})
    await hass.config_entries.options.async_configure(flow["flow_id"], {"install_name": ""})
    await hass.async_block_till_done()
    assert dr.async_get(hass).async_get_device(identifiers={(DOMAIN, "default")}).name == "Default Screensaver"


async def test_controls_button(hass, media, hass_client_no_auth):
    entry = await _setup(hass, {"calendars": [], "screensavers": {"gallery_1": "Gallery 1"}})
    client = await hass_client_no_auth()
    cfg = lambda q="": client.get(f"/api/ha_local_screensaver/config{q}")
    G, D = "ha_screensaver_screensaver_gallery_1", "ha_screensaver_default"
    s = (await (await cfg("?screensaver=gallery_1")).json())["settings"]
    assert s["controls"] is False and s["controls_text"] == "Gallery 1 Controls"
    assert (await (await cfg()).json())["settings"]["controls_text"] == "Room Controls"
    assert st(hass, f"text.{G}_controls_text").state == "" and st(hass, f"sensor.{G}_card_layout").attributes["controls"] == "Not shown"
    # on for everyone from the Default (bottom corner); card stack only on Gallery 1
    await _call(hass, "select", "select_option", f"select.{D}_bottom_left_1", option="Room Controls")
    await _call(hass, "select", "select_option", f"select.{G}_card_4", option="Room Controls")
    s = (await (await cfg("?screensaver=gallery_1")).json())["settings"]
    assert s["controls"] is True and s["controls_corner"] == ""
    assert (await (await cfg()).json())["settings"]["controls_corner"] == "left"
    # own text; the Default's text only labels the Default
    await _call(hass, "text", "set_value", f"text.{G}_controls_text", value="Gallery Controls")
    await _call(hass, "text", "set_value", f"text.{D}_controls_text", value="Lobby Controls")
    assert (await (await cfg("?screensaver=gallery_1")).json())["settings"]["controls_text"] == "Gallery Controls"
    assert (await (await cfg()).json())["settings"]["controls_text"] == "Lobby Controls"
    assert st(hass, f"button.{G}_controls_text_reset") is not None
    await _call(hass, "text", "set_value", f"text.{G}_controls_text", value="")   # cleared: automatic again
    assert (await (await cfg("?screensaver=gallery_1")).json())["settings"]["controls_text"] == "Gallery 1 Controls"
    assert st(hass, f"button.{G}_controls_text_reset") is None
    # the alarm keeps its own position
    hass.states.async_set("alarm_control_panel.house", "armed_away", {"supported_features": 3})
    await _configure_alarm(hass, entry, "alarm_control_panel.house")
    s = (await (await cfg("?screensaver=gallery_1")).json())["settings"]
    assert s["alarm_corner"] == "left" and s["controls_corner"] == ""


async def test_per_screensaver_calendars(hass, media, hass_client_no_auth):
    from homeassistant.core import SupportsResponse
    from homeassistant.util import dt as dt_util
    now = dt_util.now().isoformat()
    for cal in ("family", "gallery", "lobby"):
        hass.states.async_set(f"calendar.{cal}", "off", {"friendly_name": cal.title()})
    async def get_events(call):
        ids = [call.data["entity_id"]] if isinstance(call.data["entity_id"], str) else call.data["entity_id"]
        return {e: {"events": [{"summary": e, "start": now, "end": now}]} for e in ids}
    hass.services.async_register("calendar", "get_events", get_events, supports_response=SupportsResponse.ONLY)
    entry = await _setup(hass, {"calendars": ["calendar.family", "calendar.gallery"], "screensavers": {"gallery": "Gallery"}})
    G, D = "ha_screensaver_screensaver_gallery", "ha_screensaver_default"
    mgr = entry.runtime_data
    for dev in (G, D):                                                         # picked calendars start on the Default
        assert st(hass, f"sensor.{dev}_calendars_shown").attributes["calendars"] == ["Family", "Gallery"]
    assert st(hass, f"sensor.{G}_calendars_shown").attributes["follows_default"] is True
    assert st(hass, f"switch.{G}_calendar_family") is None                     # no switch per calendar (0.5.8)
    assert st(hass, f"select.{G}_calendar_show_add").attributes["options"] == ["Pick to add"]
    client = await hass_client_no_auth()
    agenda = lambda q: client.get(f"/api/ha_local_screensaver/agenda{q}")
    # Gallery shows only its own calendar: first on its list = first color
    await _call(hass, "select", "select_option", f"select.{G}_calendar_show_remove", option="Family")
    assert st(hass, f"select.{G}_calendar_show_remove").state == "Pick to remove"
    j = await (await agenda("?screensaver=gallery")).json()
    assert [(e["title"], e["cal"]) for e in j["events"]] == [("calendar.gallery", 0)]
    assert len((await (await agenda("")).json())["events"]) == 2
    assert st(hass, f"button.{G}_calendars_reset") is not None
    await _call(hass, "select", "select_option", f"select.{G}_calendar_show_add", option="Family")   # added at the end
    assert mgr.calendars_for("gallery") == ["calendar.gallery", "calendar.family"]
    # a calendar added in Configure: not on the Default (it already shows some), not on Gallery
    flow = await _classic(hass, entry)
    flow = await hass.config_entries.options.async_configure(flow["flow_id"], {"next_step_id": "calendars"})
    await hass.config_entries.options.async_configure(
        flow["flow_id"], {"calendars": ["calendar.family", "calendar.gallery", "calendar.lobby"]})
    await hass.async_block_till_done()
    mgr = entry.runtime_data
    assert mgr.calendars_for("default") == ["calendar.family", "calendar.gallery"]
    assert "Lobby" in st(hass, f"select.{G}_calendar_show_add").attributes["options"]
    # Configure > Screensaver calendars: a multi-pick, in color order
    flow = await _classic(hass, entry)
    flow = await hass.config_entries.options.async_configure(flow["flow_id"], {"next_step_id": "screensaver_calendars"})
    flow = await hass.config_entries.options.async_configure(flow["flow_id"], {"screensaver": "gallery"})
    assert flow["step_id"] == "screensaver_calendars_pick"
    await hass.config_entries.options.async_configure(flow["flow_id"], {"calendars": ["calendar.lobby", "calendar.gallery"]})
    await hass.async_block_till_done()
    mgr = entry.runtime_data
    assert mgr.calendars_for("gallery") == ["calendar.lobby", "calendar.gallery"]
    # Set calendars action (for automations)
    dev = next(d for d in dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)
               if (DOMAIN, "gallery") in d.identifiers)
    await hass.services.async_call(DOMAIN, "set_calendars", {"device_id": dev.id, "calendars": [
        "calendar.family", "calendar.nope"]}, blocking=True)
    assert mgr.calendars_for("gallery") == ["calendar.family"]
    # removed in Configure: it drops out everywhere
    flow = await _classic(hass, entry)
    flow = await hass.config_entries.options.async_configure(flow["flow_id"], {"next_step_id": "calendars"})
    await hass.config_entries.options.async_configure(flow["flow_id"], {"calendars": ["calendar.gallery", "calendar.lobby"]})
    await hass.async_block_till_done()
    assert (await (await agenda("?screensaver=gallery")).json())["events"] == []      # nothing left: Nothing scheduled
    await _call(hass, "button", "press", f"button.{G}_calendars_reset")
    assert entry.runtime_data.calendars_for("gallery") == ["calendar.gallery"]


async def test_add_rooms_from_calendars(hass, media):
    """Configure > Add rooms from calendars: one screensaver per calendar (Now and next, its own calendar), added to
    the pool without landing on the Default; a name already used is skipped."""
    for cal, name in (("calendar.room_101", "Room 101"), ("calendar.room_102", "Room 102"), ("calendar.lobby", "Lobby")):
        hass.states.async_set(cal, "off", {"friendly_name": name})
    entry = await _setup(hass, {"calendars": ["calendar.lobby"], "screensavers": {"lobby": "Lobby"}})
    flow = await _classic(hass, entry)
    assert "add_rooms" in flow["menu_options"] and "screensaver_calendars" in flow["menu_options"]
    flow = await hass.config_entries.options.async_configure(flow["flow_id"], {"next_step_id": "add_rooms"})
    flow = await hass.config_entries.options.async_configure(flow["flow_id"], {"calendars": [
        "calendar.room_101", "calendar.room_102", "calendar.lobby"]})
    assert flow["step_id"] == "add_rooms_done" and "Lobby" in flow["description_placeholders"]["skipped"]
    await hass.config_entries.options.async_configure(flow["flow_id"], {})
    await hass.async_block_till_done()
    mgr = entry.runtime_data
    assert mgr.screensavers == {"lobby": "Lobby", "room_101": "Room 101", "room_102": "Room 102"}
    assert mgr.calendars_for("room_101") == ["calendar.room_101"]
    assert mgr.get("room_102", "calendar_style") == "Now and next"
    assert mgr.calendars_for("default") == ["calendar.lobby"]                  # rooms stay off the Default
    assert st(hass, "sensor.ha_screensaver_screensaver_room_101_calendars_shown").state == "1"


async def test_weather_picked_and_repair(hass, media):
    issues = lambda: {i.issue_id: i.translation_key for i in ir.async_get(hass).issues.values() if i.domain == DOMAIN
                      and i.issue_id not in ("dashboard_failed", "dashboard_retiring")}   # (no dashboards loaded in tests)
    entry = await _setup(hass, {"calendars": [], "screensavers": {"lobby": "Lobby"}})
    mgr = entry.runtime_data
    await mgr.async_check_weather()
    assert issues() == {"weather": "no_weather"}
    msg = ir.async_get(hass).async_get_issue(DOMAIN, "weather").translation_placeholders["screensavers"]
    assert msg == "Default Screensaver, Screensaver Lobby"
    hass.states.async_set("weather.forecast_home", "sunny", {"temperature": 50})     # Met.no from onboarding
    await mgr.async_check_weather(); await hass.async_block_till_done()
    assert st(hass, "select.ha_screensaver_default_weather_source").state == "weather.forecast_home"
    assert issues() == {}
    # a second weather with nothing picked: ask to pick one
    hass.states.async_set("weather.accuweather", "cloudy", {"temperature": 40})
    await _call(hass, "select", "select_option", "select.ha_screensaver_default_weather_source", option="Not picked")
    await mgr.async_check_weather()
    assert issues() == {"weather": "pick_weather"}
    assert st(hass, "select.ha_screensaver_default_weather_source").state == "Not picked"
    # Weather card off everywhere: no repair needed ...
    await _call(hass, "select", "select_option", "select.ha_screensaver_default_card_1", option="None")
    await mgr.async_check_weather()
    assert issues() == {}
    # ... unless clock weather is on (it needs the weather too)
    await _call(hass, "switch", "turn_on", "switch.ha_screensaver_screensaver_lobby_clock_weather")
    await mgr.async_check_weather()
    assert issues() == {"weather": "pick_weather"}
    assert ir.async_get(hass).async_get_issue(DOMAIN, "weather").translation_placeholders["screensavers"] == "Screensaver Lobby"
    await _call(hass, "switch", "turn_off", "switch.ha_screensaver_screensaver_lobby_clock_weather")
    await _call(hass, "select", "select_option", "select.ha_screensaver_default_card_1", option="Weather")
    await _call(hass, "select", "select_option", "select.ha_screensaver_default_weather_source", option="weather.accuweather")
    await mgr.async_check_weather()
    assert issues() == {}
    # the picked one removed: repair again
    hass.states.async_remove("weather.accuweather")
    await mgr.async_check_weather()
    assert issues() == {"weather": "no_weather"}


async def _pair(hass, entry, client, name, screensaver, fully=True):
    req = await (await client.post("/api/ha_local_screensaver/pair/start")).json()
    flow = await _classic(hass, entry)
    assert "pair_tablet" in flow["menu_options"]
    flow = await hass.config_entries.options.async_configure(flow["flow_id"], {"next_step_id": "pair_tablet"})
    flow = await hass.config_entries.options.async_configure(
        flow["flow_id"], {"code": req["code"][:3] + " " + req["code"][3:], "name": name, "screensaver": screensaver})
    assert flow["type"] == "abort" and flow["reason"] == "paired", flow
    await hass.async_block_till_done()
    r = await client.get("/api/ha_local_screensaver/pair/status", params={"id": req["id"]})
    assert (await r.json())["state"] == "paired"
    if fully:          # 0.9.14 leaves Uses Fully Kiosk off when no Fully device is at its address yet; these tests add one
        for t in entry.runtime_data.tablets.values():
            t.pop("no_fully", None)
    return r


async def test_pairing_tablets_pick_screensaver(hass, media, hass_client_no_auth):
    entry = await _setup(hass, {"calendars": [], "screensavers": {"gallery_1": "Gallery 1", "lobby": "Lobby"},
                                "access": "pairing", "install_name": "Venue"})
    client = await hass_client_no_auth()
    assert (await client.get("/ha_local_screensaver/")).status == 200                # the page itself loads
    r = await client.get("/api/ha_local_screensaver/config")
    assert r.status == 401 and (await r.json())["reason"] == "unpaired"
    for ep in ("photos", "agenda", "weather"):
        assert (await client.get(f"/api/ha_local_screensaver/{ep}")).status == 401
    # wrong code, then a name already used, keep the form filled in
    req = await (await client.post("/api/ha_local_screensaver/pair/start")).json()
    assert set(req) == {"id", "code"}
    flow = await _classic(hass, entry)
    flow = await hass.config_entries.options.async_configure(flow["flow_id"], {"next_step_id": "pair_tablet"})
    assert "a screen at 127.0.0.1" in flow["description_placeholders"]["waiting"]
    bad = "000000" if req["code"] != "000000" else "111111"
    flow = await hass.config_entries.options.async_configure(flow["flow_id"], {"code": bad, "name": "Door A", "screensaver": "lobby"})
    assert flow["errors"] == {"code": "bad_code"}
    # pair: name + screensaver
    r = await _pair(hass, entry, client, "Gallery 1 Door A", "gallery_1")
    cookie = r.cookies.get("hals_t_gallery_1_door_a"); assert cookie and cookie["httponly"]
    T = "ha_screensaver_device_gallery_1_door_a"
    names = sorted(d.name for d in dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id))
    assert names == ["Dashboard Management Venue", "Default Screensaver Venue", "Device Gallery 1 Door A",
                     "Message Templates Venue", "Screensaver Editor Venue",
                     "Screensaver Gallery 1", "Screensaver Lobby", "Screensaver Management Venue"]
    assert st(hass, f"select.{T}_assigned_screensaver").state == "Gallery 1"
    assert st(hass, f"select.{T}_assigned_screensaver").attributes["options"] == ["Default", "Gallery 1", "Lobby"]
    assert st(hass, f"binary_sensor.{T}_paired").state == "on"
    assert st(hass, "binary_sensor.ha_screensaver_screensaver_gallery_1_page_showing") is None     # lives on the tablet now
    j = await (await client.get("/api/ha_local_screensaver/config")).json()
    assert j["screensaver"] == "gallery_1" and j["settings"]["controls_text"] == "Gallery 1 Controls"
    await hass.async_block_till_done()
    assert st(hass, f"binary_sensor.{T}_page_showing").state == "on"
    # the address can't move a paired tablet: HA picks its screensaver
    assert (await (await client.get("/api/ha_local_screensaver/config?screensaver=lobby")).json())["screensaver"] == "gallery_1"
    await _call(hass, "select", "select_option", f"select.{T}_assigned_screensaver", option="Lobby")
    assert (await (await client.get("/api/ha_local_screensaver/config")).json())["screensaver"] == "lobby"
    # buttons on the tablet act on that tablet
    await _call(hass, "button", "press", f"button.{T}_page_reload")
    assert (await (await client.get("/api/ha_local_screensaver/config")).json())["reload"] == 1
    # paired through a reload; a wrong cookie doesn't work
    assert await hass.config_entries.async_reload(entry.entry_id); await hass.async_block_till_done()
    assert (await client.get("/api/ha_local_screensaver/config")).status == 200
    # removing its screensaver: the tablet shows the Default
    flow = await _classic(hass, entry)
    flow = await hass.config_entries.options.async_configure(flow["flow_id"], {"next_step_id": "remove_screensaver"})
    await hass.config_entries.options.async_configure(flow["flow_id"], {"screensaver": "lobby"})
    await hass.async_block_till_done()
    assert (await (await client.get("/api/ha_local_screensaver/config")).json())["screensaver"] == "default"
    assert st(hass, f"select.{T}_assigned_screensaver").state == "Default"
    # Pairing unpair: revoked at once and its device goes away
    await _call(hass, "button", "press", f"button.{T}_pairing_unpair")
    await hass.async_block_till_done()
    assert (await client.get("/api/ha_local_screensaver/config")).status == 401
    assert all(not d.name.startswith("Tablet") for d in dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id))


async def test_pairing_too_many_tries(hass, media):
    entry = await _setup(hass, {"calendars": [], "screensavers": {}, "access": "pairing"})
    flow = await _classic(hass, entry)
    flow = await hass.config_entries.options.async_configure(flow["flow_id"], {"next_step_id": "pair_tablet"})
    for _ in range(5):
        flow = await hass.config_entries.options.async_configure(flow["flow_id"], {"code": "123456", "name": "X", "screensaver": "default"})
    assert flow["type"] == "abort" and flow["reason"] == "too_many_tries"


async def test_pairing_requests_per_address(hass, media):
    from custom_components.ha_local_screensaver import manager as m
    entry = await _setup(hass, {"calendars": [], "screensavers": {}, "access": "pairing"})
    mgr = entry.runtime_data
    real = mgr.pair_start("192.168.1.20")
    other = mgr.pair_start("192.168.1.66")
    assert {r["code"] for r in mgr.pending_list()} == {real["code"], other["code"]}
    again = mgr.pair_start("192.168.1.20")                    # same device asks again: replaces its own
    assert real["id"] not in mgr.pending and again["id"] in mgr.pending
    clock = [1000.0]
    with patch.object(m.time, "monotonic", lambda: clock[0]):
        mgr.pending[again["id"]]["expires"] = clock[0] + m.PAIR_CODE_GRACE
        for _ in range(10):
            clock[0] += 60
            assert mgr.pair_collect(again["id"])[0] == "waiting"
        clock[0] += m.PAIR_CODE_GRACE + 1
        assert mgr.pair_collect(again["id"])[0] == "expired"
    mgr.pending.clear()
    first = mgr.pair_start("10.0.0.1")
    for i in range(2, 12):
        mgr.pair_start(f"10.0.0.{i}")
    assert len(mgr.pending) == m.PAIR_MAX_PENDING and first["id"] not in mgr.pending
    await _call(hass, "button", "press", "button.ha_screensaver_default_pairing_clear_requests")
    assert mgr.pending_list() == []


async def test_upgrade_from_036(hass, media, hass_client_no_auth, hass_storage):
    """0.3.x tablets become screensavers; Custom tablets keep only what differs; paired ones become tablet
    devices (same cookie); manual device names are cleared and entity IDs follow the new names."""
    secret = "s3cret"
    old_default = {"card_side": "Right", "photo_interval": 10, "show_weather": True, "card_width": 32}
    hass_storage["ha_local_screensaver.settings"] = {"version": 1, "minor_version": 1, "key": "ha_local_screensaver.settings",
        "data": {"default": old_default,
                 "tablets": {"hall": {**old_default, "card_side": "Left"}, "kitchen": {**old_default, "card_width": 40}},
                 "custom": {"hall": True, "kitchen": False}}}
    hass_storage["ha_local_screensaver.pairing"] = {"version": 1, "minor_version": 1, "key": "ha_local_screensaver.pairing",
        "data": {"hall": {"hash": hashlib.sha256(secret.encode()).hexdigest(), "paired_at": "2026-12-01T00:00:00", "ip": "10.0.0.5"}}}
    hass.states.async_set("calendar.family", "off", {"friendly_name": "Family"})
    entry = MockConfigEntry(domain=DOMAIN, data={}, title="HA Local Screensaver",
                            options={"calendars": ["calendar.family"], "tablets": {"hall": "Hall", "kitchen": "Kitchen"},
                                     "access": "pairing", "photo_size": "1440p"})
    entry.add_to_hass(hass)
    dev_reg, ent_reg = dr.async_get(hass), er.async_get(hass)
    for key, name in (("default", "Screensaver Default"), ("hall", "Hall Screensaver"), ("kitchen", "Kitchen Screensaver")):
        dev = dev_reg.async_get_or_create(config_entry_id=entry.entry_id, identifiers={(DOMAIN, key)}, name=name)
        if key == "default":
            dev_reg.async_update_device(dev.id, name_by_user="Screensaver Unimatrix")
        obj = "screensaver_unimatrix" if key == "default" else f"{key}_screensaver"
        ent_reg.async_get_or_create("select", DOMAIN, f"{key}_card_side", suggested_object_id=f"{obj}_card_side",
                                    config_entry=entry, device_id=dev.id)
        if key != "default":
            ent_reg.async_get_or_create("switch", DOMAIN, f"{key}_custom", suggested_object_id=f"{obj}_custom_settings",
                                        config_entry=entry, device_id=dev.id)
    assert await async_setup_component(hass, "http", {})
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    await _rescanned(hass, entry)
    mgr = entry.runtime_data
    assert entry.options["install_name"] == "Unimatrix" and "tablets" not in entry.options
    assert entry.options["screensavers"] == {"hall": "Hall", "kitchen": "Kitchen"}
    # (0.6.7: Hall's alarm stays on its photo side, now the bottom right corner)
    assert mgr.overrides("hall") == {"card_side": "Left", "alarm_position": "Bottom right 1"}
    assert mgr.overrides("kitchen") == {}
    assert mgr.get("hall", "photo_interval") == 10                                    # still follows the Default
    names = sorted(d.name_by_user or d.name for d in dr.async_entries_for_config_entry(dev_reg, entry.entry_id))
    assert names == ["Dashboard Management Unimatrix", "Default Screensaver Unimatrix", "Device Hall",
                     "Message Templates Unimatrix", "Screensaver Editor Unimatrix", "Screensaver Hall",
                     "Screensaver Kitchen", "Screensaver Management Unimatrix"]
    assert st(hass, "select.ha_screensaver_default_card_side").state == "Right"
    assert st(hass, "select.ha_screensaver_screensaver_hall_card_side").state == "Left"
    assert st(hass, "select.ha_screensaver_screensaver_kitchen_card_side").state == "Right"
    assert st(hass, "select.hall_screensaver_card_side") is None
    assert not [e for e in er.async_entries_for_config_entry(ent_reg, entry.entry_id) if e.unique_id.endswith("_custom")]
    assert st(hass, "button.ha_screensaver_screensaver_hall_card_side_reset") is not None
    assert st(hass, "sensor.ha_screensaver_screensaver_hall_calendars_shown").attributes["entity_ids"] == ["calendar.family"]
    assert st(hass, "select.ha_screensaver_device_hall_assigned_screensaver").state == "Hall"
    # the tablet paired in 0.3.x keeps working with its old cookie and address
    client = await hass_client_no_auth()
    client.session.cookie_jar.update_cookies({"hals_hall": secret})
    j = await (await client.get("/api/ha_local_screensaver/config?tablet=hall")).json()
    assert j["screensaver"] == "hall" and j["settings"]["card_side"] == "left"
    # second start: nothing renamed again, manual names now stay
    dev = dev_reg.async_get_device(identifiers={(DOMAIN, "hall")})
    dev_reg.async_update_device(dev.id, name_by_user="Hallway")
    assert await hass.config_entries.async_reload(entry.entry_id); await hass.async_block_till_done()
    assert dev_reg.async_get(dev.id).name_by_user == "Hallway"
    assert st(hass, "select.ha_screensaver_screensaver_hall_card_side").state == "Left"


async def test_upgrade_from_030_alarm(hass, media, hass_client_no_auth, hass_storage):
    """0.3.0 kept the panel on each device; it moves into Configure and turns into Alarm visible."""
    hass.states.async_set("alarm_control_panel.house", "armed_home", {"supported_features": 3})
    hass_storage["ha_local_screensaver.settings"] = {"version": 1, "minor_version": 1, "key": "ha_local_screensaver.settings", "data": {
        "default": {"alarm_entity": "alarm_control_panel.house", "alarm_position": "Card stack"},
        "tablets": {"kitchen": {"alarm_entity": "", "card_side": "Right", "alarm_position": "Card stack"}},
        "custom": {"kitchen": True}}}
    entry = await _setup(hass, {"calendars": [], "tablets": {"hall": "Hall", "kitchen": "Kitchen"}})
    assert entry.options["alarm_panel"] == "alarm_control_panel.house"
    assert st(hass, "select.ha_screensaver_default_card_4").state == "Alarm"           # Card stack: after the cards
    assert st(hass, "select.ha_screensaver_screensaver_hall_card_4").state == "Alarm"
    assert st(hass, "sensor.ha_screensaver_screensaver_kitchen_card_layout").attributes["alarm"] == "Not shown"
    client = await hass_client_no_auth()
    j = await (await client.get("/api/ha_local_screensaver/config?tablet=hall")).json()
    assert j["alarm"] == "armed_home" and j["settings"]["alarm_corner"] == ""


def test_no_angle_brackets_in_translations():
    import json, pathlib
    base = pathlib.Path(__file__).resolve().parents[1] / "custom_components" / DOMAIN
    for f in (base / "strings.json", base / "translations" / "en.json"):
        text = f.read_text()
        assert "<" not in text and ">" not in text, f     # HA reads < > as tags: "Translation error: INVALID_TAG"
        json.loads(text)


# ---------------------------------------------------------------- 0.4.1 ----------------------------------------------------------------
async def test_weather_card_and_clock_weather(hass, media, hass_client_no_auth):
    entry = await _setup(hass, {"calendars": [], "screensavers": {"lobby": "Lobby"}})
    client = await hass_client_no_auth()
    cfg = lambda q="": client.get(f"/api/ha_local_screensaver/config{q}")
    assert st(hass, "select.ha_screensaver_default_weather_style").state == "Current and forecast"
    assert st(hass, "switch.ha_screensaver_default_clock_weather").state == "off"
    assert st(hass, "switch.ha_screensaver_default_weather_visible") is None             # replaced in 0.4.2
    assert st(hass, "switch.ha_screensaver_default_weather_current_only") is None
    s = (await (await cfg()).json())["settings"]
    assert (s["show_weather"], s["weather_mode"], s["clock_weather"]) == (True, "both", False)
    await _call(hass, "select", "select_option", "select.ha_screensaver_screensaver_lobby_weather_style", option="Forecast")
    await _call(hass, "switch", "turn_on", "switch.ha_screensaver_screensaver_lobby_clock_weather")
    s = (await (await cfg("?screensaver=lobby")).json())["settings"]
    assert (s["show_weather"], s["weather_mode"], s["clock_weather"]) == (True, "forecast", True)
    await _call(hass, "select", "select_option", "select.ha_screensaver_screensaver_lobby_card_1", option="None")
    s = (await (await cfg("?screensaver=lobby")).json())["settings"]
    assert (s["show_weather"], s["clock_weather"]) == (False, True)
    assert (await (await cfg()).json())["settings"]["weather_mode"] == "both"
    assert st(hass, "button.ha_screensaver_screensaver_lobby_clock_weather_reset") is not None
    dev = dr.async_get(hass).async_get_device(identifiers={(DOMAIN, "lobby")})
    await hass.services.async_call(DOMAIN, "reset", {"device_id": dev.id, "setting": "weather_card"}, blocking=True)
    await hass.async_block_till_done()
    assert st(hass, "select.ha_screensaver_screensaver_lobby_weather_style").state == "Current and forecast"
    # Reset all to default sits under Controls, the single resets under Configuration
    ent_reg = er.async_get(hass)
    assert ent_reg.async_get("button.ha_screensaver_screensaver_lobby_reset_all_to_default").entity_category is None
    assert ent_reg.async_get("button.ha_screensaver_screensaver_lobby_clock_weather_reset").entity_category == "config"


async def test_weather_settings_upgrade_from_041(hass, media, hass_storage):
    """Weather visible / Weather current only (0.4.1) become the Weather card select."""
    hass_storage["ha_local_screensaver.settings"] = {"version": 1, "minor_version": 1, "key": "ha_local_screensaver.settings",
        "data": {"schema": 2, "default": {"show_weather": True, "weather_current_only": True},
                 "screens": {"a": {"show_weather": False}, "b": {"weather_current_only": False},
                             "c": {"weather_current_only": True}, "d": {}},
                 "known_calendars": []}}
    entry = await _setup(hass, {"calendars": [], "screensavers": {"a": "A", "b": "B", "c": "C", "d": "D"}})
    mgr = entry.runtime_data
    assert mgr.default["weather_card"] == "Current" and "show_weather" not in mgr.default
    # was Off (0.6.8: the cards under it move up a number; the screen looks the same)
    assert mgr.overrides("a") == {"weather_card": "Current and forecast", "weather_position": "Not shown",
                                  "calendar_position": "1", "message_position": "2"}
    assert mgr.overrides("b") == {"weather_card": "Current and forecast"}
    assert mgr.overrides("c") == {} and mgr.overrides("d") == {}         # same as the Default: follows


async def test_screensaver_address_sensor(hass, media):
    await hass.config.async_update(internal_url="http://192.168.1.10:8124")
    entry = await _setup(hass, {"calendars": [], "screensavers": {"gallery_1": "Gallery 1"}})
    base = "http://192.168.1.10:8124/ha_local_screensaver/"
    assert st(hass, "sensor.ha_screensaver_default_screensaver_address").state == base
    assert st(hass, "sensor.ha_screensaver_screensaver_gallery_1_screensaver_address").state == base + "?screensaver=gallery_1"
    assert st(hass, "sensor.ha_screensaver_screensaver_gallery_1_screensaver_address").attributes["address"] == base + "?screensaver=gallery_1"
    # Pairing mode: the same plain address everywhere
    flow = await _classic(hass, entry)
    flow = await hass.config_entries.options.async_configure(flow["flow_id"], {"next_step_id": "access"})
    await hass.config_entries.options.async_configure(flow["flow_id"], {"access": "pairing"})
    await hass.async_block_till_done()
    assert st(hass, "sensor.ha_screensaver_screensaver_gallery_1_screensaver_address").state == base


# ---------------------------------------------------------------- 0.4.2 ----------------------------------------------------------------
async def test_photo_library_and_folder_path(hass, media):
    """The Photo folder list only offers the photo library and its subfolders; the path box takes any folder."""
    (media / "NAS" / "Pictures" / "Screensavers" / "Gallery").mkdir(parents=True)
    (media / "NAS" / "Pictures" / "Screensavers" / "Breakout 1").mkdir(parents=True)
    (media / "NAS" / "Movies" / "Cars").mkdir(parents=True)
    entry = await _setup(hass, {"calendars": [], "screensavers": {"gallery": "Gallery"}})
    opts = lambda: st(hass, "select.ha_screensaver_default_photo_folder").attributes["options"]
    assert opts() == ["Screensaver", "Screensaver/General", "Screensaver/Seasonal", "Screensaver/Seasonal/Fall",
                      "Screensaver/Seasonal/Spring", "Screensaver/Seasonal/Summer", "Screensaver/Seasonal/Winter"]
    # (0.9.20 starter folders; Screensavers/ itself isn't a choice) the default library; nothing else from /media
    # Configure -> Photo library: open NAS, Pictures, Screensavers, then use it
    flow = await _classic(hass, entry)
    flow = await hass.config_entries.options.async_configure(flow["flow_id"], {"next_step_id": "photo_library"})
    labels = [o["value"] for o in flow["data_schema"].schema["folder"].config["options"]]
    assert labels[:2] == ["__use__", "__up__"]               # starts in the current library
    flow = await hass.config_entries.options.async_configure(flow["flow_id"], {"folder": "__up__"})
    labels = [o["value"] for o in flow["data_schema"].schema["folder"].config["options"]]
    assert "NAS" in labels and ".screensaver_cache" not in labels and "__use__" not in labels   # /media itself can't be used
    for name in ("NAS", "Pictures", "Screensavers"):
        flow = await hass.config_entries.options.async_configure(flow["flow_id"], {"folder": name})
    assert flow["description_placeholders"]["current"] == "/media/NAS/Pictures/Screensavers"
    flow = await hass.config_entries.options.async_configure(flow["flow_id"], {"folder": "__use__"})
    assert flow["step_id"] == "photo_library_path"
    assert flow["data_schema"]({})["path"] == "NAS/Pictures/Screensavers"   # filled in, ready to copy or change
    bad = await hass.config_entries.options.async_configure(flow["flow_id"], {"path": "NAS/Nope"})
    assert bad["errors"] == {"path": "folder_missing"}
    await hass.config_entries.options.async_configure(flow["flow_id"], {"path": "/media/NAS/Pictures/Screensavers"})
    await hass.async_block_till_done()
    await _rescanned(hass, entry)
    assert entry.options["photo_library"] == "NAS/Pictures/Screensavers"
    assert opts() == ["NAS/Pictures/Screensavers", "NAS/Pictures/Screensavers/Breakout 1",
                      "NAS/Pictures/Screensavers/Gallery", "Screensaver/General"]   # + the folder still picked, at the end
    # picking in the list fills the path box; Photo folder and Photo folder path share one setting and one reset
    await _call(hass, "select", "select_option", "select.ha_screensaver_screensaver_gallery_photo_folder",
                option="NAS/Pictures/Screensavers/Gallery")
    assert st(hass, "text.ha_screensaver_screensaver_gallery_photo_folder_path").state == "NAS/Pictures/Screensavers/Gallery"
    await _call(hass, "text", "set_value", "text.ha_screensaver_screensaver_gallery_photo_folder_path", value="\\Wallpapers\\sub\\")
    assert st(hass, "select.ha_screensaver_screensaver_gallery_photo_folder").state == "Wallpapers/sub"   # outside the library: still fine
    assert st(hass, "button.ha_screensaver_screensaver_gallery_photo_folder_reset") is not None
    assert st(hass, "button.ha_screensaver_screensaver_gallery_photo_folder_path_reset") is None
    ent_reg = er.async_get(hass)
    assert ent_reg.async_get("select.ha_screensaver_screensaver_gallery_photo_folder").entity_category is None      # Controls
    assert ent_reg.async_get("text.ha_screensaver_screensaver_gallery_photo_folder_path").entity_category is None
    with pytest.raises(Exception):
        await _call(hass, "text", "set_value", "text.ha_screensaver_screensaver_gallery_photo_folder_path", value="../etc")


async def test_missing_folder_repair(hass, media):
    issues = lambda: {i.issue_id: i for i in ir.async_get(hass).issues.values() if i.domain == DOMAIN}
    entry = await _setup(hass, {"calendars": [], "screensavers": {"lobby": "Lobby"}})
    assert "photo_folder" not in issues()
    await _call(hass, "text", "set_value", "text.ha_screensaver_screensaver_lobby_photo_folder_path", value="Wallpaperz")
    await _rescanned(hass, entry)
    issue = issues()["photo_folder"]
    assert issue.translation_key == "missing_folder"
    assert issue.translation_placeholders["folders"] == "- Wallpaperz (Screensaver Lobby)"
    await _call(hass, "text", "set_value", "text.ha_screensaver_screensaver_lobby_photo_folder_path", value="Wallpapers")
    await _rescanned(hass, entry)
    assert "photo_folder" not in issues()


async def test_photo_share_sensor(hass, media):
    await hass.config.async_update(internal_url="http://homeassistant.local:8123")
    entry = await _setup(hass, {"calendars": [], "screensavers": {"lobby": "Lobby"}})
    s = st(hass, "sensor.ha_screensaver_default_photo_share")
    assert s.state == "\\\\homeassistant.local\\media\\Screensaver\\General"      # 0.9.20: the Default uses General
    assert s.attributes["mac"] == "smb://homeassistant.local/media/Screensaver/General"
    assert s.attributes["ha_path"] == "/media/Screensaver/General" and s.attributes["on_nas"] is False
    # a folder on network storage: the NAS share instead
    mgr = entry.runtime_data
    mgr.mounts = [("NAS", "//192.168.1.5/Media", "cifs")]
    await _call(hass, "text", "set_value", "text.ha_screensaver_screensaver_lobby_photo_folder_path", value="NAS/Pictures/Gallery")
    s = st(hass, "sensor.ha_screensaver_screensaver_lobby_photo_share")
    assert s.state == "\\\\192.168.1.5\\Media\\Pictures\\Gallery"
    assert s.attributes["mac"] == "smb://192.168.1.5/Media/Pictures/Gallery" and s.attributes["on_nas"] is True
    assert st(hass, "sensor.ha_screensaver_default_photo_share").state == "\\\\homeassistant.local\\media\\Screensaver\\General"


async def test_nightly_rescan(hass, media):
    entry = await _setup(hass)
    mgr = entry.runtime_data
    assert st(hass, "switch.ha_screensaver_default_nightly_rescan").state == "on"
    assert st(hass, "time.ha_screensaver_default_nightly_rescan_time").state == "03:00:00"
    ent_reg = er.async_get(hass)
    assert ent_reg.async_get("switch.ha_screensaver_default_nightly_rescan").entity_category is None   # Controls
    calls = []

    def at(hour, minute, days=0):
        now = dt_util.now()
        target = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        return target + timedelta(days=days + (1 if target <= now else 0))

    with patch.object(mgr, "start_rescan", lambda *a, **k: calls.append(a)):
        await _call(hass, "time", "set_value", "time.ha_screensaver_default_nightly_rescan_time", time="02:15:00")
        assert mgr.install["nightly_rescan_time"] == "02:15"
        async_fire_time_changed(hass, at(2, 15))
        await hass.async_block_till_done()
        assert len(calls) == 1
        await _call(hass, "switch", "turn_off", "switch.ha_screensaver_default_nightly_rescan")
        async_fire_time_changed(hass, at(2, 15, days=1))
        await hass.async_block_till_done()
        assert len(calls) == 1
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.runtime_data.install == {"nightly_rescan": False, "nightly_rescan_time": "02:15",
                                          "trash_keep_days": 30, "upload_size": "4K",
                                          "keep_originals": False, "starter_folders": True}   # kept


# ---------------------------------------------------------------- 0.4.3 ----------------------------------------------------------------
async def test_photo_order(hass, media, hass_client_no_auth):
    entry = await _setup(hass, {"calendars": [], "screensavers": {"lobby": "Lobby"}})
    client = await hass_client_no_auth()
    order = lambda q="": client.get(f"/api/ha_local_screensaver/config{q}")
    sel = st(hass, "select.ha_screensaver_default_photo_order")
    assert sel.state == "Random"
    assert sel.attributes["options"] == ["Random", "Sequential, continue", "Sequential, from start"]
    assert (await (await order()).json())["settings"]["photo_order"] == "random"
    await _call(hass, "select", "select_option", "select.ha_screensaver_default_photo_order", option="Sequential, continue")
    await _call(hass, "select", "select_option", "select.ha_screensaver_screensaver_lobby_photo_order", option="Sequential, from start")
    assert (await (await order()).json())["settings"]["photo_order"] == "continue"
    assert (await (await order("?screensaver=lobby")).json())["settings"]["photo_order"] == "start"
    dev = dr.async_get(hass).async_get_device(identifiers={(DOMAIN, "lobby")})
    await hass.services.async_call(DOMAIN, "reset", {"device_id": dev.id, "setting": "photo_order"}, blocking=True)
    await hass.async_block_till_done()
    assert st(hass, "select.ha_screensaver_screensaver_lobby_photo_order").state == "Sequential, continue"


# ---------------------------------------------------------------- 0.4.4 ----------------------------------------------------------------
async def test_pair_waiting_repair(hass, media):
    from custom_components.ha_local_screensaver import manager as m
    entry = await _setup(hass, {"calendars": [], "screensavers": {}, "access": "pairing"})
    mgr = entry.runtime_data
    issue = lambda: ir.async_get(hass).async_get_issue(DOMAIN, "pair_waiting")
    clock = [1000.0]
    with patch.object(m.time, "monotonic", lambda: clock[0]):
        req = mgr.pair_start("192.168.1.42")
        for _ in range(20):                                  # the screen keeps asking every 3 s or so
            clock[0] += 15
            assert mgr.pair_collect(req["id"])[0] == "waiting"
        mgr.check_pair_waiting()
        assert issue() is None                                # 5 minutes, not more
        clock[0] += 61
        mgr.pair_collect(req["id"]); mgr.check_pair_waiting()
        assert issue().translation_key == "pair_waiting"
        assert issue().translation_placeholders["screens"] == "- 192.168.1.42, waiting 6 minutes"
        req = mgr.pair_start("192.168.1.42")                  # same screen asks again: keeps its wait time
        clock[0] += 120
        mgr.pair_collect(req["id"]); mgr.check_pair_waiting()
        assert issue().translation_placeholders["screens"] == "- 192.168.1.42, waiting 8 minutes"
        await _call(hass, "button", "press", "button.ha_screensaver_default_pairing_clear_requests")
        assert issue() is None
        # stops asking (screen closed): its request expires and the repair goes
        req = mgr.pair_start("192.168.1.43")
        clock[0] += 400
        mgr.check_pair_waiting()
        assert issue() is None and mgr.pending_list() == []


async def test_tablet_address_and_fully_link(hass, media, hass_client_no_auth):
    entry = await _setup(hass, {"calendars": [], "screensavers": {"lobby": "Lobby"}, "access": "pairing"})
    client = await hass_client_no_auth()
    await _pair(hass, entry, client, "Lobby Door", "lobby")
    mgr = entry.runtime_data
    T = "ha_screensaver_device_lobby_door"
    assert st(hass, f"sensor.{T}_address").state == "127.0.0.1"
    assert st(hass, f"sensor.{T}_address").attributes["paired_from"] == "127.0.0.1"
    assert st(hass, f"sensor.{T}_fully_kiosk_remote_link").state == "http://127.0.0.1:2323"
    dev_reg = dr.async_get(hass)
    ours = lambda: dev_reg.async_get_device(identifiers={(DOMAIN, "tablet:lobby_door")})
    assert ours().configuration_url == "http://127.0.0.1:2323" and ours().via_device_id is None
    # a new DHCP lease: the address follows, pairing is untouched
    mgr.seen("tablet:lobby_door", "192.168.1.50"); await hass.async_block_till_done()
    s = st(hass, f"sensor.{T}_address")
    assert s.state == "192.168.1.50" and s.attributes["paired_from"] == "127.0.0.1" and s.attributes["changed"]
    # the Fully Kiosk Browser integration has a device at that address: linked, devices kept separate
    fully_entry = MockConfigEntry(domain="fully_kiosk", data={"host": "192.168.1.50", "ssl": False})
    fully_entry.add_to_hass(hass)
    fdev = dev_reg.async_get_or_create(config_entry_id=fully_entry.entry_id, identifiers={("fully_kiosk", "abc123")},
                                       name="Lobby Tab S6", configuration_url="http://192.168.1.50:2323")
    await hass.async_block_till_done()
    assert ours().via_device_id == fdev.id and ours().id != fdev.id
    assert ours().configuration_url == "http://192.168.1.50:2323"
    assert st(hass, f"sensor.{T}_fully_kiosk_remote_link").attributes["fully_device"] == "Lobby Tab S6"
    assert dev_reg.async_get(fdev.id).name == "Lobby Tab S6"                    # Fully's device keeps its name
    # tablet moves to another address Fully doesn't know: link cleared
    mgr.seen("tablet:lobby_door", "192.168.1.77"); await hass.async_block_till_done()
    assert ours().via_device_id is None
    assert st(hass, f"sensor.{T}_fully_kiosk_remote_link").state == "http://192.168.1.77:2323"
    # Fully learns the new address (it keeps its own device link current): linked again
    dev_reg.async_update_device(fdev.id, configuration_url="http://192.168.1.77:2323"); await hass.async_block_till_done()
    assert ours().via_device_id == fdev.id


async def test_open_mode_addresses(hass, media):
    from datetime import timedelta
    from homeassistant.util import dt as dt_util
    entry = await _setup(hass, {"calendars": [], "screensavers": {"gallery_1": "Gallery 1"}})
    mgr = entry.runtime_data
    mgr.seen("gallery_1", "192.168.1.57"); mgr.seen("gallery_1", "192.168.1.42"); await hass.async_block_till_done()
    s = st(hass, "sensor.ha_screensaver_screensaver_gallery_1_last_seen")
    assert s.attributes["addresses"] == "192.168.1.42, 192.168.1.57"
    mgr.status["gallery_1"]["addresses"]["192.168.1.57"] -= timedelta(seconds=61)   # stopped showing it
    mgr._check_showing(); await hass.async_block_till_done()
    assert st(hass, "sensor.ha_screensaver_screensaver_gallery_1_last_seen").attributes["addresses"] == "192.168.1.42"
    assert st(hass, "sensor.ha_screensaver_screensaver_gallery_1_address") is None             # Address is for paired tablets


# ---------------------------------------------------------------- 0.4.5 ----------------------------------------------------------------
async def test_layout_upgrade_from_044(hass, media, hass_storage):
    """The visible switches, Card order and Card stack pickers become one position pick list per item."""
    hass_storage["ha_local_screensaver.settings"] = {"version": 1, "minor_version": 1, "key": "ha_local_screensaver.settings",
        "data": {"schema": 2, "default": {"show_clock": True, "clock_position": "Top of cards", "card_order": "Calendar on top",
                                          "controls_visible": True, "controls_position": "Card stack", "weather_card": "Forecast"},
                 "screens": {"a": {"show_calendar": False}, "b": {"card_order": "Weather on top", "show_clock": False},
                             "c": {"controls_visible": False}, "d": {"weather_card": "Off", "clock_position": "Over photo"}},
                 "known_calendars": []}}
    entry = await _setup(hass, {"calendars": [], "screensavers": {k: k.upper() for k in "abcd"}})
    mgr = entry.runtime_data
    d = mgr.default
    # (0.6.8: numbered 1-5 with no ties, in the same order)
    P = lambda k: tuple(mgr.positions(k)[i] for i in ("clock", "calendar", "weather", "message", "controls"))
    assert P("default") == ("1", "2", "3", "4", "5")
    assert d["weather_card"] == "Forecast" and not any(k in d for k in ("show_clock", "card_order", "controls_visible"))
    assert P("a") == ("1", "Not shown", "2", "3", "4")
    assert P("b") == ("Not shown", "2", "1", "3", "4")
    assert P("c") == ("1", "2", "3", "4", "Not shown")
    assert P("d") == ("Over photo", "1", "Not shown", "2", "3")
    assert mgr.overrides("d")["weather_card"] == "Current and forecast"
    for gone in ("switch.ha_screensaver_default_clock_visible", "switch.ha_screensaver_default_calendar_visible",
                 "switch.ha_screensaver_default_controls_visible", "select.ha_screensaver_default_card_order"):
        assert st(hass, gone) is None
    assert st(hass, "select.ha_screensaver_default_weather_style").attributes["options"] == ["Current", "Forecast", "Current and forecast"]
    # second start: no migration again
    await hass.config_entries.async_reload(entry.entry_id); await hass.async_block_till_done()
    assert entry.runtime_data.default["clock_position"] == "1"


async def test_card_positions(hass, media, hass_client_no_auth):
    entry = await _setup(hass, {"calendars": [], "screensavers": {"lobby": "Lobby"}})
    client = await hass_client_no_auth()
    cfg = lambda q="": client.get(f"/api/ha_local_screensaver/config{q}")
    # 0.6.8 Card layout: Card 1-5 and Bottom left / right 1-3 (the alarm only with an alarm panel)
    assert st(hass, "select.ha_screensaver_default_card_1").attributes["options"] == [
        "None", "Clock", "Weather", "Calendar", "Message", "Logo", "Room Controls"]
    assert st(hass, "select.ha_screensaver_default_bottom_left_1").attributes["options"] == ["None", "Logo", "Room Controls"]
    assert st(hass, "select.ha_screensaver_default_logo_position") is None             # the old lists are gone
    assert [st(hass, f"select.ha_screensaver_default_card_{n}").state for n in range(1, 6)] == [
        "Weather", "Calendar", "Message", "None", "None"]
    assert st(hass, "sensor.ha_screensaver_default_card_layout").state == "3 cards · 0 corners"
    s = (await (await cfg()).json())["settings"]
    assert s["order"] == {"clock": 0, "logo": 0, "weather": 12, "calendar": 23, "message": 34, "alarm": 0, "controls": 0}
    assert s["clock_over_photo"] is True and s["show_message"] is True
    # Lobby: Message in Card 1 (Weather comes off, Message leaves Card 3), Clock in Card 3
    await _call(hass, "select", "select_option", "select.ha_screensaver_screensaver_lobby_card_1", option="Message")
    await _call(hass, "select", "select_option", "select.ha_screensaver_screensaver_lobby_card_3", option="Clock")
    s = (await (await cfg("?screensaver=lobby")).json())["settings"]
    assert s["order"]["message"] < s["order"]["calendar"] < s["order"]["clock"]
    assert s["show_weather"] is False and s["clock_over_photo"] is False and s["show_clock"] is True
    lay = st(hass, "sensor.ha_screensaver_screensaver_lobby_card_layout").attributes
    assert (lay["message"], lay["calendar"], lay["clock"], lay["weather"]) == ("Card 1", "Card 2", "Card 3", "Not shown")
    # the Clock picker shows where it is, and Over photo takes it back out of the stack
    clock = st(hass, "select.ha_screensaver_screensaver_lobby_clock_position")
    assert clock.state == "In the stack (Card 3)" and clock.attributes["options"] == [
        "Over photo", "Above photo", "Not shown", "In the stack (Card 3)"]
    await _call(hass, "select", "select_option", "select.ha_screensaver_screensaver_lobby_clock_position", option="Over photo")
    assert st(hass, "select.ha_screensaver_screensaver_lobby_card_3").state == "None"
    assert (await (await cfg("?screensaver=lobby")).json())["settings"]["clock_over_photo"] is True
    # corners: side by side, 1 = the very corner; None empties a slot
    await _call(hass, "select", "select_option", "select.ha_screensaver_screensaver_lobby_bottom_right_2", option="Logo")
    await _call(hass, "select", "select_option", "select.ha_screensaver_screensaver_lobby_bottom_right_1", option="Room Controls")
    assert (await (await cfg("?screensaver=lobby")).json())["settings"]["corners"] == {"left": [], "right": ["controls", "logo"]}
    await _call(hass, "select", "select_option", "select.ha_screensaver_screensaver_lobby_bottom_left_3", option="Room Controls")
    assert st(hass, "select.ha_screensaver_screensaver_lobby_bottom_right_1").state == "None"      # one place only
    await _call(hass, "select", "select_option", "select.ha_screensaver_screensaver_lobby_bottom_right_2", option="None")
    assert st(hass, "sensor.ha_screensaver_screensaver_lobby_card_layout").attributes["logo"] == "Not shown"
    assert st(hass, "button.ha_screensaver_screensaver_lobby_weather_position_reset") is not None
    # 24-hour clock and calendar style
    await _call(hass, "switch", "turn_on", "switch.ha_screensaver_screensaver_lobby_clock_time_24_hour")
    await _call(hass, "select", "select_option", "select.ha_screensaver_screensaver_lobby_calendar_style", option="Now and next")
    s = (await (await cfg("?screensaver=lobby")).json())["settings"]
    assert s["clock_24h"] is True and s["calendar_style"] == "nownext" and s["screen_label"] == "Lobby"


async def test_messages(hass, media, hass_client_no_auth):
    from homeassistant.core import SupportsResponse
    from homeassistant.util import dt as dt_util
    from datetime import timedelta
    now = dt_util.utcnow()
    hass.states.async_set("calendar.venue_messages", "on")
    hass.states.async_set("calendar.lobby_messages", "on")
    async def get_events(call):
        evs = {"calendar.venue_messages": [
                   {"summary": "Welcome, Smith Wedding", "description": "Reception in the Gallery at 6",
                    "start": (now - timedelta(hours=1)).isoformat(), "end": (now + timedelta(hours=1)).isoformat()},
                   {"summary": "Later thing", "start": (now + timedelta(hours=2)).isoformat(), "end": (now + timedelta(hours=3)).isoformat()}],
               "calendar.lobby_messages": [
                   {"summary": "Lobby closed today", "start": dt_util.now().date().isoformat(),
                    "end": (dt_util.now().date() + timedelta(days=1)).isoformat()}]}
        return {e: {"events": evs[e]} for e in ([call.data["entity_id"]] if isinstance(call.data["entity_id"], str) else call.data["entity_id"])}
    hass.services.async_register("calendar", "get_events", get_events, supports_response=SupportsResponse.ONLY)
    entry = await _setup(hass, {"calendars": [], "screensavers": {"lobby": "Lobby"}})
    mgr = entry.runtime_data
    client = await hass_client_no_auth()
    msgs = lambda q="": client.get(f"/api/ha_local_screensaver/config{q}")
    assert (await (await msgs()).json())["messages"] == []                 # none: no message card
    await _call(hass, "select", "select_option", "select.ha_screensaver_default_message_calendar", option="calendar.venue_messages")
    await _call(hass, "select", "select_option", "select.ha_screensaver_screensaver_lobby_message_calendar", option="calendar.lobby_messages")
    await _call(hass, "text", "set_value", "text.ha_screensaver_screensaver_lobby_message_text_1_title", value="Fire drill at 2:00")
    m = (await (await msgs("?screensaver=lobby")).json())["messages"]
    assert [x["text"] for x in m] == ["Fire drill at 2:00", "Lobby closed today", "Welcome, Smith Wedding"]   # room first
    assert m[2]["sub"] == "Reception in the Gallery at 6"
    assert [x["text"] for x in (await (await msgs()).json())["messages"]] == ["Welcome, Smith Wedding"]
    assert st(hass, "button.ha_screensaver_screensaver_lobby_message_text_1_title_reset") is None   # messages are cleared, not reset
    # Message ends: the quick message clears itself
    await hass.services.async_call("datetime", "set_value", {"entity_id": "datetime.ha_screensaver_screensaver_lobby_message_ends",
                                   "datetime": (dt_util.now() + timedelta(seconds=1)).isoformat()}, blocking=True)
    mgr.screens["lobby"]["message_ends"] = (now - timedelta(seconds=1)).isoformat()
    mgr._expire_messages(); await hass.async_block_till_done()
    assert st(hass, "text.ha_screensaver_screensaver_lobby_message_text_1_title").state == ""
    # Reset all keeps the messages; Message position Not shown hides them
    await _call(hass, "select", "select_option", "select.ha_screensaver_screensaver_lobby_card_side", option="Left")
    await _call(hass, "button", "press", "button.ha_screensaver_screensaver_lobby_reset_all_to_default")
    assert mgr.screens["lobby"].get("message_calendar") == "calendar.lobby_messages"
    await _call(hass, "select", "select_option", "select.ha_screensaver_screensaver_lobby_card_3", option="None")
    assert (await (await msgs("?screensaver=lobby")).json())["messages"] == []


async def test_logo(hass, media, hass_client_no_auth):
    entry = await _setup(hass, {"calendars": [], "screensavers": {"lobby": "Lobby"}})
    client = await hass_client_no_auth()
    logos = media / "Screensaver Logos"
    assert logos.is_dir()                                                       # made at setup
    Image.new("RGBA", (2000, 1600), (10, 20, 30, 0)).save(logos / "cedar.png")
    (logos / "notes.txt").write_text("x")
    sel = lambda k="ha_screensaver_default": st(hass, f"select.{k}_logo_source")
    assert sel().attributes["options"] == ["None"]                              # new files: after a rescan
    await _call(hass, "button", "press", "button.ha_screensaver_default_photo_rescan"); await _rescanned(hass, entry)
    assert sel().attributes["options"] == ["None", "cedar.png"]
    assert "Screensaver Logos" not in st(hass, "select.ha_screensaver_default_photo_folder").attributes["options"]
    await _call(hass, "select", "select_option", "select.ha_screensaver_default_logo_source", option="cedar.png")
    await _call(hass, "select", "select_option", "select.ha_screensaver_default_bottom_right_1", option="Logo")
    await hass.async_block_till_done()
    assert sel("ha_screensaver_screensaver_lobby").state == "cedar.png"                       # follows the Default
    s = (await (await client.get("/api/ha_local_screensaver/config")).json())["settings"]["logo"]
    assert s["show"] is True and s["card"] is False and s["corner"] == "right" and s["backing"] == "dark" and s["size"] == 7
    r = await client.get("/api/ha_local_screensaver/logo")
    assert r.status == 200 and r.headers["Content-Type"] == "image/png"
    assert Image.open(io.BytesIO(await r.read())).size == (1000, 800)               # big logos shrink to fit 2400 x 800
    assert sel().attributes["found"] is True
    assert st(hass, "text.ha_screensaver_default_logo_file") is None                  # the text box is gone
    share = st(hass, "sensor.ha_screensaver_default_photo_share").attributes
    assert share["logos_share"].endswith("\\media\\Screensaver Logos")
    # survives a full rescan (cache cleanup) and a cache rebuild
    await _call(hass, "button", "press", "button.ha_screensaver_default_photo_cache_rebuild"); await _rescanned(hass, entry)
    assert (await client.get("/api/ha_local_screensaver/logo")).status == 200
    # file removed from the folder: still picked, logo hidden
    (logos / "cedar.png").unlink()
    await _call(hass, "button", "press", "button.ha_screensaver_default_photo_rescan"); await _rescanned(hass, entry)
    assert sel().state == "cedar.png" and sel().attributes["found"] is False


async def test_logo_path_upgrade_from_045(hass, media, hass_storage):
    (media / "Branding").mkdir()
    Image.new("RGB", (400, 100), (1, 2, 3)).save(media / "Branding" / "venue.png")
    hass_storage["ha_local_screensaver.settings"] = {"version": 1, "minor_version": 1, "key": "ha_local_screensaver.settings",
        "data": {"schema": 2, "layout": 3, "default": {"logo_file": "Branding/venue.png", "logo_position": "1"},
                 "screens": {}, "known_calendars": []}}
    await _setup(hass, {"calendars": [], "screensavers": {}})
    assert (media / "Screensaver Logos" / "venue.png").exists()
    assert st(hass, "select.ha_screensaver_default_logo_source").state == "venue.png"


async def test_photo_sync(hass, media, hass_client_no_auth):
    entry = await _setup(hass, {"calendars": [], "screensavers": {"gallery": "Gallery"}, "access": "pairing"})
    client = await hass_client_no_auth()
    await _pair(hass, entry, client, "Gallery Door", "gallery")
    mgr = entry.runtime_data                                   # pairing reloads: the manager after it
    await _call(hass, "text", "set_value", "text.ha_screensaver_screensaver_gallery_photo_folder_path", value="Wallpapers")
    await _rescanned(hass, entry)
    assert st(hass, "button.ha_screensaver_device_gallery_door_photo_next").state != "unavailable"
    await _call(hass, "switch", "turn_on", "switch.ha_screensaver_screensaver_gallery_photo_sync")
    assert st(hass, "button.ha_screensaver_device_gallery_door_photo_next").state == "unavailable"   # use the screensaver's
    a = await (await client.get("/api/ha_local_screensaver/sync")).json()
    b = mgr.sync_state("gallery")
    assert a["current"]["p"] == b["current"]["p"] and a["next"]["start"] == b["next"]["start"]   # one schedule for all
    assert a["next"]["start"] - a["current"]["start"] == 60000 and a["current"]["p"] in ("big.jpg", "sub/small.png")
    assert a["current"]["start"] <= a["now"] < a["next"]["start"]
    # Photo next on the screensaver: the next photo starts now on every screen
    before = mgr.sync_state("gallery")
    await _call(hass, "button", "press", "button.ha_screensaver_screensaver_gallery_photo_next")
    after = mgr.sync_state("gallery")
    assert after["current"]["p"] == before["next"]["p"] and after["now"] - after["current"]["start"] < 1000
    # the tablet's own button does nothing while synced
    nxt = mgr.counters.get("tablet:gallery_door", {}).get("next", 0)
    mgr.bump("tablet:gallery_door", "next")
    assert mgr.counters.get("tablet:gallery_door", {}).get("next", 0) == nxt
    # Sequential: A to Z with numbers as numbers
    assert sorted(["IMG_10.jpg", "img_2.jpg", "2024/b.jpg"], key=mgr._natural) == ["2024/b.jpg", "img_2.jpg", "IMG_10.jpg"]


async def test_offline_repair(hass, media, hass_client_no_auth):
    from datetime import timedelta
    from homeassistant.util import dt as dt_util
    entry = await _setup(hass, {"calendars": [], "screensavers": {}, "access": "pairing"})
    client = await hass_client_no_auth()
    await _pair(hass, entry, client, "Lobby Door", "default")
    mgr = entry.runtime_data
    issue = lambda: ir.async_get(hass).async_get_issue(DOMAIN, "offline")
    assert st(hass, "number.ha_screensaver_device_lobby_door_check_in_alert_after").state == "30"
    mgr._offline_tick()
    assert issue() is None
    mgr.status.setdefault("tablet:lobby_door", {"showing": False})["last_seen"] = dt_util.utcnow() - timedelta(minutes=45)
    mgr._offline_tick()
    assert issue().translation_placeholders["screens"] == "- Device Lobby Door: last seen 45 minutes ago"
    await _call(hass, "number", "set_value", "number.ha_screensaver_device_lobby_door_check_in_alert_after", value=60)
    assert issue() is None
    # 0.8.0: Check-in alerts off (the minutes are kept)
    await _call(hass, "switch", "turn_off", "switch.ha_screensaver_device_lobby_door_check_in_alerts")
    mgr.status["tablet:lobby_door"]["last_seen"] = dt_util.utcnow() - timedelta(days=3)
    mgr._offline_tick()
    assert issue() is None
    assert st(hass, "number.ha_screensaver_device_lobby_door_check_in_alert_after").state == "60"
    rows = st(hass, "sensor.ha_screensaver_management_devices").attributes
    assert rows["tablets"][0]["checkin"] is False and rows["late"] == 0
    await _call(hass, "switch", "turn_on", "switch.ha_screensaver_management_device_check_in_alerts")   # the picked one
    assert issue() is not None and st(hass, "sensor.ha_screensaver_management_devices").attributes["late"] == 1


async def test_diagnostics_have_no_secrets(hass, media, hass_client_no_auth):
    from custom_components.ha_local_screensaver.diagnostics import async_get_config_entry_diagnostics
    entry = await _setup(hass, {"calendars": [], "screensavers": {}, "access": "pairing"})
    client = await hass_client_no_auth()
    await _pair(hass, entry, client, "Lobby Door", "default")
    diag = await async_get_config_entry_diagnostics(hass, entry)
    text = str(diag)
    rec = entry.runtime_data.tablets["lobby_door"]
    assert rec["hash"] not in text and rec["cookie"] not in text
    assert diag["tablets"]["lobby_door"]["address"] == "127.0.0.1" and diag["version"] == "0.10.0b5"


# ---------------------------------------------------------------- 0.4.6 ----------------------------------------------------------------
async def test_settings_order_names(hass, media):
    """Each topic's position sorts first, then size, source, style, text; Card side and width sit under Controls."""
    entry = await _setup(hass, {"calendars": [], "screensavers": {}})
    ent_reg = er.async_get(hass)
    names = sorted(e.original_name for e in er.async_entries_for_config_entry(ent_reg, entry.entry_id)
                   if e.entity_category == "config" and e.original_name.split()[0] in ("Calendar", "Clock", "Logo", "Weather"))
    assert names == ["Calendar range", "Calendar show add", "Calendar show remove", "Calendar style",
                     "Clock date", "Clock position", "Clock size", "Clock style", "Clock time 24-hour", "Clock weather",
                     "Logo size", "Logo source", "Logo style",
                     "Weather source", "Weather style"]       # 0.6.8: the other positions are on Card layout
    for eid in ("select.ha_screensaver_default_card_side", "number.ha_screensaver_default_card_width"):
        assert ent_reg.async_get(eid).entity_category is None



# ---------------------------------------------------------------- 0.4.7 ----------------------------------------------------------------
async def test_logo_big_odd_files_and_styles(hass, media, hass_client_no_auth):
    logos = media / "Screensaver Logos"
    entry = await _setup(hass, {"calendars": [], "screensavers": {}})
    client = await hass_client_no_auth()
    Image.new("CMYK", (6000, 2000), (0, 50, 100, 0)).save(logos / "print.jpg")      # print artwork: CMYK, huge
    (logos / "broken.png").write_bytes(b"not an image")
    await _call(hass, "button", "press", "button.ha_screensaver_default_photo_rescan"); await _rescanned(hass, entry)
    await _call(hass, "select", "select_option", "select.ha_screensaver_default_card_4", option="Logo")
    await _call(hass, "select", "select_option", "select.ha_screensaver_default_logo_source", option="print.jpg")
    await hass.async_block_till_done()
    r = await client.get("/api/ha_local_screensaver/logo")
    assert r.status == 200 and Image.open(io.BytesIO(await r.read())).size == (2400, 800)
    sel = lambda: st(hass, "select.ha_screensaver_default_logo_source")
    assert sel().attributes["found"] is True and sel().attributes["error"] is None
    await _call(hass, "select", "select_option", "select.ha_screensaver_default_logo_source", option="broken.png")
    await hass.async_block_till_done()
    assert sel().attributes["found"] is False and "couldn't read the image" in sel().attributes["error"]
    # Logo style: Shadow, Darker shadow, Glow (no card)
    style = st(hass, "select.ha_screensaver_default_logo_style")
    assert style.attributes["options"] == ["None", "Shadow", "Darker shadow", "Glow", "Dark card", "Light card"]
    await _call(hass, "select", "select_option", "select.ha_screensaver_default_logo_source", option="print.jpg")
    await _call(hass, "select", "select_option", "select.ha_screensaver_default_logo_style", option="Glow")
    await hass.async_block_till_done()
    s = (await (await client.get("/api/ha_local_screensaver/config")).json())["settings"]["logo"]
    assert s["backing"] == "glow" and s["show"] is True


# ---------------------------------------------------------------- 0.4.8 ----------------------------------------------------------------
async def test_message_board(hass, media, hass_client_no_auth):
    """Background: Message board shows the messages big (also with Message position Not shown); Message title +
    content; colors are lights (color wheel); Message when none and Message default; header/footer images."""
    entry = await _setup(hass, {"calendars": [], "screensavers": {"lobby": "Lobby"}})
    mgr = await _enable_pickers(hass, entry)
    client = await hass_client_no_auth()
    cfg = lambda q="": client.get(f"/api/ha_local_screensaver/config{q}")
    s = (await (await cfg()).json())["settings"]
    assert s["background"] == "photos" and s["card_look"] == "dark" and s["message_font"] == ""   # as before 0.4.8
    assert s["content_font"] is None                                                # same as the title
    assert s["board"]["color"] == "#1f3350" and s["board"]["color2"] is None and s["board"]["style"] == "radial"
    assert s["board"]["empty"] == "photos" and s["board"]["header"] is None
    # the settings, named so they sort together
    for eid in ("select.ha_screensaver_default_background", "select.ha_screensaver_default_background_style",
                "light.ha_screensaver_default_background_color_1", "light.ha_screensaver_default_background_color_2",
                "light.ha_screensaver_default_message_color_1_title", "select.ha_screensaver_default_message_font_1_title",
                "select.ha_screensaver_default_message_font_2_content",
                "select.ha_screensaver_default_message_size", "select.ha_screensaver_default_message_align",
                "number.ha_screensaver_default_message_rotate", "text.ha_screensaver_default_message_text_1_title",
                "text.ha_screensaver_default_message_text_2_content",
                "select.ha_screensaver_default_background_when_no_message", "text.ha_screensaver_default_message_default_1_title",
                "text.ha_screensaver_default_message_default_2_content",
                "select.ha_screensaver_default_message_image_1_header", "number.ha_screensaver_default_message_image_1_header_size",
                "select.ha_screensaver_default_message_image_2_footer", "number.ha_screensaver_default_message_image_2_footer_size",
                "select.ha_screensaver_default_card_look"):
        assert st(hass, eid) is not None, eid
    for gone in ("select.ha_screensaver_default_background_fill", "text.ha_screensaver_default_background_color",
                 "text.ha_screensaver_default_message_color"):
        assert st(hass, gone) is None, gone
    ent_reg = er.async_get(hass)
    for eid in ("select.ha_screensaver_default_background", "select.ha_screensaver_default_card_look"):
        assert ent_reg.async_get(eid).entity_category is None                       # under Controls
    assert ent_reg.async_get("light.ha_screensaver_default_background_color_1").entity_category == "config"
    assert len(st(hass, "select.ha_screensaver_default_message_font_1_title").attributes["options"]) == 11
    assert st(hass, "select.ha_screensaver_default_message_font_2_content").attributes["options"][0] == "Same as title"
    assert st(hass, "select.ha_screensaver_default_background_style").attributes["options"] == [
        "Solid", "Radial", "Top to bottom", "Diagonal left to right", "Diagonal right to left"]
    # board on the Lobby only; title + content show big, even with Message position Not shown
    await _call(hass, "select", "select_option", "select.ha_screensaver_screensaver_lobby_background", option="Message board")
    await _call(hass, "select", "select_option", "select.ha_screensaver_screensaver_lobby_card_3", option="None")
    await _call(hass, "text", "set_value", "text.ha_screensaver_screensaver_lobby_message_text_1_title", value="Welcome")
    await _call(hass, "text", "set_value", "text.ha_screensaver_screensaver_lobby_message_text_2_content", value="Check in at the desk")
    r = await (await cfg("?screensaver=lobby")).json()
    assert r["messages"] == [{"text": "Welcome", "sub": "Check in at the desk"}]
    assert r["settings"]["background"] == "board" and r["settings"]["show_message"] is False   # no message card too
    assert (await (await cfg()).json())["settings"]["background"] == "photos"          # the Default didn't change
    assert st(hass, "button.ha_screensaver_screensaver_lobby_message_text_2_content_reset") is None          # cleared, not reset
    # content alone is a message too; clearing both clears Message ends
    await _call(hass, "text", "set_value", "text.ha_screensaver_screensaver_lobby_message_text_1_title", value="")
    assert (await (await cfg("?screensaver=lobby")).json())["messages"] == [{"text": "", "sub": "Check in at the desk"}]
    # colors: color wheels (lights); Background color 2 off = one color; the others can't be turned off
    light = lambda svc, eid, **d: _call(hass, "light", svc, eid, **d)
    await light("turn_on", "light.ha_screensaver_screensaver_lobby_background_color_1", rgb_color=[244, 239, 230])
    await light("turn_on", "light.ha_screensaver_screensaver_lobby_message_color_1_title", rgb_color=[29, 42, 68])
    await light("turn_off", "light.ha_screensaver_screensaver_lobby_message_color_1_title")
    assert st(hass, "light.ha_screensaver_screensaver_lobby_message_color_1_title").state == "on"
    c2 = "light.ha_screensaver_screensaver_lobby_background_color_2"
    assert st(hass, c2).state == "off"
    await light("turn_on", c2, rgb_color=[107, 45, 92])
    await _call(hass, "select", "select_option", "select.ha_screensaver_screensaver_lobby_background_style", option="Diagonal left to right")
    await _call(hass, "select", "select_option", "select.ha_screensaver_screensaver_lobby_message_font_1_title", option="Great Vibes")
    await _call(hass, "select", "select_option", "select.ha_screensaver_screensaver_lobby_message_font_2_content", option="Lora")
    await _call(hass, "select", "select_option", "select.ha_screensaver_screensaver_lobby_card_look", option="Light")
    await _call(hass, "select", "select_option", "select.ha_screensaver_screensaver_lobby_message_size", option="Extra large")
    b = (await (await cfg("?screensaver=lobby")).json())["settings"]
    assert b["board"]["color"] == "#f4efe6" and b["board"]["color2"] == "#6b2d5c" and b["board"]["style"] == "diagonal"
    assert b["board"]["text_color"] == "#1d2a44" and b["board"]["size"] == 3
    assert b["message_font"] == "great-vibes" and b["content_font"] == "lora" and b["card_look"] == "light"
    assert st(hass, "button.ha_screensaver_screensaver_lobby_background_color_1_reset") is not None
    assert st(hass, c2).attributes["hex"] == "#6b2d5c"
    await light("turn_off", c2)
    assert st(hass, c2).state == "off" and (await (await cfg("?screensaver=lobby")).json())["settings"]["board"]["color2"] is None
    await light("turn_on", c2)                                                  # back on: the color it had
    assert st(hass, c2).attributes["hex"] == "#6b2d5c"
    # no active message: Message when none + Message default title / content
    await _call(hass, "text", "set_value", "text.ha_screensaver_screensaver_lobby_message_text_2_content", value="")
    await _call(hass, "select", "select_option", "select.ha_screensaver_screensaver_lobby_background_when_no_message", option="Default message")
    await _call(hass, "text", "set_value", "text.ha_screensaver_screensaver_lobby_message_default_1_title", value="Welcome to Cedar Hall")
    await _call(hass, "text", "set_value", "text.ha_screensaver_screensaver_lobby_message_default_2_content", value="Please check in")
    b = (await (await cfg("?screensaver=lobby")).json())["settings"]["board"]
    assert b["empty"] == "default" and b["default"] == {"text": "Welcome to Cedar Hall", "sub": "Please check in"}
    # header/footer images: their own folder, listed after a rescan, cached only while a board uses them
    images = media / "Screensaver Images"
    assert images.is_dir()
    Image.new("RGBA", (6000, 1500), (200, 160, 90, 255)).convert("CMYK").save(images / "crest.jpg")
    Image.new("RGBA", (800, 60), (200, 160, 90, 0)).save(images / "flourish.png")
    sel = st(hass, "select.ha_screensaver_screensaver_lobby_message_image_1_header")
    assert sel.attributes["options"][0] == "None" and "crest" not in sel.attributes["options"]   # new files: after a rescan
    assert "Holiday - Christmas trees" in sel.attributes["options"]          # 0.5.0 starter images, by category
    await _call(hass, "button", "press", "button.ha_screensaver_default_photo_rescan"); await _rescanned(hass, entry)
    opts = st(hass, "select.ha_screensaver_screensaver_lobby_message_image_1_header").attributes["options"]
    assert "crest" in opts and "flourish" in opts and len(opts) == 584 and opts[:2] == ["None", "Screensaver logo"]
    await _call(hass, "select", "select_option", "select.ha_screensaver_screensaver_lobby_message_image_1_header", option="crest")
    await _call(hass, "select", "select_option", "select.ha_screensaver_screensaver_lobby_message_image_2_footer", option="flourish")
    assert mgr.get("lobby", "header_file") == "crest.jpg"
    await hass.async_block_till_done()
    b = (await (await cfg("?screensaver=lobby")).json())["settings"]["board"]
    assert b["header"]["size"] == 12 and b["footer"]["size"] == 6 and b["header_color"] == "#d9b76a"
    r = await client.get(f"/api/ha_local_screensaver/image?v={b['header']['v']}")
    assert r.status == 200 and Image.open(io.BytesIO(await r.read())).size == (2400, 600)   # shrunk like logos
    assert (await client.get("/api/ha_local_screensaver/image?v=0123456789ab")).status == 404
    assert (await client.get("/api/ha_local_screensaver/image?v=../../x")).status in (400, 404)
    assert st(hass, "select.ha_screensaver_screensaver_lobby_message_image_1_header").attributes["found"] is True
    share = st(hass, "sensor.ha_screensaver_default_photo_share").attributes
    assert share["images_share"].endswith("\\media\\Screensaver Images")
    # back to Photos: survives a full rescan only while in use
    await _call(hass, "select", "select_option", "select.ha_screensaver_screensaver_lobby_background", option="Photos")
    await _call(hass, "button", "press", "button.ha_screensaver_default_photo_cache_rebuild"); await _rescanned(hass, entry)
    assert mgr.image_path(b["header"]["v"]) is None


async def test_message_fonts_served(hass, media, hass_client_no_auth):
    await _setup(hass)
    client = await hass_client_no_auth()
    r = await client.get("/ha_local_screensaver/fonts/great-vibes.woff2")
    assert r.status == 200 and r.headers["Content-Type"] == "font/woff2" and len(await r.read()) > 10000
    assert (await client.get("/ha_local_screensaver/fonts/lora-700.woff2")).status == 200
    assert (await client.get("/ha_local_screensaver/fonts/great-vibes-700.woff2")).status == 404   # only one weight
    assert (await client.get("/ha_local_screensaver/fonts/..%2Fmanifest.json")).status in (400, 404)
    from custom_components.ha_local_screensaver.const import MESSAGE_FONTS
    www = os.path.join(os.path.dirname(__file__), "..", "custom_components", DOMAIN, "www", "fonts")
    for stem in filter(None, MESSAGE_FONTS.values()):
        assert os.path.isfile(os.path.join(www, stem + ".woff2")) and os.path.isfile(os.path.join(www, "licenses", stem + ".txt"))



# ---------------------------------------------------------------- 0.4.9 ----------------------------------------------------------------
async def test_board_upgrade_from_048(hass, media, hass_storage):
    """"title | content" in one box becomes two; Background fill becomes Background style."""
    hass_storage["ha_local_screensaver.settings"] = {"version": 1, "minor_version": 1, "key": "ha_local_screensaver.settings",
        "data": {"schema": 2, "layout": 3,
                 "default": {"board_fill": "Gradient", "board_default": "Welcome to Cedar Hall | Please check in",
                             "message_text": "Lunch is ready"},
                 "screens": {"a": {"board_fill": "Solid", "message_text": "Fire drill | At 2:00 today"},
                             "b": {"board_fill": "Gradient"}},
                 "known_calendars": []}}
    entry = await _setup(hass, {"calendars": [], "screensavers": {"a": "A", "b": "B"}})
    mgr = entry.runtime_data
    d = mgr.default
    assert d["board_style"] == "Radial" and "board_fill" not in d
    assert (d["board_default"], d["board_default_content"]) == ("Welcome to Cedar Hall", "Please check in")
    assert d["message_text"] == "Lunch is ready" and not d.get("message_content")
    assert mgr.overrides("a") == {"board_style": "Solid", "message_text": "Fire drill", "message_content": "At 2:00 today"}
    assert mgr.overrides("b") == {}                                     # same as the Default: follows


async def test_calendar_descriptions_plain_text(hass, media, hass_client_no_auth):
    from homeassistant.core import SupportsResponse
    now = dt_util.utcnow()
    hass.states.async_set("calendar.venue", "on")
    long = "x" * 900

    async def get_events(call):
        return {"calendar.venue": {"events": [
            {"summary": "Smith Wedding", "description": "<p>Dinner at <b>7</b>&nbsp;&amp; dancing</p><p>Bar open</p>",
             "start": (now - timedelta(hours=1)).isoformat(), "end": (now + timedelta(hours=1)).isoformat()},
            {"summary": "Long", "description": long,
             "start": (now - timedelta(hours=1)).isoformat(), "end": (now + timedelta(hours=1)).isoformat()}]}}
    hass.services.async_register("calendar", "get_events", get_events, supports_response=SupportsResponse.ONLY)
    await _setup(hass, {"calendars": [], "screensavers": {}})
    await _call(hass, "select", "select_option", "select.ha_screensaver_default_message_calendar", option="calendar.venue")
    client = await hass_client_no_auth()
    m = (await (await client.get("/api/ha_local_screensaver/config")).json())["messages"]
    assert m[0]["sub"] == "Dinner at 7 & dancing\nBar open" and len(m[1]["sub"]) == 500


# ---------------------------------------------------------------- 0.4.10 ---------------------------------------------------------------
async def test_color_brightness_and_content_color(hass, media, hass_client_no_auth):
    """The wheel picks the hue, the brightness slider how dark (black = white at the lowest brightness); Message color
    2 content off = the title's color."""
    await _setup(hass, {"calendars": [], "screensavers": {}})
    client = await hass_client_no_auth()
    board = lambda: client.get("/api/ha_local_screensaver/config")
    c1 = "light.ha_screensaver_default_background_color_1"
    s = st(hass, c1)
    assert s.attributes["hex"] == "#1f3350" and s.attributes["brightness"] == 0x50     # navy = blue at ~31 %
    await _call(hass, "light", "turn_on", c1, rgb_color=[255, 255, 255])               # white from the wheel
    await _call(hass, "light", "turn_on", c1, brightness=1)                            # slider all the way down
    assert (await (await board()).json())["settings"]["board"]["color"] == "#010101"
    await _call(hass, "light", "turn_on", c1, rgb_color=[0, 0, 0])                     # exact black from an automation
    assert (await (await board()).json())["settings"]["board"]["color"] == "#000000"
    assert st(hass, c1).state == "on" and st(hass, c1).attributes["brightness"] == 1
    await _call(hass, "light", "turn_on", c1, rgb_color=[0, 0, 255])
    await _call(hass, "light", "turn_on", c1, brightness=128)                          # darker blue, same hue
    assert (await (await board()).json())["settings"]["board"]["color"] == "#000080"
    cc = "light.ha_screensaver_default_message_color_2_content"
    assert st(hass, cc).state == "off" and (await (await board()).json())["settings"]["board"]["content_color"] is None
    await _call(hass, "light", "turn_on", cc, rgb_color=[241, 230, 210])
    assert (await (await board()).json())["settings"]["board"]["content_color"] == "#f1e6d2"
    await _call(hass, "light", "turn_off", cc)
    assert (await (await board()).json())["settings"]["board"]["content_color"] is None


async def test_upgrade_from_049_names_and_ids(hass, media, hass_storage):
    """0.4.10: Solid color -> Color, Header and footer only -> Color, and the renamed entities get new IDs."""
    hass_storage["ha_local_screensaver.settings"] = {"version": 1, "minor_version": 1, "key": "ha_local_screensaver.settings",
        "data": {"schema": 2, "layout": 3, "default": {"background": "Solid color", "board_empty": "Header and footer only",
                                                       "board_style": "Radial"},
                 "screens": {"lobby": {"background": "Message board", "message_font": "Lora"}}, "known_calendars": []}}
    entry = MockConfigEntry(domain=DOMAIN, data={}, title="HA Local Screensaver",
                            options={"calendars": [], "screensavers": {"lobby": "Lobby"}})
    entry.add_to_hass(hass)
    dev_reg, ent_reg = dr.async_get(hass), er.async_get(hass)
    dev = dev_reg.async_get_or_create(config_entry_id=entry.entry_id, identifiers={(DOMAIN, "lobby")}, name="Screensaver Lobby")
    for domain, uid, old in (("text", "lobby_message_text", "ha_screensaver_screensaver_lobby_message_title"),
                             ("select", "lobby_message_font", "ha_screensaver_screensaver_lobby_message_title_font"),
                             ("light", "lobby_message_color_light", "ha_screensaver_screensaver_lobby_message_color"),
                             ("select", "lobby_board_empty", "ha_screensaver_screensaver_lobby_message_when_none"),
                             ("button", "lobby_reset_message_font", "ha_screensaver_screensaver_lobby_message_title_font_reset")):
        ent_reg.async_get_or_create(domain, DOMAIN, uid, suggested_object_id=old, config_entry=entry, device_id=dev.id)
    assert await async_setup_component(hass, "http", {})
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    await _rescanned(hass, entry)
    mgr = entry.runtime_data
    assert mgr.default["background"] == "Color" and mgr.default["board_empty"] == "Color"
    for eid in ("text.ha_screensaver_screensaver_lobby_message_text_1_title", "select.ha_screensaver_screensaver_lobby_message_font_1_title",
                "light.ha_screensaver_screensaver_lobby_message_color_1_title", "select.ha_screensaver_screensaver_lobby_background_when_no_message",
                "button.ha_screensaver_screensaver_lobby_message_font_1_title_reset"):
        assert st(hass, eid) is not None, eid
    for gone in ("text.ha_screensaver_screensaver_lobby_message_title", "select.ha_screensaver_screensaver_lobby_message_title_font"):
        assert st(hass, gone) is None and ent_reg.async_get(gone) is None
    assert st(hass, "select.ha_screensaver_screensaver_lobby_background").attributes["options"] == ["Photos", "Message board", "Color"]
    assert st(hass, "select.ha_screensaver_screensaver_lobby_background_when_no_message").attributes["options"] == [
        "Photos", "Color", "Default message"]
    assert er.async_get(hass).async_get("select.ha_screensaver_screensaver_lobby_background_when_no_message").entity_category is None
    # renamed once: a later rename by hand is kept
    ent_reg.async_update_entity("text.ha_screensaver_screensaver_lobby_message_text_1_title", new_entity_id="text.lobby_welcome")
    await hass.config_entries.async_reload(entry.entry_id); await hass.async_block_till_done()
    assert st(hass, "text.lobby_welcome") is not None


# ---------------------------------------------------------------- 0.5.0 ----------------------------------------------------------------
async def test_templates_dashboard_editor(hass, media, hass_client_no_auth):
    """Message Templates device: a manager makes and changes templates (no delete), previews them on a tablet or by
    link, and screensavers pick them."""
    from homeassistant.exceptions import ServiceValidationError
    entry = await _setup(hass, {"calendars": [], "screensavers": {"lobby": "Lobby"}, "install_name": "Venue"})
    mgr = entry.runtime_data
    client = await hass_client_no_auth()
    cfg = lambda q="?screensaver=lobby": client.get(f"/api/ha_local_screensaver/config{q}")
    T = "ha_screensaver_templates"                                       # fixed IDs (0.5.11)
    dev = dr.async_get(hass).async_get_device(identifiers={(DOMAIN, "templates")})
    assert dev.name == "Message Templates Venue" and dev.model == "Message templates"
    starters = sorted((t["name"] for t in mgr.templates.values()), key=str.lower)
    assert len(starters) == 29 and "Event - Wedding" in starters and "Holiday - Halloween" in starters
    assert st(hass, f"select.{T}_template").attributes["options"] == ["New"] + starters
    names = lambda: sorted(t["name"] for t in mgr.templates.values() if t["name"] not in starters)
    for eid in (f"select.{T}_background_style", f"select.{T}_message_font_1_title", f"select.{T}_message_image_1_header",
                f"light.{T}_background_color_1", f"light.{T}_message_image_1_header_color", f"number.{T}_message_image_1_header_size",
                f"text.{T}_template_name", f"button.{T}_template_save", f"button.{T}_template_save_as_new",
                f"sensor.{T}_template_preview_link", f"select.{T}_template_preview_on"):
        assert st(hass, eid) is not None, eid
        assert er.async_get(hass).async_get(eid).entity_category is None, eid          # all under Controls
    assert not [e for e in hass.states.async_entity_ids("button") if e.startswith(f"button.{T}") and "delete" in e]
    # save without a name: refused
    with pytest.raises(ServiceValidationError):
        await _call(hass, "button", "press", f"button.{T}_template_save")
    await _call(hass, "text", "set_value", f"text.{T}_template_name", value="Wedding")
    await _call(hass, "light", "turn_on", f"light.{T}_background_color_1", rgb_color=[244, 239, 230])
    await _call(hass, "select", "select_option", f"select.{T}_message_font_1_title", option="Great Vibes")
    await _call(hass, "select", "select_option", f"select.{T}_message_image_1_header", option="Event - Wedding rings")
    await _call(hass, "light", "turn_on", f"light.{T}_message_color_1_title", rgb_color=[29, 42, 68])
    assert names() == []                                                          # nothing saved yet
    # the preview link follows the draft (home network, no pairing needed)
    link = st(hass, f"sensor.{T}_template_preview_link").attributes["url"]
    token = link.split("preview=")[1]
    r = await client.get(f"/api/ha_local_screensaver/preview?token={token}")
    d = await r.json()
    assert r.status == 200 and d["name"] == "Wedding" and d["board"]["color"] == "#f4efe6"
    assert d["board"]["font"] == "great-vibes" and d["board"]["header_color"] == "#d9b76a"
    assert d["messages"][0]["text"] == "Wedding"
    assert (await client.get("/api/ha_local_screensaver/preview?token=nope")).status == 404
    await hass.async_block_till_done()
    assert (await client.get(f"/api/ha_local_screensaver/image?v={d['board']['header']['v']}")).status == 200
    # Template preview on Lobby: its screens show the draft for 2 minutes
    await _call(hass, "select", "select_option", f"select.{T}_template_preview_on", option="Lobby")
    c = await (await cfg()).json()
    assert c["settings"]["background"] == "board" and c["settings"]["board"]["color"] == "#f4efe6"
    assert c["messages"][0]["text"] == "Wedding"
    assert (await (await cfg("")).json())["settings"]["background"] == "photos"      # the Default's screens: not
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=125)); await hass.async_block_till_done()
    assert st(hass, f"select.{T}_template_preview_on").state == "Off"
    assert (await (await cfg()).json())["settings"]["background"] == "photos"
    # save, then the screensaver picks it
    await _call(hass, "button", "press", f"button.{T}_template_save")
    assert names() == ["Wedding"]
    assert st(hass, f"select.{T}_template").state == "Wedding"
    sel = "select.ha_screensaver_screensaver_lobby_message_template"
    assert st(hass, sel).attributes["options"] == ["None"] + sorted(starters + ["Wedding"], key=str.lower)
    assert st(hass, sel).state == "None"
    assert er.async_get(hass).async_get(sel).entity_category is None
    await _call(hass, "select", "select_option", "select.ha_screensaver_screensaver_lobby_background", option="Message board")
    await _call(hass, "select", "select_option", sel, option="Wedding")
    assert st(hass, "button.ha_screensaver_screensaver_lobby_message_template_reset") is not None
    b = (await (await cfg()).json())["settings"]
    assert b["board"]["color"] == "#f4efe6" and b["board"]["text_color"] == "#1d2a44" and b["message_font"] == "great-vibes"
    # change it: the screensaver follows after Save only
    await _call(hass, "light", "turn_on", f"light.{T}_background_color_1", rgb_color=[107, 45, 92])
    assert (await (await cfg()).json())["settings"]["board"]["color"] == "#f4efe6"
    await _call(hass, "button", "press", f"button.{T}_template_save")
    assert (await (await cfg()).json())["settings"]["board"]["color"] == "#6b2d5c"
    # save as new: needs its own name
    with pytest.raises(ServiceValidationError):
        await _call(hass, "button", "press", f"button.{T}_template_save_as_new")
    await _call(hass, "text", "set_value", f"text.{T}_template_name", value="Gala")
    await _call(hass, "button", "press", f"button.{T}_template_save_as_new")
    assert names() == ["Gala", "Wedding"]
    assert "Gala" in st(hass, sel).attributes["options"]
    # load one, New starts over
    await _call(hass, "select", "select_option", f"select.{T}_template", option="Wedding")
    assert st(hass, f"text.{T}_template_name").state == "Wedding"
    await _call(hass, "select", "select_option", f"select.{T}_template", option="New")
    assert st(hass, f"text.{T}_template_name").state == "" and st(hass, f"select.{T}_template").state == "New"
    # kept over a restart
    await hass.config_entries.async_reload(entry.entry_id); await hass.async_block_till_done()
    assert len(entry.runtime_data.templates) == 31                    # starters not added again
    assert st(hass, sel).state == "Wedding"


async def test_template_per_calendar_event(hass, media, hass_client_no_auth):
    """A "template: Name" line in an event's description: hidden, and that message shows with the template's look."""
    from homeassistant.core import SupportsResponse
    now = dt_util.utcnow()
    hass.states.async_set("calendar.venue", "on")

    async def get_events(call):
        ev = lambda s, d: {"summary": s, "description": d, "start": (now - timedelta(hours=1)).isoformat(),
                           "end": (now + timedelta(hours=1)).isoformat()}
        return {"calendar.venue": {"events": [ev("Smith Wedding", "<p>Dinner at 7</p><p>Template: wedding</p>"),
                                               ev("Board meeting", "Room B"), ev("Odd", "template: Nope\nHi")]}}
    hass.services.async_register("calendar", "get_events", get_events, supports_response=SupportsResponse.ONLY)
    entry = await _setup(hass, {"calendars": [], "screensavers": {}})
    mgr = entry.runtime_data
    mgr.save_template("Wedding", {"board_color": "#f4efe6", "message_font": "Great Vibes",
                                  "header_file": "Event - Wedding rings.svg"})
    await _call(hass, "select", "select_option", "select.ha_screensaver_default_message_calendar", option="calendar.venue")
    client = await hass_client_no_auth()
    get = lambda: client.get("/api/ha_local_screensaver/config")
    m = (await (await get()).json())["messages"]
    assert [x["sub"] for x in m] == ["Dinner at 7", "Room B", "Hi"]
    assert all("look" not in x for x in m)                          # photos background: the looks don't apply
    await _call(hass, "select", "select_option", "select.ha_screensaver_default_background", option="Message board")
    m = (await (await get()).json())["messages"]
    assert m[0]["look"]["color"] == "#f4efe6" and m[0]["look"]["font"] == "great-vibes"
    assert m[0]["look"]["header"] is not None                       # template images are always cached
    assert "look" not in m[1] and "look" not in m[2]                # no line / unknown name: the screensaver's look


async def test_templates_configure_wizard(hass, media, hass_client_no_auth):
    """Configure -> Message templates: add (with a test link before saving), change, remove."""
    entry = await _setup(hass, {"calendars": [], "screensavers": {"lobby": "Lobby"}})
    mgr = entry.runtime_data
    client = await hass_client_no_auth()
    flow = await _classic(hass, entry)
    assert "templates" in flow["menu_options"]
    flow = await hass.config_entries.options.async_configure(flow["flow_id"], {"next_step_id": "templates"})
    assert flow["menu_options"] == ["template_add", "template_pick", "template_remove", "template_export",
                                    "template_export_all", "template_import", "template_options"]   # the starter templates
    starters = set(mgr.templates)
    flow = await hass.config_entries.options.async_configure(flow["flow_id"], {"next_step_id": "template_add"})
    assert flow["step_id"] == "template_look"
    keys = {str(k): k for k in flow["data_schema"].schema}
    form = {str(k): (k.default() if callable(getattr(k, "default", None)) else None) for k in flow["data_schema"].schema}
    assert {"name", "board_color", "board_color2_on", "header_file", "header_color_on", "footer_color"} <= set(keys)
    form.update(name="", board_color=[20, 40, 60])
    bad = await hass.config_entries.options.async_configure(flow["flow_id"], form)
    assert bad["errors"] == {"name": "template_name_missing"}
    form.update(name="Holiday Party", header_file="Holiday - Christmas trees.svg", board_color2_on=True,
                board_color2=[107, 45, 92], header_color_on=False)
    test = await hass.config_entries.options.async_configure(flow["flow_id"], form)
    assert test["step_id"] == "template_test" and "?preview=" in test["description_placeholders"]["link"]
    token = test["description_placeholders"]["link"].split("preview=")[1]
    d = await (await client.get(f"/api/ha_local_screensaver/preview?token={token}")).json()
    assert d["board"]["color"] == "#14283c" and d["board"]["color2"] == "#6b2d5c" and d["board"]["header_color"] is None
    assert set(mgr.templates) == starters
    back = await hass.config_entries.options.async_configure(flow["flow_id"], {"next": "change"})
    assert back["step_id"] == "template_look"
    test = await hass.config_entries.options.async_configure(flow["flow_id"], form)
    done = await hass.config_entries.options.async_configure(flow["flow_id"], {"next": "save"})
    assert done["type"] == "create_entry"
    (tid, t), = ((k, v) for k, v in mgr.templates.items() if k not in starters)
    assert t["name"] == "Holiday Party" and t["header_file"] == "Holiday - Christmas trees.svg" and t["header_color"] == ""
    assert "Holiday Party" in st(hass, "select.ha_screensaver_screensaver_lobby_message_template").attributes["options"]
    # a second one with the same name: refused
    flow = await _classic(hass, entry)
    flow = await hass.config_entries.options.async_configure(flow["flow_id"], {"next_step_id": "templates"})
    assert flow["menu_options"][:3] == ["template_add", "template_pick", "template_remove"]
    flow = await hass.config_entries.options.async_configure(flow["flow_id"], {"next_step_id": "template_add"})
    bad = await hass.config_entries.options.async_configure(flow["flow_id"], {**form, "name": "holiday party"})
    assert bad["errors"] == {"name": "template_name_taken"}
    # change it
    flow = await _classic(hass, entry)
    flow = await hass.config_entries.options.async_configure(flow["flow_id"], {"next_step_id": "templates"})
    flow = await hass.config_entries.options.async_configure(flow["flow_id"], {"next_step_id": "template_pick"})
    flow = await hass.config_entries.options.async_configure(flow["flow_id"], {"template": tid})
    assert flow["step_id"] == "template_look"
    await hass.config_entries.options.async_configure(flow["flow_id"], {**form, "message_size": "Small"})
    await hass.config_entries.options.async_configure(flow["flow_id"], {"next": "save"})
    assert mgr.templates[tid]["message_size"] == "Small" and len(mgr.templates) == 30
    # remove: a screensaver using it goes back to its own look
    await _call(hass, "select", "select_option", "select.ha_screensaver_screensaver_lobby_message_template", option="Holiday Party")
    flow = await _classic(hass, entry)
    flow = await hass.config_entries.options.async_configure(flow["flow_id"], {"next_step_id": "templates"})
    flow = await hass.config_entries.options.async_configure(flow["flow_id"], {"next_step_id": "template_remove"})
    done = await hass.config_entries.options.async_configure(flow["flow_id"], {"templates": [tid]})
    await hass.async_block_till_done()
    assert set(mgr.templates) == starters and st(hass, "select.ha_screensaver_screensaver_lobby_message_template").state == "None"
    assert "message_template" not in mgr.overrides("lobby")


async def test_starter_images_and_header_colors(hass, media, hass_storage):
    """152 starter images, named by category, copied once (a deleted one stays deleted); images picked before 0.5.0
    keep their own colors."""
    hass_storage["ha_local_screensaver.settings"] = {"version": 1, "minor_version": 1, "key": "ha_local_screensaver.settings",
        "data": {"schema": 2, "layout": 4, "default": {"background": "Message board", "header_file": "crest.png"},
                 "screens": {"lobby": {"footer_file": "line.png"}}, "known_calendars": []}}
    images = media / "Screensaver Images"
    images.mkdir()
    (images / "Border - Flourish.svg").write_text("<svg xmlns='http://www.w3.org/2000/svg'/>")   # mine: kept
    entry = await _setup(hass, {"calendars": [], "screensavers": {"lobby": "Lobby"}})
    mgr = entry.runtime_data
    files = sorted(p.name for p in images.iterdir())
    assert len(files) == 580 and all(" - " in f for f in files)
    assert {f.split(" - ")[0] for f in files} == {"Animal", "Border", "Event", "Fantasy", "Farm", "Geek", "Hero",
                                                 "Holiday", "Music", "Outdoors", "School", "Season", "Sports", "Western",
                                                 # 0.8.4
                                                 "Fall", "Food", "Home", "Kids", "Notice", "Ocean", "Spring", "Summer",
                                                 "Vacation", "Venue", "Weather", "Wildlife", "Winter"}
    assert (images / "Border - Flourish.svg").read_text() == "<svg xmlns='http://www.w3.org/2000/svg'/>"
    assert "currentColor" in (images / "Holiday - Christmas trees.svg").read_text()
    assert mgr.default["header_color"] == "" and mgr.get("lobby", "footer_color") == ""
    assert mgr.get("lobby", "header_color") == "", (mgr.default, mgr.screens)
    (images / "Farm - Cow.svg").unlink()
    await hass.config_entries.async_reload(entry.entry_id); await hass.async_block_till_done()
    assert not (images / "Farm - Cow.svg").exists()
    assert entry.runtime_data.default["header_color"] == ""           # migrated once



# ---------------------------------------------------------------- 0.5.1 ----------------------------------------------------------------
async def test_starter_templates_once(hass, media, hass_storage):
    """29 starter templates named by category, added once: one already there by that name is kept, one removed later
    isn't added again."""
    hass_storage["ha_local_screensaver.settings"] = {"version": 1, "minor_version": 1, "key": "ha_local_screensaver.settings",
        "data": {"schema": 2, "layout": 5, "default": {}, "screens": {}, "known_calendars": [],
                 "templates": {"mine1234": {"name": "Event - Wedding", "board_color": "#000000"}}}}
    entry = await _setup(hass, {"calendars": [], "screensavers": {}})
    mgr = entry.runtime_data
    names = sorted(t["name"] for t in mgr.templates.values())
    assert len(names) == 29 and len(mgr.starter_templates) == 29
    assert {n.split(" - ")[0] for n in names} == {"Holiday", "Event", "Venue"}
    assert mgr.templates["mine1234"]["board_color"] == "#000000"                # mine: kept as it was
    assert "Holiday - 4th of July (color)" in names and "Venue - Meeting (light)" in names
    hal = mgr.template_id("Holiday - Halloween")
    assert mgr.templates[hal]["header_file"] == "Holiday - Halloween pumpkins.svg"
    for t in mgr.templates.values():                                           # every image they use is there
        for f in ("header_file", "footer_file"):
            assert t.get(f, "") in ("", "@logo") or (media / "Screensaver Images" / t[f]).exists(), (t["name"], t[f])
    mgr.remove_template(hal)
    await hass.config_entries.async_reload(entry.entry_id); await hass.async_block_till_done()
    assert entry.runtime_data.template_id("Holiday - Halloween") is None
    assert len(entry.runtime_data.templates) == 28


async def test_screensaver_logo_header_and_controls_under(hass, media, hass_client_no_auth):
    """Message image 1 header = Screensaver logo: each screensaver's own Logo source, in its own colors (Venue - Logo);
    Controls position Bottom of cards."""
    logos = media / "Screensaver Logos"
    logos.mkdir(parents=True, exist_ok=True)
    Image.new("RGBA", (600, 200), (200, 160, 80, 255)).save(logos / "cedar.png")
    entry = await _setup(hass, {"calendars": [], "screensavers": {"lobby": "Lobby"}})
    mgr = await _enable_pickers(hass, entry)
    await _call(hass, "button", "press", "button.ha_screensaver_default_photo_rescan"); await _rescanned(hass, entry)
    await _call(hass, "select", "select_option", "select.ha_screensaver_default_logo_source", option="cedar.png")
    await _call(hass, "select", "select_option", "select.ha_screensaver_screensaver_lobby_background", option="Message board")
    await _call(hass, "select", "select_option", "select.ha_screensaver_screensaver_lobby_message_template", option="Venue - Logo")
    await hass.async_block_till_done()
    client = await hass_client_no_auth()
    b = (await (await client.get("/api/ha_local_screensaver/config?screensaver=lobby")).json())["settings"]["board"]
    assert b["header"] is not None and b["header_color"] is None and b["font"] == "playfair-display"
    r = await client.get(f"/api/ha_local_screensaver/image?v={b['header']['v']}")
    assert r.status == 200 and Image.open(io.BytesIO(await r.read())).size == (600, 200)
    # the pick list offers it (header only)
    hdr = st(hass, "select.ha_screensaver_screensaver_lobby_message_image_1_header").attributes["options"]
    assert hdr[:2] == ["None", "Screensaver logo"]
    assert "Screensaver logo" not in st(hass, "select.ha_screensaver_screensaver_lobby_message_image_2_footer").attributes["options"]
    await _call(hass, "select", "select_option", "select.ha_screensaver_screensaver_lobby_message_image_1_header", option="Screensaver logo")
    assert mgr.get("lobby", "header_file") == "@logo"
    # Controls position: Bottom right corner (0.6.7: the screen's corners)
    await _call(hass, "select", "select_option", "select.ha_screensaver_screensaver_lobby_bottom_right_1", option="Room Controls")
    s = (await (await client.get("/api/ha_local_screensaver/config?screensaver=lobby")).json())["settings"]
    assert s["controls"] and s["controls_corner"] == "right"
    assert (await (await client.get("/api/ha_local_screensaver/config")).json())["settings"]["controls_corner"] == ""


async def test_upgrade_from_050_image_names(hass, media, hass_storage):
    """0.5.1: Message image 1 header / 2 footer: the entity IDs follow the new names once."""
    hass_storage["ha_local_screensaver.settings"] = {"version": 1, "minor_version": 1, "key": "ha_local_screensaver.settings",
        "data": {"schema": 2, "layout": 5, "default": {}, "screens": {"lobby": {}}, "known_calendars": []}}
    entry = MockConfigEntry(domain=DOMAIN, data={}, title="HA Local Screensaver",
                            options={"calendars": [], "screensavers": {"lobby": "Lobby"}})
    entry.add_to_hass(hass)
    dev_reg, ent_reg = dr.async_get(hass), er.async_get(hass)
    dev = dev_reg.async_get_or_create(config_entry_id=entry.entry_id, identifiers={(DOMAIN, "lobby")}, name="Screensaver Lobby")
    for domain, uid, old in (("select", "lobby_header_file", "ha_screensaver_screensaver_lobby_message_header"),
                             ("number", "lobby_footer_size", "ha_screensaver_screensaver_lobby_message_footer_size"),
                             ("light", "lobby_header_color_light", "ha_screensaver_screensaver_lobby_message_header_color")):
        ent_reg.async_get_or_create(domain, DOMAIN, uid, suggested_object_id=old, config_entry=entry, device_id=dev.id)
    assert await async_setup_component(hass, "http", {})
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    await _rescanned(hass, entry)
    for eid in ("number.ha_screensaver_screensaver_lobby_message_image_2_footer_size",
                "light.ha_screensaver_screensaver_lobby_message_image_1_header_color"):
        assert st(hass, eid) is not None, eid
    assert st(hass, "select.ha_screensaver_screensaver_lobby_message_header") is None
    # 0.8.5: the picker is renamed too, and turned off (the Screensaver Editor sets it)
    reg = ent_reg.async_get("select.ha_screensaver_screensaver_lobby_message_image_1_header")
    assert reg is not None and reg.disabled_by is er.RegistryEntryDisabler.INTEGRATION


# ---------------------------------------------------------------- 0.5.2 ----------------------------------------------------------------
async def test_message_height_fade_and_card_look(hass, media, hass_client_no_auth, hass_storage):
    """Message height and Card look are part of templates (starter templates filled in on upgrade without touching
    changes); Message fade is per screensaver; the screensaver's own Card look is used on photos."""
    hass_storage["ha_local_screensaver.settings"] = {"version": 1, "minor_version": 1, "key": "ha_local_screensaver.settings",
        "data": {"schema": 2, "layout": 6, "default": {}, "screens": {"lobby": {}}, "known_calendars": [],
                 "starter_templates": ["Event - Wedding", "Venue - Closed"],
                 "templates": {"w1": {"name": "Event - Wedding", "board_color": "#f4efe6"},           # from 0.5.1
                               "c1": {"name": "Venue - Closed", "board_color": "#000000", "card_look": "Light"}}}}
    entry = await _setup(hass, {"calendars": [], "screensavers": {"lobby": "Lobby"}})
    mgr = entry.runtime_data
    assert mgr.templates["w1"]["card_look"] == "Light" and mgr.templates["w1"]["message_height"] == 47
    assert mgr.templates["c1"]["card_look"] == "Light" and mgr.templates["c1"]["board_color"] == "#000000"  # kept
    assert mgr.templates[mgr.template_id("Event - Birthday")]["card_look"] == "Dark"
    assert st(hass, "select.ha_screensaver_default_card_look").attributes["options"] == ["Dark", "Light", "Match background"]
    n = st(hass, "number.ha_screensaver_screensaver_lobby_message_height")
    assert n.state == "47.0" and n.attributes["min"] == 0 and n.attributes["max"] == 100
    f = st(hass, "number.ha_screensaver_screensaver_lobby_message_fade")
    assert f.state == "0.8" and f.attributes["step"] == 0.1 and f.attributes["max"] == 3
    T = "ha_screensaver_templates"
    assert st(hass, f"number.{T}_message_height") is not None and st(hass, f"select.{T}_card_look") is not None
    assert st(hass, f"number.{T}_message_fade") is None                       # not part of a template
    await _call(hass, "number", "set_value", "number.ha_screensaver_screensaver_lobby_message_fade", value=1.2)
    await _call(hass, "select", "select_option", "select.ha_screensaver_screensaver_lobby_card_look", option="Match background")
    client = await hass_client_no_auth()
    get = lambda: client.get("/api/ha_local_screensaver/config?screensaver=lobby")
    s = (await (await get()).json())["settings"]
    assert s["message_fade"] == 1.2 and s["card_look"] == "auto" and s["board"]["height"] == 47
    assert s["board"]["card_look"] == "auto"
    # a template: its look (card look, height) on the board; the screensaver keeps its own card look for photos
    await _call(hass, "select", "select_option", "select.ha_screensaver_screensaver_lobby_background", option="Message board")
    await _call(hass, "select", "select_option", "select.ha_screensaver_screensaver_lobby_message_template", option="Event - Wedding")
    s = (await (await get()).json())["settings"]
    assert s["board"]["card_look"] == "light" and s["card_look"] == "auto" and s["board"]["height"] == 47
    await _call(hass, "number", "set_value", f"number.{T}_message_height", value=60)
    await _call(hass, "select", "select_option", f"select.{T}_card_look", option="Dark")
    assert mgr.draft["message_height"] == 60 and mgr.draft["card_look"] == "Dark"


# ---------------------------------------------------------------- 0.5.4 ----------------------------------------------------------------
async def test_footer_position_and_message_card(hass, media, hass_client_no_auth):
    """Message image 2 footer position (part of templates) and Message card style Rotate (calendar events' templates
    reach the card)."""
    from homeassistant.core import SupportsResponse
    now = dt_util.utcnow()
    hass.states.async_set("calendar.venue", "on")

    async def get_events(call):
        ev = lambda s, d: {"summary": s, "description": d, "start": (now - timedelta(hours=1)).isoformat(),
                           "end": (now + timedelta(hours=1)).isoformat()}
        return {"calendar.venue": {"events": [ev("Smith Wedding", "template: Event - Wedding")]}}
    hass.services.async_register("calendar", "get_events", get_events, supports_response=SupportsResponse.ONLY)
    entry = await _setup(hass, {"calendars": [], "screensavers": {"lobby": "Lobby"}})
    mgr = entry.runtime_data
    sel = st(hass, "select.ha_screensaver_screensaver_lobby_message_image_2_footer_position")
    assert sel.state == "Under the message" and sel.attributes["options"] == ["Under the message", "At the bottom"]
    card = st(hass, "select.ha_screensaver_screensaver_lobby_message_card_style")
    assert card.state == "List" and card.attributes["options"] == ["List", "Rotate"]
    assert st(hass, "select.ha_screensaver_templates_message_image_2_footer_position") is not None   # in templates
    assert st(hass, "select.ha_screensaver_templates_message_card_style") is None                   # not in templates
    assert all(t["footer_position"] == "Under the message" for t in mgr.templates.values())
    client = await hass_client_no_auth()
    get = lambda: client.get("/api/ha_local_screensaver/config?screensaver=lobby")
    await _call(hass, "select", "select_option", "select.ha_screensaver_screensaver_lobby_message_calendar", option="calendar.venue")
    d = await (await get()).json()
    assert d["settings"]["board"]["footer_pos"] == "under" and d["settings"]["message_card"] == "list"
    assert "look" not in d["messages"][0]                       # List card on photos: no template looks
    await _call(hass, "select", "select_option", "select.ha_screensaver_screensaver_lobby_message_image_2_footer_position", option="At the bottom")
    await _call(hass, "select", "select_option", "select.ha_screensaver_screensaver_lobby_message_card_style", option="Rotate")
    d = await (await get()).json()
    assert d["settings"]["board"]["footer_pos"] == "bottom" and d["settings"]["message_card"] == "rotate"
    assert d["messages"][0]["look"]["color"] == "#f4efe6" and d["messages"][0]["look"]["footer_pos"] == "under"
    assert d["messages"][0]["sub"] == ""                        # the template line is hidden



# ---------------------------------------------------------------- 0.5.5 ----------------------------------------------------------------
async def test_template_export_import(hass, media, hass_client_no_auth):
    """Export (preview page file, Configure code / export all) and import (Configure, preview page into the editor):
    custom images travel inside, starter images by name; names that are taken get (2); nothing is replaced."""
    from custom_components.ha_local_screensaver import transfer
    entry = await _setup(hass, {"calendars": [], "screensavers": {}})
    mgr = entry.runtime_data
    client = await hass_client_no_auth()
    images = media / "Screensaver Images"
    Image.new("RGB", (400, 100), (200, 30, 30)).save(images / "Client logo.png")
    await _call(hass, "button", "press", "button.ha_screensaver_default_photo_rescan"); await _rescanned(hass, entry)
    tid = mgr.save_template("Client Gala", {"board_color": "#112233", "header_file": "Client logo.png",
                                            "footer_file": "Border - Dots.svg", "header_color": ""})
    data = await mgr.async_export(mgr.export_items([tid]))
    assert data["format"] == "ha_local_screensaver.templates" and data["templates"][0]["name"] == "Client Gala"
    assert list(data["images"]) == ["Client logo.png"]                   # starter image: by name only
    code = transfer.to_code(data)
    assert code.startswith("HALS1:") and transfer.parse(code)["templates"][0]["board_color"] == "#112233"
    # the editor's preview link downloads the draft as a file
    T = "ha_screensaver_templates"
    await _call(hass, "select", "select_option", f"select.{T}_template", option="Client Gala")
    token = mgr.draft_token
    r = await client.get(f"/api/ha_local_screensaver/template_export?token={token}")
    assert r.status == 200 and "Client%20Gala.template.json" in r.headers["Content-Disposition"]
    file_text = await r.text()
    assert (await client.get("/api/ha_local_screensaver/template_export?token=nope")).status == 404
    # import that file on "another install": the image arrives, the name is taken here so it gets (2), into the draft
    (images / "Client logo.png").unlink()
    await _call(hass, "select", "select_option", f"select.{T}_template", option="New")
    r = await client.post(f"/api/ha_local_screensaver/template_import?token={token}", data=file_text)
    assert r.status == 200 and (await r.json())["loaded"] == "Client Gala (2)"
    assert (images / "Client logo.png").exists() and "Client logo.png" in mgr.image_files
    assert mgr.draft["name"] == "Client Gala (2)" and mgr.draft["board_color"] == "#112233" and mgr.draft["id"] is None
    assert mgr.template_id("Client Gala (2)") is None                     # unsaved until Template save
    assert (await client.post("/api/ha_local_screensaver/template_import?token=nope", data=file_text)).status == 404
    bad = await client.post(f"/api/ha_local_screensaver/template_import?token={token}", data="{}")
    assert bad.status == 400 and "error" in await bad.json()
    # a file with several templates: choose one
    many = transfer.to_file(await mgr.async_export(mgr.export_items(None)))
    d = await (await client.post(f"/api/ha_local_screensaver/template_import?token={token}", data=many)).json()
    assert len(d["choose"]) == 30
    d = await (await client.post(f"/api/ha_local_screensaver/template_import?token={token}&pick=0", data=many)).json()
    assert d["loaded"] == "Client Gala (2)"
    # Configure: export all (code and a download link), then import two of them
    count = len(mgr.templates)
    flow = await _classic(hass, entry)
    flow = await hass.config_entries.options.async_configure(flow["flow_id"], {"next_step_id": "templates"})
    flow = await hass.config_entries.options.async_configure(flow["flow_id"], {"next_step_id": "template_export_all"})
    assert flow["step_id"] == "template_code"
    code = next(k.default() for k in flow["data_schema"].schema if str(k) == "code")
    link = flow["description_placeholders"]["link"]
    assert code.startswith("HALS1:") and "template_export?token=" in link
    r = await client.get(link[link.index("/api/"):])
    assert r.status == 200 and len(transfer.parse(await r.text())["templates"]) == 30
    done = await hass.config_entries.options.async_configure(flow["flow_id"], {"code": code})
    assert done["type"] == "create_entry"
    flow = await _classic(hass, entry)
    flow = await hass.config_entries.options.async_configure(flow["flow_id"], {"next_step_id": "templates"})
    flow = await hass.config_entries.options.async_configure(flow["flow_id"], {"next_step_id": "template_import"})
    bad = await hass.config_entries.options.async_configure(flow["flow_id"], {"code": "hello"})
    assert bad["errors"] == {"code": "import_invalid"}
    pick = await hass.config_entries.options.async_configure(flow["flow_id"], {"code": code})
    assert pick["step_id"] == "template_import_pick"
    done = await hass.config_entries.options.async_configure(flow["flow_id"], {"templates": ["0", "1"]})
    assert done["type"] == "create_entry" and len(mgr.templates) == count + 2
    names = sorted(t["name"] for t in mgr.templates.values())
    assert "Client Gala (2)" in names and mgr.templates[tid]["name"] == "Client Gala"      # nothing replaced


async def test_screensaver_editor(hass, media, hass_client_no_auth):
    """0.5.6 Screensaver Editor: pick, draft, live message, save (changed only), discard, reset, preview."""
    entry = await _setup(hass, {"calendars": [], "screensavers": {"lobby": "Lobby", "gallery": "Gallery"}})
    mgr = entry.runtime_data
    client = await hass_client_no_auth()
    E = "ha_screensaver_editor"
    assert hass.states.get(f"select.{E}_screensaver").state == "Default"
    assert hass.states.get(f"select.{E}_card_side").state == "Right"
    await _call(hass, "select", "select_option", f"select.{E}_screensaver", option="Lobby")
    # a draft: Lobby doesn't change until Save
    await _call(hass, "select", "select_option", f"select.{E}_card_side", option="Left")
    await _call(hass, "number", "set_value", f"number.{E}_card_width", value=40)
    await hass.async_block_till_done()
    assert hass.states.get(f"select.{E}_card_side").state == "Left"
    assert mgr.get("lobby", "card_side") == "Right" and hass.states.get("select.ha_screensaver_screensaver_lobby_card_side").state == "Right"
    st = hass.states.get(f"sensor.{E}_status")
    assert st.state == "Unsaved changes" and st.attributes["unsaved"] == ["Card side", "Card width"]
    # back to the saved value: nothing to save for it
    await _call(hass, "number", "set_value", f"number.{E}_card_width", value=32)
    assert list(mgr.ed_edits) == ["card_side"]
    # the message goes straight to Lobby
    await _call(hass, "text", "set_value", f"text.{E}_message_text_1_title", value="Welcome")
    assert mgr._own("lobby")["message_text"] == "Welcome" and "message_text" not in mgr.ed_edits
    # preview link: the draft, Lobby's name, the editor bar's status
    r = await client.get(f"/api/ha_local_screensaver/config?editor={mgr.ed_token}")
    d = await r.json()
    assert r.status == 200 and d["settings"]["card_side"] == "left" and d["screensaver"] == "lobby"
    assert d["editor"]["screensaver"] == "Lobby" and d["editor"]["unsaved"] is True
    assert d["messages"][0]["text"] == "Welcome"
    assert (await client.get("/api/ha_local_screensaver/config?editor=nope")).status == 404
    url = hass.states.get(f"sensor.{E}_preview_link").attributes["url"]
    assert url is None or url.endswith(f"?editor={mgr.ed_token}")
    # tablets: Lobby's show the draft while Preview on, then go back
    r = await (await client.get("/api/ha_local_screensaver/config?screensaver=lobby")).json()
    assert r["settings"]["card_side"] == "right"
    await _call(hass, "select", "select_option", f"select.{E}_preview_on", option="Lobby")
    r = await (await client.get("/api/ha_local_screensaver/config?screensaver=lobby")).json()
    assert r["settings"]["card_side"] == "left" and r["screensaver"] == "lobby"
    r2 = await (await client.get("/api/ha_local_screensaver/config?screensaver=gallery")).json()
    assert r2["settings"]["card_side"] == "right"
    await _call(hass, "select", "select_option", f"select.{E}_preview_on", option="Off")
    # Save: only the changed setting becomes Lobby's own
    await _call(hass, "button", "press", f"button.{E}_save")
    await hass.async_block_till_done()
    assert mgr.overrides("lobby") == {"card_side": "Left", "message_text": "Welcome"}
    assert hass.states.get(f"sensor.{E}_status").state == "Saved"
    assert hass.states.get(f"sensor.{E}_status").attributes["own"] == ["Card side"]
    # Default still drives what Lobby didn't change
    await _call(hass, "select", "select_option", f"select.{E}_screensaver", option="Default")
    await _call(hass, "select", "select_option", f"select.{E}_clock_style", option="Panel")
    await _call(hass, "button", "press", f"button.{E}_save")
    assert mgr.get("lobby", "clock_style") == "Panel" and mgr.get("gallery", "clock_style") == "Panel"
    # discard, and picking another screensaver throws unsaved changes away (and says so)
    await _call(hass, "select", "select_option", f"select.{E}_clock_style", option="Shadow")
    await _call(hass, "button", "press", f"button.{E}_discard_changes")
    assert mgr.ed_edits == {} and hass.states.get(f"select.{E}_clock_style").state == "Panel"
    await _call(hass, "select", "select_option", f"select.{E}_clock_style", option="Shadow")
    await _call(hass, "select", "select_option", f"select.{E}_screensaver", option="Lobby")
    await hass.async_block_till_done()
    assert "thrown away" in hass.states.get(f"sensor.{E}_status").attributes["note"]
    assert mgr.get("default", "clock_style") == "Panel"
    # Reset to default: Lobby follows the Default again (its message stays)
    await _call(hass, "button", "press", f"button.{E}_reset_to_default")
    assert mgr.overrides("lobby") == {"message_text": "Welcome"}
    await _call(hass, "select", "select_option", f"select.{E}_screensaver", option="Default")
    await hass.async_block_till_done()
    assert hass.states.get(f"button.{E}_reset_to_default").state == "unavailable"


async def test_screensaver_export_import(hass, media, hass_client_no_auth):
    """0.5.6 screensaver files: logo and template inside, install-only settings left out, weather fallback."""
    from custom_components.ha_local_screensaver import transfer
    entry = await _setup(hass, {"calendars": [], "screensavers": {"lobby": "Lobby"}})
    mgr = entry.runtime_data
    client = await hass_client_no_auth()
    logos = media / "Screensaver Logos"
    logos.mkdir(exist_ok=True)
    Image.new("RGB", (400, 100), (20, 30, 200)).save(logos / "Cedar Hall.png")
    await _call(hass, "button", "press", "button.ha_screensaver_default_photo_rescan"); await _rescanned(hass, entry)
    tid = mgr.save_template("Cedar Wedding", {"board_color": "#223344"})
    for f, v in (("card_side", "Left"), ("logo_file", "Cedar Hall.png"), ("logo_position", "1"),
                 ("message_template", tid), ("weather_entity", "weather.cedar"), ("photo_folder", "Wallpapers"),
                 ("clock_24h", True), ("message_text", "Hi")):
        mgr.set("lobby", f, v)
    data = await mgr.async_export_screensaver("lobby")
    st = data["settings"]
    assert data["format"] == "ha_local_screensaver.screensaver" and data["name"] == "Lobby"
    assert st["card_side"] == "Left" and st["message_template"] == "Cedar Wedding" and st["clock_24h"] is True
    assert "photo_folder" not in st and "message_text" not in st and "calendars_on" not in st
    assert data["template"]["board_color"] == "#223344" and data["logo"]["name"] == "Cedar Hall.png"
    # the editor's preview page downloads it
    E = "ha_screensaver_editor"
    await _call(hass, "select", "select_option", f"select.{E}_screensaver", option="Lobby")
    r = await client.get(f"/api/ha_local_screensaver/screensaver_export?editor={mgr.ed_token}")
    assert r.status == 200 and "Lobby.screensaver.json" in r.headers["Content-Disposition"]
    text = await r.text()
    # "another install": no logo, no template, no weather.cedar, two weather entities
    (logos / "Cedar Hall.png").unlink()
    mgr.logo_files = []
    mgr.templates.pop(tid)
    hass.states.async_set("weather.one", "sunny")
    hass.states.async_set("weather.two", "sunny")
    await _call(hass, "select", "select_option", f"select.{E}_screensaver", option="Default")
    r = await client.post(f"/api/ha_local_screensaver/screensaver_import?editor={mgr.ed_token}", data=text)
    d = await r.json()
    assert r.status == 200 and d["into"] == "Default"
    assert (logos / "Cedar Hall.png").exists() and mgr.template_id("Cedar Wedding")
    assert any("weather.cedar" in n and "kept" in n for n in d["notes"])
    assert mgr.ed_edits["card_side"] == "Left" and mgr.ed_edits["logo_file"] == "Cedar Hall.png"
    assert "weather_entity" not in mgr.ed_edits and mgr.get("default", "card_side") == "Right"   # unsaved
    # a template file isn't a screensaver file
    bad = await client.post(f"/api/ha_local_screensaver/screensaver_import?editor={mgr.ed_token}",
                            data=transfer.to_file(await mgr.async_export(mgr.export_items(None))))
    assert bad.status == 400 and "template file" in (await bad.json())["error"]
    # Configure import saves right away; one weather entity: that one is used; the template already here is kept
    hass.states.async_remove("weather.two")
    mgr.editor_discard()
    notes = await mgr.async_import_screensaver(transfer.parse_screensaver(transfer.to_code(data)), "lobby",
                                               into_editor=False)
    assert mgr.get("lobby", "weather_entity") == "weather.one" and any("used weather.one" in n for n in notes)
    assert any("already here" in n for n in notes)
    # bad values are dropped, not used
    cleaned = transfer.clean_settings({"card_side": "Up", "card_width": 999, "clock_24h": "yes",
                                       "weather_entity": "light.x", "photo_folder": "x"})
    assert cleaned == {"card_width": 50}


async def test_configure_screensaver_export_import(hass, media):
    """Configure: Export a screensaver (code + link), Import a screensaver (saved right away, notes shown)."""
    entry = await _setup(hass, {"calendars": [], "screensavers": {"lobby": "Lobby"}})
    mgr = entry.runtime_data
    mgr.set("lobby", "card_side", "Left")
    r = await _classic(hass, entry)
    assert "screensaver_export" in r["menu_options"] and "screensaver_import" in r["menu_options"]
    r = await hass.config_entries.options.async_configure(r["flow_id"], {"next_step_id": "screensaver_export"})
    r = await hass.config_entries.options.async_configure(r["flow_id"], {"screensaver": "lobby"})
    assert r["step_id"] == "screensaver_code" and "screensaver_export?token=" in r["description_placeholders"]["link"]
    code = r["data_schema"].schema
    code = next(k.default() for k in code if str(k) == "code")
    assert code.startswith("HALS1:")
    await hass.config_entries.options.async_configure(r["flow_id"], {})
    r = await _classic(hass, entry)
    r = await hass.config_entries.options.async_configure(r["flow_id"], {"next_step_id": "screensaver_import"})
    bad = await hass.config_entries.options.async_configure(r["flow_id"], {"code": "nope", "screensaver": "default"})
    assert bad["errors"] == {"code": "ss_import_invalid"}
    r = await hass.config_entries.options.async_configure(r["flow_id"], {"code": code, "screensaver": "default"})
    assert r["step_id"] == "screensaver_import_done" and mgr.get("default", "card_side") == "Left"
    r = await hass.config_entries.options.async_configure(r["flow_id"], {})
    assert r["type"] == "create_entry"


async def test_057_editor_extras(hass, media, hass_client_no_auth):
    """0.5.7: add / save as new screensaver from the editor, sample messages, color swap, template discard,
    uploads, two diagonals, 1-minute message rotate."""
    from custom_components.ha_local_screensaver import transfer
    entry = await _setup(hass, {"calendars": [], "screensavers": {"lobby": "Lobby"}})
    mgr = entry.runtime_data
    client = await hass_client_no_auth()
    E, T = "ha_screensaver_editor", "ha_screensaver_templates"
    assert hass.states.get(f"number.{E}_check_in_alert_after") is None          # removed from the editor
    assert hass.states.get("number.ha_screensaver_screensaver_lobby_message_rotate").attributes["max"] == 60
    # Diagonals
    opts = hass.states.get(f"select.{E}_background_style").attributes["options"]
    assert "Diagonal left to right" in opts and "Diagonal right to left" in opts and "Diagonal" not in opts
    assert transfer.clean_look({"board_style": "Diagonal"})["board_style"] == "Diagonal left to right"
    await _call(hass, "select", "select_option", f"select.{E}_background_style", option="Diagonal right to left")
    assert mgr.page_board(mgr.effective("@editor"))["style"] == "diagonal2"
    # swap colors (draft)
    await _call(hass, "light", "turn_on", f"light.{E}_background_color_2", rgb_color=[255, 0, 0])
    c1 = mgr.get("@editor", "board_color")
    await _call(hass, "button", "press", f"button.{E}_background_colors_swap")
    assert mgr.get("@editor", "board_color") == "#ff0000" and mgr.get("@editor", "board_color2") == c1
    assert mgr.get("default", "board_color") == c1                              # not saved
    await _call(hass, "light", "turn_off", f"light.{E}_background_color_2")
    with pytest.raises(Exception):
        await _call(hass, "button", "press", f"button.{E}_background_colors_swap")
    # template discard
    await _call(hass, "select", "select_option", f"select.{T}_template", option="Event - Wedding")
    saved = mgr.draft["board_color"]
    await _call(hass, "light", "turn_on", f"light.{T}_background_color_1", rgb_color=[0, 255, 0])
    await _call(hass, "button", "press", f"button.{T}_template_discard_changes")
    assert mgr.draft["board_color"] == saved
    # sample messages: only in the editor's previews
    await _call(hass, "select", "select_option", f"select.{E}_background", option="Message board")
    await _call(hass, "text", "set_value", f"text.{E}_sample_1_title", value="Wedding tonight")
    await _call(hass, "select", "select_option", f"select.{E}_sample_1_template", option="Event - Wedding")
    await _call(hass, "text", "set_value", f"text.{E}_sample_2_content", value="Doors at 6")
    d = await (await client.get(f"/api/ha_local_screensaver/config?editor={mgr.ed_token}")).json()
    assert [m["text"] for m in d["messages"]] == ["Wedding tonight", ""] and "look" in d["messages"][0]
    r = await (await client.get("/api/ha_local_screensaver/config")).json()
    assert r["messages"] == []
    # uploads: picked in the draft, never replace a file
    png = media / "x.png"
    Image.new("RGB", (60, 20), (1, 2, 3)).save(png)
    blob = png.read_bytes()
    r = await client.post(f"/api/ha_local_screensaver/upload?kind=logo&name=Client.png&editor={mgr.ed_token}", data=blob)
    assert r.status == 200 and (await r.json())["saved"] == "Client.png"
    assert (media / "Screensaver Logos" / "Client.png").exists() and mgr.get("@editor", "logo_file") == "Client.png"
    r = await client.post(f"/api/ha_local_screensaver/upload?kind=logo&name=Client.png&editor={mgr.ed_token}", data=blob)
    assert (await r.json())["saved"] == "Client (2).png"
    r = await client.post(f"/api/ha_local_screensaver/upload?kind=footer&name=Line.png&token={mgr.draft_token}", data=blob)
    assert r.status == 200 and mgr.draft["footer_file"] == "Line.png" and "Line.png" in mgr.image_files
    bad = await client.post(f"/api/ha_local_screensaver/upload?kind=header&name=a.png&editor={mgr.ed_token}", data=b"nope")
    assert bad.status == 400
    assert (await client.post(f"/api/ha_local_screensaver/upload?kind=logo&name=a.png&token={mgr.draft_token}",
                              data=blob)).status == 400                          # templates have no logo
    assert (await client.post("/api/ha_local_screensaver/upload?kind=logo&name=a.png&editor=nope", data=blob)).status == 404
    # Save as new screensaver: a copy of the draft (unsaved changes included); Lobby itself unchanged
    await _call(hass, "select", "select_option", f"select.{E}_screensaver", option="Lobby")
    await _call(hass, "select", "select_option", f"select.{E}_card_side", option="Left")
    with pytest.raises(Exception):
        await _call(hass, "button", "press", f"button.{E}_save_as_new_screensaver")   # no name yet
    await _call(hass, "text", "set_value", f"text.{E}_new_screensaver_name", value="Lobby")
    with pytest.raises(Exception):
        await _call(hass, "button", "press", f"button.{E}_save_as_new_screensaver")   # taken
    await _call(hass, "text", "set_value", f"text.{E}_new_screensaver_name", value="Gallery 2")
    await _call(hass, "button", "press", f"button.{E}_save_as_new_screensaver")
    await hass.async_block_till_done()
    mgr = entry.runtime_data                                                     # reloaded
    assert mgr.screensavers["gallery_2"] == "Gallery 2" and mgr.ed_key == "gallery_2"
    assert mgr.get("gallery_2", "card_side") == "Left" and mgr.get("lobby", "card_side") == "Right"
    assert hass.states.get(f"select.{E}_screensaver").state == "Gallery 2"
    assert mgr.samples[0]["text"] == "Wedding tonight"                          # samples kept
    # Add screensaver: follows the Default
    await _call(hass, "text", "set_value", f"text.{E}_new_screensaver_name", value="Patio")
    await _call(hass, "button", "press", f"button.{E}_add_screensaver")
    await hass.async_block_till_done()
    mgr = entry.runtime_data
    assert mgr.overrides("patio") == {} and mgr.ed_key == "patio"
    assert hass.states.get("select.ha_screensaver_screensaver_patio_card_side") is not None


async def test_057_dashboard_pairing(hass, media, hass_client_no_auth):
    """Pairing from the Screensaver Editor: only with the Configure toggle (and Pairing mode); codes never shown;
    wrong codes pause it; a good code pairs and reloads; the toggle survives other Configure steps."""
    entry = await _setup(hass, {"calendars": [], "screensavers": {"lobby": "Lobby"}, "access": "pairing"})
    client = await hass_client_no_auth()
    E = "ha_screensaver_editor"
    assert hass.states.get(f"button.{E}_pair_device").state == "unavailable"     # off by default
    # turn it on in Configure > Access
    r = await _classic(hass, entry)
    r = await hass.config_entries.options.async_configure(r["flow_id"], {"next_step_id": "access"})
    r = await hass.config_entries.options.async_configure(r["flow_id"], {"access": "pairing", "dashboard_pairing": True})
    await hass.async_block_till_done()
    mgr = entry.runtime_data
    assert mgr.dashboard_pairing and hass.states.get(f"button.{E}_pair_device") is not None
    # another Configure step keeps it
    r = await _classic(hass, entry)
    r = await hass.config_entries.options.async_configure(r["flow_id"], {"next_step_id": "install_name"})
    r = await hass.config_entries.options.async_configure(r["flow_id"], {"install_name": ""})
    await hass.async_block_till_done()
    mgr = entry.runtime_data
    assert mgr.dashboard_pairing
    req = await (await client.post("/api/ha_local_screensaver/pair/start")).json()
    await hass.async_block_till_done()
    st = hass.states.get(f"sensor.{E}_pairing_waiting")
    assert st.state == "1" and req["code"] not in str(st.attributes)             # the code isn't shown
    await _call(hass, "text", "set_value", f"text.{E}_pairing_device_name", value="Lobby Door")
    await _call(hass, "select", "select_option", f"select.{E}_pairing_screensaver", option="Lobby")
    wrong = "000000" if req["code"] != "000000" else "111111"
    for _ in range(5):
        await _call(hass, "text", "set_value", f"text.{E}_pairing_code", value=wrong)
        with pytest.raises(Exception):
            await _call(hass, "button", "press", f"button.{E}_pair_device")
    await _call(hass, "text", "set_value", f"text.{E}_pairing_code", value=req["code"])
    with pytest.raises(Exception, match="Too many"):
        await _call(hass, "button", "press", f"button.{E}_pair_device")
    mgr.pair_fails = []
    await _call(hass, "button", "press", f"button.{E}_pair_device")
    await hass.async_block_till_done()
    mgr = entry.runtime_data
    assert mgr.tablets["lobby_door"]["screensaver"] == "lobby"
    assert "Paired Tablet Lobby Door" in hass.states.get(f"sensor.{E}_pairing_waiting").attributes["note"]
    r = await client.get("/api/ha_local_screensaver/pair/status", params={"id": req["id"]})
    assert (await r.json())["state"] == "paired"
    # Open mode: no dashboard pairing even with the toggle on
    r = await _classic(hass, entry)
    r = await hass.config_entries.options.async_configure(r["flow_id"], {"next_step_id": "access"})
    await hass.config_entries.options.async_configure(r["flow_id"], {"access": "open", "dashboard_pairing": True})
    await hass.async_block_till_done()
    assert hass.states.get(f"button.{E}_pair_device") is None or hass.states.get(f"button.{E}_pair_device").state == "unavailable"


async def test_058_create_flow_and_add_photos(hass, media, hass_client_no_auth):
    """0.5.8: Create screensaver (Start fresh / Copy of ...) with a ready note and name check; Add photos shrinks and
    saves into the edited screensaver's folder (only the shrunk copy), then rescans it."""
    entry = await _setup(hass, {"calendars": [], "screensavers": {"lobby": "Lobby"}, "photo_size": "1080p"})
    mgr = entry.runtime_data
    client = await hass_client_no_auth()
    E = "ha_screensaver_editor"
    # name check shows on the Status sensor
    await _call(hass, "text", "set_value", f"text.{E}_new_screensaver_name", value="Lobby")
    assert "already" in hass.states.get(f"sensor.{E}_status").attributes["new_name_error"]
    await _call(hass, "text", "set_value", f"text.{E}_new_screensaver_name", value="Patio")
    st = hass.states.get(f"sensor.{E}_status").attributes
    assert st["new_name"] == "Patio" and st["new_name_error"] is None
    # Copy of Lobby
    await _call(hass, "select", "select_option", f"select.{E}_screensaver", option="Lobby")
    await _call(hass, "select", "select_option", f"select.{E}_card_side", option="Left")
    assert hass.states.get(f"select.{E}_new_screensaver_start").attributes["options"] == ["Start fresh", "Copy of Lobby"]
    await _call(hass, "select", "select_option", f"select.{E}_new_screensaver_start", option="Copy of Lobby")
    await _call(hass, "button", "press", f"button.{E}_create_screensaver")
    await hass.async_block_till_done()
    mgr = entry.runtime_data
    assert mgr.ed_key == "patio" and mgr.get("patio", "card_side") == "Left"
    assert hass.states.get(f"sensor.{E}_status").attributes["created"] == "Patio"
    assert hass.states.get(f"select.{E}_screensaver").state == "Patio"
    # Add photos: into Patio's folder, as a master (0.9.17: shrunk to the Upload size, 4K), JPEG
    await _call(hass, "text", "set_value", f"text.{E}_photo_folder_path", value="Wallpapers")
    big = io.BytesIO()
    Image.new("RGB", (4000, 3000), (10, 200, 30)).save(big, "PNG")
    r = await client.post(f"/api/ha_local_screensaver/upload?kind=photo&name=Beach.png&editor={mgr.ed_token}",
                          data=big.getvalue())
    d = await r.json()
    assert r.status == 200 and d["saved"] == "Beach.jpg" and d["folder"] == "Wallpapers"
    with Image.open(media / "Wallpapers" / "Beach.jpg") as im:
        assert im.size == (3840, 2880) and im.format == "JPEG"
    assert not (media / "Wallpapers" / "Beach.png").exists()
    await _rescanned(hass, entry)
    assert "Beach.jpg" in mgr.index.get("Wallpapers", {})
    r = await client.post(f"/api/ha_local_screensaver/upload?kind=photo&name=Beach.png&editor={mgr.ed_token}",
                          data=big.getvalue())
    assert (await r.json())["saved"] == "Beach (2).jpg"
    bad = await client.post(f"/api/ha_local_screensaver/upload?kind=photo&name=x.gif&editor={mgr.ed_token}", data=b"x")
    assert bad.status == 400
    assert (await client.post(f"/api/ha_local_screensaver/upload?kind=photo&name=a.jpg&token={mgr.draft_token}",
                              data=big.getvalue())).status == 400               # templates: no photos


async def test_059_catalog(hass, media, hass_client_no_auth):
    """0.5.9 Catalog: lists pictures (starters by category, yours first), logos and a folder's photos; serves files
    and thumbnails; uses a picture in the draft; uploads without picking; removes a photo."""
    entry = await _setup(hass, {"calendars": [], "screensavers": {"lobby": "Lobby"}})
    mgr = entry.runtime_data
    client = await hass_client_no_auth()
    E = "ha_screensaver_editor"
    await _call(hass, "text", "set_value", f"text.{E}_photo_folder_path", value="Wallpapers")
    await _rescanned(hass, entry)
    tok = mgr.ed_token
    d = await (await client.get(f"/api/ha_local_screensaver/catalog?editor={tok}")).json()
    assert d["editor"] == "screensaver" and d["folder"] == "Wallpapers" and len(d["photos"]) == 2
    cats = [i["category"] for i in d["images"]]
    assert "Border" in cats and "look" in d
    first = d["images"][0]
    r = await client.get(f"/api/ha_local_screensaver/catalog_file?kind=image&name={first['file']}&editor={tok}")
    assert r.status == 200
    r = await client.get(f"/api/ha_local_screensaver/catalog_file?kind=photo&name={d['photos'][0]}&folder=Wallpapers&editor={tok}")
    assert r.status == 200 and r.headers["Content-Type"] == "image/jpeg"
    assert any(n.startswith("thumb_") for n in os.listdir(mgr.cache_dir))
    assert (await client.get(f"/api/ha_local_screensaver/catalog_file?kind=image&name=../x.svg&editor={tok}")).status in (400, 404)
    assert (await client.get(f"/api/ha_local_screensaver/catalog_file?kind=image&name=nope.svg&editor={tok}")).status == 404
    # use as footer (draft), and a template token can't use logos or see photos
    r = await client.post(f"/api/ha_local_screensaver/catalog_use?kind=footer&name={first['file']}&editor={tok}")
    assert r.status == 200 and mgr.ed_edits["footer_file"] == first["file"]
    t = await (await client.get(f"/api/ha_local_screensaver/catalog?token={mgr.draft_token}")).json()
    assert t["editor"] == "template" and "photos" not in t
    assert (await client.get(f"/api/ha_local_screensaver/catalog_file?kind=photo&name=x&token={mgr.draft_token}")).status == 404
    # upload without picking
    png = io.BytesIO(); Image.new("RGB", (50, 20), (1, 2, 3)).save(png, "PNG")
    r = await client.post(f"/api/ha_local_screensaver/upload?kind=header&name=Mine.png&pick=0&editor={tok}", data=png.getvalue())
    assert r.status == 200 and "header_file" not in mgr.ed_edits
    d = await (await client.get(f"/api/ha_local_screensaver/catalog?editor={tok}")).json()
    assert d["images"][0]["category"] == "Yours" and d["images"][0]["file"] == "Mine.png"
    # 0.6.6: the normal Catalog can't remove photos (the Manage catalog moves them to Trash)
    rel = d["photos"][0]
    r = await client.post(f"/api/ha_local_screensaver/photo_remove?folder=Wallpapers&name={rel}&editor={tok}")
    assert r.status in (404, 405) and (media / "Wallpapers" / rel).exists()
    assert (await client.get("/api/ha_local_screensaver/catalog?editor=nope")).status == 404


async def test_0510_new_template_flow(hass, media):
    """0.5.10: the New template page works like New screensaver: name check, Start fresh / Copy of, Create template
    opens it; Template status shows Saved / Unsaved changes and what's unsaved."""
    entry = await _setup(hass, {"calendars": [], "screensavers": {}})
    mgr = entry.runtime_data
    T = "ha_screensaver_templates"
    await _call(hass, "select", "select_option", f"select.{T}_template", option="Event - Wedding")
    assert hass.states.get(f"sensor.{T}_template_status").state == "Saved"
    await _call(hass, "light", "turn_on", f"light.{T}_background_color_1", rgb_color=[0, 0, 255])
    st = hass.states.get(f"sensor.{T}_template_status")
    assert st.state == "Unsaved changes" and st.attributes["unsaved"] == ["Background color 1"]
    await _call(hass, "text", "set_value", f"text.{T}_new_template_name", value="Event - Wedding")
    assert "already" in hass.states.get(f"sensor.{T}_template_status").attributes["new_name_error"]
    await _call(hass, "text", "set_value", f"text.{T}_new_template_name", value="Smith Wedding")
    assert hass.states.get(f"sensor.{T}_template_status").attributes["new_name"] == "Smith Wedding"
    assert hass.states.get(f"select.{T}_new_template_start").attributes["options"] == ["Start fresh", "Copy of Event - Wedding"]
    await _call(hass, "select", "select_option", f"select.{T}_new_template_start", option="Copy of Event - Wedding")
    await _call(hass, "button", "press", f"button.{T}_create_template")
    tid = mgr.template_id("Smith Wedding")
    assert tid and mgr.templates[tid]["board_color"] == "#0000ff"                # unsaved change copied
    assert hass.states.get(f"select.{T}_template").state == "Smith Wedding"
    st = hass.states.get(f"sensor.{T}_template_status")
    assert st.state == "Saved" and st.attributes["created"] == "Smith Wedding"
    assert mgr.templates[mgr.template_id("Event - Wedding")]["board_color"] != "#0000ff"   # original not changed
    with pytest.raises(Exception):
        await _call(hass, "button", "press", f"button.{T}_create_template")      # no name
    # Start fresh: the Default's look
    await _call(hass, "text", "set_value", f"text.{T}_new_template_name", value="Plain")
    await _call(hass, "select", "select_option", f"select.{T}_new_template_start", option="Start fresh")
    await _call(hass, "button", "press", f"button.{T}_create_template")
    assert mgr.templates[mgr.template_id("Plain")]["board_color"] == mgr.get("default", "board_color")


async def test_0511_fixed_editor_ids(hass, media):
    """0.5.11: with an install name, the Screensaver Editor's and Message Templates' entity IDs stay fixed (one
    dashboard for every install); old install-name IDs move to them, IDs you renamed yourself don't."""
    from homeassistant.helpers import entity_registry as er
    entry = await _setup(hass, {"calendars": [], "screensavers": {"lobby": "Lobby"}, "install_name": "Unimatrix"})
    assert hass.states.get("select.ha_screensaver_editor_background") is not None
    assert hass.states.get("select.ha_screensaver_templates_template") is not None
    assert hass.states.get("select.ha_screensaver_templates_template_for_all_screens") is not None
    assert hass.states.get("select.ha_screensaver_default_background") is not None   # others keep the name
    reg = er.async_get(hass)
    # an old install-name ID and one renamed by hand
    reg.async_update_entity("select.ha_screensaver_editor_card_side", new_entity_id="select.ha_screensaver_editor_unimatrix_card_side")
    reg.async_update_entity("select.ha_screensaver_editor_clock_style", new_entity_id="select.server_clock_style")
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert reg.async_get("select.ha_screensaver_editor_card_side") is not None
    assert reg.async_get("select.ha_screensaver_editor_clock_style") is not None        # renamed by hand: put back
    # Template for all screens = the Default's template, right away
    mgr = entry.runtime_data
    await _call(hass, "select", "select_option", "select.ha_screensaver_templates_template_for_all_screens",
                option="Event - Wedding")
    assert mgr.get("default", "message_template") == mgr.template_id("Event - Wedding")
    assert hass.states.get("select.ha_screensaver_default_message_template").state == "Event - Wedding"


async def test_0512_bad_photo_upload(hass, media, hass_client_no_auth):
    """A file that isn't a readable photo gets a 400 with a message, not a server error."""
    entry = await _setup(hass, {"calendars": [], "screensavers": {}})
    mgr = entry.runtime_data
    client = await hass_client_no_auth()
    await _call(hass, "text", "set_value", "text.ha_screensaver_editor_photo_folder_path", value="Wallpapers")
    r = await client.post(f"/api/ha_local_screensaver/upload?kind=photo&name=x.jpg&editor={mgr.ed_token}", data=b"not a photo")
    assert r.status == 400 and "isn't a photo" in (await r.json())["error"]


async def test_0512_template_preview_images_pairing(hass, media, hass_client_no_auth):
    """Pairing mode: the Template preview page's header/footer pictures come through with its preview key (they
    were refused, so a manager's computer saw the template without its pictures)."""
    entry = await _setup(hass, {"calendars": [], "screensavers": {}, "access": "pairing"})
    mgr = entry.runtime_data
    client = await hass_client_no_auth()
    await _call(hass, "select", "select_option", "select.ha_screensaver_templates_template", option="Event - Wedding")
    await hass.async_block_till_done()
    d = await (await client.get(f"/api/ha_local_screensaver/preview?token={mgr.draft_token}")).json()
    v = (d["board"].get("header") or d["board"].get("footer"))["v"]
    assert (await client.get(f"/api/ha_local_screensaver/image?v={v}")).status in (401, 403)      # no key: refused
    r = await client.get(f"/api/ha_local_screensaver/image?v={v}&preview={mgr.draft_token}")
    assert r.status == 200
    assert (await client.get(f"/api/ha_local_screensaver/image?v={v}&preview=nope")).status == 404


async def test_0513_preview_cards(hass, media, hass_client_no_auth):
    """Preview cards (Message Templates): the Template preview reply says to show sample cards; kept over restarts."""
    entry = await _setup(hass, {"calendars": [], "screensavers": {}})
    mgr = entry.runtime_data
    client = await hass_client_no_auth()
    T = "ha_screensaver_templates"
    d = await (await client.get(f"/api/ha_local_screensaver/preview?token={mgr.draft_token}")).json()
    assert d["cards"] is False and hass.states.get(f"switch.{T}_preview_cards").state == "off"
    await _call(hass, "switch", "turn_on", f"switch.{T}_preview_cards")
    d = await (await client.get(f"/api/ha_local_screensaver/preview?token={mgr.draft_token}")).json()
    assert d["cards"] is True and d["board"]["card_look"] in ("dark", "light")
    await hass.config_entries.async_reload(entry.entry_id); await hass.async_block_till_done()
    assert entry.runtime_data.preview_cards is True
