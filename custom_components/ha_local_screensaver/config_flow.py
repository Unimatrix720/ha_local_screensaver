"""Setup and Configure screens for HA Local Screensaver."""
from __future__ import annotations

import os
import re

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import callback
from homeassistant.helpers import selector

from .const import (
    ACCESS_OPEN,
    ACCESS_PAIRING,
    CACHE_FOLDER,
    DEFAULT_FOLDER,
    LOGO_FOLDER,
    DEFAULT_KEY,
    DEFAULT_PHOTO_SIZE,
    DOMAIN,
    ALARM_ICON_AUTO,
    ALARM_ICONS,
    ALARM_MODES,
    OPT_ACCESS,
    OPT_ALARM_ICONS,
    OPT_ALARM_PANEL,
    OPT_CALENDARS,
    OPT_INSTALL_NAME,
    OPT_PHOTO_LIBRARY,
    OPT_PHOTO_SIZE,
    OPT_SCREENSAVERS,
    PHOTO_SIZES,
)
from .manager import clean_folder

ACCESS_OPTIONS = [
    selector.SelectOptionDict(value=ACCESS_OPEN, label="Open: any device on the home network; the address picks the screensaver"),
    selector.SelectOptionDict(value=ACCESS_PAIRING, label="Pairing: each tablet is approved once, and you pick its screensaver here"),
]
MAX_CODE_TRIES = 5
USE_FOLDER, UP_FOLDER = "__use__", "__up__"
MAX_BROWSE = 500


def _media_root(hass) -> str | None:
    dirs = hass.config.media_dirs or {}
    return dirs.get("local") or next(iter(dirs.values()), None)


def _subfolders(root: str, rel: str) -> list[str]:
    try:
        with os.scandir(os.path.join(root, rel)) as it:
            names = [e.name for e in it if e.is_dir() and not e.name.startswith((".", "@", "#"))
                     and e.name not in (CACHE_FOLDER, LOGO_FOLDER)]
    except OSError:
        return []
    return sorted(names, key=str.lower)[:MAX_BROWSE]


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")


class ScreensaverConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input=None) -> ConfigFlowResult:
        if self._async_current_entries():
            return self.async_abort(reason="single_instance_allowed")
        if user_input is not None:
            return self.async_create_entry(
                title="HA Local Screensaver", data={},
                options={OPT_INSTALL_NAME: (user_input.get(OPT_INSTALL_NAME) or "").strip(),
                         OPT_CALENDARS: user_input.get(OPT_CALENDARS, []), OPT_SCREENSAVERS: {},
                         OPT_ACCESS: user_input.get(OPT_ACCESS, ACCESS_OPEN)},
            )
        return self.async_show_form(step_id="user", data_schema=vol.Schema({
            vol.Optional(OPT_INSTALL_NAME, default=""): selector.TextSelector(),
            vol.Optional(OPT_CALENDARS, default=[]): selector.EntitySelector(
                selector.EntitySelectorConfig(domain="calendar", multiple=True)),
            vol.Required(OPT_ACCESS, default=ACCESS_OPEN): selector.SelectSelector(selector.SelectSelectorConfig(
                options=ACCESS_OPTIONS, mode=selector.SelectSelectorMode.LIST)),
        }))

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return ScreensaverOptionsFlow()


