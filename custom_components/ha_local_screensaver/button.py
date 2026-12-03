"""Buttons: next photo, reload page, refresh folder list."""
from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DEFAULT_KEY
from .entity import ScreensaverEntity, device_keys


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, add: AddEntitiesCallback) -> None:
    mgr = entry.runtime_data
    ents: list[ButtonEntity] = []
    for key, dev in device_keys(mgr):
        all_ = " (all tablets)" if key == DEFAULT_KEY else ""
        ents.append(CounterButton(mgr, key, dev, "next", "Next photo" + all_, "mdi:skip-next"))
        ents.append(CounterButton(mgr, key, dev, "reload", "Reload page" + all_, "mdi:refresh"))
    ents.append(FoldersButton(mgr, DEFAULT_KEY, "Screensaver Default", "refresh_folders", "Refresh folder list"))
    add(ents)


class CounterButton(ScreensaverEntity, ButtonEntity):
    def __init__(self, mgr, key, dev, field, name, icon) -> None:
        super().__init__(mgr, key, dev, field + "_button", name)
        self._what = field
        self._attr_icon = icon

    async def async_press(self) -> None:
        self.mgr.bump(self.key, self._what)    # tablets act on it at their next check-in (within ~5 s)


class FoldersButton(ScreensaverEntity, ButtonEntity):
    _attr_entity_category = EntityCategory.CONFIG
    _attr_icon = "mdi:folder-refresh"

    async def async_press(self) -> None:
        await self.mgr.async_refresh_folders()
        self.mgr._notify(DEFAULT_KEY)
        for slug in self.mgr.tablets:
            self.mgr._notify(slug)
