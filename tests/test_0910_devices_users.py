"""0.9.10: Studio access per HA user (boxes), the Users tab, the Devices tab (pair, set, Identify, manual Fully link)."""
import pytest

from custom_components.ha_local_screensaver import studio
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
    # an admin gives Devices + Users
    for b in ("devices.save", "users.save"):
        await api(hass, hass_admin_user, cmd="u_set", key=u.id, field=b, on=True)
    assert (await api(hass, u, cmd="me"))["boxes"] == ["devices", "users", "management"]
    with pytest.raises(ValueError, match="isn't available"):
        await api(hass, u, cmd="start")                       # no Screensavers / Catalog
    with pytest.raises(ValueError, match="isn't available"):
        await api(hass, u, cmd="tstart")
    assert (await api(hass, u, cmd="d_list"))["setup"] is False
    # with Users: can't give what they lack, can't change themselves, can't change an admin
    other = await hass.auth.async_create_user("Marco Chen")
    with pytest.raises(ValueError, match="only what you have"):
        await api(hass, u, cmd="u_set", key=other.id, field="templates.view", on=True)
    with pytest.raises(ValueError, match="your own"):
        await api(hass, u, cmd="u_set", key=u.id, field="devices.view", on=False)
    with pytest.raises(ValueError, match="Admins"):
        await api(hass, u, cmd="u_set", key=hass_admin_user.id, field="devices.view", on=False)
    r = await api(hass, u, cmd="u_set", key=other.id, field="devices.save", on=True)
    row = next(x for x in r["users"] if x["id"] == other.id)
    assert row["perms"] == ["devices.view", "devices.save"]
    assert mgr.studio_access[other.id] == ["devices.view", "devices.save"]
    # Catalog only: may open (look only, never the lock) but not change
    await api(hass, hass_admin_user, cmd="u_set", key=other.id, field="catalog.view", on=True)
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
    await api(hass, hass_admin_user, cmd="u_set", key=u.id, field="devices.save", on=True)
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
