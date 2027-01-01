"""Setup and Configure screens for HA Local Screensaver."""
from __future__ import annotations

import os
import re

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import callback
from homeassistant.helpers import selector

from .const import (
    OPT_DASHBOARD_PAIRING,
    OPT_EDIT_STARTERS,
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
    BOARD_STYLE,
    DEFAULT_SETTINGS,
    LOOK_FIELDS,
    MESSAGE_ALIGN,
    MESSAGE_FONTS,
    MESSAGE_SIZE,
    SAME_AS_TITLE,
    TINT_GOLD,
    LOGO_HEADER,
    SCREENSAVER_LOGO,
    CARD_LOOK,
    FOOTER_POSITION,
)
from . import transfer
from .manager import clean_color, clean_folder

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
            OPT_DASHBOARD_PAIRING: bool(self.config_entry.options.get(OPT_DASHBOARD_PAIRING)),
            OPT_EDIT_STARTERS: bool(self.config_entry.options.get(OPT_EDIT_STARTERS, True)),
        }

    def _mgr(self):
        return self.hass.data.get(DOMAIN, {}).get("manager")

    async def async_step_init(self, user_input=None) -> ConfigFlowResult:
        """0.9.14: everything is in the Screensaver Studio now; the old menu is still one step away."""
        return self.async_show_menu(step_id="init", menu_options=["studio", "classic"])

    async def async_step_studio(self, user_input=None) -> ConfigFlowResult:
        return self.async_abort(reason="use_studio")

    async def async_step_classic(self, user_input=None) -> ConfigFlowResult:
        menu = ["install_name", "calendars", "screensaver_calendars", "photos", "photo_library", "access",
                "add_screensaver", "add_rooms", "templates", "screensaver_export", "screensaver_import", "users"]
        if self.config_entry.options.get(OPT_SCREENSAVERS):
            menu.append("remove_screensaver")
        if self.config_entry.options.get(OPT_ACCESS) == ACCESS_PAIRING:
            menu.append("pair_tablet")
        if self.hass.states.async_entity_ids("alarm_control_panel") or self.config_entry.options.get(OPT_ALARM_PANEL):
            menu.append("alarm")
        return self.async_show_menu(step_id="classic", menu_options=menu)

    async def async_step_users(self, user_input=None) -> ConfigFlowResult:
        """Screensaver User and Screensaver Manager logins (0.7.0). Passwords go straight to Home Assistant."""
        from . import accounts  # noqa: PLC0415
        mgr = self._mgr()
        errors: dict[str, str] = {}
        problem = ""
        have = {r: bool(mgr and await accounts.async_user(mgr, r)) for r in accounts.ROLES}
        local = bool(mgr.install.get("accounts_local_only", True)) if mgr else True
        if user_input is not None and mgr:
            want = {r: bool(user_input.get(f"{r}_login")) for r in accounts.ROLES}
            for r in accounts.ROLES:
                pw, again = user_input.get(f"{r}_password"), user_input.get(f"{r}_password_again")
                if want[r] and (not have[r] or pw or again):
                    if bad := accounts.check_password(pw, again):
                        errors[f"{r}_password"] = bad
            if any(have[r] and not want[r] for r in accounts.ROLES) and not user_input.get("remove_confirm"):
                errors["remove_confirm"] = "confirm_remove"
            if not errors:
                local = bool(user_input.get("local_only", True))
                try:
                    for r in accounts.ROLES:
                        pw = user_input.get(f"{r}_password")
                        if want[r] and not have[r]:
                            await accounts.async_create(mgr, r, pw, local)
                        elif want[r] and pw:
                            await accounts.async_set_password(mgr, r, pw, sign_out=True)
                        elif have[r] and not want[r]:
                            await accounts.async_remove(mgr, r)
                    await accounts.async_set_local_only(mgr, local)
                except accounts.AccountError as err:
                    errors["base"] = "account_failed"
                    problem = "\n\n⚠️ " + str(err)
                else:
                    accounts.async_changed(mgr)
                    return self.async_create_entry(data=dict(self.config_entry.options))   # no reload
            have = {r: bool(await accounts.async_user(mgr, r)) for r in accounts.ROLES}
        status = await accounts.async_status(mgr) if mgr else {}
        pw = selector.TextSelector(selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD,
                                                               autocomplete="new-password"))
        schema = {}
        for r in accounts.ROLES:
            schema[vol.Required(f"{r}_login", default=have[r])] = selector.BooleanSelector()
            schema[vol.Optional(f"{r}_password")] = pw
            schema[vol.Optional(f"{r}_password_again")] = pw
        schema[vol.Required("local_only", default=local)] = selector.BooleanSelector()
        schema[vol.Optional("remove_confirm", default=False)] = selector.BooleanSelector()
        return self.async_show_form(step_id="users", data_schema=vol.Schema(schema), errors=errors,
                                    description_placeholders={"user_status": status.get("user", "Not set up"),
                                                              "manager_status": status.get("manager", "Not set up"),
                                                              "problem": problem})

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
            opts[OPT_DASHBOARD_PAIRING] = bool(user_input.get(OPT_DASHBOARD_PAIRING))
            return self.async_create_entry(data=opts)
        return self.async_show_form(step_id="access", data_schema=vol.Schema({
            vol.Required(OPT_ACCESS, default=opts[OPT_ACCESS]): selector.SelectSelector(
                selector.SelectSelectorConfig(options=ACCESS_OPTIONS, mode=selector.SelectSelectorMode.LIST)),
            vol.Required(OPT_DASHBOARD_PAIRING, default=bool(self.config_entry.options.get(OPT_DASHBOARD_PAIRING))):
                selector.BooleanSelector(),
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

    # ---------------- calendars per screensaver, rooms from calendars (0.5.8) ----------------
    _cal_key = DEFAULT_KEY

    async def async_step_screensaver_calendars(self, user_input=None) -> ConfigFlowResult:
        mgr = self._mgr()
        if mgr is None:
            return self.async_abort(reason="not_ready")
        if user_input is not None and user_input.get("screensaver") in mgr.screen_keys():
            self._cal_key = user_input["screensaver"]
            return await self.async_step_screensaver_calendars_pick()
        return self.async_show_form(step_id="screensaver_calendars", data_schema=vol.Schema({
            vol.Required("screensaver", default=DEFAULT_KEY): self._screen_selector()}))

    async def async_step_screensaver_calendars_pick(self, user_input=None) -> ConfigFlowResult:
        mgr = self._mgr()
        key = self._cal_key
        if user_input is not None:
            pool = set(mgr.calendars)
            mgr.set(key, "calendars_on", [c for c in user_input.get("calendars", []) if c in pool])
            return self.async_create_entry(data=dict(self.config_entry.options))
        labels = mgr.calendar_labels(mgr.calendars)
        follows = ("It follows the Default now: saving gives it its own list."
                   if key != DEFAULT_KEY and "calendars_on" not in mgr.overrides(key) else "")
        return self.async_show_form(
            step_id="screensaver_calendars_pick",
            description_placeholders={"screensaver": mgr.screen_label(key), "follows": follows},
            data_schema=vol.Schema({vol.Optional("calendars", default=mgr.calendars_for(key)): selector.SelectSelector(
                selector.SelectSelectorConfig(options=[selector.SelectOptionDict(value=c, label=n)
                                                       for n, c in labels.items()],
                                              multiple=True, mode=selector.SelectSelectorMode.DROPDOWN))}))

    async def async_step_add_rooms(self, user_input=None) -> ConfigFlowResult:
        mgr = self._mgr()
        if mgr is None:
            return self.async_abort(reason="not_ready")
        if user_input is not None and user_input.get("calendars"):
            cals = list(dict.fromkeys(user_input["calendars"]))
            added, skipped = mgr.add_rooms(cals)
            opts = self._opts()
            opts[OPT_CALENDARS] = list(dict.fromkeys([*opts[OPT_CALENDARS], *cals]))
            opts[OPT_SCREENSAVERS] = {**opts[OPT_SCREENSAVERS], **mgr.new_rooms}
            self._rooms_opts = opts
            self._rooms_done = (", ".join(added) or "none",
                                f"Skipped (already a screensaver with that name): {', '.join(skipped)}\n\n" if skipped
                                else "")
            return await self.async_step_add_rooms_done()
        return self.async_show_form(step_id="add_rooms", data_schema=vol.Schema({
            vol.Required("calendars", default=[]): selector.EntitySelector(
                selector.EntitySelectorConfig(domain="calendar", multiple=True))}))

    async def async_step_add_rooms_done(self, user_input=None) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(data=self._rooms_opts)
        added, skipped = self._rooms_done
        return self.async_show_form(step_id="add_rooms_done", data_schema=vol.Schema({}),
                                    description_placeholders={"added": added, "skipped": skipped})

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

    # ---------------- Message templates (0.5.0) ----------------
    _tid: str | None = None
    _tname = ""
    _look: dict | None = None
    _token: str | None = None

    async def async_step_templates(self, user_input=None) -> ConfigFlowResult:
        mgr = self._mgr()
        menu = ["template_add"] + (["template_pick", "template_remove"] if mgr and mgr.templates else [])
        menu += (["template_export", "template_export_all"] if mgr and mgr.templates else []) + ["template_import"]
        menu.append("template_options")
        return self.async_show_menu(step_id="templates", menu_options=menu)

    async def async_step_template_options(self, user_input=None) -> ConfigFlowResult:
        """0.9.8: Edit default message templates (the ones that ship with the integration), on by default."""
        opts = self._opts()
        if user_input is not None:
            opts[OPT_EDIT_STARTERS] = bool(user_input.get(OPT_EDIT_STARTERS))
            return self.async_create_entry(data=opts)
        return self.async_show_form(step_id="template_options", data_schema=vol.Schema({
            vol.Required(OPT_EDIT_STARTERS, default=opts[OPT_EDIT_STARTERS]): selector.BooleanSelector()}))

    async def async_step_template_add(self, user_input=None) -> ConfigFlowResult:
        mgr = self._mgr()
        base = mgr.effective(DEFAULT_KEY) if mgr else DEFAULT_SETTINGS
        self._tid, self._tname, self._look = None, "", {f: base[f] for f in LOOK_FIELDS}
        return await self.async_step_template_look()

    async def async_step_template_pick(self, user_input=None) -> ConfigFlowResult:
        mgr = self._mgr()
        if user_input is not None and mgr and user_input["template"] in mgr.templates:
            self._tid = user_input["template"]
            self._tname = mgr.templates[self._tid]["name"]
            self._look = mgr.template_look(self._tid)
            return await self.async_step_template_look()
        return self.async_show_form(step_id="template_pick", data_schema=vol.Schema({
            vol.Required("template"): self._template_selector(False)}))

    def _template_selector(self, multiple: bool):
        mgr = self._mgr()
        items = sorted(mgr.templates.items(), key=lambda kv: kv[1]["name"].lower()) if mgr else []
        return selector.SelectSelector(selector.SelectSelectorConfig(
            options=[selector.SelectOptionDict(value=tid, label=t["name"]) for tid, t in items],
            multiple=multiple, mode=selector.SelectSelectorMode.LIST))

    async def async_step_template_look(self, user_input=None) -> ConfigFlowResult:
        mgr = self._mgr()
        errors = {}
        if user_input is not None and mgr:
            look = _look_from_form(user_input)
            try:
                self._tname = mgr.check_template_name(user_input.get("name", ""), self._tid)
            except ValueError as err:
                self._tname = (user_input.get("name") or "").strip()
                errors["name"] = "template_name_taken" if "already" in str(err) else "template_name_missing"
            self._look = look
            if not errors:
                self._token = mgr.add_wizard_preview(self._tname, look, self._token)
                return await self.async_step_template_test()
        return self.async_show_form(step_id="template_look", errors=errors,
                                    data_schema=_look_schema(self._tname, self._look or {}, mgr.image_files if mgr else []))

    async def async_step_template_test(self, user_input=None) -> ConfigFlowResult:
        mgr = self._mgr()
        if user_input is not None and mgr:
            if user_input.get("next") == "change":
                return await self.async_step_template_look()
            try:
                mgr.save_template(self._tname, self._look or {}, self._tid)
            except ValueError:
                return await self.async_step_template_look()
            return self.async_create_entry(data=dict(self.config_entry.options))   # unchanged: no reload
        from .sensor import local_url
        base = local_url(self.hass) or ""
        link = f"{base.rstrip('/')}/ha_local_screensaver/?preview={self._token}"
        return self.async_show_form(
            step_id="template_test", description_placeholders={"link": link, "name": self._tname},
            data_schema=vol.Schema({vol.Required("next", default="save"): selector.SelectSelector(
                selector.SelectSelectorConfig(options=[
                    selector.SelectOptionDict(value="save", label="Save the template"),
                    selector.SelectOptionDict(value="change", label="Go back and change it")],
                    mode=selector.SelectSelectorMode.LIST))}))

    async def async_step_template_remove(self, user_input=None) -> ConfigFlowResult:
        mgr = self._mgr()
        if user_input is not None and mgr:
            for tid in user_input.get("templates", []):
                mgr.remove_template(tid)
            return self.async_create_entry(data=dict(self.config_entry.options))
        return self.async_show_form(step_id="template_remove", data_schema=vol.Schema({
            vol.Required("templates", default=[]): self._template_selector(True)}))


# ---------------- export / import (0.5.5): methods of the options flow ----------------
async def _step_template_export(self, user_input=None) -> ConfigFlowResult:
    mgr = self._mgr()
    if user_input is not None and mgr and user_input.get("template") in mgr.templates:
        return await self._show_code(await mgr.async_export(mgr.export_items([user_input["template"]])))
    return self.async_show_form(step_id="template_export", data_schema=vol.Schema({
        vol.Required("template"): self._template_selector(False)}))


async def _step_template_export_all(self, user_input=None) -> ConfigFlowResult:
    mgr = self._mgr()
    return await self._show_code(await mgr.async_export(mgr.export_items(None)))


async def _show_code(self, data: dict) -> ConfigFlowResult:
    from .sensor import local_url
    mgr = self._mgr()
    self._code = transfer.to_code(data)
    base = (local_url(self.hass) or "").rstrip("/")
    self._export_link = f"{base}/api/ha_local_screensaver/template_export?token={mgr.add_export(data)}"
    self._export_names = ", ".join(t["name"] for t in data["templates"])
    return await self.async_step_template_code()


async def _step_template_code(self, user_input=None) -> ConfigFlowResult:
    if user_input is not None:
        return self.async_create_entry(data=dict(self.config_entry.options))
    return self.async_show_form(
        step_id="template_code",
        description_placeholders={"link": self._export_link, "names": self._export_names},
        data_schema=vol.Schema({vol.Optional("code", default=self._code): selector.TextSelector(
            selector.TextSelectorConfig(multiline=True))}))


async def _step_template_import(self, user_input=None) -> ConfigFlowResult:
    mgr = self._mgr()
    errors, reason = {}, ""
    if user_input is not None and mgr:
        try:
            self._parsed = transfer.parse(user_input.get("code", ""))
        except transfer.TransferError as err:
            errors["code"], reason = "import_invalid", str(err)
        else:
            if len(self._parsed["templates"]) == 1:
                await mgr.async_import(self._parsed)
                return self.async_create_entry(data=dict(self.config_entry.options))
            return await self.async_step_template_import_pick()
    return self.async_show_form(step_id="template_import", errors=errors, description_placeholders={"reason": reason},
                                data_schema=vol.Schema({vol.Required("code", default=""): selector.TextSelector(
                                    selector.TextSelectorConfig(multiline=True))}))


async def _step_template_import_pick(self, user_input=None) -> ConfigFlowResult:
    mgr = self._mgr()
    names = [t["name"] for t in self._parsed["templates"]]
    if user_input is not None and mgr:
        await mgr.async_import(self._parsed, [int(i) for i in user_input.get("templates", [])])
        return self.async_create_entry(data=dict(self.config_entry.options))
    return self.async_show_form(step_id="template_import_pick", data_schema=vol.Schema({
        vol.Required("templates", default=[str(i) for i in range(len(names))]): selector.SelectSelector(
            selector.SelectSelectorConfig(options=[selector.SelectOptionDict(value=str(i), label=n)
                                                   for i, n in enumerate(names)],
                                          multiple=True, mode=selector.SelectSelectorMode.LIST))}))


def _rgb(color: str | None, fallback: str) -> list[int]:
    c = clean_color(color) or fallback
    return [int(c[i:i + 2], 16) for i in (1, 3, 5)]


def _hex(rgb) -> str:
    return "#" + "".join(f"{max(0, min(255, int(v))):02x}" for v in (rgb or [0, 0, 0])[:3])


NONE_IMAGE = "None"
# The template form: (field, on/off field or None, fallback color when off)
_COLORS = [("board_color", None, "#1f3350"), ("board_color2", "board_color2_on", "#6b2d5c"),
           ("message_color", None, "#ffffff"), ("message_color2", "message_color2_on", "#d9e2ee"),
           ("header_color", "header_color_on", TINT_GOLD), ("footer_color", "footer_color_on", TINT_GOLD)]


def _list(options) -> selector.SelectSelector:
    return selector.SelectSelector(selector.SelectSelectorConfig(options=list(options),
                                                                 mode=selector.SelectSelectorMode.DROPDOWN))


def _look_schema(name: str, look: dict, images: list[str]) -> vol.Schema:
    get = lambda f: look.get(f, DEFAULT_SETTINGS[f])     # noqa: E731
    imgs = [selector.SelectOptionDict(value=NONE_IMAGE, label=NONE_IMAGE)] + [
        selector.SelectOptionDict(value=f, label=os.path.splitext(f)[0]) for f in images]
    head = [imgs[0], selector.SelectOptionDict(value=LOGO_HEADER, label=SCREENSAVER_LOGO)] + imgs[1:]
    for which in ("header_file", "footer_file"):
        if get(which) and get(which) not in images and get(which) != LOGO_HEADER:
            imgs.append(selector.SelectOptionDict(value=get(which), label=get(which)))
    pct = lambda lo, hi: selector.NumberSelector(selector.NumberSelectorConfig(   # noqa: E731
        min=lo, max=hi, step=0.5, unit_of_measurement="%", mode=selector.NumberSelectorMode.SLIDER))
    fields: dict = {vol.Required("name", default=name): selector.TextSelector(selector.TextSelectorConfig())}
    fields[vol.Required("board_style", default=get("board_style"))] = _list(BOARD_STYLE)
    for f, on, fb in _COLORS[:4]:
        if on:
            fields[vol.Required(on, default=bool(clean_color(get(f))))] = selector.BooleanSelector()
        fields[vol.Required(f, default=_rgb(get(f), fb))] = selector.ColorRGBSelector()
    fields[vol.Required("message_font", default=get("message_font"))] = _list(MESSAGE_FONTS)
    fields[vol.Required("message_content_font", default=get("message_content_font"))] = _list(
        [SAME_AS_TITLE] + list(MESSAGE_FONTS))
    fields[vol.Required("message_size", default=get("message_size"))] = _list(MESSAGE_SIZE)
    fields[vol.Required("message_align", default=get("message_align"))] = _list(MESSAGE_ALIGN)
    fields[vol.Required("message_height", default=float(get("message_height")))] = selector.NumberSelector(
        selector.NumberSelectorConfig(min=0, max=100, step=1, mode=selector.NumberSelectorMode.SLIDER))
    fields[vol.Required("card_look", default=get("card_look"))] = _list(CARD_LOOK)
    for which, hi in (("header", 40), ("footer", 30)):
        fields[vol.Required(f"{which}_file", default=get(f"{which}_file") or NONE_IMAGE)] = selector.SelectSelector(
            selector.SelectSelectorConfig(options=head if which == "header" else imgs,
                                          mode=selector.SelectSelectorMode.DROPDOWN))
        fields[vol.Required(f"{which}_size", default=float(get(f"{which}_size")))] = pct(3, hi)
        f, on, fb = next(c for c in _COLORS if c[0] == f"{which}_color")
        fields[vol.Required(on, default=bool(clean_color(get(f))))] = selector.BooleanSelector()
        fields[vol.Required(f, default=_rgb(get(f), fb))] = selector.ColorRGBSelector()
        if which == "footer":
            fields[vol.Required("footer_position", default=get("footer_position"))] = _list(FOOTER_POSITION)
    return vol.Schema(fields)


def _look_from_form(data: dict) -> dict:
    look = {f: data.get(f, DEFAULT_SETTINGS[f]) for f in ("board_style", "message_font", "message_content_font",
                                                          "message_size", "message_align", "card_look",
                                                          "footer_position")}
    look["message_height"] = int(float(data.get("message_height", DEFAULT_SETTINGS["message_height"])))
    for f, on, _fb in _COLORS:
        look[f] = _hex(data.get(f)) if (on is None or data.get(on)) else ""
    for which in ("header", "footer"):
        pick = data.get(f"{which}_file") or NONE_IMAGE
        look[f"{which}_file"] = "" if pick == NONE_IMAGE else pick
        size = float(data.get(f"{which}_size", DEFAULT_SETTINGS[f"{which}_size"]))
        look[f"{which}_size"] = int(size) if size.is_integer() else size
    return look


# ---------------- screensaver export / import (0.5.6) ----------------
def _screen_selector(self) -> selector.SelectSelector:
    mgr = self._mgr()
    return selector.SelectSelector(selector.SelectSelectorConfig(
        options=[selector.SelectOptionDict(value=k, label=mgr.screen_label(k)) for k in mgr.screen_keys()],
        mode=selector.SelectSelectorMode.DROPDOWN))


async def _step_screensaver_export(self, user_input=None) -> ConfigFlowResult:
    from .sensor import local_url
    mgr = self._mgr()
    if user_input is not None and mgr and user_input.get("screensaver") in mgr.screen_keys():
        data = await mgr.async_export_screensaver(user_input["screensaver"])
        self._code = transfer.to_code(data)
        base = (local_url(self.hass) or "").rstrip("/")
        self._export_link = f"{base}/api/ha_local_screensaver/screensaver_export?token={mgr.add_export(data)}"
        self._export_names = data["name"]
        return await self.async_step_screensaver_code()
    return self.async_show_form(step_id="screensaver_export", data_schema=vol.Schema({
        vol.Required("screensaver", default="default"): self._screen_selector()}))


async def _step_screensaver_code(self, user_input=None) -> ConfigFlowResult:
    if user_input is not None:
        return self.async_create_entry(data=dict(self.config_entry.options))
    return self.async_show_form(
        step_id="screensaver_code",
        description_placeholders={"link": self._export_link, "names": self._export_names},
        data_schema=vol.Schema({vol.Optional("code", default=self._code): selector.TextSelector(
            selector.TextSelectorConfig(multiline=True))}))


async def _step_screensaver_import(self, user_input=None) -> ConfigFlowResult:
    mgr = self._mgr()
    errors, reason = {}, ""
    if user_input is not None and mgr:
        try:
            parsed = transfer.parse_screensaver(user_input.get("code", ""))
        except transfer.TransferError as err:
            errors["code"], reason = "ss_import_invalid", str(err)
        else:
            key = user_input.get("screensaver") if user_input.get("screensaver") in mgr.screen_keys() else "default"
            notes = await mgr.async_import_screensaver(parsed, key, into_editor=False)
            self._import_done = (mgr.screen_label(key), "\n".join(f"- {n}" for n in notes) or "Everything was used.")
            return await self.async_step_screensaver_import_done()
    return self.async_show_form(step_id="screensaver_import", errors=errors,
                                description_placeholders={"reason": reason}, data_schema=vol.Schema({
                                    vol.Required("code", default=""): selector.TextSelector(
                                        selector.TextSelectorConfig(multiline=True)),
                                    vol.Required("screensaver", default="default"): self._screen_selector()}))


async def _step_screensaver_import_done(self, user_input=None) -> ConfigFlowResult:
    if user_input is not None:
        return self.async_create_entry(data=dict(self.config_entry.options))
    name, notes = self._import_done
    return self.async_show_form(step_id="screensaver_import_done", data_schema=vol.Schema({}),
                                description_placeholders={"screensaver": name, "notes": notes})


# attach the export / import steps to the options flow
for _n, _f in (("async_step_template_export", _step_template_export),
               ("async_step_template_export_all", _step_template_export_all),
               ("_show_code", _show_code), ("async_step_template_code", _step_template_code),
               ("async_step_template_import", _step_template_import),
               ("async_step_template_import_pick", _step_template_import_pick),
               ("_screen_selector", _screen_selector),
               ("async_step_screensaver_export", _step_screensaver_export),
               ("async_step_screensaver_code", _step_screensaver_code),
               ("async_step_screensaver_import", _step_screensaver_import),
               ("async_step_screensaver_import_done", _step_screensaver_import_done)):
    setattr(ScreensaverOptionsFlow, _n, _f)
