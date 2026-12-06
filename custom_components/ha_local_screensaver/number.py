"""Number settings: photo interval, card width, agenda days, photo edge fade, photo corner radius."""
from __future__ import annotations

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import PERCENTAGE, EntityCategory, UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import PHOTO_LOOK_MAX
from .entity import ScreensaverEntity, device_keys

NUMBERS = [
    # field, name, min, max, step, unit, mode, icon
    ("photo_interval", "Photo interval", 10, 600, 5, UnitOfTime.SECONDS, NumberMode.BOX, "mdi:timer-outline"),
    ("card_width", "Card width", 20, 50, 1, PERCENTAGE, NumberMode.SLIDER, "mdi:arrow-expand-horizontal"),
    ("agenda_days", "Calendar days", 1, 14, 1, "days", NumberMode.SLIDER, "mdi:calendar-range"),
    ("photo_edge_fade", "Photo edge fade", 0, PHOTO_LOOK_MAX, 0.5, PERCENTAGE, NumberMode.SLIDER, "mdi:blur"),
    ("photo_corner_radius", "Photo corner radius", 0, PHOTO_LOOK_MAX, 0.5, PERCENTAGE, NumberMode.SLIDER, "mdi:rounded-corner"),
]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, add: AddEntitiesCallback) -> None:
    mgr = entry.runtime_data
    add([SettingNumber(mgr, key, dev, *n) for key, dev in device_keys(mgr) for n in NUMBERS])


class SettingNumber(ScreensaverEntity, NumberEntity):
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, mgr, key, dev, field, name, lo, hi, step, unit, mode, icon) -> None:
        super().__init__(mgr, key, dev, field, name)
        self._attr_native_min_value = lo
        self._attr_native_max_value = hi
        self._attr_native_step = step
        self._attr_native_unit_of_measurement = unit
        self._attr_mode = mode
        self._attr_icon = icon

    @property
    def native_value(self) -> float:
        return float(self.mgr.get(self.key, self.field))

    async def async_set_native_value(self, value: float) -> None:
        self.mgr.set(self.key, self.field, int(value) if float(value).is_integer() else value)
