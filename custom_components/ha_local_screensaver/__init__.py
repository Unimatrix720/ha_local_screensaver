"""HA Local Screensaver - photo + clock + calendar + weather screensaver for wall tablets."""
from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er

from .const import ACCESS_PAIRING, DEFAULT_KEY, DOMAIN, OPT_ALARM_PANEL, PLATFORMS
from .manager import ScreensaverManager
from .views import ALL_VIEWS


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    data = hass.data.setdefault(DOMAIN, {})
    mgr = ScreensaverManager(hass, entry)
    await mgr.async_load()
    data["manager"] = mgr
    entry.runtime_data = mgr

    # Upgrade from 0.3.0: the panel picked on a device becomes the install's panel in Configure
    if mgr.migrated_alarm_panel and not entry.options.get(OPT_ALARM_PANEL):
        hass.config_entries.async_update_entry(entry, options={**entry.options, OPT_ALARM_PANEL: mgr.migrated_alarm_panel})

    if not data.get("views"):                 # web views can only be registered once per HA run
        for view in ALL_VIEWS:
            hass.http.register_view(view(hass))
        data["views"] = True

    # Drop devices for tablets that were removed in Configure
    dev_reg = dr.async_get(hass)
    keep = {(DOMAIN, DEFAULT_KEY)} | {(DOMAIN, slug) for slug in mgr.tablets}
    for device in dr.async_entries_for_config_entry(dev_reg, entry.entry_id):
        if not (device.identifiers & keep):
            dev_reg.async_remove_device(device.id)

    # Alarm options only exist while an alarm panel is set; remove leftovers so none sit "unavailable"
    ent_reg = er.async_get(hass)
    stale = ("_alarm_entity", "_refresh_folders") + (() if mgr.alarm_panel else ("_show_alarm", "_alarm_position"))
    if mgr.access != ACCESS_PAIRING:
        stale += ("_clear_pair_requests",)
    for ent in er.async_entries_for_config_entry(ent_reg, entry.entry_id):
        if ent.unique_id.endswith(stale):
            ent_reg.async_remove(ent.entity_id)

    _rename_entity_ids(ent_reg, entry)

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_options_updated))
    return True


# 0.3.4 renamed entities so each topic sorts together (Photo..., Clock..., Pairing...).
# unique_id field -> (old entity_id ending, new ending). Only IDs still on the old default are renamed.
ENTITY_ID_RENAMES = {
    "show_clock": ("show_clock", "clock_visible"),
    "show_weather": ("show_weather", "weather_visible"),
    "show_calendar": ("show_calendar", "calendar_visible"),
    "show_alarm": ("show_alarm", "alarm_visible"),
    "agenda_days": ("agenda_days", "calendar_days"),
    "edge_medium": ("medium_edge_fade", "photo_edge_fade_medium"),
    "edge_soft": ("soft_edge_fade", "photo_edge_fade_soft"),
    "weather_entity": ("weather", "weather_entity"),
    "next_button": ("next_photo", "photo_next"),
    "reload_button": ("reload_page", "page_reload"),
    "unpair": ("unpair", "pairing_unpair"),
    "rescan_photos": ("rescan_photos", "photo_rescan"),
    "clear_cache": ("rebuild_photo_cache", "photo_cache_rebuild"),
    "clear_pair_requests": ("clear_pairing_requests", "pairing_clear_requests"),
    "rescan_status": ("photo_rescan", "photo_rescan_status"),
    "showing": ("showing", "page_showing"),
}


def _rename_entity_ids(ent_reg: er.EntityRegistry, entry: ConfigEntry) -> None:
    for ent in er.async_entries_for_config_entry(ent_reg, entry.entry_id):
        for field, (old, new) in ENTITY_ID_RENAMES.items():
            if not ent.unique_id.endswith("_" + field):
                continue
            domain, obj = ent.entity_id.split(".", 1)
            for tail in ("_all_tablets", ""):          # Default device buttons end in "(all tablets)"
                if obj.endswith(f"_{new}{tail}"):       # already renamed (e.g. pairing_unpair ends in _unpair)
                    break
                if obj.endswith(f"_{old}{tail}"):
                    new_id = f"{domain}.{obj[: -len(old + tail)]}{new}{tail}"
                    if not ent_reg.async_get(new_id):
                        ent_reg.async_update_entity(ent.entity_id, new_entity_id=new_id)
                    break
            break


async def _options_updated(hass: HomeAssistant, entry: ConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if ok:
        await entry.runtime_data.async_unload()
        hass.data[DOMAIN].pop("manager", None)
    return ok
