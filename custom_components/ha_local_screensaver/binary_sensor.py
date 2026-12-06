"""Binary sensors: is the screensaver showing on this tablet, and is the tablet paired."""
from __future__ import annotations

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from homeassistant.const import EntityCategory

from .const import ACCESS_PAIRING, DEFAULT_KEY
from .entity import ScreensaverEntity, device_keys


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, add: AddEntitiesCallback) -> None:
    mgr = entry.runtime_data
    ents: list[BinarySensorEntity] = []
    for key, dev in device_keys(mgr):
        if key == DEFAULT_KEY:
            continue
        ents.append(Showing(mgr, key, dev, "showing", "Page showing"))
        if mgr.access == ACCESS_PAIRING:
            ents.append(Paired(mgr, key, dev, "paired", "Paired"))
    add(ents)


class Showing(ScreensaverEntity, BinarySensorEntity):
    _attr_device_class = BinarySensorDeviceClass.RUNNING
    _attr_icon = "mdi:image-frame"

    @property
    def is_on(self) -> bool:
        return bool(self.mgr.status.get(self.key, {}).get("showing"))


class Paired(ScreensaverEntity, BinarySensorEntity):
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_icon = "mdi:link-variant"

    @property
    def is_on(self) -> bool:
        return self.mgr.is_paired(self.key)

    @property
    def extra_state_attributes(self) -> dict:
        rec = self.mgr.paired.get(self.key) or {}
        return {"paired_at": rec.get("paired_at"), "paired_from": rec.get("ip")}
