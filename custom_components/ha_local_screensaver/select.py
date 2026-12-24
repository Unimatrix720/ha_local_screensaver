"""Select settings: card side, clock, card order, alarm/controls position, weather, photo folder, and each tablet's
screensaver."""
from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import (ALARM_POSITION, CARD_ORDER, CARD_SIDE, CLOCK_POSITION, CLOCK_STYLE, CORNER_OR_CARDS,
                    PHOTO_ORDER,
                    DEFAULT_KEY, NO_WEATHER, TABLET_PREFIX, WEATHER_CARD)
from .entity import ScreensaverEntity, screen_keys, tablet_keys

FIXED = [
    ("card_side", "Card side", CARD_SIDE, "mdi:view-split-vertical"),
    ("clock_position", "Clock position", CLOCK_POSITION, "mdi:clock-outline"),
    ("clock_style", "Clock style", CLOCK_STYLE, "mdi:format-color-highlight"),
    ("card_order", "Card order", CARD_ORDER, "mdi:sort"),
    ("weather_card", "Weather card", WEATHER_CARD, "mdi:card-text-outline"),
    ("controls_position", "Controls position", CORNER_OR_CARDS, "mdi:gesture-tap-button"),
    ("photo_order", "Photo order", PHOTO_ORDER, "mdi:sort-alphabetical-ascending"),
]
ALARM_POS = ("alarm_position", "Alarm position", ALARM_POSITION, "mdi:shield-home-outline")


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, add: AddEntitiesCallback) -> None:
    mgr = entry.runtime_data
    ents: list[SelectEntity] = []
    for key in screen_keys(mgr):
        ents += [FixedSelect(mgr, key, f, n, o, i) for f, n, o, i in FIXED]
        if mgr.alarm_panel:
            ents.append(FixedSelect(mgr, key, *ALARM_POS))
        ents += [WeatherSelect(mgr, key, "weather_entity", "Weather entity"),
                 FolderSelect(mgr, key, "photo_folder", "Photo folder")]
    ents += [TabletScreensaverSelect(mgr, key, "screensaver", "Screensaver") for key in tablet_keys(mgr)]
    add(ents)


class FixedSelect(ScreensaverEntity, SelectEntity):
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, mgr, key, field, name, options, icon) -> None:
        super().__init__(mgr, key, field, name)
        self._attr_options = list(options)
        self._attr_icon = icon

    @property
    def current_option(self) -> str | None:
        return self.mgr.get(self.key, self.field)

    async def async_select_option(self, option: str) -> None:
        self.mgr.set(self.key, self.field, option)


class WeatherSelect(ScreensaverEntity, SelectEntity):
    """Filled in automatically when HA has exactly one weather entity; otherwise pick one here."""
    _attr_entity_category = EntityCategory.CONFIG
    _attr_icon = "mdi:weather-partly-cloudy"

    @property
    def options(self) -> list[str]:
        opts = [NO_WEATHER] + self.mgr.weather_choices()
        cur = self.mgr.get(self.key, self.field)
        if cur and cur not in opts:
            opts.append(cur)                      # removed from HA: still shown, and the repair says so
        return opts

    @property
    def current_option(self) -> str | None:
        return self.mgr.get(self.key, self.field) or NO_WEATHER

    async def async_select_option(self, option: str) -> None:
        self.mgr.set(self.key, self.field, "" if option == NO_WEATHER else option)


class FolderSelect(ScreensaverEntity, SelectEntity):
    """The photo library and its subfolders (Configure -> Photo library). Shown under Controls."""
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


class TabletScreensaverSelect(ScreensaverEntity, SelectEntity):
    """Which screensaver this tablet shows. Change it to move the tablet to another room."""
    _attr_entity_category = EntityCategory.CONFIG
    _attr_icon = "mdi:monitor-shimmer"

    @property
    def _tid(self) -> str:
        return self.key[len(TABLET_PREFIX):]

    def _labels(self) -> dict[str, str]:
        return {self.mgr.screen_label(k): k for k in self.mgr.screen_keys()}

    @property
    def options(self) -> list[str]:
        return list(self._labels())

    @property
    def current_option(self) -> str | None:
        return self.mgr.screen_label(self.mgr.screen_for_tablet(self._tid))

    async def async_select_option(self, option: str) -> None:
        self.mgr.set_tablet_screensaver(self._tid, self._labels().get(option, DEFAULT_KEY))
