"""0.8.1: Keep levels in step, one Schedule name box, Remove on the top picker, Device schedule on Devices, who is
editing (in-use warning, status says who), and the shipped dashboard's templates."""
from datetime import datetime, timedelta
from unittest.mock import patch

from homeassistant.core import Context
from homeassistant.util import dt as dt_util

from tests.test_080_devices import _fully
from tests.test_screensaver import _call, _pair, _setup, media, st  # noqa: F401
from custom_components.ha_local_screensaver import schedules

M = "ha_screensaver_management"


def _set_levels(hass, serial, saver, full):
    s = serial.lower()
    hass.states.async_set(f"number.{s}_screensaverbrightness", str(float(saver)))
    hass.states.async_set(f"number.{s}_screenbrightness", str(float(full)))


async def test_081_keep_levels_in_step(hass, media):
    entry = await _setup(hass, {"calendars": [], "screensavers": {}})
    mgr = entry.runtime_data
    assert st(hass, f"switch.{M}_keep_levels_in_step").state == "on"                 # on by default
    mgr.schedules["standard"]["full_mode"] = "set"                                  # these tests set both levels
    _fully(hass)
    wrote = []
    clock = [dt_util.utcnow()]

    async def fake_write(_hass, fd, want, had):
        wrote.append((fd.name, want))
    noon = datetime.combine(dt_util.now().date(), datetime.min.time(), tzinfo=dt_util.get_default_time_zone()) + \
        timedelta(hours=12, minutes=30)

    async def tick(minutes=1):
        clock[0] += timedelta(minutes=minutes)
        await schedules.async_apply(mgr)
        await hass.async_block_till_done()

    def row():
        return st(hass, f"sensor.{M}_device_schedules").attributes["devices"][0]

    with patch.object(schedules, "_write", fake_write), patch.object(schedules.dt_util, "now", return_value=noon), \
            patch.object(schedules, "_now", lambda: clock[0]):
        await tick(0)
        assert wrote == [("Lobby Fully", (20, 150))] and row()["levels"] == "sending"    # step sent: settling
        wrote.clear()
        _set_levels(hass, "F1", 60, 60)                                                 # Fully hasn't caught up yet
        await tick(1)
        assert wrote == []                                                              # < 2 minutes: no compare
        _set_levels(hass, "F1", 20, 150)
        await tick(2)
        assert wrote == [] and row()["levels"] == ""                                    # matches: done, nothing sent
        # someone changes Fully by hand: found by the 5-minute check, sent once, then confirmed
        _set_levels(hass, "F1", 200, 255)
        await tick(1)
        assert wrote == []                                                              # not 5 minutes yet
        await tick(4)
        assert wrote == [("Lobby Fully", (20, 150))] and row()["levels"] == "sending"
        assert "was 200 / 255, now 20 / 150" in st(hass, f"sensor.{M}_status").state
        assert st(hass, f"sensor.{M}_status").attributes["by"] is None                  # the integration did it
        wrote.clear()
        _set_levels(hass, "F1", 20, 150)
        await tick(3)
        assert wrote == [] and "confirmed" in st(hass, f"sensor.{M}_status").state
        # a device that won't take the levels: sent twice, then "didn't stick", then left alone
        _set_levels(hass, "F1", 99, 99)
        await tick(5)
        await tick(3)
        assert len(wrote) == 2 and row()["levels"] == "sending"
        await tick(3)
        assert len(wrote) == 2 and row()["levels"] == "stuck"
        assert "didn't stick" in st(hass, f"sensor.{M}_status").state
        await tick(10)
        assert len(wrote) == 2                                                          # no endless retries
        # Send levels now clears it
        wrote.clear()
        await _call(hass, "button", "press", f"button.{M}_send_levels_now")
        assert wrote and row()["levels"] == "sending"
        # off: nothing is compared, the marks go
        await _call(hass, "switch", "turn_off", f"switch.{M}_keep_levels_in_step")
        await hass.async_block_till_done()
        assert row()["levels"] == "" and mgr.sched_keep is False
        wrote.clear()
        await tick(10)
        assert wrote == []


