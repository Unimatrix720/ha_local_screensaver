"""Buttons: photo next, page reload, photo rescan, photo cache rebuild, pairing, and the reset buttons.

A screensaver gets a "<Setting> reset" button for each setting changed on it, plus "Reset all to default" while
anything is changed. They appear and disappear as settings are changed and reset.
"""
from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from homeassistant.exceptions import ServiceValidationError

from .const import ACCESS_PAIRING, DEFAULT_KEY, NO_RESET_BUTTON, SETTING_NAMES, TABLET_PREFIX, TEMPLATES_KEY, EDITOR_KEY
from . import manage
from .entity import ScreensaverEntity, screen_keys, tablet_keys


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, add: AddEntitiesCallback) -> None:
    mgr = entry.runtime_data
    ents: list[ButtonEntity] = []
    for key in screen_keys(mgr) + tablet_keys(mgr):
        all_ = " (all devices)" if key == DEFAULT_KEY else ""
        ents.append(CounterButton(mgr, key, "next", "Photo next" + all_, "mdi:skip-next"))
        ents.append(CounterButton(mgr, key, "reload", "Page reload" + all_, "mdi:refresh"))
    for key in tablet_keys(mgr):
        ents.append(UnpairButton(mgr, key, "unpair", "Pairing unpair"))
    ents.append(RescanButton(mgr, DEFAULT_KEY, "rescan_photos", "Photo rescan"))
    ents.append(RebuildCacheButton(mgr, DEFAULT_KEY, "clear_cache", "Photo cache rebuild"))
    if mgr.access == ACCESS_PAIRING:
        ents.append(ClearRequestsButton(mgr, DEFAULT_KEY, "clear_pair_requests", "Pairing clear requests"))
    ents += [SaveTemplateButton(mgr, TEMPLATES_KEY, "template_save", "Template save", False),
             SaveTemplateButton(mgr, TEMPLATES_KEY, "template_save_as_new", "Template save as new", True)]
    ents += [EditorButton(mgr, EDITOR_KEY, f, n, i) for f, n, i in EDITOR_BUTTONS]
    ents += [SwapColorsButton(mgr, k, "board_colors_swap", "Background colors swap") for k in (EDITOR_KEY, TEMPLATES_KEY)]
    ents.append(DiscardTemplateButton(mgr, TEMPLATES_KEY, "template_discard", "Template discard changes"))
    ents.append(CreateTemplateButton(mgr, TEMPLATES_KEY, "template_create", "Create template"))
    # editor pairing: always made (0.6.2), unavailable while dashboard pairing is off
    ents += [EditorButton(mgr, EDITOR_KEY, "pair_tablet", "Pair device", "mdi:link-variant-plus"),
             EditorButton(mgr, EDITOR_KEY, "pair_clear", "Pairing clear requests", "mdi:playlist-remove"),
             EditorButton(mgr, EDITOR_KEY, "samples_clear", "Clear sample messages", "mdi:message-off-outline")]
    ents += manage.entities(mgr, "button")
    from . import sched_entities  # noqa: PLC0415
    ents += sched_entities.device_entities(mgr, "button")         # 0.8.0 Fully controls on each device
    add(ents)

    # Reset buttons follow the changed settings
    shown: dict[str, ResetButton] = {}

    @callback
    def sync_resets() -> None:
        wanted: dict[str, tuple[str, str | None]] = {}
        for key in mgr.screensavers:
            own = mgr.shown_overrides(key)
            for field in own:
                if field not in NO_RESET_BUTTON:
                    wanted[f"{key}_reset_{field}"] = (key, field)
            if own:
                wanted[f"{key}_reset_all"] = (key, None)
        new = [ResetButton(mgr, key, field) for uid, (key, field) in wanted.items() if uid not in shown]
        for btn in new:
            shown[btn.unique_id] = btn
        if new:
            add(new)
        ent_reg = er.async_get(hass)
        for uid in [u for u in shown if u not in wanted]:
            btn = shown.pop(uid)
            if btn.entity_id and ent_reg.async_get(btn.entity_id):
                ent_reg.async_remove(btn.entity_id)       # gone, not left behind as "unavailable"

    sync_resets()
    entry.async_on_unload(mgr.async_add_override_listener(sync_resets))


