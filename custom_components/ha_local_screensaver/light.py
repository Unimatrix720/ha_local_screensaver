"""Color pickers: Background color 1, Background color 2 and Message color, as lights so HA shows its color wheel.
Background color 2 off = the board uses one color. The other two are always on (turning them off is ignored).
Set from automations with light.turn_on and rgb_color."""
from __future__ import annotations

from typing import Any

from homeassistant.components.light import ATTR_RGB_COLOR, ColorMode, LightEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DEFAULT_SETTINGS
from .entity import ScreensaverEntity, screen_keys
from .manager import clean_color

COLORS = [("board_color", "Background color 1", "mdi:palette"),
          ("board_color2", "Background color 2", "mdi:palette-outline"),
          ("message_color", "Message color", "mdi:format-color-text")]
COLOR2_START = "#6b2d5c"     # Background color 2 when first turned on without a color


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, add: AddEntitiesCallback) -> None:
    mgr = entry.runtime_data
    add([ColorLight(mgr, key, f, n, i) for key in screen_keys(mgr) for f, n, i in COLORS])


def _hex(rgb) -> str:
    return "#" + "".join(f"{max(0, min(255, int(c))):02x}" for c in rgb)


class ColorLight(ScreensaverEntity, LightEntity):
    # Configuration section: HA leaves these out when an automation or voice command targets an area's lights
    _attr_entity_category = EntityCategory.CONFIG
    _attr_color_mode = ColorMode.RGB
    _attr_supported_color_modes = {ColorMode.RGB}

    def __init__(self, mgr, key, field, name, icon) -> None:
        super().__init__(mgr, key, field, name)
        mgr.made.discard(self._attr_unique_id)
        self._attr_unique_id = f"{key}_{field}_light"       # 0.4.8's text boxes used the plain field: removed
        mgr.made.add(self._attr_unique_id)
        self._attr_icon = icon
        self._last = COLOR2_START

    def _value(self) -> str | None:
        return clean_color(self.mgr.get(self.key, self.field))

    @property
    def is_on(self) -> bool:
        return self.field != "board_color2" or bool(self._value())

    @property
    def rgb_color(self) -> tuple[int, int, int] | None:
        c = self._value() or (self._last if self.field == "board_color2" else DEFAULT_SETTINGS[self.field])
        return int(c[1:3], 16), int(c[3:5], 16), int(c[5:7], 16)

    @property
    def brightness(self) -> int:
        return 255

    async def async_turn_on(self, **kwargs: Any) -> None:
        if ATTR_RGB_COLOR in kwargs:
            color = _hex(kwargs[ATTR_RGB_COLOR])
        else:
            color = self._value() or self._last
        if self.field == "board_color2":
            self._last = color
        self.mgr.set(self.key, self.field, color)
        self.async_write_ha_state()

    async def async_turn_off(self, **kwargs: Any) -> None:
        if self.field == "board_color2":
            if self._value():
                self._last = self._value()
            self.mgr.set(self.key, self.field, "")
        self.async_write_ha_state()                         # the others stay on