class ScreensaverOptionsFlow(OptionsFlow):
    """Configure: install name, calendars, photo size, access, screensavers, pairing, alarm."""

    _code_tries = 0

    def _opts(self) -> dict:
        return {
            OPT_CALENDARS: list(self.config_entry.options.get(OPT_CALENDARS, [])),
            OPT_SCREENSAVERS: dict(self.config_entry.options.get(OPT_SCREENSAVERS, {})),
            OPT_INSTALL_NAME: self.config_entry.options.get(OPT_INSTALL_NAME, ""),
            OPT_ACCESS: self.config_entry.options.get(OPT_ACCESS, ACCESS_OPEN),
            OPT_ALARM_PANEL: self.config_entry.options.get(OPT_ALARM_PANEL, ""),
            OPT_PHOTO_SIZE: self.config_entry.options.get(OPT_PHOTO_SIZE, DEFAULT_PHOTO_SIZE),
            OPT_PHOTO_LIBRARY: self.config_entry.options.get(OPT_PHOTO_LIBRARY, DEFAULT_FOLDER),
            OPT_ALARM_ICONS: {k: dict(v) for k, v in self.config_entry.options.get(OPT_ALARM_ICONS, {}).items()},
        }

    def _mgr(self):
        return self.hass.data.get(DOMAIN, {}).get("manager")

    async def async_step_init(self, user_input=None) -> ConfigFlowResult:
        menu = ["install_name", "calendars", "photos", "photo_library", "access", "add_screensaver"]
        if self.config_entry.options.get(OPT_SCREENSAVERS):
            menu.append("remove_screensaver")
        if self.config_entry.options.get(OPT_ACCESS) == ACCESS_PAIRING:
            menu.append("pair_tablet")
        if self.hass.states.async_entity_ids("alarm_control_panel") or self.config_entry.options.get(OPT_ALARM_PANEL):
            menu.append("alarm")
        return self.async_show_menu(step_id="init", menu_options=menu)

    async def async_step_install_name(self, user_input=None) -> ConfigFlowResult:
        opts = self._opts()
        if user_input is not None:
            opts[OPT_INSTALL_NAME] = (user_input.get(OPT_INSTALL_NAME) or "").strip()
            return self.async_create_entry(data=opts)
        return self.async_show_form(step_id="install_name", data_schema=vol.Schema({
            vol.Optional(OPT_INSTALL_NAME, description={"suggested_value": opts[OPT_INSTALL_NAME] or None}):
                selector.TextSelector(),
        }))

    _alarm_panel: str | None = None

    async def async_step_alarm(self, user_input=None) -> ConfigFlowResult:
        """Step 1: the install's alarm panel (leave empty for none). Then its icons."""
        current = self.config_entry.options.get(OPT_ALARM_PANEL, "")
        if user_input is not None:
            panel = user_input.get("panel") or ""
            if not panel:                                   # cleared: no alarm on any tablet
                opts = self._opts()
                opts[OPT_ALARM_PANEL] = ""
                return self.async_create_entry(data=opts)
            self._alarm_panel = panel
            return await self.async_step_alarm_icon_modes()
        return self.async_show_form(step_id="alarm", data_schema=vol.Schema({
            vol.Optional("panel", description={"suggested_value": current or None}): selector.EntitySelector(
                selector.EntitySelectorConfig(domain="alarm_control_panel")),
        }))

    def _panel_modes(self, panel: str) -> list[str]:
        """The modes this panel supports (from HA's supported_features), plus Disarmed."""
        st = self.hass.states.get(panel)
        feats = int(st.attributes.get("supported_features", 0) or 0) if st else 0
        modes = [m for m, bit in ALARM_MODES if bit is None or not feats or feats & bit]
        return modes

    async def async_step_alarm_icon_modes(self, user_input=None) -> ConfigFlowResult:
        """Step 2: an icon dropdown for each mode the panel has."""
        panel = self._alarm_panel
        modes = self._panel_modes(panel)
        opts = self._opts()
        current = opts[OPT_ALARM_ICONS].get(panel, {})
        if user_input is not None and any(m in user_input for m in modes):
            chosen = {m: user_input[m] for m in modes if user_input.get(m, ALARM_ICON_AUTO) != ALARM_ICON_AUTO}
            if chosen:
                opts[OPT_ALARM_ICONS][panel] = chosen
            else:
                opts[OPT_ALARM_ICONS].pop(panel, None)
            opts[OPT_ALARM_PANEL] = panel
            return self.async_create_entry(data=opts)
        choices = selector.SelectSelector(selector.SelectSelectorConfig(
            options=[ALARM_ICON_AUTO] + ALARM_ICONS, translation_key="alarm_icon",
            mode=selector.SelectSelectorMode.DROPDOWN))
        st = self.hass.states.get(panel)
        name = (st.attributes.get("friendly_name") if st else None) or panel
        return self.async_show_form(
            step_id="alarm_icon_modes",
            description_placeholders={"panel": name},
            data_schema=vol.Schema({vol.Required(m, default=current.get(m, ALARM_ICON_AUTO)): choices for m in modes}),
        )

    async def async_step_photos(self, user_input=None) -> ConfigFlowResult:
        """Photo size for the whole install. Changing it rebuilds the copies (the originals are never touched)."""
        opts = self._opts()
        if user_input is not None:
            opts[OPT_PHOTO_SIZE] = user_input[OPT_PHOTO_SIZE]
            return self.async_create_entry(data=opts)
        return self.async_show_form(step_id="photos", data_schema=vol.Schema({
            vol.Required(OPT_PHOTO_SIZE, default=opts[OPT_PHOTO_SIZE]): selector.SelectSelector(
                selector.SelectSelectorConfig(options=list(PHOTO_SIZES), translation_key="photo_size",
                                              mode=selector.SelectSelectorMode.LIST)),
        }))

    _browse: str | None = None

    async def async_step_photo_library(self, user_input=None) -> ConfigFlowResult:
        """Step 1: browse /media one level at a time (starts at the current library), then Use this folder."""
        root = _media_root(self.hass)
        if not root:
            return self.async_abort(reason="no_media")
        if self._browse is None:
            lib = clean_folder(self.config_entry.options.get(OPT_PHOTO_LIBRARY)) or DEFAULT_FOLDER
            exists = await self.hass.async_add_executor_job(os.path.isdir, os.path.join(root, lib))
            self._browse = lib if exists else ""
        if user_input is not None:
            pick = user_input.get("folder")
            if pick == USE_FOLDER and self._browse:
                return await self.async_step_photo_library_path()
            if pick == UP_FOLDER:
                self._browse = self._browse.rpartition("/")[0]
            elif pick and pick != USE_FOLDER:
                self._browse = "/".join(p for p in (self._browse, pick) if p)
        subs = await self.hass.async_add_executor_job(_subfolders, root, self._browse)
        choices = []
        if self._browse:
            choices.append(selector.SelectOptionDict(value=USE_FOLDER, label=f"Use this folder: {self._browse}"))
            choices.append(selector.SelectOptionDict(value=UP_FOLDER, label="Up one level"))
        choices += [selector.SelectOptionDict(value=s, label=f"Open {s}") for s in subs]
        return self.async_show_form(
            step_id="photo_library",
            description_placeholders={"current": "/media/" + self._browse if self._browse else "/media"},
            data_schema=vol.Schema({vol.Required("folder"): selector.SelectSelector(selector.SelectSelectorConfig(
                options=choices, mode=selector.SelectSelectorMode.DROPDOWN))}),
        )

    async def async_step_photo_library_path(self, user_input=None) -> ConfigFlowResult:
        """Step 2: the picked folder as a path to check, copy, or change (type a deeper path if you like)."""
        root = _media_root(self.hass)
        errors = {}
        if user_input is not None and "path" in user_input:
            folder = clean_folder(user_input.get("path"))
            if not folder:
                errors["path"] = "invalid_folder"
            elif not await self.hass.async_add_executor_job(os.path.isdir, os.path.join(root, folder)):
                errors["path"] = "folder_missing"
            else:
                opts = self._opts()
                opts[OPT_PHOTO_LIBRARY] = folder
                return self.async_create_entry(data=opts)
        current = (user_input or {}).get("path") or self._browse or ""
        return self.async_show_form(
            step_id="photo_library_path", errors=errors,
            data_schema=vol.Schema({vol.Required("path", default=current): selector.TextSelector()}),
        )

    async def async_step_access(self, user_input=None) -> ConfigFlowResult:
        opts = self._opts()
        if user_input is not None:
            opts[OPT_ACCESS] = user_input[OPT_ACCESS]
            return self.async_create_entry(data=opts)
        return self.async_show_form(step_id="access", data_schema=vol.Schema({
            vol.Required(OPT_ACCESS, default=opts[OPT_ACCESS]): selector.SelectSelector(
                selector.SelectSelectorConfig(options=ACCESS_OPTIONS, mode=selector.SelectSelectorMode.LIST)),
        }))

    async def async_step_pair_tablet(self, user_input=None) -> ConfigFlowResult:
        mgr = self._mgr()
        if mgr is None:
            return self.async_abort(reason="not_ready")
        errors = {}
        if user_input is not None:
            name = (user_input.get("name") or "").strip()
            tid = _slug(name)
            if not tid:
                errors["name"] = "invalid_name"
            elif tid in mgr.tablets:
                errors["name"] = "tablet_exists"
            else:
                req = mgr.approve(user_input["code"], name, user_input.get("screensaver") or DEFAULT_KEY)
                if req:
                    self.hass.config_entries.async_schedule_reload(self.config_entry.entry_id)   # adds its device
                    return self.async_abort(reason="paired", description_placeholders={
                        "name": f"Tablet {name}", "ip": req["ip"],
                        "screensaver": mgr.device_name(mgr.screen_for_tablet(tid))})
                self._code_tries += 1
                if self._code_tries >= MAX_CODE_TRIES:
                    return self.async_abort(reason="too_many_tries")
                errors["code"] = "bad_code"
        waiting = mgr.pending_list()
        lines = "\n".join(f"- a screen at {r['ip']}" for r in waiting)
        choices = [selector.SelectOptionDict(value=DEFAULT_KEY, label=mgr.device_name(DEFAULT_KEY))] + [
            selector.SelectOptionDict(value=k, label=mgr.device_name(k)) for k in mgr.screensavers]
        defaults = user_input or {}
        return self.async_show_form(
            step_id="pair_tablet", errors=errors,
            description_placeholders={"waiting": lines or "- none right now. Open the screensaver on the tablet first."},
            data_schema=vol.Schema({
                vol.Required("code", default=defaults.get("code", "")): selector.TextSelector(),
                vol.Required("name", default=defaults.get("name", "")): selector.TextSelector(),
                vol.Required("screensaver", default=defaults.get("screensaver", DEFAULT_KEY)): selector.SelectSelector(
                    selector.SelectSelectorConfig(options=choices, mode=selector.SelectSelectorMode.DROPDOWN)),
            }),
        )

    async def async_step_calendars(self, user_input=None) -> ConfigFlowResult:
        opts = self._opts()
        if user_input is not None:
            opts[OPT_CALENDARS] = user_input.get(OPT_CALENDARS, [])
            return self.async_create_entry(data=opts)
        return self.async_show_form(step_id="calendars", data_schema=vol.Schema({
            vol.Optional(OPT_CALENDARS, default=opts[OPT_CALENDARS]): selector.EntitySelector(
                selector.EntitySelectorConfig(domain="calendar", multiple=True)),
        }))

    async def async_step_add_screensaver(self, user_input=None) -> ConfigFlowResult:
        opts = self._opts()
        errors = {}
        if user_input is not None:
            name = user_input["name"].strip()
            slug = _slug(name)
            if not slug or slug == DEFAULT_KEY:
                errors["name"] = "invalid_name"
            elif slug in opts[OPT_SCREENSAVERS]:
                errors["name"] = "already_exists"
            else:
                opts[OPT_SCREENSAVERS][slug] = name
                return self.async_create_entry(data=opts)
        return self.async_show_form(step_id="add_screensaver", errors=errors, data_schema=vol.Schema({
            vol.Required("name"): selector.TextSelector(),
        }))

    async def async_step_remove_screensaver(self, user_input=None) -> ConfigFlowResult:
        opts = self._opts()
        if user_input is not None:
            slug = user_input["screensaver"]
            opts[OPT_SCREENSAVERS].pop(slug, None)
            mgr = self._mgr()
            if mgr:
                mgr.remove_screensaver_data(slug)
            return self.async_create_entry(data=opts)
        return self.async_show_form(step_id="remove_screensaver", data_schema=vol.Schema({
            vol.Required("screensaver"): selector.SelectSelector(selector.SelectSelectorConfig(
                options=[selector.SelectOptionDict(value=s, label=f"Screensaver {n}")
                         for s, n in opts[OPT_SCREENSAVERS].items()],
                mode=selector.SelectSelectorMode.LIST)),
        }))
