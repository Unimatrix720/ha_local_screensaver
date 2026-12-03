"""HA Local Screensaver - photo + clock + calendar + weather screensaver for wall tablets."""
from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr

from .const import DEFAULT_KEY, DOMAIN, PLATFORMS
from .manager import ScreensaverManager
from .views import ALL_VIEWS


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    data = hass.data.setdefault(DOMAIN, {})
    mgr = ScreensaverManager(hass, entry)
    await mgr.async_load()
    data["manager"] = mgr
    entry.runtime_data = mgr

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

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_options_updated))
    return True


async def _options_updated(hass: HomeAssistant, entry: ConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if ok:
        await entry.runtime_data.async_unload()
        hass.data[DOMAIN].pop("manager", None)
    return ok
