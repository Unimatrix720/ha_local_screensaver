"""0.8.0: ha_screensaver_ entity IDs (one-time rename), check-in alerts, Device Schedules with Fully Kiosk."""
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import patch

from homeassistant.helpers import device_registry as dr, entity_registry as er, issue_registry as ir
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry

from tests.test_screensaver import _call, _pair, _setup, media, st  # noqa: F401
from custom_components.ha_local_screensaver import schedules

DOMAIN = "ha_local_screensaver"
M = "ha_screensaver_management"


async def test_080_ids_renamed_once(hass, media, hass_storage):
    """0.7.x IDs move to ha_screensaver_*; an ID renamed by hand stays; a list is written and a notice shown."""
    assert await async_setup_component(hass, "http", {})
    hass_storage["ha_local_screensaver.settings"] = {"version": 1, "minor_version": 1,
                                                     "key": "ha_local_screensaver.settings",
                                                     "data": {"schema": 99, "layout": 9, "offline": {"lobby": 0}}}
    entry = MockConfigEntry(domain=DOMAIN, data={}, options={"calendars": [], "screensavers": {"lobby": "Lobby"},
                            "install_name": "Unimatrix"}, title="HA Local Screensaver")
    entry.add_to_hass(hass)
    dev_reg, ent_reg = dr.async_get(hass), er.async_get(hass)
    old = {("select", "lobby_clock_position", "screensaver_lobby_clock_position", "lobby", "Screensaver Lobby"),
           ("select", "lobby_slot_card_1", "my_lobby_top_card", "lobby", "Screensaver Lobby"),          # renamed by hand
           ("select", "default_card_side", "default_screensaver_unimatrix_card_side", "default",
            "Default Screensaver Unimatrix"),
           ("sensor", "@manage_tablets", "management_tablets", "@manage", "Screensaver Management Unimatrix"),
           ("switch", "@dashboards_screens", "dashboard_management_screensavers_and_tablets", "@dashboards",
            "Dashboard Management Unimatrix")}
    for domain, uid, obj, key, dname in old:
        dev = dev_reg.async_get_or_create(config_entry_id=entry.entry_id, identifiers={(DOMAIN, key)}, name=dname)
        ent_reg.async_get_or_create(domain, DOMAIN, uid, suggested_object_id=obj, config_entry=entry,
                                    device_id=dev.id)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert st(hass, "select.ha_screensaver_screensaver_lobby_clock_position").state == "Over photo"
    assert st(hass, "select.my_lobby_top_card") is not None                       # left alone
    assert st(hass, "select.ha_screensaver_default_card_side") is not None
    assert st(hass, "sensor.ha_screensaver_management_devices") is not None
    assert st(hass, "switch.ha_screensaver_dashboard_screensavers") is not None
    text = open(hass.config.path("ha_local_screensaver_renamed.txt")).read()
    assert "select.screensaver_lobby_clock_position -> select.ha_screensaver_screensaver_lobby_clock_position" in text
    assert "my_lobby_top_card" not in text
    from homeassistant.components import persistent_notification
    assert "ha_local_screensaver_ids_080" in persistent_notification._async_get_or_create_notifications(hass)
    mgr = entry.runtime_data
    assert mgr.checkin_on("lobby") is False and mgr.offline_minutes("lobby") == 30    # 0 (never) -> alerts off
    assert mgr.dash["devices"] is True and mgr.dash["device_schedules"] is True
    # renaming a screensaver keeps the scheme
    hass.config_entries.async_update_entry(entry, options={**entry.options, "screensavers": {"lobby": "Main Lobby"}})
    await hass.async_block_till_done()
    import asyncio
    await asyncio.sleep(0.3)
    await hass.async_block_till_done()
    assert st(hass, "select.ha_screensaver_screensaver_main_lobby_clock_position") is not None


async def test_080_new_device_checkin_defaults(hass, media, hass_client_no_auth):
    entry = await _setup(hass, {"calendars": [], "screensavers": {}, "access": "pairing"})
    mgr = entry.runtime_data
    client = await hass_client_no_auth()
    await _call(hass, "switch", "turn_off", f"switch.{M}_new_device_check_in_alerts")
    await _call(hass, "number", "set_value", f"number.{M}_new_device_check_in_alert_after", value=90)
    await _pair(hass, entry, client, "Suite 101", "default")
    assert mgr.checkin_on("tablet:suite_101") is False and mgr.offline_minutes("tablet:suite_101") == 90
    assert st(hass, "switch.ha_screensaver_device_suite_101_check_in_alerts").state == "off"
    assert st(hass, "select.ha_screensaver_device_suite_101_assigned_screensaver").state == "Default"
    assert st(hass, "button.ha_screensaver_device_suite_101_restart_fully").state == "unavailable"   # no Fully yet


