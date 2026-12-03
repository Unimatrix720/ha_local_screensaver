"""Binary sensor: is the screensaver showing on this tablet right now."""
from __future__ import annotations

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DEFAULT_KEY
from .entity import ScreensaverEntity, device_keys


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, add: AddEntitiesCallback) -> None:
    mgr = entry.runtime_data
    add([Showing(mgr, key, dev, "showing", "Showing")
         for key, dev in device_keys(mgr) if key != DEFAULT_KEY])


class Showing(ScreensaverEntity, BinarySensorEntity):
    _attr_device_class = BinarySensorDeviceClass.RUNNING
    _attr_icon = "mdi:image-frame"

    @property
    def is_on(self) -> bool:
        return bool(self.mgr.status.get(self.key, {}).get("showing"))
