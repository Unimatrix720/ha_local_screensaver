"""Switches: show clock / weather / calendar / alarm, and each tablet's "Custom settings"."""
from __future__ import annotations

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DEFAULT_KEY
from .entity import ScreensaverEntity, device_keys

SHOW = [
    ("show_clock", "Clock visible", "mdi:clock-digital"),
    ("show_weather", "Weather visible", "mdi:weather-partly-cloudy"),
    ("show_calendar", "Calendar visible", "mdi:calendar"),
]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, add: AddEntitiesCallback) -> None:
    mgr = entry.runtime_data
    ents: list[SwitchEntity] = []
    for key, dev in device_keys(mgr):
        ents += [ShowSwitch(mgr, key, dev, f, n, i) for f, n, i in SHOW]
        if mgr.alarm_panel:
            ents.append(ShowSwitch(mgr, key, dev, "show_alarm", "Alarm visible", "mdi:shield-home"))
        if key != DEFAULT_KEY:
            ents.append(CustomSwitch(mgr, key, dev, "custom", "Custom settings"))
    add(ents)


class ShowSwitch(ScreensaverEntity, SwitchEntity):
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, mgr, key, dev, field, name, icon) -> None:
        super().__init__(mgr, key, dev, field, name)
        self._attr_icon = icon

    @property
    def is_on(self) -> bool:
        return bool(self.mgr.get(self.key, self.field))

    async def async_turn_on(self, **kwargs) -> None:
        self.mgr.set(self.key, self.field, True)

    async def async_turn_off(self, **kwargs) -> None:
        self.mgr.set(self.key, self.field, False)


class CustomSwitch(ScreensaverEntity, SwitchEntity):
    """Off = this tablet follows Screensaver Default. Changing any of its settings turns this on."""

    _attr_entity_category = EntityCategory.CONFIG
    _attr_icon = "mdi:tune-variant"

    @property
    def is_on(self) -> bool:
        return bool(self.mgr.custom.get(self.key))

    async def async_turn_on(self, **kwargs) -> None:
        self.mgr.set_custom(self.key, True)

    async def async_turn_off(self, **kwargs) -> None:
        self.mgr.set_custom(self.key, False)