def _fully(hass, serial="F1", name="Lobby Fully", addr="192.168.1.41", settings=None, ok=True):
    fentry = MockConfigEntry(domain="fully_kiosk", data={"host": addr}, title=name)
    fentry.add_to_hass(hass)
    fentry.runtime_data = SimpleNamespace(data={"settings": settings if settings is not None else {
        "screensaverPlaylist": '[{"url": "http://ha/ha_local_screensaver/"}]', "timeToScreensaverV2": "60",
        "timeToScreenOffV2": "0", "sleepSchedule": ""}}, last_update_success=ok)
    dev = dr.async_get(hass).async_get_or_create(config_entry_id=fentry.entry_id, identifiers={("fully_kiosk", serial)},
                                                 name=name, configuration_url=f"http://{addr}:2323")
    ent_reg = er.async_get(hass)
    for p, key in schedules.FULLY_ENTS:
        e = ent_reg.async_get_or_create(p, "fully_kiosk", f"{serial}-{key}", config_entry=fentry, device_id=dev.id,
                                        suggested_object_id=f"{serial.lower()}_{key.lower()}")
        hass.states.async_set(e.entity_id, "off" if p == "switch" else "60")
    return dev


async def test_080_device_schedules(hass, media):
    entry = await _setup(hass, {"calendars": [], "screensavers": {}})
    mgr = entry.runtime_data
    d1 = _fully(hass)
    d2 = _fully(hass, "F2", "Gallery Fully", "192.168.1.51", settings={
        "screensaverPlaylist": "[]", "timeToScreensaverV2": "0", "timeToScreenOffV2": "300", "sleepSchedule": "x"})
    wrote = []

    async def fake_write(_hass, fd, want, had):
        wrote.append((fd.name, want))
    noon = datetime.combine(dt_util.now().date(), datetime.min.time(), tzinfo=dt_util.get_default_time_zone()) + \
        timedelta(hours=12, minutes=30)
    with patch.object(schedules, "_write", fake_write), patch.object(schedules.dt_util, "now", return_value=noon):
        await schedules.async_apply(mgr)
        await hass.async_block_till_done()
        # both devices go on Standard (new devices); at 12:30 the Sunrise step runs (20 / 150)
        assert mgr.sched_assign == {d1.id: "standard", d2.id: "standard"}
        assert sorted(wrote) == [("Gallery Fully", (20, 150)), ("Lobby Fully", (20, 150))]
        wrote.clear()
        await schedules.async_apply(mgr)
        assert wrote == []                                                         # nothing changed: nothing sent
        # Fully checks: the Gallery device fights the screensaver
        issue = ir.async_get(hass).async_get_issue(DOMAIN, "fully_checks")
        lines = issue.translation_placeholders["lines"]
        assert "Gallery Fully: Fully's screensaver playlist" in lines and "timer is 0" in lines
        assert "screen-off timer" in lines and "sleep schedule" in lines and "Lobby Fully" not in lines
        # new schedule with dynamic steps
        await _call(hass, "text", "set_value", f"text.{M}_schedule_name", value="Bedrooms")
        await _call(hass, "button", "press", f"button.{M}_add_schedule")
        assert st(hass, f"select.{M}_schedule").state == "Bedrooms"
        assert st(hass, f"select.{M}_schedule_step").attributes["options"] == ["1: 12:00 PM"]
        await _call(hass, "number", "set_value", f"number.{M}_step_screensaver_brightness", value=4)
        await _call(hass, "button", "press", f"button.{M}_add_step")
        await _call(hass, "time", "set_value", f"time.{M}_step_clock_time", time="21:00:00")
        await _call(hass, "number", "set_value", f"number.{M}_step_full_brightness", value=30)
        await _call(hass, "select", "select_option", f"select.{M}_schedule_step", option="1: 12:00 PM")
        await _call(hass, "select", "select_option", f"select.{M}_step_time", option="Sunset")
        await _call(hass, "number", "set_value", f"number.{M}_step_minutes_before_or_after", value=-30)
        opts = st(hass, f"select.{M}_schedule_step").attributes["options"]
        assert opts[0] == "1: Sunset −30 min" or opts == ["1: 9:00 PM", "2: Sunset −30 min"]
        # assign the Gallery device: it gets Bedrooms' running step
        await _call(hass, "select", "select_option", f"select.{M}_schedule_devices", option="Gallery Fully")
        await _call(hass, "select", "select_option", f"select.{M}_assign_schedule", option="Bedrooms")
        wrote.clear()
        await _call(hass, "button", "press", f"button.{M}_assign")
        await hass.async_block_till_done()
        assert mgr.sched_assign[d2.id] == "bedrooms" and wrote and wrote[0][0] == "Gallery Fully"
        rows = {r["name"]: r for r in st(hass, f"sensor.{M}_device_schedules").attributes["devices"]}
        assert rows["Gallery Fully"]["schedule"] == "Bedrooms" and rows["Lobby Fully"]["schedule"] == "Standard"
        # None = hands off
        await _call(hass, "select", "select_option", f"select.{M}_assign_schedule", option="None")
        wrote.clear()
        await _call(hass, "button", "press", f"button.{M}_assign")
        await hass.async_block_till_done()
        assert wrote == [] and mgr.sched_assign[d2.id] == "None"
        # one step can't be removed; Standard can't be removed; removing a schedule moves its devices
        await _call(hass, "select", "select_option", f"select.{M}_schedule", option="Standard")
        await _call(hass, "button", "press", f"button.{M}_remove_step")
        await _call(hass, "button", "press", f"button.{M}_remove_step")
        assert len(mgr.schedules["standard"]["steps"]) == 1
        try:
            await _call(hass, "button", "press", f"button.{M}_remove_step")
            raise AssertionError("last step removed")
        except Exception as err:  # noqa: BLE001
            assert "at least one step" in str(err)
        await _call(hass, "select", "select_option", f"select.{M}_move_from_schedule", option="Standard")
        await _call(hass, "select", "select_option", f"select.{M}_move_to_schedule", option="Bedrooms")
        await _call(hass, "button", "press", f"button.{M}_move_all")
        assert mgr.sched_assign[d1.id] == "bedrooms"
        await _call(hass, "switch", "turn_on", f"switch.{M}_schedule_remove_confirm")      # Standard is picked
        try:
            await _call(hass, "button", "press", f"button.{M}_remove_schedule")
            raise AssertionError("Standard removed")
        except Exception as err:  # noqa: BLE001
            assert "can't be removed" in str(err)
        await _call(hass, "select", "select_option", f"select.{M}_schedule", option="Bedrooms")  # 0.8.1: the top picker
        assert st(hass, f"switch.{M}_schedule_remove_confirm").state == "off"           # a new pick: confirm again
        await _call(hass, "switch", "turn_on", f"switch.{M}_schedule_remove_confirm")
        await _call(hass, "button", "press", f"button.{M}_remove_schedule")
        assert "bedrooms" not in mgr.schedules and mgr.sched_assign[d1.id] == "standard"


