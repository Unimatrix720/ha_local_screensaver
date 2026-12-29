"""0.8.2: Full Brightness Mode (Tablet), Device Upkeep (timed / after-restart refresh, Refresh now), Uses Fully
Kiosk, the picked device's Fully Kiosk controls, Kiosk Mode for admins only."""
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from homeassistant.core import Context
from homeassistant.helpers import issue_registry as ir
from homeassistant.util import dt as dt_util

from custom_components.ha_local_screensaver import schedules, upkeep
from custom_components.ha_local_screensaver.const import DOMAIN
from tests.test_080_devices import _fully
from tests.test_screensaver import _call, _pair, _setup, media, st  # noqa: F401

M = "ha_screensaver_management"


def _coord(hass, dev):
    from homeassistant.helpers import device_registry as dr
    entry = hass.config_entries.async_get_entry(next(iter(dr.async_get(hass).async_get(dev.id).config_entries)))
    entry.runtime_data.fully = SimpleNamespace(setConfigurationString=AsyncMock(), setConfigurationBool=AsyncMock(),
                                               getScreenshot=AsyncMock(return_value=b"png"))
    entry.runtime_data.async_request_refresh = AsyncMock()
    return entry.runtime_data


async def test_082_full_mode(hass, media):
    # upgrade: an unchanged Standard leaves screen brightness to the tablet, anything else keeps setting it
    mgr = SimpleNamespace()
    schedules.load(mgr, {"schedules": {"standard": {"name": "Standard", "steps": schedules.OLD_STANDARD},
                                       "night": {"name": "Night", "steps": [{"at": "time", "time": "22:00",
                                                                             "saver": 1, "full": 50}]}}})
    assert mgr.schedules["standard"]["full_mode"] == "tablet" and mgr.schedules["night"]["full_mode"] == "tablet"
    # 0.8.3: every schedule switches to Tablet once; after that, an admin's Set by schedule stays
    schedules.load(mgr, {"full_083": True, "schedules": {"night": {"name": "Night", "full_mode": "set", "steps": [
        {"at": "time", "time": "22:00", "saver": 1, "full": 50}]}}})
    assert mgr.schedules["night"]["full_mode"] == "set"
    entry = await _setup(hass, {"calendars": [], "screensavers": {}})
    mgr = entry.runtime_data
    assert mgr.schedules["standard"]["full_mode"] == "tablet"                           # a new install
    assert st(hass, f"select.{M}_full_brightness_mode").state == "Tablet"
    await _call(hass, "text", "set_value", f"text.{M}_schedule_name", value="Lobby")
    await _call(hass, "button", "press", f"button.{M}_add_schedule")
    assert mgr.schedules["lobby"]["full_mode"] == "tablet"                              # new ones too
    await _call(hass, "select", "select_option", f"select.{M}_full_brightness_mode", option="Set by schedule")
    assert mgr.schedules["lobby"]["full_mode"] == "set"
    attrs = st(hass, f"sensor.{M}_device_schedules").attributes
    assert attrs["full_tablet"] is False and "/" in attrs["now"]
    assert {r["name"]: r["full"] for r in attrs["schedules"]} == {"Standard": "Tablet", "Lobby": "Set"}


async def test_082_tablet_write_clears_fully(hass, media):
    await _setup(hass, {"calendars": [], "screensavers": {}})
    dev = _fully(hass, settings={"screenBrightness": "120"})
    coord = _coord(hass, dev)
    fd = next(f for f in schedules.fully_devices(hass) if f.id == dev.id)
    calls = []

    async def fake(_self, domain, service, data, blocking=False):
        calls.append((domain, service, data.get("entity_id")))
    from homeassistant.core import ServiceRegistry
    with patch.object(ServiceRegistry, "async_call", fake):
        await schedules._write(hass, fd, (12, None), None)
    assert [c[:2] for c in calls] == [("number", "set_value")]                          # only the screensaver level
    coord.fully.setConfigurationString.assert_awaited_once_with("screenBrightness", "")
    fd.settings["screenBrightness"] = ""
    hass.states.async_set(fd.ents["screensaverBrightness"], "12")
    assert schedules.levels(hass, fd) == (12, None)                                     # cleared = matches Tablet
    coord.fully.setConfigurationString.reset_mock()
    with patch.object(ServiceRegistry, "async_call", fake):
        await schedules._write(hass, fd, (12, None), None)
    coord.fully.setConfigurationString.assert_not_awaited()                             # already cleared


