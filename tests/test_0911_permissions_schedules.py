"""0.9.11: View / Save / New / Delete permissions, Studio-made logins, days on schedule steps, the Schedules tab."""
from datetime import date, datetime, timedelta
from unittest.mock import patch

import pytest

from homeassistant.util import dt as dt_util

from custom_components.ha_local_screensaver import schedules, studio, studio_devices as sd
from tests.access_helpers import grant
from tests.test_080_devices import _fully
from tests.test_screensaver import _setup, media  # noqa: F401


async def api(hass, user, **msg):
    return await studio.api(hass, user, msg)


def test_0911_migrate_boxes():
    out = sd.migrate_boxes({"a": ["screensavers", "catalog"], "b": ["devices", "device_setup", "users"],
                            "c": ["schedules"], "d": [], "e": ["devices.save"]})
    assert out["a"] == ["screensavers.view", "screensavers.save", "screensavers.new", "screensavers.delete",
                        "catalog.view", "catalog.save", "catalog.new", "catalog.delete"]
    assert out["b"] == ["devices.view", "devices.save", "devices.new", "devices.delete", "devices.setup",
                        "users.view", "users.save"]
    assert out["c"] == ["schedules.view"] and "d" not in out
    assert out["e"] == ["devices.view", "devices.save"]            # already 0.9.11: tidied only


async def test_0911_permissions_and_users(hass, media, hass_admin_user, hass_read_only_user):
    """0.10.0: the same rules through permission groups (levels close upward, only what you have)."""
    entry = await _setup(hass, {"calendars": [], "screensavers": {"lobby": "Lobby"}})
    mgr = entry.runtime_data
    u, admin = hass_read_only_user, hass_admin_user
    other = await hass.auth.async_create_user("Marco Chen")
    # ticking Delete ticks Save and View; unticking View unticks the rest
    r = await api(hass, admin, cmd="g_new", data={"name": "Crew"})
    gid = r["group"]["id"]
    await api(hass, admin, cmd="g_row", key=gid, field="schedules", data={"scope": "all"})
    r = await api(hass, admin, cmd="g_row", key=gid, field="schedules", data={"level": "delete", "on": True})
    row = next(x for x in r["group"]["rows"] if x["kind"] == "schedules")
    assert row["can"] == ["view", "save", "delete"]
    r = await api(hass, admin, cmd="g_row", key=gid, field="schedules", data={"level": "view", "on": False})
    assert next(x for x in r["group"]["rows"] if x["kind"] == "schedules")["can"] == []
    with pytest.raises(ValueError, match="Unknown permission"):
        await api(hass, admin, cmd="g_install", key=gid, field="users", data={"level": "setup", "on": True})
    # Users: Save only within what you have; New / Delete need their own ticks
    for p in ("users.save", "devices.save", "templates.view", "groups.save"):
        grant(mgr, u.id, p)
    me = await api(hass, u, cmd="me")
    assert me["boxes"] == ["templates", "devices", "users", "groups", "management"] and "devices.setup" not in me["perms"]
    await api(hass, admin, cmd="g_row", key=gid, field="tablets", data={"scope": "all"})
    await api(hass, admin, cmd="g_row", key=gid, field="tablets", data={"level": "setup", "on": True})
    with pytest.raises(ValueError, match="gives more than you have"):
        await api(hass, u, cmd="u_group", key=other.id, field=gid, on=True)
    with pytest.raises(ValueError, match="isn't available"):
        await api(hass, u, cmd="u_new", data={"name": "X", "username": "x1", "password": "12345678", "again": "12345678"})
    with pytest.raises(ValueError, match="isn't available"):
        await api(hass, u, cmd="u_remove", key=other.id)
    # a group giving no more than u has: u can put people in it and take them out again
    r = await api(hass, admin, cmd="g_new", data={"name": "Front desk"})
    fid = r["group"]["id"]
    await api(hass, admin, cmd="g_row", key=fid, field="tablets", data={"scope": "all"})
    await api(hass, admin, cmd="g_row", key=fid, field="tablets", data={"level": "save", "on": True})
    third = await hass.auth.async_create_user("Priya Shah")
    await api(hass, u, cmd="u_group", key=third.id, field=fid, on=True)
    await api(hass, u, cmd="u_group", key=other.id, field=fid, on=True)
    await api(hass, admin, cmd="u_group", key=other.id, field=gid, on=True)         # Crew: more than u has
    # Delete from the Studio: out of every group, the HA user stays; not if they're in a group you can't change
    grant(mgr, u.id, "users.delete")
    with pytest.raises(ValueError, match="which you can't change"):
        await api(hass, u, cmd="u_remove", key=other.id)
    r = await api(hass, u, cmd="u_remove", key=third.id)
    assert any(x["id"] == third.id and x["summary"] == "No Studio" for x in r["users"])
    assert await hass.auth.async_get_user(third.id) is not None


