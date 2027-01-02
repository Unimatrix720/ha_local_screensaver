"""0.10.0b1: permission groups — scopes (None / Only these / All), no climbing, managing other groups, new items
landing in groups, photo folders, and 0.9.x grids becoming groups."""
import pytest

from custom_components.ha_local_screensaver import access, studio
from tests.test_screensaver import _setup, media  # noqa: F401


class U:
    def __init__(self, uid, name, admin=False):
        self.id, self.name, self.is_admin = uid, name, admin


A = U("admin1", "Kaleb", True)


async def api(hass, user, **msg):
    return await studio.api(hass, user, msg)


async def _group(hass, name, rows=(), install=(), members=()):
    """rows: (kind, scope, [items], [levels]); install: (area, [levels])."""
    r = await api(hass, A, cmd="g_new", data={"name": name})
    gid = r["group"]["id"]
    for kind, scope, items, levels in rows:
        await api(hass, A, cmd="g_row", key=gid, field=kind, data={"scope": scope})
        if items:
            await api(hass, A, cmd="g_row", key=gid, field=kind, data={"items": items})
        for lv in levels:
            await api(hass, A, cmd="g_row", key=gid, field=kind, data={"level": lv, "on": True})
    for area, levels in install:
        for lv in levels:
            await api(hass, A, cmd="g_install", key=gid, field=area, data={"level": lv, "on": True})
    mgr = hass.config_entries.async_entries("ha_local_screensaver")[0].runtime_data
    mgr.groups[gid]["members"] += list(members)
    return gid


async def test_0100_scoped_screensavers_templates_tablets(hass, media):
    entry = await _setup(hass, {"calendars": [], "screensavers": {"lobby": "Lobby", "hall": "Hall", "patio": "Patio"}})
    mgr = entry.runtime_data
    tid = next(iter(mgr.templates))
    mgr.tablets["t1"] = {"name": "Lobby Kiosk", "screensaver": "lobby", "cookie": "x", "hash": "x"}
    mgr.tablets["t2"] = {"name": "Hall Kiosk", "screensaver": "hall", "cookie": "x", "hash": "x"}
    j = U("j1", "Jordan")
    await _group(hass, "Lobby staff", [("screensavers", "some", ["lobby"], ["save"]),
                                       ("templates", "some", [tid], ["view"]),
                                       ("tablets", "some", ["t1"], ["save"])], members=["j1"])
    start = await api(hass, j, cmd="start")
    assert [s["key"] for s in start["screensavers"]] == ["lobby"]                   # not the Default, not Hall
    assert [t["id"] for t in (await api(hass, j, cmd="tstart"))["templates"]] == [tid]
    a = await api(hass, j, cmd="open", key="lobby")
    assert a["can_edit"] and not a["look_only"]
    for key in ("hall", "default"):
        with pytest.raises(ValueError, match="isn't available"):
            await api(hass, j, cmd="open", key=key)
    with pytest.raises(ValueError, match="isn't available"):
        await api(hass, j, cmd="ss_rename", key="hall", data={"name": "Big Hall"})
    d = await api(hass, j, cmd="d_list")
    assert [x["id"] for x in d["devices"]] == ["t1"] and [s["key"] for s in d["screensavers"]] == ["lobby"]
    with pytest.raises(ValueError, match="isn't available"):
        await api(hass, j, cmd="d_set", key="t2", field="screensaver", value="lobby")
    with pytest.raises(ValueError, match="isn't available"):
        await api(hass, j, cmd="d_set", key="t1", field="screensaver", value="hall")
    await api(hass, j, cmd="d_set", key="t1", field="screensaver", value="lobby")
    # All screensavers (and the Default) with a second group: least restrictive wins
    await _group(hass, "Viewers", [("screensavers", "all", [], ["view"])], members=["j1"])
    start = await api(hass, j, cmd="start")
    assert [s["key"] for s in start["screensavers"]] == ["default", "lobby", "hall", "patio"]
    h = await api(hass, j, cmd="open", key="hall")
    assert h["look_only"]                                                             # View only there
    # deleting a screensaver takes it out of every group
    await api(hass, A, cmd="ss_delete", key="lobby")
    assert all("lobby" not in g["rows"]["screensavers"]["items"] for g in mgr.groups.values())