async def test_082_timed_and_restart_refresh(hass, media, hass_client_no_auth):
    entry = await _setup(hass, {"calendars": [], "screensavers": {}, "access": "pairing"})
    client = await hass_client_no_auth()
    await _pair(hass, entry, client, "Front Desk", "default")
    await _pair(hass, entry, await hass_client_no_auth(), "Lobby TV", "default")
    mgr = entry.runtime_data
    tids = {r["name"]: t for t, r in mgr.tablets.items()}
    mgr.tablets[tids["Lobby TV"]].update(address="10.0.0.9", ip="10.0.0.9")        # a TV elsewhere
    dev = _fully(hass, addr=mgr.tablet_address(tids["Front Desk"]))
    mgr.link_fully()
    fd = next(f for f in schedules.fully_devices(hass, mgr) if f.id == dev.id)
    saver = fd.ents["screensaver"]
    pressed, bumped = [], []
    clock = [dt_util.utcnow()]

    async def fake_call(_self, domain, service, data, blocking=False, **kw):
        pressed.append(data["entity_id"])
    from homeassistant.core import ServiceRegistry
    mgr.bump = lambda key, what: bumped.append((key, what))
    with patch.object(upkeep, "_now", lambda: clock[0]), \
            patch.object(ServiceRegistry, "async_call", fake_call):
        async def tick(minutes):
            clock[0] += timedelta(minutes=minutes)
            await upkeep.async_tick(mgr)
        hass.states.async_set(saver, "on")
        await tick(0)
        await tick(60)
        assert pressed == []                                                            # 1 h: not yet
        hass.states.async_set(saver, "off")                                             # a touch: count restarts
        await tick(1)
        hass.states.async_set(saver, "on")
        await tick(1)
        await tick(90)
        assert pressed == []
        await tick(31)
        assert pressed == [fd.ents["loadStartUrl"]]                                     # 2 h of screensaver
        assert ("tablet:" + tids["Front Desk"], "reload") in bumped
        row = next(r for r in st(hass, f"sensor.{M}_devices").attributes["tablets"] if r["name"] == "Front Desk")
        assert row["refresh"].startswith("Every 2 h · ")
        tv = next(r for r in st(hass, f"sensor.{M}_devices").attributes["tablets"] if r["name"] == "Lobby TV")
        assert tv["refresh"] == "Refresh now only"
        # page refresh off for the device: no timed refresh
        mgr.refresh["tablet:" + tids["Front Desk"]]["on"] = False
        pressed.clear()
        await tick(300)
        assert pressed == []
        # after a Home Assistant restart: every device, page refresh on or off; non-Fully ones only when included
        bumped.clear()
        mgr.upkeep_restart = {"at": clock[0] + timedelta(seconds=60), "done": set()}
        await tick(0)
        assert pressed == []
        await tick(2)
        assert pressed == [fd.ents["loadStartUrl"]] and ("tablet:" + tids["Lobby TV"], "reload") not in bumped
        assert "after the Home Assistant restart" in st(hass, f"sensor.{M}_status").state
        await tick(1)
        assert len(pressed) == 1                                                        # once per device
        mgr.upkeep["non_fully"] = True
        mgr.upkeep_restart = {"at": clock[0], "done": set()}
        await tick(1)
        assert ("tablet:" + tids["Lobby TV"], "reload") in bumped
        await tick(15)
        assert mgr.upkeep_restart is None


