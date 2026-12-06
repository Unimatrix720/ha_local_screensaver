"""Buttons: next photo, reload page, rescan photos, rebuild photo cache, clear pairing requests, unpair."""
from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import ACCESS_PAIRING, DEFAULT_KEY
from .entity import ScreensaverEntity, device_keys


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, add: AddEntitiesCallback) -> None:
    mgr = entry.runtime_data
    ents: list[ButtonEntity] = []
    for key, dev in device_keys(mgr):
        all_ = " (all tablets)" if key == DEFAULT_KEY else ""
        ents.append(CounterButton(mgr, key, dev, "next", "Photo next" + all_, "mdi:skip-next"))
        ents.append(CounterButton(mgr, key, dev, "reload", "Page reload" + all_, "mdi:refresh"))
        if key != DEFAULT_KEY and mgr.access == ACCESS_PAIRING:
            ents.append(UnpairButton(mgr, key, dev, "unpair", "Pairing unpair"))
    ents.append(RescanButton(mgr, DEFAULT_KEY, "Screensaver Default", "rescan_photos", "Photo rescan"))
    ents.append(RebuildCacheButton(mgr, DEFAULT_KEY, "Screensaver Default", "clear_cache", "Photo cache rebuild"))
    if mgr.access == ACCESS_PAIRING:
        ents.append(ClearRequestsButton(mgr, DEFAULT_KEY, "Screensaver Default", "clear_pair_requests",
                                        "Pairing clear requests"))
    add(ents)


class CounterButton(ScreensaverEntity, ButtonEntity):
    def __init__(self, mgr, key, dev, field, name, icon) -> None:
        super().__init__(mgr, key, dev, field + "_button", name)
        self._what = field
        self._attr_icon = icon

    async def async_press(self) -> None:
        self.mgr.bump(self.key, self._what)    # tablets act on it at their next check-in (within ~5 s)


class RescanButton(ScreensaverEntity, ButtonEntity):
    """Re-reads the photo folders and the folder list, and makes copies of new or changed photos.
    This is the only time the photo folders are read (plus HA startup), so press it, or use an automation,
    after adding photos."""
    _attr_icon = "mdi:folder-refresh"

    async def async_press(self) -> None:
        self.mgr.start_rescan()


class RebuildCacheButton(ScreensaverEntity, ButtonEntity):
    """Deletes every copy (never the original photos) and makes them all again."""
    _attr_entity_category = EntityCategory.CONFIG
    _attr_icon = "mdi:image-refresh"

    async def async_press(self) -> None:
        await self.mgr.async_rebuild_cache()


class ClearRequestsButton(ScreensaverEntity, ButtonEntity):
    """Throws away every waiting pairing request. Paired tablets keep working; a tablet still showing
    a code asks again by itself and shows a new one."""
    _attr_entity_category = EntityCategory.CONFIG
    _attr_icon = "mdi:link-variant-remove"

    async def async_press(self) -> None:
        self.mgr.clear_pairing_requests()


class UnpairButton(ScreensaverEntity, ButtonEntity):
    """Revokes this tablet's pairing at once; it shows a new code until paired again."""
    _attr_entity_category = EntityCategory.CONFIG
    _attr_icon = "mdi:link-variant-off"

    async def async_press(self) -> None:
        self.mgr.unpair(self.key)
