"""Shared entity base: the Default Screensaver, one device per screensaver, one per paired tablet."""
from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import Entity

from homeassistant.const import EntityCategory

from .const import DASH_KEY, DEFAULT_KEY, DOMAIN, EDITOR_KEY, MANAGE_KEY, TABLET_PREFIX, TEMPLATES_KEY, VERSION
from .manager import ScreensaverManager, slugify, tablet_key


def screen_keys(mgr: ScreensaverManager) -> list[str]:
    """The Default and every screensaver (the devices that hold settings)."""
    return mgr.screen_keys()


def tablet_keys(mgr: ScreensaverManager) -> list[str]:
    """Paired tablets (only in Pairing mode)."""
    return [tablet_key(t) for t in mgr.tablets] if mgr.access == "pairing" else []


# 0.5.11: the Screensaver Editor and Message Templates are one per install, so their entity IDs don't carry the
# install name (select.screensaver_editor_background on every install): one dashboard fits them all.
FIXED_PREFIX = {EDITOR_KEY: "screensaver_editor", TEMPLATES_KEY: "message_templates", MANAGE_KEY: "management",
                DASH_KEY: "dashboard_management"}


def fixed_object_id(key: str, name: str) -> str | None:
    return f"{FIXED_PREFIX[key]}_{slugify(name)}" if key in FIXED_PREFIX else None


def device_info(mgr: ScreensaverManager, key: str) -> DeviceInfo:
    if key == DEFAULT_KEY:
        model = "Default settings"
    elif key == TEMPLATES_KEY:
        model = "Message templates"
    elif key == EDITOR_KEY:
        model = "Screensaver editor"
    elif key == MANAGE_KEY:
        model = "Management"
    elif key == DASH_KEY:
        model = "Dashboard management"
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
        if key in FIXED_PREFIX:
            # the editor's / management entities sit under Controls (for dashboards); Dashboard Management's under Configuration
            self._attr_entity_category = EntityCategory.CONFIG if key == DASH_KEY else None
            domain = next((c.__module__.split(".")[2] for c in type(self).__mro__
                           if c.__module__.startswith("homeassistant.components.")), None)
            if domain:                              # a fixed ID (no install name): used when it's first added
                self.entity_id = f"{domain}.{fixed_object_id(key, name)}"

    @property
    def device_info(self) -> DeviceInfo:
        """Built each time (not kept), so an entity added again after a rename keeps the device's new name."""
        return device_info(self.mgr, self.key)

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(self.mgr.async_add_listener(self.key, self.async_write_ha_state))