async def test_082_uses_fully_and_controls(hass, media, hass_client_no_auth, hass_admin_user):
    entry = await _setup(hass, {"calendars": [], "screensavers": {}, "access": "pairing"})
    client = await hass_client_no_auth()
    await _pair(hass, entry, client, "Front Desk", "default")
    mgr = entry.runtime_data
    tid = next(iter(mgr.tablets))
    dev = _fully(hass, addr=mgr.tablet_address(tid))
    coord = _coord(hass, dev)
    mgr.link_fully()
    mgr._notify(M)
    await hass.async_block_till_done()
    fd = next(f for f in schedules.fully_devices(hass, mgr) if f.id == dev.id)
    # the picked device's Fully controls follow Fully's own entities
    hass.states.async_set(fd.ents["batteryLevel"], "87")
    hass.states.async_set(fd.ents["plugged"], "on")
    hass.states.async_set(fd.ents["screenOn"], "on")
    hass.states.async_set(fd.ents["kioskMode"], "off")
    await hass.async_block_till_done()
    bat = st(hass, f"sensor.{M}_device_battery")
    assert bat.state == "87" and bat.attributes["charging"] is True
    assert st(hass, f"binary_sensor.{M}_device_screen").state == "on"
    assert st(hass, f"switch.{M}_device_kiosk_mode").state == "off"
    assert st(hass, f"image.{M}_device_screenshot") is not None
    # Kiosk Mode: admins only
    other = await hass.auth.async_create_user("Front Desk", group_ids=["system-users"])
    with patch("custom_components.ha_local_screensaver.accounts.is_admin", lambda mgr, ctx: ctx.user_id ==
               hass_admin_user.id):
        try:
            await hass.services.async_call("switch", "turn_on", {"entity_id": f"switch.{M}_device_kiosk_mode"},
                                           blocking=True, context=Context(user_id=other.id))
            raise AssertionError("not an admin")
        except Exception as err:  # noqa: BLE001
            assert "Only an admin" in str(err)
        await hass.services.async_call("switch", "turn_on", {"entity_id": f"switch.{M}_device_kiosk_mode"},
                                       blocking=True, context=Context(user_id=hass_admin_user.id))
    coord.fully.setConfigurationBool.assert_awaited_once_with("kioskMode", True)
    # Uses Fully Kiosk off: no Fully checks, not schedulable, its controls unavailable
    ir.async_create_issue(hass, DOMAIN, "fully_checks", is_fixable=False, severity=ir.IssueSeverity.WARNING,
                          translation_key="fully_checks", translation_placeholders={"lines": "x"})
    mgr._fully_issue = "x"                                                              # as if it were raised
    await _call(hass, "switch", "turn_off", f"switch.{M}_device_uses_fully_kiosk")
    await hass.async_block_till_done()
    assert mgr.tablets[tid]["no_fully"] is True
    assert dev.id not in {f.id for f in schedules.fully_devices(hass, mgr)}
    row = st(hass, f"sensor.{M}_devices").attributes["tablets"][0]
    assert row["schedule"] == "No Fully (by choice)" and row["no_fully"] is True
    assert st(hass, f"sensor.{M}_device_battery").state == "unavailable"
    assert ir.async_get(hass).async_get_issue(DOMAIN, "fully_checks") is None
    srow = st(hass, f"sensor.{M}_device_schedules").attributes["devices"][0]
    assert srow["status"] == "no Fully (by choice)" and srow["no_fully"] is True
    # Refresh now: a non-Fully device reloads its screensaver page
    bumped = []
    mgr.bump = lambda key, what: bumped.append((key, what))
    await _call(hass, "button", "press", f"button.{M}_refresh_now")
    assert bumped == [("tablet:" + tid, "reload")]
    assert "Front Desk refreshed: screensaver reloaded" in st(hass, f"sensor.{M}_status").state
    await _call(hass, "switch", "turn_on", f"switch.{M}_device_uses_fully_kiosk")
    assert "no_fully" not in mgr.tablets[tid]


