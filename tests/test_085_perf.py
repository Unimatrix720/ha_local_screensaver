"""0.8.5: performance (no listener on every state change, tables out of history, cached lists), per-screensaver
image pickers off, previews gone, the Catalog's full-size photos."""
from unittest.mock import patch

from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.ha_local_screensaver import schedules, upkeep
from custom_components.ha_local_screensaver.const import DOMAIN
from custom_components.ha_local_screensaver.select import image_labels
from tests.test_080_devices import _fully
from tests.test_screensaver import _rescanned, _setup, media, st  # noqa: F401

M = "ha_screensaver_management"


async def test_085_pickers_off_and_previews_gone(hass, media):
    entry = await _setup(hass, {"calendars": [], "screensavers": {"lobby": "Lobby"}})
    reg = er.async_get(hass)
    for eid in ("select.ha_screensaver_default_message_image_1_header",
                "select.ha_screensaver_screensaver_lobby_message_image_2_footer"):
        assert st(hass, eid) is None and reg.async_get(eid).disabled_by is er.RegistryEntryDisabler.INTEGRATION
    for eid in ("select.ha_screensaver_editor_message_image_1_header", "select.ha_screensaver_templates_message_image_2_footer"):
        assert st(hass, eid) is not None
    assert not [s for s in hass.states.async_all("image") if s.entity_id.endswith("_preview")]
    # turned back on by hand: stays on (the upgrade step runs once)
    reg.async_update_entity("select.ha_screensaver_screensaver_lobby_message_image_2_footer", disabled_by=None)
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert st(hass, "select.ha_screensaver_screensaver_lobby_message_image_2_footer") is not None


async def test_085_upgrade_turns_pickers_off_once(hass, media, hass_storage):
    hass_storage["ha_local_screensaver.settings"] = {"version": 1, "minor_version": 1, "key": "ha_local_screensaver.settings",
        "data": {"schema": 2, "layout": 6, "default": {}, "screens": {"lobby": {}}, "known_calendars": [], "ids": 0}}
    entry = MockConfigEntry(domain=DOMAIN, data={}, title="HA Local Screensaver",
                            options={"calendars": [], "screensavers": {"lobby": "Lobby"}})
    entry.add_to_hass(hass)
    reg = er.async_get(hass)
    old = reg.async_get_or_create("select", DOMAIN, "lobby_header_file", config_entry=entry,
                                  suggested_object_id="ha_screensaver_screensaver_lobby_message_image_1_header")
    ed = reg.async_get_or_create("select", DOMAIN, "@editor_header_file", config_entry=entry,
                                 suggested_object_id="ha_screensaver_editor_message_image_1_header")
    assert old.disabled_by is None
    from homeassistant.setup import async_setup_component
    assert await async_setup_component(hass, "http", {})
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    await _rescanned(hass, entry)
    assert reg.async_get(old.entity_id).disabled_by is er.RegistryEntryDisabler.INTEGRATION
    assert reg.async_get(ed.entity_id).disabled_by is None
    assert entry.runtime_data.pickers_085 is True


async def test_085_no_listener_on_every_state_change(hass, media):
    entry = await _setup(hass, {"calendars": [], "screensavers": {}, "access": "pairing"})
    calls = []
    real = upkeep._picked_ents
    with patch.object(upkeep, "_picked_ents", lambda mgr: calls.append(1) or real(mgr)):
        for i in range(200):
            hass.states.async_set("sensor.somebody_else", str(i))
        await hass.async_block_till_done()
    assert calls == []
    # the picked device's Fully entities are watched: a change updates the Management device
    mgr = entry.runtime_data
    dev = _fully(hass)
    fd = next(f for f in schedules.fully_devices(hass) if f.id == dev.id)
    notified = []
    mgr.async_add_listener("@manage", lambda: notified.append(1))
    with patch.object(upkeep, "_picked_ents", lambda m: set(fd.ents.values())):
        mgr._notify("@manage")                      # re-picks and subscribes
        notified.clear()
        hass.states.async_set(fd.ents["screensaver"], "on")
        await hass.async_block_till_done()
    assert notified


async def test_085_tables_kept_out_of_history(hass, media):
    await _setup(hass, {"calendars": [], "screensavers": {"lobby": "Lobby"}, "access": "pairing"})

    def unrec(eid):
        return set(hass.states.get(eid).state_info["unrecorded_attributes"])
    assert {"tablets", "upkeep"} <= unrec(f"sensor.{M}_devices")
    assert "screensavers" in unrec(f"sensor.{M}_screensavers")
    assert {"devices", "schedules", "steps"} <= unrec(f"sensor.{M}_device_schedules")
    assert "templates" in unrec(f"sensor.{M}_message_templates")


async def test_085_cached_lists(hass, media):
    assert image_labels(["Holiday - A.svg", "Holiday - A.png", "B.svg"]) == {
        "Holiday - A.svg": "Holiday - A.svg", "Holiday - A.png": "Holiday - A.png", "B": "B.svg"}
    assert image_labels(["B.svg"]) is not image_labels(["B.svg"])           # a fresh dict each time (callers may change it)
    await _setup(hass, {"calendars": [], "screensavers": {}})
    dev = _fully(hass)
    first = next(f for f in schedules.fully_devices(hass) if f.id == dev.id)
    assert first.ents and hass.data[f"{DOMAIN}_fully_ents"]["ents"]
    er.async_get(hass).async_update_entity(first.ents["screensaver"], new_entity_id="switch.renamed_screensaver")
    await hass.async_block_till_done()
    again = next(f for f in schedules.fully_devices(hass) if f.id == dev.id)
    assert again.ents["screensaver"] == "switch.renamed_screensaver"        # the cache empties on registry changes


async def test_085_catalog_full_size_photo(hass, media):
    entry = await _setup(hass, {"calendars": [], "screensavers": {}})
    mgr = entry.runtime_data
    folder, rel = next((f, r) for f, ents in mgr.index.items() for r in ents)
    thumb = mgr.catalog_file("photo", rel, folder)
    full = mgr.catalog_file("photo", rel, folder, full=True)
    assert thumb and full and thumb != full and "thumb_" in thumb and full == mgr.photo_path(folder, rel)
