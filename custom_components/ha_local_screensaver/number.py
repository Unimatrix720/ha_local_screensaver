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
    ("message_rotate", "Message rotate", 3, 120, 1, UnitOfTime.SECONDS, NumberMode.BOX, "mdi:rotate-right"),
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
        + [OfflineAfter(mgr, key, "offline_after", "Offline repair after") for key in mgr.viewer_keys()]
        + ([EditorOfflineAfter(mgr, EDITOR_KEY, "offline_after", "Offline repair after")]
           if mgr.access != "pairing" else []))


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
    """Minutes without a check-in before Settings > Repairs lists this screen (0 = never). On each tablet (Pairing
    mode) or each screensaver (Open mode)."""
    _attr_entity_category = EntityCategory.CONFIG
    _attr_icon = "mdi:lan-disconnect"
    _attr_native_min_value = 0
    _attr_native_max_value = 1440
    _attr_native_step = 5
    _attr_native_unit_of_measurement = UnitOfTime.MINUTES
    _attr_mode = NumberMode.BOX

    @property
    def native_value(self) -> float:
        return self.mgr.offline_minutes(self.key)

    async def async_set_native_value(self, value: float) -> None:
        self.mgr.set_offline(self.key, int(value))


class EditorOfflineAfter(OfflineAfter):
    """Offline repair after, for the screensaver picked on the Screensaver Editor (Open mode; not the Default).
    Changes right away (not part of Editor save)."""

    @property
    def available(self) -> bool:
        return self.mgr.ed_key in self.mgr.viewer_keys()

    @property
    def native_value(self) -> float | None:
        return self.mgr.offline_minutes(self.mgr.ed_key) if self.available else None

    async def async_set_native_value(self, value: float) -> None:
        if self.available:
            self.mgr.set_offline(self.mgr.ed_key, int(value))
            self.mgr._notify(EDITOR_KEY)