async def test_082_settings_and_new_devices(hass, media, hass_client_no_auth):
    entry = await _setup(hass, {"calendars": [], "screensavers": {}, "access": "pairing"})
    mgr = entry.runtime_data
    assert st(hass, f"switch.{M}_refresh_after_ha_restart").state == "on"
    assert st(hass, f"switch.{M}_include_non_fully_devices").state == "off"
    await _call(hass, "number", "set_value", f"number.{M}_new_device_refresh_every", value=3)
    await _call(hass, "switch", "turn_off", f"switch.{M}_new_device_page_refresh")
    client = await hass_client_no_auth()
    await _pair(hass, entry, client, "Suite 101", "default")
    mgr = entry.runtime_data
    vk = "tablet:" + next(iter(mgr.tablets))
    assert mgr.refresh[vk] == {"on": False, "hours": 3}                               # New Devices defaults
    await _call(hass, "number", "set_value", f"number.{M}_device_refresh_every", value=5)
    await _call(hass, "switch", "turn_on", f"switch.{M}_device_page_refresh")
    assert mgr.refresh[vk] == {"on": True, "hours": 5}
    assert upkeep.save_data(mgr)["refresh"][vk]["hours"] == 5


async def test_082_kiosk_tile_admins_only(hass, media, hass_admin_user):
    from custom_components.ha_local_screensaver import accounts
    from custom_components.ha_local_screensaver.dashboard import yaml_path
    import yaml
    cfg = yaml.safe_load(open(yaml_path()))
    accounts._admin_only(cfg, [hass_admin_user.id])
    tiles = []

    def walk(n):
        if isinstance(n, dict):
            if n.get("entity") == f"switch.{M}_device_kiosk_mode":
                tiles.append(n)
            for v in n.values():
                walk(v)
        elif isinstance(n, list):
            for x in n:
                walk(x)
    walk(cfg)
    assert tiles and all({"condition": "user", "users": [hass_admin_user.id]} in t["visibility"] for t in tiles)


async def test_083_full_mode_admins_only(hass, media, hass_admin_user):
    from homeassistant.core import Context
    entry = await _setup(hass, {"calendars": [], "screensavers": {}})
    mgr = entry.runtime_data
    mgr.admin_ids = {hass_admin_user.id}
    other = await hass.auth.async_create_user("Front Desk", group_ids=["system-users"])
    for domain, service, eid, data in (("select", "select_option", f"select.{M}_full_brightness_mode",
                                        {"option": "Set by schedule"}),
                                       ("number", "set_value", f"number.{M}_step_full_brightness", {"value": 90})):
        try:
            await hass.services.async_call(domain, service, {"entity_id": eid, **data}, blocking=True,
                                           context=Context(user_id=other.id))
            raise AssertionError("not an admin")
        except Exception as err:  # noqa: BLE001
            assert "Only an admin" in str(err)
    assert mgr.schedules["standard"]["full_mode"] == "tablet"
    dev = _fully(hass)
    await schedules.async_apply(mgr)
    await hass.services.async_call("select", "select_option", {"entity_id": f"select.{M}_full_brightness_mode",
                                   "option": "Set by schedule"}, blocking=True,
                                   context=Context(user_id=hass_admin_user.id))
    assert mgr.schedules["standard"]["full_mode"] == "set"
    assert "turns Adaptive brightness off" in st(hass, f"sensor.{M}_status").state
    await hass.services.async_call("select", "select_option", {"entity_id": f"select.{M}_full_brightness_mode",
                                   "option": "Tablet"}, blocking=True, context=Context(user_id=hass_admin_user.id))
    assert "back on by hand (Settings › Display) on: Lobby Fully" in st(hass, f"sensor.{M}_status").state
    assert dev.id in mgr.sched_assign
    # the dashboard: the picker, the Full brightness tile and the warning are for admins only
    import yaml
    from custom_components.ha_local_screensaver import accounts
    from custom_components.ha_local_screensaver.dashboard import yaml_path
    cfg = yaml.safe_load(open(yaml_path()))
    accounts._admin_only(cfg, [hass_admin_user.id])
    edit = next(v for v in cfg["views"] if v["path"] == "management-schedule-edit")
    cards = [c for s in edit["sections"] for c in s["cards"]]
    cond = {"condition": "user", "users": [hass_admin_user.id]}
    for c in cards:
        if c.get("entity") in (f"select.{M}_full_brightness_mode", f"number.{M}_step_full_brightness") or \
                "Adaptive brightness off" in str(c.get("content", "")):
            assert cond in c["visibility"], c