async def test_081_back_online(hass, media):
    entry = await _setup(hass, {"calendars": [], "screensavers": {}})
    mgr = entry.runtime_data
    mgr.schedules["standard"]["full_mode"] = "set"
    dev = _fully(hass)
    from homeassistant.helpers import device_registry as dr
    fentry = hass.config_entries.async_get_entry(next(iter(dr.async_get(hass).async_get(dev.id).config_entries)))
    wrote = []
    clock = [dt_util.utcnow()]

    async def fake_write(_hass, fd, want, had):
        wrote.append(want)
    noon = datetime.combine(dt_util.now().date(), datetime.min.time(), tzinfo=dt_util.get_default_time_zone()) + \
        timedelta(hours=12, minutes=30)
    with patch.object(schedules, "_write", fake_write), patch.object(schedules.dt_util, "now", return_value=noon), \
            patch.object(schedules, "_now", lambda: clock[0]):
        _set_levels(hass, "F1", 20, 150)
        await schedules.async_apply(mgr)
        clock[0] += timedelta(minutes=3)
        await schedules.async_apply(mgr)
        wrote.clear()
        fentry.runtime_data.last_update_success = False                              # goes offline
        clock[0] += timedelta(minutes=1)
        await schedules.async_apply(mgr)
        fentry.runtime_data.last_update_success = True                               # back, reset to Fully's own
        _set_levels(hass, "F1", 255, 255)
        clock[0] += timedelta(minutes=1)
        await schedules.async_apply(mgr)
        assert wrote == []                                                           # readings may be old: wait 30 s
        clock[0] += timedelta(seconds=40)
        await schedules.async_apply(mgr)
        assert wrote == [(20, 150)]
        # a device back with the right levels gets nothing
        wrote.clear()
        _set_levels(hass, "F1", 20, 150)
        clock[0] += timedelta(minutes=3)
        await schedules.async_apply(mgr)
        fentry.runtime_data.last_update_success = False
        clock[0] += timedelta(minutes=1)
        await schedules.async_apply(mgr)
        fentry.runtime_data.last_update_success = True
        clock[0] += timedelta(minutes=1)
        await schedules.async_apply(mgr)
        clock[0] += timedelta(minutes=1)
        await schedules.async_apply(mgr)
        assert wrote == []


async def test_081_name_box_remove_and_device_page(hass, media, hass_client_no_auth):
    entry = await _setup(hass, {"calendars": [], "screensavers": {}, "access": "pairing"})
    mgr = entry.runtime_data
    assert st(hass, f"text.{M}_new_schedule_name") is None and st(hass, f"text.{M}_rename_schedule_to") is None
    assert st(hass, f"select.{M}_schedule_to_remove") is None
    await _call(hass, "text", "set_value", f"text.{M}_schedule_name", value="Night")
    await _call(hass, "button", "press", f"button.{M}_add_schedule")
    assert st(hass, f"select.{M}_schedule").state == "Night" and st(hass, f"text.{M}_schedule_name").state == ""
    try:                                                                          # the name is taken
        await _call(hass, "text", "set_value", f"text.{M}_schedule_name", value="standard")
        await _call(hass, "button", "press", f"button.{M}_add_schedule")
        raise AssertionError("duplicate")
    except Exception as err:  # noqa: BLE001
        assert "already a schedule" in str(err)
    await _call(hass, "text", "set_value", f"text.{M}_schedule_name", value="Late Night")
    await _call(hass, "button", "press", f"button.{M}_rename_schedule")            # renames the picked one
    assert st(hass, f"select.{M}_schedule").state == "Late Night" and len(mgr.schedules) == 2
    attrs = st(hass, f"sensor.{M}_device_schedules").attributes
    assert attrs["removable"] is True and attrs["keep"] is True
    # Devices page: the picked device's schedule
    client = await hass_client_no_auth()
    await _pair(hass, entry, client, "Suite 101", "default", fully=False)
    assert st(hass, f"select.{M}_device_schedule").state == "Not schedulable"          # no Fully matched
    mgr = entry.runtime_data                                    # pairing reloads the integration
    tid = next(iter(mgr.tablets))
    assert mgr.tablets[tid].get("no_fully") is True     # 0.9.14: no Fully Kiosk at its address when it paired
    mgr.tablets[tid].pop("no_fully")                    # (turned on by hand once Fully is added)
    dev = _fully(hass, addr=mgr.tablet_address(tid))
    mgr.link_fully()
    assert mgr.fully[tid]["id"] == dev.id
    mgr._notify(M)
    await hass.async_block_till_done()
    await _call(hass, "select", "select_option", f"select.{M}_device", option="Suite 101")
    await _call(hass, "select", "select_option", f"select.{M}_device_schedule", option="Late Night")
    assert mgr.sched_assign[dev.id] == "late_night" or mgr.schedules[mgr.sched_assign[dev.id]]["name"] == "Late Night"
    assert "Suite 101 is on Late Night" in st(hass, f"sensor.{M}_status").state
    # Remove: the schedule picked at the top
    await _call(hass, "switch", "turn_on", f"switch.{M}_schedule_remove_confirm")
    await _call(hass, "button", "press", f"button.{M}_remove_schedule")
    assert list(mgr.schedules) == ["standard"] and mgr.sched_assign[dev.id] == "standard"
    assert st(hass, f"sensor.{M}_device_schedules").attributes["removable"] is False


