"""Text boxes: Controls text (what the controls button says; empty = "<Screensaver name> Controls", "Room Controls"
on the Default), Photo folder path (the same setting as the Photo folder select, typed or copied as a path), Message
text, Message default, and the Background color and Message color boxes."""
from __future__ import annotations

from homeassistant.components.text import TextEntity, TextMode
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import COLOR_MAX, CONTROLS_TEXT_MAX, MESSAGE_MAX, PHOTO_FOLDER_MAX
from .entity import ScreensaverEntity, screen_keys
from .manager import clean_color, clean_folder


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, add: AddEntitiesCallback) -> None:
    mgr = entry.runtime_data
    add([ControlsText(mgr, key, "controls_text", "Controls text") for key in screen_keys(mgr)]
        + [PhotoFolderPath(mgr, key, "photo_folder_path", "Photo folder path") for key in screen_keys(mgr)]
        + [MessageText(mgr, key, "message_text", "Message text") for key in screen_keys(mgr)]
        + [DefaultMessage(mgr, key, "board_default", "Message default") for key in screen_keys(mgr)]
        + [ColorText(mgr, key, f, n) for key in screen_keys(mgr)
           for f, n in (("board_color", "Background color"), ("message_color", "Message color"))])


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


class PhotoFolderPath(ScreensaverEntity, TextEntity):
    """Shows the picked Photo folder as a path to copy; type a path (any folder under /media, also outside the
    photo library) to use it. /media/ in front and backslashes are fine. Shown under Controls."""
    _attr_icon = "mdi:folder-edit-outline"
    _attr_native_min = 0
    _attr_native_max = PHOTO_FOLDER_MAX
    _attr_mode = TextMode.TEXT

    @property
    def native_value(self) -> str:
        return self.mgr.get(self.key, "photo_folder") or ""

    async def async_set_value(self, value: str) -> None:
        folder = clean_folder(value)
        if folder:
            self.mgr.set(self.key, "photo_folder", folder)
        else:
            raise ServiceValidationError("Type a folder under /media, for example Wallpapers/Christmas.")


class MessageText(ScreensaverEntity, TextEntity):
    """The quick message (shows within 5 s). Each screensaver its own; the Default's shows on every screen too.
    Clears itself at Message ends, if set. Empty = no quick message."""
    _attr_icon = "mdi:message-text-outline"
    _attr_native_min = 0
    _attr_native_max = MESSAGE_MAX
    _attr_mode = TextMode.TEXT

    @property
    def native_value(self) -> str:
        return self.mgr._own(self.key).get("message_text") or ""

    async def async_set_value(self, value: str) -> None:
        self.mgr.set(self.key, "message_text", (value or "").strip()[:MESSAGE_MAX])


class DefaultMessage(ScreensaverEntity, TextEntity):
    """What the Message board shows when no message is active and Message when none is Default message.
    "Big line | small line" puts the part after | on a smaller second line. Follows the Default."""
    _attr_entity_category = EntityCategory.CONFIG
    _attr_icon = "mdi:message-badge-outline"
    _attr_native_min = 0
    _attr_native_max = MESSAGE_MAX
    _attr_mode = TextMode.TEXT

    @property
    def native_value(self) -> str:
        return self.mgr.get(self.key, self.field) or ""

    async def async_set_value(self, value: str) -> None:
        self.mgr.set(self.key, self.field, (value or "").strip()[:MESSAGE_MAX])


class ColorText(ScreensaverEntity, TextEntity):
    """A color: #hex code (#1f3350) or a name (white, navy, cream, red, gold...). Stored as #rrggbb."""
    _attr_entity_category = EntityCategory.CONFIG
    _attr_icon = "mdi:palette"
    _attr_native_min = 0
    _attr_native_max = COLOR_MAX
    _attr_mode = TextMode.TEXT

    @property
    def native_value(self) -> str:
        return self.mgr.get(self.key, self.field) or ""

    async def async_set_value(self, value: str) -> None:
        color = clean_color(value)
        if not color:
            raise ServiceValidationError(
                "Type a color as a #hex code (for example #1f3350) or a name such as white, black, navy, cream, "
                "red, gold, charcoal or teal.")
        self.mgr.set(self.key, self.field, color)
