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
