"""Shared entity base: one device for the defaults, one per tablet."""
from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import Entity

from .const import DEFAULT_KEY, DOMAIN, VERSION
from .manager import ScreensaverManager


def device_keys(mgr: ScreensaverManager) -> list[tuple[str, str]]:
    """(key, device name) for the Default device and every tablet."""
    return [(DEFAULT_KEY, "Screensaver Default")] + [(s, f"{n} Screensaver") for s, n in mgr.tablets.items()]


class ScreensaverEntity(Entity):
    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, mgr: ScreensaverManager, key: str, device_name: str, field: str, name: str) -> None:
        self.mgr = mgr
        self.key = key
        self.field = field
        self._attr_name = name
        self._attr_unique_id = f"{key}_{field}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, key)}, name=device_name,
            manufacturer="HA Local", model="Screensaver" if key != DEFAULT_KEY else "Screensaver defaults",
            sw_version=VERSION,
        )

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(self.mgr.async_add_listener(self.key, self.async_write_ha_state))
