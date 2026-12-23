"""Controls text: what the controls button says. Empty = "<Screensaver name> Controls" ("Room Controls" on the
Default). Each screensaver has its own; the Default's only labels screens showing the Default."""
from __future__ import annotations

from homeassistant.components.text import TextEntity, TextMode
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import CONTROLS_TEXT_MAX
from .entity import ScreensaverEntity, screen_keys


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, add: AddEntitiesCallback) -> None:
    mgr = entry.runtime_data
    add([ControlsText(mgr, key, "controls_text", "Controls text") for key in screen_keys(mgr)])


class ControlsText(ScreensaverEntity, TextEntity):
    _attr_entity_category = EntityCategory.CONFIG
    _attr_icon = "mdi:form-textbox"
    _attr_native_min = 0
    _attr_native_max = CONTROLS_TEXT_MAX
    _attr_mode = TextMode.TEXT

    @property
    def native_value(self) -> str:
        return self.mgr.get(self.key, self.field) or ""

    @property
    def extra_state_attributes(self) -> dict:
        return {"shown_as": self.mgr.controls_label(self.key)}

    async def async_set_value(self, value: str) -> None:
        self.mgr.set(self.key, self.field, (value or "").strip()[:CONTROLS_TEXT_MAX])
