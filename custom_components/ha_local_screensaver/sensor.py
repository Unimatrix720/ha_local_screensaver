"""Sensors: each tablet's last check-in, the photo count, and the photo cache size."""
from __future__ import annotations

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory, UnitOfInformation
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DEFAULT_KEY
from .entity import ScreensaverEntity, device_keys


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, add: AddEntitiesCallback) -> None:
    mgr = entry.runtime_data
    ents: list[SensorEntity] = []
    for key, dev in device_keys(mgr):
        ents.append(PhotoCount(mgr, key, dev, "photo_count", "Photo count"))
        if key != DEFAULT_KEY:
            ents.append(LastSeen(mgr, key, dev, "last_seen", "Last seen"))
    ents.append(CacheSize(mgr, DEFAULT_KEY, "Screensaver Default", "cache_size", "Photo cache size"))
    add(ents)


class LastSeen(ScreensaverEntity, SensorEntity):
    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_icon = "mdi:tablet-dashboard"

    @property
    def native_value(self):
        return self.mgr.status.get(self.key, {}).get("last_seen")


class PhotoCount(ScreensaverEntity, SensorEntity):
    _attr_icon = "mdi:image-multiple"
    _attr_native_unit_of_measurement = "photos"
    _attr_should_poll = True              # re-counted every 30 s so new photos show up

    async def async_update(self) -> None:
        photos = await self.mgr.async_photos(self.mgr.get(self.key, "photo_folder"), max_age=30)
        self._attr_native_value = len(photos)


class CacheSize(ScreensaverEntity, SensorEntity):
    """Size of the resized-photo cache (kept under 1 GB; cleaned at startup and every 6 hours)."""
    _attr_device_class = SensorDeviceClass.DATA_SIZE
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_native_unit_of_measurement = UnitOfInformation.MEGABYTES
    _attr_suggested_display_precision = 1
    _attr_icon = "mdi:database"

    @property
    def native_value(self) -> float:
        return round(self.mgr.cache_bytes / 1_000_000, 1)

    @property
    def extra_state_attributes(self) -> dict:
        return {"cached_photos": self.mgr.cache_files}