class CounterButton(ScreensaverEntity, ButtonEntity):
    def __init__(self, mgr, key, field, name, icon) -> None:
        super().__init__(mgr, key, field + "_button", name)
        self._what = field
        self._attr_icon = icon

    @property
    def available(self) -> bool:
        """A tablet's Photo next is off while its screensaver has Photo sync on: use the screensaver's."""
        if self._what == "next" and self.key.startswith(TABLET_PREFIX):
            return not self.mgr.synced(self.mgr.screen_for_tablet(self.key[len(TABLET_PREFIX):]))
        return True

    async def async_press(self) -> None:
        self.mgr.bump(self.key, self._what)    # the screens act on it at their next check-in (within ~5 s)


class ResetButton(ScreensaverEntity, ButtonEntity):
    """Makes one changed setting (or all of them) follow the Default again. "Reset all to default" sits under
    Controls; the per-setting ones under Configuration."""
    _attr_icon = "mdi:restore"

    def __init__(self, mgr, key, setting: str | None) -> None:
        name = "Reset all to default" if setting is None else f"{SETTING_NAMES[setting]} reset"
        super().__init__(mgr, key, "reset_all" if setting is None else f"reset_{setting}", name)
        self.setting = setting
        if setting is not None:
            self._attr_entity_category = EntityCategory.CONFIG

    async def async_press(self) -> None:
        self.mgr.reset(self.key, self.setting)


class SaveTemplateButton(ScreensaverEntity, ButtonEntity):
    """Template save: keeps the changes (a new template if Template is New). Template save as new: a copy under the
    Template name (give it a new name first). There is no delete here: templates are removed on Management ›
    Message Templates or in Configure."""

    def __init__(self, mgr, key, field, name, as_new: bool) -> None:
        super().__init__(mgr, key, field, name)
        self.as_new = as_new
        self._attr_icon = "mdi:content-save-plus-outline" if as_new else "mdi:content-save-outline"

    async def async_press(self) -> None:
        try:
            self.mgr.save_draft(self.as_new)
        except ValueError as err:
            raise ServiceValidationError(str(err)) from err


class RescanButton(ScreensaverEntity, ButtonEntity):
    """Re-reads the photo folders and the folder list, and makes copies of new or changed photos.
    This is the only time the photo folders are read (plus HA startup), so press it, or use an automation,
    after adding photos."""
    _attr_icon = "mdi:folder-refresh"

    async def async_press(self) -> None:
        self.mgr.start_rescan()


class RebuildCacheButton(ScreensaverEntity, ButtonEntity):
    """Deletes every copy (never the original photos) and makes them all again."""
    _attr_entity_category = EntityCategory.CONFIG
    _attr_icon = "mdi:image-refresh"

    async def async_press(self) -> None:
        await self.mgr.async_rebuild_cache()


class ClearRequestsButton(ScreensaverEntity, ButtonEntity):
    """Throws away every waiting pairing request. Paired tablets keep working; a screen still showing
    a code asks again by itself and shows a new one."""
    _attr_entity_category = EntityCategory.CONFIG
    _attr_icon = "mdi:link-variant-remove"

    async def async_press(self) -> None:
        self.mgr.clear_pairing_requests()


class UnpairButton(ScreensaverEntity, ButtonEntity):
    """Revokes this tablet's pairing at once; its device goes away and the screen shows a new code."""
    _attr_entity_category = EntityCategory.CONFIG
    _attr_icon = "mdi:link-variant-off"

    async def async_press(self) -> None:
        self.mgr.unpair(self.key[len(TABLET_PREFIX):])


