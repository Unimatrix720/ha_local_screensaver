"""Binary sensors: is the screensaver showing (per tablet, or per screensaver in Open mode), and is a tablet paired."""
from __future__ import annotations

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import TABLET_PREFIX
from .entity import ScreensaverEntity, tablet_keys
from .sensor import viewer_keys


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, add: AddEntitiesCallback) -> None:
    mgr = entry.runtime_data
    ents: list[BinarySensorEntity] = [Showing(mgr, key, "showing", "Page showing") for key in viewer_keys(mgr)]
    ents += [Paired(mgr, key, "paired", "Paired") for key in tablet_keys(mgr)]
    from . import manage  # noqa: PLC0415
    ents += manage.entities(mgr, "binary_sensor")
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
        return self.key[len(TABLET_PREFIX):] in self.mgr.tablets

    @property
    def extra_state_attributes(self) -> dict:
        rec = self.mgr.tablets.get(self.key[len(TABLET_PREFIX):]) or {}
        return {"paired_at": rec.get("paired_at"), "paired_from": rec.get("ip")}
