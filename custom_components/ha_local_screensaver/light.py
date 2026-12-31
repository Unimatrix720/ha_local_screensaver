"""Color pickers, as lights so HA shows its color wheel: Background color 1 and 2, Message color 1 title and 2 content.
The wheel picks the hue; the brightness slider sets how dark (black = white at the lowest brightness).
Background color 2 off = the board uses one color; Message color 2 content off = the content uses the title's color.
The other two are always on (turning them off is ignored). Automations: light.turn_on with rgb_color sets an exact
color (e.g. rgb_color: [0, 0, 0] for black)."""
from __future__ import annotations

from typing import Any

from homeassistant.components.light import ATTR_BRIGHTNESS, ATTR_RGB_COLOR, ColorMode, LightEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DEFAULT_SETTINGS, EDITOR_KEY, TEMPLATES_KEY, TINT_GOLD
from .entity import ScreensaverEntity, screen_keys
from .manager import clean_color

COLORS = [("board_color", "Background color 1", "mdi:palette"),
          ("board_color2", "Background color 2", "mdi:palette-outline"),
          ("message_color", "Message color 1 title", "mdi:format-color-text"),
          ("message_color2", "Message color 2 content", "mdi:format-color-text"),
          ("header_color", "Message image 1 header color", "mdi:format-color-fill"),
          ("footer_color", "Message image 2 footer color", "mdi:format-color-fill"),
          ("color_bg", "Color background 1", "mdi:palette"),
          ("color_bg2", "Color background 2", "mdi:palette-outline")]
# These can be turned off (the color used when turned on again first). Header/footer color off = the image's own
# colors (full-color logos and photos); on = one-color images drawn in that color.
COLOR_BG = ("color_bg", "color_bg2")      # 0.9.1: the Color background's own (not in templates)
CAN_TURN_OFF = {"color_bg2": "#6b2d5c", "board_color2": "#6b2d5c", "message_color2": "#d9e2ee", "header_color": TINT_GOLD,
                "footer_color": TINT_GOLD}


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, add: AddEntitiesCallback) -> None:
    mgr = entry.runtime_data
    add([ColorLight(mgr, key, f, n, i) for key in screen_keys(mgr) + [TEMPLATES_KEY, EDITOR_KEY] for f, n, i in COLORS
         if key != TEMPLATES_KEY or f not in COLOR_BG])


def _hex(rgb) -> str:
    return "#" + "".join(f"{max(0, min(255, round(c))):02x}" for c in rgb)


def _split(color: str) -> tuple[tuple[float, float, float], int]:
    """#rrggbb -> (the color at full strength, brightness 1-255): what HA's wheel and slider show."""
    rgb = [int(color[i:i + 2], 16) for i in (1, 3, 5)]
    top = max(rgb)
    if top == 0:
        return (255, 255, 255), 1                       # black: white at the lowest brightness
    return tuple(c * 255 / top for c in rgb), top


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
        mgr.want_ids[self._attr_unique_id] = mgr.want_ids.pop(f"{key}_{field}", self.entity_id)
        self._attr_icon = icon
        self._last = CAN_TURN_OFF.get(field)

    def _value(self) -> str | None:
        return clean_color(self.mgr.get(self.key, self.field))

    def _shown(self) -> str:
        return self._value() or self._last or DEFAULT_SETTINGS[self.field]

    @property
    def is_on(self) -> bool:
        return self.field not in CAN_TURN_OFF or bool(self._value())

    @property
    def rgb_color(self) -> tuple[int, int, int]:
        return tuple(round(c) for c in _split(self._shown())[0])

    @property
    def brightness(self) -> int:
        return _split(self._shown())[1]

    @property
    def extra_state_attributes(self) -> dict:
        return {"hex": self._value()}

    async def async_turn_on(self, **kwargs: Any) -> None:
        base, level = _split(self._shown())
        rgb = kwargs.get(ATTR_RGB_COLOR)
        if rgb is not None and ATTR_BRIGHTNESS not in kwargs:
            color = _hex(rgb)              # a color from the wheel (full strength) or an exact one from an automation
        else:
            if rgb is not None:
                base = rgb
            level = kwargs.get(ATTR_BRIGHTNESS, level)       # the slider: same hue, lighter or darker
            color = _hex(c * max(1, level) / 255 for c in base)
        if self.field in CAN_TURN_OFF:
            self._last = color
        self.mgr.set(self.key, self.field, color)
        self.async_write_ha_state()

    async def async_turn_off(self, **kwargs: Any) -> None:
        if self.field in CAN_TURN_OFF:
            if self._value():
                self._last = self._value()
            self.mgr.set(self.key, self.field, "")
        self.async_write_ha_state()                         # the others stay on
