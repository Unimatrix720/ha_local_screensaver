"""0.10.0b2: Permission groups and Users are saved with Save (the whole group / a person's groups at once),
rows follow the tab order, and Tablets is called Devices."""
import pytest

from tests.test_0100_groups import A, U, _group, api
from tests.test_screensaver import _setup, media  # noqa: F401


async def test_0100b2_rows_in_tab_order(hass, media):
    await _setup(hass, {"calendars": [], "screensavers": {"lobby": "Lobby"}})
    gid = await _group(hass, "Front desk")
    rows = (await api(hass, A, cmd="g_list", key=gid))["group"]["rows"]
    assert [(r["kind"], r["label"]) for r in rows][:4] == [("screensavers", "Screensavers"), ("templates", "Templates"),
                                                          ("tablets", "Devices"), ("schedules", "Schedules")]


async def test_0100b2_group_saves_whole(hass, media, hass_admin_user):
    entry = await _setup(hass, {"calendars": [], "screensavers": {"lobby": "Lobby", "hall": "Hall"}})
    mgr = entry.runtime_data
    sam = await hass.auth.async_create_user("Sam Whitaker", group_ids=["system-users"])
    gid = await _group(hass, "Front desk")
    draft = {"name": "Front desk team", "studio_only": True, "kiosk": False, "members": [sam.id],
             "install": {"activity": ["view"], "general": ["save"]},
             "rows": {"screensavers": {"scope": "some", "can": ["new"], "items": ["lobby", "nope"]},
                      "tablets": {"scope": "all", "can": [], "items": []},
                      "templates": {"scope": "none", "can": ["save"], "items": []}}}
    r = await api(hass, A, cmd="g_save", key=gid, data=draft)
    g = mgr.groups[gid]
    assert r["note"] == "Saved Front desk team." and g["name"] == "Front desk team" and g["studio_only"]
    assert g["rows"]["screensavers"] == {"scope": "some", "items": ["lobby"], "can": ["view", "save", "new"]}   # needs filled in, unknown dropped
    assert g["rows"]["tablets"]["can"] == ["view"] and g["rows"]["templates"]["can"] == []
    assert g["install"] == {"activity": ["view"], "general": ["view", "save"]} and g["members"] == [sam.id]
    # no climbing: a lead who only has Lobby can't save Hall into it, and nothing is changed
    lead = U("l1", "Priya")
    await _group(hass, "Leads", [("screensavers", "some", ["lobby"], ["save"]), ("groups", "some", [gid], ["save"])],
                 members=["l1"])
    await api(hass, A, cmd="g_save", key=gid, data={**draft, "install": {}, "rows": {
        "tablets": {"scope": "none", "can": [], "items": []}, "screensavers": {"scope": "some", "can": ["view"], "items": ["lobby"]}}})
    before = {k: dict(v) for k, v in mgr.groups[gid]["rows"].items()}
    with pytest.raises(ValueError, match="only give what you can do yourself"):
        await api(hass, lead, cmd="g_save", key=gid, data={"name": "Front desk team",
                  "rows": {"screensavers": {"scope": "some", "can": ["view"], "items": ["lobby", "hall"]}}})
    assert mgr.groups[gid]["rows"] == before
    with pytest.raises(ValueError, match="your own"):
        await api(hass, lead, cmd="g_save", key=gid, data={"name": "Front desk team", "members": [sam.id, "l1"]})
    with pytest.raises(ValueError, match="already a group"):
        await api(hass, A, cmd="g_save", key=gid, data={"name": "leads"})


async def test_0100b2_user_groups_save(hass, media, hass_admin_user):
    entry = await _setup(hass, {"calendars": [], "screensavers": {"lobby": "Lobby"}})
    mgr = entry.runtime_data
    sam = await hass.auth.async_create_user("Sam Whitaker", group_ids=["system-users"])
    a = await _group(hass, "Front desk", [("screensavers", "some", ["lobby"], ["view"])], members=[sam.id])
    b = await _group(hass, "Banquet", [("screensavers", "some", ["lobby"], ["view"])])
    c = await _group(hass, "Managers", [("screensavers", "all", [], ["save"])])
    u = await api(hass, A, cmd="u_groups", key=sam.id, data={"groups": [b, c]})
    assert [g["name"] for g in next(x for x in u["users"] if x["id"] == sam.id)["groups"]] == ["Banquet", "Managers"]
    assert sam.id not in mgr.groups[a]["members"]
    # a lead who manages only Banquet can't take Sam out of Managers (or put him in Front desk)
    lead = U("l1", "Priya")
    await _group(hass, "Leads", [("screensavers", "some", ["lobby"], ["view"]), ("groups", "some", [b], ["save"])],
                 install=[("users", ["save"])], members=["l1"])
    with pytest.raises(ValueError, match="can't change Managers"):
        await api(hass, lead, cmd="u_groups", key=sam.id, data={"groups": [b]})
    await api(hass, lead, cmd="u_groups", key=sam.id, data={"groups": [c]})        # Banquet out, Managers untouched
    assert sam.id not in mgr.groups[b]["members"] and sam.id in mgr.groups[c]["members"]