async def test_0100_new_items_land_in_groups(hass, media):
    entry = await _setup(hass, {"calendars": [], "screensavers": {"lobby": "Lobby"}})
    mgr = entry.runtime_data
    j = U("j1", "Jordan")
    g1 = await _group(hass, "Cedar staff", [("screensavers", "some", ["lobby"], ["new"])], members=["j1"])
    g2 = await _group(hass, "Garden crew", [("screensavers", "some", [], ["new"])], members=["j1"])
    g3 = await _group(hass, "Managers", [("screensavers", "all", [], ["view"])])
    start = await api(hass, j, cmd="start")
    assert [g["id"] for g in start["groups_new"]["screensavers"]] == [g1, g2]
    assert start["groups_auto"]["screensavers"] == ["Managers"]
    with pytest.raises(ValueError, match="at least one group"):
        await api(hass, j, cmd="ss_new", data={"name": "Cedar Garden", "groups": []})
    assert "cedar_garden" not in mgr.screensavers                                   # nothing left behind
    r = await api(hass, j, cmd="ss_new", data={"name": "Cedar Garden", "groups": [g2]})
    await hass.async_block_till_done()
    mgr = entry.runtime_data                                                       # (reloaded: its device)
    assert r["key"] in mgr.groups[g2]["rows"]["screensavers"]["items"]
    assert r["key"] not in mgr.groups[g1]["rows"]["screensavers"]["items"] and g3   # All: it's in already
    # only one group fits: no question
    mgr.groups[g2]["members"].remove("j1")
    r = await api(hass, j, cmd="ss_new", data={"name": "Cedar Patio"})
    await hass.async_block_till_done()
    mgr = entry.runtime_data
    assert r["key"] in mgr.groups[g1]["rows"]["screensavers"]["items"]
    # schedules the same way
    await api(hass, A, cmd="g_row", key=g1, field="schedules", data={"scope": "some"})
    await api(hass, A, cmd="g_row", key=g1, field="schedules", data={"level": "new", "on": True})
    r = await api(hass, j, cmd="s_new", data={"name": "Cedar evenings"})
    sid = next(k for k, s in mgr.schedules.items() if s["name"] == "Cedar evenings")
    assert sid in mgr.groups[g1]["rows"]["schedules"]["items"] and [s["name"] for s in r["schedules"]] == ["Cedar evenings"]


async def test_0100_no_climbing_and_managing_groups(hass, media, hass_admin_user):
    entry = await _setup(hass, {"calendars": [], "screensavers": {"lobby": "Lobby", "hall": "Hall"}})
    mgr = entry.runtime_data
    lead = U("l1", "Priya")
    staff = await _group(hass, "Cedar staff", [("screensavers", "some", ["lobby"], ["view"])])
    leads = await _group(hass, "Cedar leads", [("screensavers", "some", ["lobby"], ["save"]),
                                               ("groups", "some", [staff], ["save"])],
                         install=[("users", ["save"])], members=["l1"])
    # they see only the groups they manage
    r = await api(hass, lead, cmd="g_list")
    assert [g["id"] for g in r["groups"]] == [staff] and r["group"]["editable"]
    with pytest.raises(ValueError, match="isn't available"):
        await api(hass, lead, cmd="g_row", key=leads, field="screensavers", data={"scope": "all"})
    # no climbing: can give Lobby Save (they have it), not Hall or All
    await api(hass, lead, cmd="g_row", key=staff, field="screensavers", data={"level": "save", "on": True})
    with pytest.raises(ValueError, match="only give what you can do yourself"):
        await api(hass, lead, cmd="g_row", key=staff, field="screensavers", data={"items": ["lobby", "hall"]})
    with pytest.raises(ValueError, match="only give what you can do yourself"):
        await api(hass, lead, cmd="g_row", key=staff, field="screensavers", data={"scope": "all"})
    with pytest.raises(ValueError, match="only give what you can do yourself"):
        await api(hass, lead, cmd="g_install", key=staff, field="general", data={"level": "view", "on": True})
    # members: yes for others, not themselves, not admins
    sam = await hass.auth.async_create_user("Sam Whitaker", group_ids=["system-users"])
    r = await api(hass, lead, cmd="g_member", key=staff, data={"user": sam.id, "on": True})
    assert r["group"]["members"][0]["name"] == "Sam Whitaker"
    with pytest.raises(ValueError, match="your own"):
        await api(hass, lead, cmd="g_member", key=staff, data={"user": "l1", "on": True})
    # Users shows the people in the groups they manage (and themselves)
    u = await api(hass, lead, cmd="u_list")
    assert {x["id"] for x in u["users"]} == {sam.id}                  # (not the admin; l1 is a test login)
    # an admin raises Cedar staff above the lead: now it's off limits for them
    await api(hass, A, cmd="g_row", key=staff, field="tablets", data={"scope": "all"})
    with pytest.raises(ValueError, match="gives more than you have"):
        await api(hass, lead, cmd="g_member", key=staff, data={"user": sam.id, "on": False})
    # a group can't manage itself
    with pytest.raises(ValueError, match="manage itself"):
        await api(hass, A, cmd="g_row", key=leads, field="groups", data={"items": [leads]})


