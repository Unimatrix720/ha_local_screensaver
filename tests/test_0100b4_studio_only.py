"""0.10.0b4: Studio only sets a member's home page to the Studio and hides the other sidebar items, and puts back
exactly what it changed when it's turned off."""
from homeassistant.components import frontend
from homeassistant.components.frontend.storage import async_user_store

from custom_components.ha_local_screensaver import studio_only
from tests.test_0100_groups import A, _group, api
from tests.test_screensaver import _setup, media  # noqa: F401


async def test_0100b4_studio_only(hass, media, hass_admin_user):
    entry = await _setup(hass, {"calendars": [], "screensavers": {"lobby": "Lobby"}})
    mgr = entry.runtime_data
    frontend.async_register_built_in_panel(hass, "map", "Map", "mdi:map")
    frontend.async_register_built_in_panel(hass, "history", "History", "mdi:chart-box")
    hass.data[frontend.DATA_PANELS].setdefault("screensaver-studio", hass.data[frontend.DATA_PANELS]["map"])
    sam = await hass.auth.async_create_user("Sam Whitaker", group_ids=["system-users"])
    ana = await hass.auth.async_create_user("Ana Reyes", group_ids=["system-users"])
    st = await async_user_store(hass, sam.id)
    await st.async_set_item("core", {"default_panel": "lovelace-kitchen", "showEntityIdPicker": True})
    await st.async_set_item("sidebar", {"hiddenPanels": ["history"], "panelOrder": ["map"]})
    gid = await _group(hass, "Front desk", [("screensavers", "some", ["lobby"], ["view"])], members=[sam.id, ana.id])
    await api(hass, A, cmd="g_switch", key=gid, field="studio_only", data={"on": True})
    await studio_only.sync(mgr)
    assert st.data["core"] == {"default_panel": "screensaver-studio", "showEntityIdPicker": True}
    hidden = st.data["sidebar"]["hiddenPanels"]
    assert "map" in hidden and "history" in hidden and "screensaver-studio" not in hidden
    assert st.data["sidebar"]["panelOrder"] == ["map"]                    # their order is left alone
    assert mgr.so_applied[sam.id]["hid"] and "history" not in mgr.so_applied[sam.id]["hid"]
    # in another group without Studio only: least restrictive wins, so it's put back
    await _group(hass, "Pool", [("screensavers", "some", ["lobby"], ["view"])], members=[sam.id])
    await studio_only.sync(mgr)
    assert st.data["core"]["default_panel"] == "lovelace-kitchen"
    assert st.data["sidebar"]["hiddenPanels"] == ["history"]             # theirs stays hidden, ours comes back
    assert sam.id not in mgr.so_applied
    # Ana had no home page of her own: turning it off removes the Studio one
    sa = await async_user_store(hass, ana.id)
    assert sa.data["core"]["default_panel"] == "screensaver-studio"
    await api(hass, A, cmd="g_switch", key=gid, field="studio_only", data={"on": False})
    await studio_only.sync(mgr)
    assert "default_panel" not in sa.data["core"] and sa.data["sidebar"]["hiddenPanels"] == []
    # admins are never Studio only
    await api(hass, A, cmd="g_switch", key=gid, field="studio_only", data={"on": True})
    await studio_only.sync(mgr)
    adm = await async_user_store(hass, hass_admin_user.id)
    assert "core" not in adm.data
    # removing the integration puts everyone back
    await studio_only.restore_all(hass, mgr.so_applied)
    assert "default_panel" not in sa.data["core"]


async def test_0100b5_dashboards_lock_and_snap_back(hass, media, hass_admin_user):
    """0.10.0b5: a group's Dashboards row decides what Studio only members keep; with none they're locked to the
    Studio (the page gets lock = true); changes they make to their home page or sidebar snap back."""
    import asyncio
    entry = await _setup(hass, {"calendars": [], "screensavers": {"lobby": "Lobby"}})
    mgr = entry.runtime_data
    frontend.async_register_built_in_panel(hass, "map", "Map", "mdi:map")
    frontend.async_register_built_in_panel(hass, "lovelace", "Lobby board", "mdi:view", frontend_url_path="lobby-board")
    frontend.async_register_built_in_panel(hass, "lovelace", "Office", "mdi:view", frontend_url_path="office", require_admin=True)
    sam = await hass.auth.async_create_user("Sam Whitaker", group_ids=["system-users"])
    gid = await _group(hass, "Front desk", [("screensavers", "some", ["lobby"], ["view"])], members=[sam.id])
    r = await api(hass, A, cmd="g_list", key=gid)
    names = {d["id"]: d["name"] for d in r["pick_dashboards"]}
    assert names.get("map") == "Map" and names.get("lobby-board") == "Lobby board" and "office" not in names   # no admin-only
    assert r["group"]["dashboards"]["scope"] == "none"
    await api(hass, A, cmd="g_save", key=gid, data={"name": "Front desk", "studio_only": True,
                                                    "dashboards": {"scope": "some", "items": ["lobby-board", "office"]}})
    assert mgr.groups[gid]["dashboards"] == {"scope": "some", "items": ["lobby-board"]}
    from custom_components.ha_local_screensaver import access
    assert access.dashboards_of(mgr, sam.id) == {"lobby-board"} and not access.locked(mgr, sam.id)
    await studio_only.sync(mgr)
    st = await async_user_store(hass, sam.id)
    assert "map" in st.data["sidebar"]["hiddenPanels"] and "lobby-board" not in st.data["sidebar"]["hiddenPanels"]
    # snap back: they un-hide Map and set their own home page; it's put back
    await st.async_set_item("sidebar", {"hiddenPanels": [p for p in st.data["sidebar"]["hiddenPanels"] if p != "map"]})
    await st.async_set_item("core", {"default_panel": "map"})
    await asyncio.sleep(1.2)
    await hass.async_block_till_done()
    assert st.data["core"]["default_panel"] == "screensaver-studio" and "map" in st.data["sidebar"]["hiddenPanels"]
    # no dashboards: locked (the page gets lock: true and offers Change my password / Sign out)
    await api(hass, A, cmd="g_save", key=gid, data={"name": "Front desk", "dashboards": {"scope": "none", "items": []}})
    assert access.locked(mgr, sam.id)
    me = await api(hass, sam, cmd="me")
    assert me["lock"] is True
    await studio_only.sync(mgr)
    assert "lobby-board" in st.data["sidebar"]["hiddenPanels"]
    # All: every dashboard comes back (the ones the Studio hid)
    await api(hass, A, cmd="g_save", key=gid, data={"name": "Front desk", "dashboards": {"scope": "all", "items": []}})
    await studio_only.sync(mgr)
    assert st.data["sidebar"]["hiddenPanels"] == [] and not (await api(hass, sam, cmd="me"))["lock"]
