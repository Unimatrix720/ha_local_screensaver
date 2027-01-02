"""0.9.10: Studio access per HA user (boxes), the Users tab, the Devices tab (pair, set, Identify, manual Fully link)."""
import pytest

from custom_components.ha_local_screensaver import studio
from tests.access_helpers import grant
from tests.test_screensaver import _setup, media  # noqa: F401


async def api(hass, user, **msg):
    return await studio.api(hass, user, msg)


async def test_0910_access_boxes_and_users_tab(hass, media, hass_admin_user, hass_read_only_user):
    entry = await _setup(hass, {"calendars": [], "screensavers": {"lobby": "Lobby"}})
    mgr = entry.runtime_data
    u = hass_read_only_user
    assert (await api(hass, u, cmd="me"))["boxes"] == []
    with pytest.raises(ValueError, match="isn't available"):
        await api(hass, u, cmd="start")
    # an admin gives Devices + Users (0.10.0: through the user's own group)
    for b in ("devices.save", "users.save"):
        grant(mgr, u.id, b)
    assert (await api(hass, u, cmd="me"))["boxes"] == ["devices", "users", "management"]
    with pytest.raises(ValueError, match="isn't available"):
        await api(hass, u, cmd="start")                       # no Screensavers / Catalog
    with pytest.raises(ValueError, match="isn't available"):
        await api(hass, u, cmd="tstart")
    assert (await api(hass, u, cmd="d_list"))["setup"] is False
    # 0.10.0 Users: they can't put people in groups without Permission groups, nor themselves or an admin
    other = await hass.auth.async_create_user("Marco Chen")
    gid = next(k for k, g in mgr.groups.items() if g.get("for") == u.id)
    with pytest.raises(ValueError, match="available"):
        await api(hass, u, cmd="u_group", key=other.id, field=gid, on=True)
    grant(mgr, u.id, "groups.save")                          # (a 0.9.x grid covers All groups)
    with pytest.raises(ValueError, match="your own"):
        await api(hass, u, cmd="u_group", key=u.id, field=gid, on=False)
    with pytest.raises(ValueError, match="Admins"):
        await api(hass, u, cmd="u_group", key=hass_admin_user.id, field=gid, on=True)
    crew = await api(hass, hass_admin_user, cmd="g_new", data={"name": "Crew"})
    cid = next(g["id"] for g in crew["groups"] if g["name"] == "Crew")
    await api(hass, hass_admin_user, cmd="g_row", key=cid, field="tablets", data={"scope": "all"})
    await api(hass, hass_admin_user, cmd="g_row", key=cid, field="tablets", data={"level": "save", "on": True})
    r = await api(hass, u, cmd="u_group", key=other.id, field=cid, on=True)      # their own group covers All groups
    row = next(x for x in r["users"] if x["id"] == other.id)
    assert row["perms"] == ["devices.view", "devices.save"] and row["groups"][0]["name"] == "Crew"
    await api(hass, hass_admin_user, cmd="g_row", key=cid, field="templates", data={"scope": "all"})
    with pytest.raises(ValueError, match="gives more than you have"):         # Crew now gives what u lacks
        await api(hass, u, cmd="u_group", key=other.id, field=cid, on=False)
    # Catalog only: may open (look only, never the lock) but not change
    grant(mgr, other.id, "catalog.view")
    grant(mgr, other.id, "screensavers.view")           # 0.10.0: opening a screensaver needs it covered
    a = await api(hass, other, cmd="open", key="lobby")
    assert not a["can_edit"] and "lobby" not in mgr.studio.locks
    with pytest.raises(ValueError, match="isn't available"):
        await api(hass, other, cmd="set", token=a["token"], field="clock_size", value=20)


async def test_0910_devices_tab(hass, media, hass_admin_user, hass_read_only_user, hass_client_no_auth):
    entry = await _setup(hass, {"calendars": [], "screensavers": {"lobby": "Lobby"}, "access": "pairing"})
    mgr = entry.runtime_data
    client = await hass_client_no_auth()
    req = await (await client.post("/api/ha_local_screensaver/pair/start")).json()
    d = await api(hass, hass_admin_user, cmd="d_list")
    assert d["setup"] and d["requests"][0]["code"] == req["code"]
    r = await api(hass, hass_admin_user, cmd="d_act", value="approve", key=d["requests"][0]["id"], name="Lobby Kiosk",
                  field="lobby")
    assert "Paired Lobby Kiosk" in r["note"]
    await hass.async_block_till_done()
    mgr = entry.runtime_data
    tid = "lobby_kiosk"
    assert mgr.tablets[tid]["screensaver"] == "lobby"
    # a Devices-only login: change the screensaver, Identify; not rename / unpair
    u = hass_read_only_user
    grant(mgr, u.id, "devices.save")
    grant(mgr, u.id, "screensavers.view")              # 0.10.0: a tablet's screensaver must be one they can see
    d = await api(hass, u, cmd="d_list")
    dev = d["devices"][0]
    assert "requests" not in d and "addrs" not in dev and dev["screensaver"] == "lobby"
    await api(hass, u, cmd="d_set", key=tid, field="screensaver", value="default")
    assert mgr.screen_for_tablet(tid) == "default"
    r = await api(hass, u, cmd="d_act", key=tid, value="identify")
    assert mgr.identify_for(f"tablet:{tid}")["name"] == "Lobby Kiosk"
    with pytest.raises(ValueError, match="isn't available"):
        await api(hass, u, cmd="d_set", key=tid, field="name", value="X")
    with pytest.raises(ValueError, match="isn't available"):
        await api(hass, u, cmd="d_act", key=tid, value="unpair")
    # Device setup: rename, extra address, check-in, size
    await api(hass, hass_admin_user, cmd="d_set", key=tid, field="name", value="Lobby Wall")
    await api(hass, hass_admin_user, cmd="d_set", key=tid, field="add_address", value="192.168.41.77")
    await api(hass, hass_admin_user, cmd="d_set", key=tid, field="checkin_minutes", value=30)
    d = await api(hass, hass_admin_user, cmd="d_set", key=tid, field="size", value="1920x1200")
    dev = d["devices"][0]
    assert dev["name"] == "Lobby Wall" and {"address": "192.168.41.77", "own": False} in dev["addrs"]
    assert dev["checkin"]["minutes"] == 30 and dev["size"]["override"] == [1920, 1200]
    with pytest.raises(ValueError, match="IP address"):
        await api(hass, hass_admin_user, cmd="d_set", key=tid, field="add_address", value="nope")
    d = await api(hass, hass_admin_user, cmd="d_set", key="all", field="new_minutes", value=45)
    assert d["all"]["new_minutes"] == 45