async def test_081_who_is_editing(hass, media, hass_admin_user):
    entry = await _setup(hass, {"calendars": [], "screensavers": {}})
    mgr = entry.runtime_data
    mgr.user_names[hass_admin_user.id] = "Kaleb"
    await hass.services.async_call("text", "set_value", {"entity_id": f"text.{M}_schedule_name", "value": "Lobby"},
                                   blocking=True, context=Context(user_id=hass_admin_user.id))
    await hass.services.async_call("button", "press", {"entity_id": f"button.{M}_add_schedule"}, blocking=True,
                                   context=Context(user_id=hass_admin_user.id))
    await hass.async_block_till_done()
    s = st(hass, f"sensor.{M}_status")
    assert s.attributes["by"] == "Kaleb" and "Lobby created" in s.state                  # the status says who
    act = s.attributes["activity"]
    assert act[f"button.{M}_add_schedule"]["by"] == "Kaleb" and act[f"text.{M}_schedule_name"]["what"] == \
        "Schedule name"
    # automations aren't counted
    await _call(hass, "select", "select_option", f"select.{M}_schedule", option="Standard")
    assert f"select.{M}_schedule" not in st(hass, f"sensor.{M}_status").attributes["activity"]


async def test_081_dashboard_templates(hass, media, hass_admin_user):
    """The 0.8.1 dashboard's new templates render: in-use warning (someone else / you / shared login), the Remove
    title, the levels marks."""
    import yaml
    from custom_components.ha_local_screensaver.dashboard import yaml_path
    from homeassistant.helpers.template import Template
    entry = await _setup(hass, {"calendars": [], "screensavers": {}})
    mgr = entry.runtime_data
    cfg = yaml.safe_load(open(yaml_path()))
    views = {v["path"]: v for v in cfg["views"]}
    edit = views["management-schedule-edit"]["sections"][0]["cards"]
    banner = edit[1]["content"]
    assert "is editing here" in banner
    for p in ("management-schedules", "management-devices", "screensavers", "screensavers-advanced",
              "message-templates", "management-access"):
        assert "is editing here" in yaml.safe_dump(views[p]["sections"][0]["cards"][:2]), p
    assert "switch.ha_screensaver_dashboard_dashboard" not in open(yaml_path()).read()

    def render(text, user):
        tpl = Template(text, hass)
        return tpl.async_render({"user": user}, parse_result=False).strip()
    assert render(banner, "Kaleb") == ""
    mgr.user_names[hass_admin_user.id] = "Kaleb"
    await hass.services.async_call("select", "select_option", {"entity_id": f"select.{M}_schedule_step",
                                   "option": "1: Sunrise"}, blocking=True, context=Context(user_id=hass_admin_user.id))
    await hass.async_block_till_done()
    assert render(banner, "Kaleb") == ""                                                   # your own change
    out = render(banner, "Front Desk")
    assert out.startswith("⚠️ **Kaleb is editing here** (changed *Schedule step* just now)"), out
    # the Devices page doesn't warn about a Device Schedules change
    devices_banner = views["management-devices"]["sections"][0]["cards"][1]["content"]
    assert render(devices_banner, "Front Desk") == ""
    # a shared login: a hint even for the same name
    mgr.accounts["user"] = {"id": hass_admin_user.id}
    await hass.services.async_call("select", "select_option", {"entity_id": f"select.{M}_schedule_step",
                                   "option": "1: Sunrise"}, blocking=True, context=Context(user_id=hass_admin_user.id))
    assert render(banner, "Kaleb").startswith("ℹ️ Last change here just now")
    # Remove title
    title = next(c["content"] for c in edit if "Remove" in str(c.get("content", "")) and "##" in c["content"])
    assert "can't be removed" in render(title, "x")                                         # Standard
    await _call(hass, "text", "set_value", f"text.{M}_schedule_name", value="Night")
    await _call(hass, "button", "press", f"button.{M}_add_schedule")
    await hass.async_block_till_done()
    assert render(title, "x").startswith("## ⚠️ Remove Night ⚠️")