async def test_0911_new_login(hass, media, hass_admin_user, hass_read_only_user):
    from homeassistant.auth.providers import homeassistant as auth_ha
    entry = await _setup(hass, {"calendars": [], "screensavers": {}})
    mgr = entry.runtime_data
    admin, u = hass_admin_user, hass_read_only_user
    grant(mgr, u.id, "devices.save")
    ugid = next(k for k, g in mgr.groups.items() if g.get("for") == u.id)
    with patch.object(auth_ha, "async_get_provider") as gp:
        prov = gp.return_value
        prov.data.users = [{"username": "taken"}]
        prov.data.normalize_username = lambda n: n.lower()

        async def noop(*a, **k):
            return None
        prov.async_add_auth = noop
        prov.async_change_password = noop
        with pytest.raises(ValueError, match="already has a login"):
            await api(hass, admin, cmd="u_new", data={"name": "T", "username": "Taken", "password": "12345678",
                                                        "again": "12345678"})
        with pytest.raises(ValueError, match="don't match"):
            await api(hass, admin, cmd="u_new", data={"name": "T", "username": "venue2", "password": "12345678",
                                                        "again": "87654321"})
        with patch.object(hass.auth, "async_link_user", noop), patch.object(prov, "async_get_or_create_credentials", noop,
                                                                             create=True):
            r = await api(hass, admin, cmd="u_new", data={"name": "Venue staff 2", "username": "venue2",
                                                           "password": "12345678", "again": "12345678",
                                                           "local_only": True, "groups": [ugid]})
        new = await hass.auth.async_get_user(r["made"])
        assert new.name == "Venue staff 2" and not new.is_admin and new.local_only
        assert mgr.studio_made == [new.id] and new.id in mgr.groups[ugid]["members"]
        row = next(x for x in r["users"] if x["id"] == new.id)
        assert row["made"] and row["summary"] == "1 group" and row["perms"] == ["devices.view", "devices.save"]
        await api(hass, admin, cmd="u_login", key=new.id, data={"name": "Venue staff B", "local_only": False})
        new = await hass.auth.async_get_user(new.id)
        assert new.name == "Venue staff B" and not new.local_only
        with pytest.raises(ValueError, match="made in the Studio"):
            await api(hass, admin, cmd="u_login", key=u.id, data={"name": "Nope"})


async def test_0911_view_only_screensavers_and_templates(hass, media, hass_admin_user, hass_read_only_user):
    entry = await _setup(hass, {"calendars": [], "screensavers": {"lobby": "Lobby"}})
    mgr = entry.runtime_data
    u, admin = hass_read_only_user, hass_admin_user
    for p in ("screensavers.view", "templates.view"):
        grant(mgr, u.id, p)
    a = await api(hass, u, cmd="open", key="lobby")
    assert a["look_only"] and not a["can_edit"] and "lobby" not in mgr.studio.locks
    with pytest.raises(ValueError, match="isn't available"):
        await api(hass, u, cmd="set", token=a["token"], field="clock_size", value=20)
    tid = next(iter(mgr.templates))
    t = await api(hass, u, cmd="topen", key=tid)
    assert t["look_only"] and not t["can_edit"]
    with pytest.raises(ValueError, match="isn't available"):
        await api(hass, u, cmd="set", token=t["token"], field="message_title_size", value=40)
    with pytest.raises(ValueError, match="isn't available"):
        await api(hass, u, cmd="topen")                                  # a new one needs New
    await api(hass, u, cmd="sample", token=t["token"], value="Hi")       # trying a sample is fine
    # Save without New: no Save as new…, no delete
    grant(mgr, u.id, "templates.save")
    t = await api(hass, u, cmd="topen", key=tid, token=t["token"])
    assert t["can_edit"] and not t["look_only"]
    with pytest.raises(ValueError, match="isn't available"):
        await api(hass, u, cmd="save", token=t["token"], name="Mine", on=True)
    with pytest.raises(ValueError, match="isn't available"):
        await api(hass, u, cmd="delete", token=t["token"])


def _steps_day(hass, steps, day):
    return [i for _t, i in schedules.ordered(hass, steps, day)]


async def test_0911_step_days(hass, media):
    await _setup(hass, {"calendars": [], "screensavers": {}})
    steps = [{"at": "time", "time": "08:00", "saver": 100, "full": 0, "days": [0, 1, 2, 3, 4]},
             {"at": "time", "time": "10:00", "saver": 60, "full": 0, "days": [5, 6]},
             {"at": "time", "time": "22:00", "saver": 1, "full": 0, "days": [4]}]
    mon, sat, sun = date(2027, 1, 4), date(2027, 1, 9), date(2027, 1, 10)
    assert _steps_day(hass, steps, mon) == [0] and _steps_day(hass, steps, sat) == [1]
    tz = dt_util.get_default_time_zone()
    at = lambda d, h: datetime.combine(d, datetime.min.time(), tzinfo=tz) + timedelta(hours=h)   # noqa: E731
    assert schedules.running(hass, steps, at(sat, 9)) == 2          # Friday 10 PM still holds Saturday morning
    assert schedules.running(hass, steps, at(sat, 11)) == 1
    assert schedules.running(hass, steps, at(mon, 7)) == 1          # Sunday's 10 AM carries into Monday
    assert schedules.day_plan(hass, steps, sun) == [{"at": 0, "i": 1}, {"at": 600, "i": 1}]
    assert [schedules.days_label(s) for s in steps] == ["weekdays", "weekends", "Fri"]
    assert schedules.days_label({"days": [0, 1, 2, 3]}) == "Mon–Thu"
    assert schedules.days_label({}) == "every day"


