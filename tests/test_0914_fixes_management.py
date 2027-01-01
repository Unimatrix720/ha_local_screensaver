"""0.9.14: reloads leave showing screensavers alone, pairing checks for Fully Kiosk, Activity, Logins, Dashboard,
Backup, About, and Configure pointing to the Studio."""
import json
from unittest.mock import patch

import pytest

from homeassistant.core import ServiceRegistry

from custom_components.ha_local_screensaver import schedules, studio
from tests.test_080_devices import _fully
from tests.test_090_studio import A
from tests.test_screensaver import _setup, media  # noqa: F401


async def api(hass, user, **msg):
    return await studio.api(hass, user, msg)


async def test_0914_reload_keeps_screensavers_showing(hass, media):
    entry = await _setup(hass, {"calendars": [], "screensavers": {}})
    mgr = entry.runtime_data
    dev = _fully(hass, settings={"screensaverPlaylist": '[{"url": "http://ha/ha_local_screensaver/"}]',
                                 "timeToScreensaverV2": "60", "timeToScreenOffV2": "0", "sleepSchedule": "",
                                 "screenBrightness": ""})
    fd = next(f for f in schedules.fully_devices(hass, mgr) if f.id == dev.id)
    calls = []

    async def fake_call(_self, domain, service, data, blocking=False, **kw):
        calls.append((domain, service, data.get("entity_id"), data.get("value")))
        if domain == "number":
            hass.states.async_set(data["entity_id"], str(data["value"]))
    with patch.object(ServiceRegistry, "async_call", fake_call):
        hass.states.async_set(fd.ents["screensaver"], "on")
        await schedules.async_apply(mgr)
        first = list(calls)
        assert any(c[0] == "number" for c in first)
        # a reload (pairing, a new screensaver…): the same levels aren't sent again, the screensaver stays on
        calls.clear()
        await hass.config_entries.async_reload(entry.entry_id)
        await hass.async_block_till_done()
        mgr = entry.runtime_data
        await schedules.async_apply(mgr)
        assert not [c for c in calls if c[:2] == ("switch", "turn_off")]
        assert not [c for c in calls if c[0] == "number"]
        # even with the memory gone, a tablet that already has the levels gets nothing
        mgr.sched_applied.clear()
        calls.clear()
        await schedules.async_apply(mgr)
        assert calls == []


async def test_0914_pairing_checks_fully(hass, media):
    entry = await _setup(hass, {"calendars": [], "screensavers": {}, "access": "pairing"})
    mgr = entry.runtime_data
    _fully(hass, addr="192.168.40.58")
    assert mgr.fully_at("192.168.40.58") == "Lobby Fully" and mgr.fully_at("192.168.40.59") is None
    mgr.pending["p1"] = {"code": "123456", "ip": "192.168.40.58", "secret": None, "first": 0, "created": 0,
                         "expires": 10 ** 12}
    mgr.pending["p2"] = {"code": "654321", "ip": "192.168.40.99", "secret": None, "first": 0, "created": 0,
                         "expires": 10 ** 12}
    r = await api(hass, A, cmd="d_list")
    assert {q["id"]: q["fully"] for q in r["requests"]} == {"p1": "Lobby Fully", "p2": None}
    with patch.object(hass.config_entries, "async_schedule_reload"):
        await api(hass, A, cmd="d_act", value="approve", key="p1", name="Lobby Kiosk", field="default")
        await api(hass, A, cmd="d_act", value="approve", key="p2", name="Wall PC", field="default")
    assert not mgr.tablets["lobby_kiosk"].get("no_fully") and mgr.tablets["wall_pc"]["no_fully"] is True


async def test_0914_activity_logins_dashboard_about(hass, media):
    entry = await _setup(hass, {"calendars": [], "screensavers": {"lobby": "Lobby"}})
    mgr = entry.runtime_data
    await api(hass, A, cmd="m_set", key="general", field="trash_days", value=20)
    await api(hass, A, cmd="m_set", key="dashboard", field="photos", value=False)
    assert mgr.dash["photos"] is False
    r = await api(hass, A, cmd="m_list")
    assert r["activity"]["log"][0]["what"] == "Management › dashboard: changed photos"
    assert r["activity"]["log"][1]["by"] == A.name
    assert r["about"]["version"] and r["logins"]["logins"][0]["ready"] is False
    with pytest.raises(ValueError, match="at least"):
        await api(hass, A, cmd="m_act", key="logins", value="create", data={"role": "user", "password": "x", "again": "x"})
    # Users › View alone: Management shows just Users
    from tests.test_0913_management import U
    u = U("v1", "Viewer")
    mgr.studio_access["v1"] = ["users.view"]
    me = await api(hass, u, cmd="me")
    assert "management" in me["boxes"]
    assert (await api(hass, u, cmd="m_list"))["sections"] == ["users"]


async def test_0914_backup_roundtrip(hass, media):
    entry = await _setup(hass, {"calendars": [], "screensavers": {"lobby": "Lobby"}})
    mgr = entry.runtime_data
    mgr.set("lobby", "clock_size", 133)
    r = await api(hass, A, cmd="m_act", key="backup", value="export",
                  data={"screensavers": ["lobby"], "templates": [], "schedules": ["standard"], "settings": True})
    f = r["file"]
    b = json.loads(f["text"])
    assert f["name"].endswith(".json") and b["kind"] == "ha_local_screensaver_backup" and "tablets" not in b
    r = await api(hass, A, cmd="m_act", key="backup", value="peek", data={"text": f["text"]})
    assert r["contents"]["screensavers"] == ["Lobby"] and r["contents"]["schedules"] == ["Standard"]
    r = await api(hass, A, cmd="m_act", key="backup", value="import", data={"text": f["text"]})
    await hass.async_block_till_done()
    mgr = entry.runtime_data
    assert r["reload"] and "Lobby (2)" in r["note"] and "Standard (2)" in r["note"]
    new = next(k for k, n in mgr.screensavers.items() if n == "Lobby (2)")
    assert mgr.get(new, "clock_size") == 133
    with pytest.raises(ValueError, match="backup file"):
        await api(hass, A, cmd="m_act", key="backup", value="peek", data={"text": "{}"})


async def test_0914_configure_points_to_studio(hass, media):
    entry = await _setup(hass, {"calendars": [], "screensavers": {}})
    flow = await hass.config_entries.options.async_init(entry.entry_id)
    assert flow["menu_options"] == ["studio", "classic"]
    flow = await hass.config_entries.options.async_configure(flow["flow_id"], {"next_step_id": "studio"})
    assert flow["type"] == "abort" and flow["reason"] == "use_studio"
