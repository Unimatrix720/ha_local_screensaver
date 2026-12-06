"""Select settings: card side, clock position, clock style, card order, weather, photo folder, alarm."""
from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import ALARM_POSITION, CARD_ORDER, CARD_SIDE, CLOCK_POSITION, CLOCK_STYLE, PHOTO_CORNERS, PHOTO_EDGES
from .entity import ScreensaverEntity, device_keys

FIXED = [
    ("card_side", "Card side", CARD_SIDE, "mdi:view-split-vertical"),
    ("clock_position", "Clock position", CLOCK_POSITION, "mdi:clock-outline"),
    ("clock_style", "Clock style", CLOCK_STYLE, "mdi:format-color-highlight"),
    ("card_order", "Card order", CARD_ORDER, "mdi:sort"),
    ("photo_edges", "Photo edges", PHOTO_EDGES, "mdi:blur"),
    ("photo_corners", "Photo corners", PHOTO_CORNERS, "mdi:rounded-corner"),
]
ALARM_POS = ("alarm_position", "Alarm position", ALARM_POSITION, "mdi:shield-home-outline")
AUTO_WEATHER = "Automatic"


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, add: AddEntitiesCallback) -> None:
    mgr = entry.runtime_data
    ents: list[SelectEntity] = []
    for key, dev in device_keys(mgr):
        ents += [FixedSelect(mgr, key, dev, f, n, o, i) for f, n, o, i in FIXED]
        if mgr.alarm_panel:
            ents.append(FixedSelect(mgr, key, dev, *ALARM_POS))
        ents += [WeatherSelect(mgr, key, dev, "weather_entity", "Weather entity"),
                 FolderSelect(mgr, key, dev, "photo_folder", "Photo folder")]
    add(ents)


class FixedSelect(ScreensaverEntity, SelectEntity):
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, mgr, key, dev, field, name, options, icon) -> None:
        super().__init__(mgr, key, dev, field, name)
        self._attr_options = list(options)
        self._attr_icon = icon

    @property
    def current_option(self) -> str | None:
        return self.mgr.get(self.key, self.field)

    async def async_select_option(self, option: str) -> None:
        self.mgr.set(self.key, self.field, option)


class WeatherSelect(ScreensaverEntity, SelectEntity):
    _attr_entity_category = EntityCategory.CONFIG
    _attr_icon = "mdi:weather-partly-cloudy"

    @property
    def options(self) -> list[str]:
        return [AUTO_WEATHER] + sorted(self.hass.states.async_entity_ids("weather"))

    @property
    def current_option(self) -> str | None:
        return self.mgr.get(self.key, self.field) or AUTO_WEATHER

    async def async_select_option(self, option: str) -> None:
        self.mgr.set(self.key, self.field, "" if option == AUTO_WEATHER else option)


class FolderSelect(ScreensaverEntity, SelectEntity):
    _attr_entity_category = EntityCategory.CONFIG
    _attr_icon = "mdi:folder-image"

    @property
    def options(self) -> list[str]:
        opts = list(self.mgr.folders)
        cur = self.mgr.get(self.key, self.field)
        if cur and cur not in opts:
            opts.append(cur)
        return opts

    @property
    def current_option(self) -> str | None:
        return self.mgr.get(self.key, self.field)

    async def async_select_option(self, option: str) -> None:
        self.mgr.set(self.key, self.field, option)