def test_080_step_times():
    assert schedules.step_label({"at": "sunset", "offset": -30}) == "Sunset −30 min"
    assert schedules.step_label({"at": "sunrise", "offset": 15}) == "Sunrise +15 min"
    assert schedules.step_label({"at": "time", "time": "22:00"}) == "10:00 PM"


async def test_080_write_calls_fully(hass):
    """The levels go to Fully's own number entities; a device showing the screensaver restarts it."""
    calls = []

    async def fake(_self, domain, service, data, blocking=False):
        calls.append((domain, service, data))
    from homeassistant.core import ServiceRegistry
    fd = schedules.FullyDevice("d1", "Lobby", "1.2.3.4", {"screensaverBrightness": "number.f1_saver",
                               "screenBrightness": "number.f1_screen", "screensaver": "switch.f1_saver"})
    hass.states.async_set("switch.f1_saver", "on")
    with patch.object(ServiceRegistry, "async_call", fake):
        await schedules._write(hass, fd, (12, 100), (20, 150))
    assert calls == [("number", "set_value", {"entity_id": "number.f1_saver", "value": 12}),
                     ("number", "set_value", {"entity_id": "number.f1_screen", "value": 100}),
                     ("switch", "turn_off", {"entity_id": "switch.f1_saver"}),
                     ("switch", "turn_on", {"entity_id": "switch.f1_saver"})]
    calls.clear()
    hass.states.async_set("switch.f1_saver", "off")                                 # in use: not interrupted
    with patch.object(ServiceRegistry, "async_call", fake):
        await schedules._write(hass, fd, (1, 50), (12, 100))
    assert [c[0] for c in calls] == ["number", "number"]