async def test_0100_photo_folders(hass, media, hass_client_no_auth):
    entry = await _setup(hass, {"calendars": [], "screensavers": {"lobby": "Lobby"}})
    mgr = entry.runtime_data
    (media / "Screensaver" / "Seasonal" / "Winter").mkdir(parents=True, exist_ok=True)
    mgr.start_rescan()
    await hass.async_block_till_done()
    j = U("j1", "Jordan")
    await _group(hass, "Lobby staff", [("screensavers", "some", ["lobby"], ["save"]),
                                       ("folders", "some", ["Screensaver/Seasonal"], ["new"])], members=["j1"])
    assert access.covers(mgr, j, "folders", "Screensaver/Seasonal/Winter")                  # subfolders too
    assert not access.covers(mgr, j, "folders", "Screensaver/General")
    assert access.covers(mgr, j, "folders", "Screensaver/Screensavers/Lobby")                # its own folder
    a = await api(hass, j, cmd="open", key="lobby")
    opts = next(f for sec in a["sections"] for p in sec["parts"] for f in p["fields"]
                if f.get("field") == "photo_folder")["options"]
    assert "Screensaver" not in opts and "Screensaver/Seasonal/Winter" in opts     # (its current one stays listed)
    with pytest.raises(ValueError, match="isn't available"):
        await api(hass, j, cmd="set", token=a["token"], field="photo_folder", value="Screensaver/General")
    await api(hass, j, cmd="set", token=a["token"], field="photo_folder", value="Screensaver/Seasonal/Winter")
    client = await hass_client_no_auth()
    c = await (await client.get(f"/api/ha_local_screensaver/catalog?editor={a['token']}&folder=Screensaver/General")).json()
    assert "Screensaver/General" not in c["folders"] and c["folder"] != "Screensaver/General"
    up = await client.post(f"/api/ha_local_screensaver/upload?kind=photo&name=a.jpg&folder=Screensaver/General"
                           f"&editor={a['token']}", data=b"x")
    assert up.status == 400 and "isn't available" in (await up.json())["error"]


async def test_0100_migration_and_switches(hass, media):
    entry = await _setup(hass, {"calendars": [], "screensavers": {"lobby": "Lobby"}})
    mgr = entry.runtime_data
    mgr.studio_access = {"d1": ["devices.view", "devices.save", "users.view"]}
    access.migrate(mgr, {"d1": "Dana"})
    g = next(g for g in mgr.groups.values() if g.get("for") == "d1")
    assert g["name"] == "Dana's access" and g["members"] == ["d1"] and not mgr.studio_access
    assert g["rows"]["tablets"] == {"scope": "all", "items": [], "can": ["view", "save"]}
    assert g["install"] == {"users": ["view"]}
    gid = next(k for k, v in mgr.groups.items() if v is g)
    await api(hass, A, cmd="g_switch", key=gid, field="studio_only", data={"on": True})
    with pytest.raises(ValueError, match="Unknown setting"):                       # 0.10.0b5: Kiosk Mode switch gone
        await api(hass, A, cmd="g_switch", key=gid, field="kiosk", data={"on": True})
    assert access.studio_only(mgr, "d1") and access.locked(mgr, "d1")                # no dashboards: full screen
    other = await _group(hass, "Front desk", [("tablets", "all", [], ["view"])], members=["d1"])
    assert not access.studio_only(mgr, "d1")                                        # least restrictive wins
    r = await api(hass, A, cmd="u_list")
    row = next(x for x in r["users"] if x["id"] == "d1") if any(x["id"] == "d1" for x in r["users"]) else None
    assert row is None or {g["id"] for g in row["groups"]} == {gid, other}
    await api(hass, A, cmd="g_delete", key=other)
    assert other not in mgr.groups and access.studio_only(mgr, "d1")