async def test_0911_schedules_tab(hass, media, hass_admin_user, hass_read_only_user):
    entry = await _setup(hass, {"calendars": [], "screensavers": {}})
    mgr = entry.runtime_data
    d1, d2 = _fully(hass), _fully(hass, "F2", "Gallery Fully", "192.168.1.51")
    wrote = []

    async def fake_write(_hass, fd, want, had):
        wrote.append((fd.name, want))
    admin, u = hass_admin_user, hass_read_only_user
    with patch.object(schedules, "_write", fake_write):
        await schedules.async_apply(mgr)
        r = await api(hass, admin, cmd="s_list")
        S = r["schedule"]
        assert S["id"] == "standard" and {x["name"] for x in S["devices"]} == {"Lobby Fully", "Gallery Fully"}
        assert len(S["days"]) == 7 and S["days"][0]["today"] and all(s["days"] == list(range(7)) for s in S["steps"])
        assert r["can"] == {"view": True, "save": True, "new": True, "delete": True}
        # New, save with days, take one device off, add it to another
        r = await api(hass, admin, cmd="s_new", data={"name": "Lobby hours", "copy_of": "standard"})
        sid = r["schedule"]["id"]
        steps = [dict(s, days=[0, 1, 2, 3, 4]) if i == 0 else s for i, s in enumerate(r["schedule"]["steps"])]
        r = await api(hass, admin, cmd="s_save", key=sid, data={"name": "Lobby hours", "full_mode": "set",
                                                                 "steps": steps})
        assert mgr.schedules[sid]["steps"][0]["days"] == [0, 1, 2, 3, 4] and "days" not in mgr.schedules[sid]["steps"][1]
        assert mgr.schedules[sid]["full_mode"] == "set" and r["schedule"]["steps"][0]["days_label"] == "weekdays"
        with pytest.raises(ValueError, match="at least one day"):
            await api(hass, admin, cmd="s_save", key=sid, data={"steps": [dict(steps[0], days=[])]})
        with pytest.raises(ValueError, match="already a schedule"):
            await api(hass, admin, cmd="s_save", key=sid, data={"name": "standard", "steps": steps})
        r = await api(hass, admin, cmd="s_devices", key=sid)
        assert {x["schedule"] for x in r["devices"]} == {"Standard"} and not any(x["here"] for x in r["devices"])
        r = await api(hass, admin, cmd="s_assign", key=sid, data={"ids": [d1.id, d2.id]})
        assert mgr.sched_assign == {d1.id: sid, d2.id: sid} and len(r["schedule"]["devices"]) == 2
        r = await api(hass, admin, cmd="s_assign", key=sid, value="off", data={"ids": [d2.id]})
        assert mgr.sched_assign[d2.id] == "None" and "hands off" in r["note"]
        wrote.clear()
        await api(hass, admin, cmd="s_send", key=sid)
        assert [w[0] for w in wrote] == ["Lobby Fully"]                          # only this schedule's devices
        # permissions: View sees, doesn't change; Save can't make, delete or change All schedules
        grant(mgr, u.id, "schedules.view")
        r = await api(hass, u, cmd="s_list", key=sid)
        assert r["can"] == {"view": True} and r["schedule"]["name"] == "Lobby hours"
        for cmd, extra in (("s_save", {"data": {"steps": steps}}), ("s_send", {}), ("s_assign", {"data": {"ids": [d2.id]}})):
            with pytest.raises(ValueError, match="isn't available"):
                await api(hass, u, cmd=cmd, key=sid, **extra)
        grant(mgr, u.id, "schedules.save")
        grant(mgr, u.id, "devices.save")                # 0.10.0: adding devices needs their tablets covered
        await api(hass, u, cmd="s_assign", key=sid, data={"ids": [d2.id]})
        for cmd, extra in (("s_new", {"data": {"name": "X"}}), ("s_delete", {}), ("s_all", {"field": "keep", "value": False})):
            with pytest.raises(ValueError, match="isn't available"):
                await api(hass, u, cmd=cmd, key=sid, **extra)
        # Delete: devices go to the schedule for new devices; Standard stays
        r = await api(hass, admin, cmd="s_delete", key=sid)
        assert sid not in mgr.schedules and mgr.sched_assign == {d1.id: "standard", d2.id: "standard"}
        with pytest.raises(ValueError, match="Standard can't"):
            await api(hass, admin, cmd="s_delete", key="standard")
        await api(hass, admin, cmd="s_all", field="keep", value=False)
        assert mgr.sched_keep is False
        await hass.async_block_till_done()