EDITOR_BUTTONS = [("editor_save", "Save", "mdi:content-save"),
                  ("editor_discard", "Discard changes", "mdi:undo-variant"),
                  ("editor_reset", "Reset to default", "mdi:restore"),
                  ("editor_add", "Add screensaver", "mdi:tablet-dashboard"),
                  ("editor_save_as_new", "Save as new screensaver", "mdi:content-save-plus"),
                  ("editor_create", "Create screensaver", "mdi:tablet-dashboard"),
                  ("editor_rename", "Rename screensaver", "mdi:rename"),
                  ("editor_photo_next", "Photo next", "mdi:skip-next"),
                  ("editor_page_reload", "Page reload", "mdi:refresh")]


class EditorButton(ScreensaverEntity, ButtonEntity):
    """The Screensaver Editor's buttons. Save sends the changes to the screensaver being edited (only the ones
    changed become its own); Discard reloads its saved settings; Reset to default makes it follow the Default for
    everything (not on the Default). Photo next and Page reload act on it right away."""

    def __init__(self, mgr, key, field, name, icon) -> None:
        super().__init__(mgr, key, field, name)
        self._attr_icon = icon

    @property
    def available(self) -> bool:
        if self.field in ("editor_reset", "editor_rename"):
            return self.mgr.ed_key != DEFAULT_KEY
        if self.field in ("pair_tablet", "pair_clear"):
            return self.mgr.dashboard_pairing
        return True

    async def async_press(self) -> None:
        mgr = self.mgr
        if self.field == "editor_save":
            mgr.editor_save()
        elif self.field == "editor_discard":
            mgr.editor_discard()
        elif self.field == "editor_reset":
            if mgr.ed_key == DEFAULT_KEY:
                raise ServiceValidationError("The Default has nothing to reset: pick a screensaver first.")
            mgr.editor_reset()
        elif self.field in ("editor_add", "editor_save_as_new", "editor_create"):
            try:
                mgr.add_screensaver(copy=self.field == "editor_save_as_new" or (
                    self.field == "editor_create" and mgr.ed_new_copy))
            except ValueError as err:
                raise ServiceValidationError(str(err)) from err
        elif self.field == "editor_rename":            # 0.8.4: the Name box's Rename
            try:
                mgr.editor_rename()
            except ValueError as err:
                raise ServiceValidationError(str(err)) from err
        elif self.field == "pair_tablet":
            try:
                mgr.dashboard_pair()
            except ValueError as err:
                raise ServiceValidationError(str(err)) from err
        elif self.field == "pair_clear":
            mgr.clear_pairing_requests()
        elif self.field == "samples_clear":
            mgr.clear_samples()
        elif self.field == "editor_photo_next":
            mgr.bump(mgr.ed_key, "next")
        elif self.field == "editor_page_reload":
            mgr.bump(mgr.ed_key, "reload")


class SwapColorsButton(ScreensaverEntity, ButtonEntity):
    """Background colors swap (Screensaver Editor, Message Templates): Color 1 and Color 2 trade places, so the
    gradient flips. A draft change like the others: it waits for Save."""
    _attr_icon = "mdi:swap-horizontal"

    async def async_press(self) -> None:
        try:
            self.mgr.swap_colors(self.key)
        except ValueError as err:
            raise ServiceValidationError(str(err)) from err


class DiscardTemplateButton(ScreensaverEntity, ButtonEntity):
    """Template discard changes (Message Templates): back to the template's saved look (New: starts over)."""
    _attr_icon = "mdi:undo-variant"

    async def async_press(self) -> None:
        self.mgr.pick_draft_again()


class CreateTemplateButton(ScreensaverEntity, ButtonEntity):
    """Create template (Message Templates): makes the template named in New template name (Start fresh or a copy)
    and opens it in the editor."""
    _attr_icon = "mdi:palette-swatch-variant"

    async def async_press(self) -> None:
        try:
            self.mgr.create_template()
        except ValueError as err:
            raise ServiceValidationError(str(err)) from err
