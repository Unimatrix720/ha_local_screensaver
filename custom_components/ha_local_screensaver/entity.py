"""Shared entity base: the Default Screensaver, one device per screensaver, one per paired tablet."""
from __future__ import annotations

from homeassistant.core import callback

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


# 0.8.0: every entity ID starts with ha_screensaver_ and a group word, then the name (no install name, so one
# dashboard fits every install): ha_screensaver_screensaver_lobby_*, ha_screensaver_default_*,
# ha_screensaver_device_hall_*, ha_screensaver_editor_*, ha_screensaver_templates_*, ha_screensaver_management_*,
# ha_screensaver_dashboard_*. The group word keeps a screensaver named "Management" from clashing.
ID_PREFIX = "ha_screensaver"
FIXED_PREFIX = {EDITOR_KEY: f"{ID_PREFIX}_editor", TEMPLATES_KEY: f"{ID_PREFIX}_templates",
                MANAGE_KEY: f"{ID_PREFIX}_management", DASH_KEY: f"{ID_PREFIX}_dashboard",
                DEFAULT_KEY: f"{ID_PREFIX}_default"}


def object_prefix(mgr: ScreensaverManager, key: str) -> str:
    """The start of every entity ID on a device (without the domain or a trailing _)."""
    if key in FIXED_PREFIX:
        return FIXED_PREFIX[key]
    if key.startswith(TABLET_PREFIX):
        tid = key[len(TABLET_PREFIX):]
        return f"{ID_PREFIX}_device_{slugify(mgr.tablets.get(tid, {}).get('name', tid))}"
    return f"{ID_PREFIX}_screensaver_{slugify(mgr.screensavers.get(key, key))}"


def object_id(mgr: ScreensaverManager, key: str, name: str) -> str:
    return f"{object_prefix(mgr, key)}_{slugify(name)}"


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
        model = "Device"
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
        if key in FIXED_PREFIX and key != DEFAULT_KEY:
            # the editor's / management entities sit under Controls (for dashboards); Dashboard Management's under Configuration
            self._attr_entity_category = EntityCategory.CONFIG if key == DASH_KEY else None
        domain = next((c.__module__.split(".")[2] for c in type(self).__mro__
                       if c.__module__.startswith("homeassistant.components.")), None)
        if domain:                                  # 0.8.0 scheme: used when it's first added
            self.entity_id = f"{domain}.{object_id(mgr, key, name)}"
            mgr.want_ids[self._attr_unique_id] = self.entity_id

    @property
    def device_info(self) -> DeviceInfo:
        """Built each time (not kept), so an entity added again after a rename keeps the device's new name."""
        return device_info(self.mgr, self.key)

    @callback
    def async_set_context(self, context) -> None:
        """Home Assistant sets this just before a pick, press or change made through a service (0.8.1): note who
        is editing, for the in-use warning and the status line."""
        super().async_set_context(context)
        from . import activity  # noqa: PLC0415
        activity.touched(self.mgr, self.entity_id, str(self._attr_name or ""), context)

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(self.mgr.async_add_listener(self.key, self.async_write_ha_state))
