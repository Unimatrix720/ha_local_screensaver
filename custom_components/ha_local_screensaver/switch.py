"""Switches: clock weather, 24-hour clock, photo sync, and nightly rescan. (Calendars: Calendar add / remove, 0.5.8.)"""
from __future__ import annotations

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DEFAULT_KEY, EDITOR_KEY, MANAGE_KEY, TEMPLATES_KEY
from . import manage
from .entity import ScreensaverEntity, screen_keys

SHOW = [
    ("clock_weather", "Clock weather", "mdi:weather-cloudy-clock"),
    ("clock_24h", "Clock time 24-hour", "mdi:hours-24"),
    ("photo_sync", "Photo sync", "mdi:sync"),
    ("clock_date", "Clock date", "mdi:calendar-today"),
    ("message_card_always", "Message card always", "mdi:card-text-outline"),
]
FOLLOW_FIELDS = ("footer_color_follow", "footer_file_follow")
# 0.9.2: footer follows the header (screensavers, the editor and Message Templates)
FOLLOW = [
    ("footer_color_follow", "Message image 2 footer color same as header", "mdi:palette-swatch-outline"),
    ("footer_file_follow", "Message image 2 footer matches header", "mdi:link-variant"),
]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, add: AddEntitiesCallback) -> None:
    mgr = entry.runtime_data
    ents: list[SwitchEntity] = []
    for key in screen_keys(mgr) + [EDITOR_KEY]:
        ents += [ShowSwitch(mgr, key, f, n, i) for f, n, i in SHOW + FOLLOW]
    ents += [ShowSwitch(mgr, TEMPLATES_KEY, f, n, i) for f, n, i in FOLLOW]
    ents.append(NightlyRescanSwitch(mgr, DEFAULT_KEY, "nightly_rescan", "Nightly rescan"))
    ents.append(PreviewCardsSwitch(mgr, TEMPLATES_KEY, "preview_cards", "Preview cards"))
    ents += manage.entities(mgr, "switch")
    ents.append(NightlyRescanSwitch(mgr, MANAGE_KEY, "nightly_rescan", "Nightly rescan"))
    ents += [CheckinSwitch(mgr, key, "checkin", "Check-in alerts") for key in mgr.viewer_keys()]
    add(ents)


class CheckinSwitch(ScreensaverEntity, SwitchEntity):
    """Check-in alerts (0.8.0): a Repair when this device (Open mode: screensaver) stops checking in."""
    _attr_entity_category = EntityCategory.CONFIG
    _attr_icon = "mdi:bell-ring-outline"

    @property
    def is_on(self) -> bool:
        return self.mgr.checkin_on(self.key)

    async def async_turn_on(self, **kwargs) -> None:
        self.mgr.set_checkin(self.key, True)

    async def async_turn_off(self, **kwargs) -> None:
        self.mgr.set_checkin(self.key, False)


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

    @property
    def entity_registry_enabled_default(self) -> bool:
        """0.9.4: each screensaver's own footer switches start off (the editor's and Message Templates' are used)."""
        return self.field not in FOLLOW_FIELDS or self.key in (EDITOR_KEY, TEMPLATES_KEY)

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



class PreviewCardsSwitch(ScreensaverEntity, SwitchEntity):
    """Preview cards (Message Templates): the Template preview page also shows a sample calendar card and the Room
    Controls button, in the template's Card look, to see what Dark, Light and Match background do."""
    _attr_icon = "mdi:card-multiple-outline"

    @property
    def is_on(self) -> bool:
        return self.mgr.preview_cards

    async def async_turn_on(self, **kwargs) -> None:
        self.mgr.preview_cards = True
        self.mgr._save()
        self.mgr._notify(self.key)

    async def async_turn_off(self, **kwargs) -> None:
        self.mgr.preview_cards = False
        self.mgr._save()
        self.mgr._notify(self.key)
