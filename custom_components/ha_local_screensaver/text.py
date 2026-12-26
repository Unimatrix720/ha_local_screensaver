"""Text boxes: Controls text (what the controls button says; empty = "<Screensaver name> Controls", "Room Controls"
on the Default), Photo folder path (the same setting as the Photo folder select, typed or copied as a path), Message
title and content, and Message default title and content."""
from __future__ import annotations

from homeassistant.components.text import TextEntity, TextMode
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import EDITOR_KEY, NEW_NAME_MAX, SAMPLE_COUNT, CONTROLS_TEXT_MAX, MESSAGE_MAX, PHOTO_FOLDER_MAX, TEMPLATE_NAME_MAX, TEMPLATES_KEY
from . import manage
from .entity import ScreensaverEntity, screen_keys
from .manager import clean_folder


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, add: AddEntitiesCallback) -> None:
    mgr = entry.runtime_data
    add(manage.entities(mgr, "text") + [ControlsText(mgr, key, "controls_text", "Controls text") for key in screen_keys(mgr) + [EDITOR_KEY]]
        + [PhotoFolderPath(mgr, key, "photo_folder_path", "Photo folder path") for key in screen_keys(mgr) + [EDITOR_KEY]]
        + [MessageText(mgr, key, f, n) for key in screen_keys(mgr) + [EDITOR_KEY]
           for f, n in (("message_text", "Message text 1 title"), ("message_content", "Message text 2 content"))]
        + [DefaultMessage(mgr, key, f, n) for key in screen_keys(mgr) + [EDITOR_KEY]
           for f, n in (("board_default", "Message default 1 title"),
                            ("board_default_content", "Message default 2 content"))]
        + [TemplateName(mgr, TEMPLATES_KEY, "name", "Template name")]
        + [NewScreensaverName(mgr, EDITOR_KEY, "new_screensaver_name", "New screensaver name")]
        + [NewTemplateName(mgr, TEMPLATES_KEY, "new_template_name", "New template name")]
        + ([PairText(mgr, EDITOR_KEY, f, n) for f, n in (("code", "Pairing code"), ("name", "Pairing tablet name"))]
           )                                 # 0.6.2: always (unavailable while dashboard pairing is off)
        + [SampleText(mgr, EDITOR_KEY, i, f, n) for i in range(SAMPLE_COUNT)
           for f, n in (("text", "title"), ("sub", "content"))])


class TemplateName(ScreensaverEntity, TextEntity):
    """Template name (Message Templates device): the name screensavers and calendar events pick it by."""
    _attr_icon = "mdi:rename-outline"
    _attr_native_min = 0
    _attr_native_max = TEMPLATE_NAME_MAX
    _attr_mode = TextMode.TEXT

    @property
    def native_value(self) -> str:
        return self.mgr.draft.get("name", "")

    async def async_set_value(self, value: str) -> None:
        self.mgr.set(self.key, "name", (value or "").strip()[:TEMPLATE_NAME_MAX])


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
    """The quick message: Message text 1 title (big line) and Message text 2 content (smaller line); either alone is fine. Shows
    within 5 s. Each screensaver its own; the Default's shows on every screen too. Message ends clears both."""
    _attr_icon = "mdi:message-text-outline"
    _attr_native_min = 0
    _attr_native_max = MESSAGE_MAX
    _attr_mode = TextMode.TEXT

    @property
    def native_value(self) -> str:
        return self.mgr._own(self.key).get(self.field) or ""

    async def async_set_value(self, value: str) -> None:
        self.mgr.set(self.key, self.field, (value or "").strip()[:MESSAGE_MAX])


class DefaultMessage(ScreensaverEntity, TextEntity):
    """What the Message board shows when no message is active and Message when none is Default message: Message
    default 1 title (big line) and Message default 2 content (smaller line). Follows the Default."""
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



class NewScreensaverName(ScreensaverEntity, TextEntity):
    """New screensaver name (Screensaver Editor): the name for Add screensaver / Save as new screensaver."""
    _attr_icon = "mdi:tablet-dashboard"
    _attr_native_min = 0
    _attr_native_max = NEW_NAME_MAX
    _attr_mode = TextMode.TEXT

    @property
    def native_value(self) -> str:
        return self.mgr.ed_new_name

    async def async_set_value(self, value: str) -> None:
        self.mgr.ed_new_name = (value or "").strip()[:NEW_NAME_MAX]
        self.mgr.created = ""                     # a new one is being named: the last "is ready" goes
        self.mgr._notify(self.key)


class SampleText(ScreensaverEntity, TextEntity):
    """Sample 1-3 title / content (Screensaver Editor): messages the editor's previews rotate through (the preview
    link and Preview on tablets) instead of the real ones. Never shown on the screens otherwise."""
    _attr_icon = "mdi:message-text-outline"
    _attr_native_min = 0
    _attr_native_max = MESSAGE_MAX
    _attr_mode = TextMode.TEXT

    def __init__(self, mgr, key, index: int, part: str, label: str) -> None:
        super().__init__(mgr, key, f"sample_{index + 1}_{label}", f"Sample {index + 1} {label}")
        self.index, self.part = index, part

    @property
    def native_value(self) -> str:
        return self.mgr.samples[self.index][self.part]

    async def async_set_value(self, value: str) -> None:
        self.mgr.set_sample(self.index, self.part, (value or "").strip()[:MESSAGE_MAX])


class PairText(ScreensaverEntity, TextEntity):
    """Pairing code / Pairing tablet name (Screensaver Editor, when pairing from the dashboard is allowed in
    Configure > Access): the code on the tablet's screen and the name for its device. Then press Pair tablet."""

    @property
    def available(self) -> bool:          # 0.6.2: always made; unavailable while dashboard pairing is off
        return self.mgr.dashboard_pairing
    _attr_icon = "mdi:link-variant"
    _attr_native_min = 0
    _attr_native_max = 40
    _attr_mode = TextMode.TEXT

    def __init__(self, mgr, key, part: str, name: str) -> None:
        super().__init__(mgr, key, f"pair_{part}", name)
        self.part = part

    @property
    def native_value(self) -> str:
        return self.mgr.pair_form[self.part]

    async def async_set_value(self, value: str) -> None:
        self.mgr.pair_form[self.part] = (value or "").strip()[:40]
        self.mgr._notify(self.key)


class NewTemplateName(ScreensaverEntity, TextEntity):
    """New template name (Message Templates): the name for Create template."""
    _attr_icon = "mdi:rename-outline"
    _attr_native_min = 0
    _attr_native_max = TEMPLATE_NAME_MAX
    _attr_mode = TextMode.TEXT

    @property
    def native_value(self) -> str:
        return self.mgr.t_new_name

    async def async_set_value(self, value: str) -> None:
        self.mgr.t_new_name = (value or "").strip()[:TEMPLATE_NAME_MAX]
        self.mgr.t_created = ""
        self.mgr._notify(self.key)
