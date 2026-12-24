"""Switches: clock / calendar / alarm / controls visible, clock weather, one per calendar, and nightly rescan."""
from __future__ import annotations

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DEFAULT_KEY
from .entity import ScreensaverEntity, screen_keys
from .manager import slugify

SHOW = [
    ("show_clock", "Clock visible", "mdi:clock-digital"),
    ("show_calendar", "Calendar visible", "mdi:calendar"),
    ("controls_visible", "Controls visible", "mdi:gesture-tap-button"),
    ("clock_weather", "Clock weather", "mdi:weather-cloudy-clock"),
]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, add: AddEntitiesCallback) -> None:
    mgr = entry.runtime_data
    ents: list[SwitchEntity] = []
    for key in screen_keys(mgr):
        ents += [ShowSwitch(mgr, key, f, n, i) for f, n, i in SHOW]
        if mgr.alarm_panel:
            ents.append(ShowSwitch(mgr, key, "show_alarm", "Alarm visible", "mdi:shield-home"))
        for cal in mgr.calendars:
            st = hass.states.get(cal)
            label = (st.attributes.get("friendly_name") if st else None) or cal.split(".", 1)[1].replace("_", " ").title()
            ents.append(CalendarSwitch(mgr, key, cal, label))
    ents.append(NightlyRescanSwitch(mgr, DEFAULT_KEY, "nightly_rescan", "Nightly rescan"))
    add(ents)


class NightlyRescanSwitch(ScreensaverEntity, SwitchEntity):
    """Rescan every photo folder in use once a night (only new or changed photos are processed). Whole install."""
    _attr_icon = "mdi:folder-clock"

    @property
    def is_on(self) -> bool:
        return bool(self.mgr.install.get("nightly_rescan"))

    async def async_turn_on(self, **kwargs) -> None:
        self.mgr.set_install("nightly_rescan", True)

    async def async_turn_off(self, **kwargs) -> None:
        self.mgr.set_install("nightly_rescan", False)


class ShowSwitch(ScreensaverEntity, SwitchEntity):
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, mgr, key, field, name, icon) -> None:
        super().__init__(mgr, key, field, name)
        self._attr_icon = icon

    @property
    def is_on(self) -> bool:
        return bool(self.mgr.get(self.key, self.field))

    async def async_turn_on(self, **kwargs) -> None:
        self.mgr.set(self.key, self.field, True)

    async def async_turn_off(self, **kwargs) -> None:
        self.mgr.set(self.key, self.field, False)


class CalendarSwitch(ScreensaverEntity, SwitchEntity):
    """Show this calendar on this screensaver. All of a screensaver's calendar switches share one Calendar reset."""
    _attr_entity_category = EntityCategory.CONFIG
    _attr_icon = "mdi:calendar-check"

    def __init__(self, mgr, key, calendar: str, label: str) -> None:
        obj = calendar.split(".", 1)[1]
        super().__init__(mgr, key, f"calendar_{obj}", f"Calendar {label}")
        self.calendar = calendar
        # ID from the calendar's entity ID, so renaming the calendar in HA doesn't change it
        self.entity_id = f"switch.{slugify(mgr.device_name(key))}_calendar_{obj}"

    @property
    def is_on(self) -> bool:
        return self.calendar in (self.mgr.get(self.key, "calendars_on") or [])

    async def async_turn_on(self, **kwargs) -> None:
        self.mgr.set_calendar(self.key, self.calendar, True)

    async def async_turn_off(self, **kwargs) -> None:
        self.mgr.set_calendar(self.key, self.calendar, False)
