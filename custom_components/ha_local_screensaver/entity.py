"""Shared entity base: the Default Screensaver, one device per screensaver, one per paired tablet."""
from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import Entity

from .const import DEFAULT_KEY, DOMAIN, EDITOR_KEY, TABLET_PREFIX, TEMPLATES_KEY, VERSION
from .manager import ScreensaverManager, tablet_key


def screen_keys(mgr: ScreensaverManager) -> list[str]:
    """The Default and every screensaver (the devices that hold settings)."""
    return mgr.screen_keys()


def tablet_keys(mgr: ScreensaverManager) -> list[str]:
    """Paired tablets (only in Pairing mode)."""
    return [tablet_key(t) for t in mgr.tablets] if mgr.access == "pairing" else []


def device_info(mgr: ScreensaverManager, key: str) -> DeviceInfo:
    if key == DEFAULT_KEY:
        model = "Default settings"
    elif key == TEMPLATES_KEY:
        model = "Message templates"
    elif key == EDITOR_KEY:
        model = "Screensaver editor"
    elif key.startswith(TABLET_PREFIX):
        model = "Tablet"
    else:
        model = "Screensaver"
    return DeviceInfo(identifiers={(DOMAIN, key)}, name=mgr.device_name(key), manufacturer="HA Local",
                      model=model, sw_version=VERSION)


class ScreensaverEntity(Entity):
    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, mgr: ScreensaverManager, key: str, field: str, name: str) -> None:
        self.mgr = mgr
        self.key = key
        self.field = field
        self._attr_name = name
        self._attr_unique_id = f"{key}_{field}"
        mgr.made.add(self._attr_unique_id)          # anything not made this run is removed at startup
        self._attr_device_info = device_info(mgr, key)
        if key in (TEMPLATES_KEY, EDITOR_KEY):
            self._attr_entity_category = None       # the editor's entities all sit under Controls (for dashboards)

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(self.mgr.async_add_listener(self.key, self.async_write_ha_state))
