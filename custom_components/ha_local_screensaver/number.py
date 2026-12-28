"""Number settings: photo interval, card width, calendar days, photo edge fade, photo corner radius, logo size, message
rotate, message header and footer size, and
each screen's Offline repair after."""
from __future__ import annotations

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import PERCENTAGE, EntityCategory, UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import EDITOR_KEY, PHOTO_LOOK_MAX, TEMPLATES_KEY
from . import manage, sched_entities
from .entity import ScreensaverEntity, screen_keys

NUMBERS = [
    # field, name, min, max, step, unit, mode, icon
    ("photo_interval", "Photo interval", 10, 600, 5, UnitOfTime.SECONDS, NumberMode.BOX, "mdi:timer-outline"),
    ("card_width", "Card width", 20, 50, 1, PERCENTAGE, NumberMode.SLIDER, "mdi:arrow-expand-horizontal"),
    ("agenda_days", "Calendar range", 1, 14, 1, "days", NumberMode.SLIDER, "mdi:calendar-range"),
    ("photo_edge_fade", "Photo edge fade", 0, PHOTO_LOOK_MAX, 0.5, PERCENTAGE, NumberMode.SLIDER, "mdi:blur"),
    ("photo_corner_radius", "Photo corner radius", 0, PHOTO_LOOK_MAX, 0.5, PERCENTAGE, NumberMode.SLIDER,
     "mdi:rounded-corner"),
    ("logo_size", "Logo size", 3, 20, 0.5, PERCENTAGE, NumberMode.SLIDER, "mdi:resize"),
    ("clock_size", "Clock size", 50, 200, 10, PERCENTAGE, NumberMode.SLIDER, "mdi:format-size"),
    ("message_rotate", "Message rotate", 3, 60, 1, UnitOfTime.SECONDS, NumberMode.SLIDER, "mdi:rotate-right"),
    ("message_height", "Message height", 0, 100, 1, None, NumberMode.SLIDER, "mdi:arrow-up-down"),
    ("message_fade", "Message fade", 0, 3, 0.1, UnitOfTime.SECONDS, NumberMode.SLIDER, "mdi:transition"),
    ("header_size", "Message image 1 header size", 3, 40, 0.5, PERCENTAGE, NumberMode.SLIDER, "mdi:arrow-expand-vertical"),
    ("footer_size", "Message image 2 footer size", 3, 30, 0.5, PERCENTAGE, NumberMode.SLIDER, "mdi:arrow-expand-vertical"),
]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, add: AddEntitiesCallback) -> None:
    mgr = entry.runtime_data
    add([SettingNumber(mgr, key, *n) for key in screen_keys(mgr) + [EDITOR_KEY] for n in NUMBERS]
        + [SettingNumber(mgr, TEMPLATES_KEY, *n) for n in NUMBERS if n[0] in ("header_size", "footer_size",
                                                                               "message_height")]
        + [OfflineAfter(mgr, key, "offline_after", "Check-in alert after") for key in mgr.viewer_keys()]
        + manage.entities(mgr, "number")
        + sched_entities.device_entities(mgr, "number"))


class SettingNumber(ScreensaverEntity, NumberEntity):
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, mgr, key, field, name, lo, hi, step, unit, mode, icon) -> None:
        super().__init__(mgr, key, field, name)
        self._attr_native_min_value = lo
        self._attr_native_max_value = hi
        self._attr_native_step = step
        self._attr_native_unit_of_measurement = unit
        self._attr_mode = mode
        self._attr_icon = icon
        if field == "card_width":
            self._attr_entity_category = None     # under Controls, with Card side

    @property
    def native_value(self) -> float:
        return float(self.mgr.get(self.key, self.field))

    async def async_set_native_value(self, value: float) -> None:
        value = round(float(value), 2)
        self.mgr.set(self.key, self.field, int(value) if value.is_integer() else value)


class OfflineAfter(ScreensaverEntity, NumberEntity):
    """Check-in alert after (0.8.0, was Offline repair after): minutes without a check-in before Settings > Repairs
    lists this device (Open mode: screensaver), while its Check-in alerts switch is on."""
    _attr_entity_category = EntityCategory.CONFIG
    _attr_icon = "mdi:timer-alert-outline"
    _attr_native_min_value = 5
    _attr_native_max_value = 1440
    _attr_native_step = 5
    _attr_native_unit_of_measurement = UnitOfTime.MINUTES
    _attr_mode = NumberMode.BOX

    @property
    def native_value(self) -> float:
        return self.mgr.offline_minutes(self.key)

    async def async_set_native_value(self, value: float) -> None:
        self.mgr.set_offline(self.key, max(5, int(value)))

