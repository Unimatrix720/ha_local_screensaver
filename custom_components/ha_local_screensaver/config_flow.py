"""Setup and Configure screens for HA Local Screensaver."""
from __future__ import annotations

import re

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import callback
from homeassistant.helpers import selector

from .const import (
    ACCESS_OPEN,
    ACCESS_PAIRING,
    DEFAULT_KEY,
    DOMAIN,
    OPT_ACCESS,
    OPT_CALENDARS,
    OPT_TABLETS,
)

ACCESS_OPTIONS = [
    selector.SelectOptionDict(value=ACCESS_OPEN, label="Open: any device on the home network"),
    selector.SelectOptionDict(value=ACCESS_PAIRING, label="Pairing: each tablet is approved once"),
]
MAX_CODE_TRIES = 5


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
                options={OPT_CALENDARS: user_input.get(OPT_CALENDARS, []), OPT_TABLETS: {},
                         OPT_ACCESS: user_input.get(OPT_ACCESS, ACCESS_OPEN)},
            )
        return self.async_show_form(step_id="user", data_schema=vol.Schema({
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
    """Configure: calendars, access, add / pair / remove a tablet."""

    _code_tries = 0

    def _opts(self) -> dict:
        return {
            OPT_CALENDARS: list(self.config_entry.options.get(OPT_CALENDARS, [])),
            OPT_TABLETS: dict(self.config_entry.options.get(OPT_TABLETS, {})),
            OPT_ACCESS: self.config_entry.options.get(OPT_ACCESS, ACCESS_OPEN),
        }

    def _mgr(self):
        return self.hass.data.get(DOMAIN, {}).get("manager")

    async def async_step_init(self, user_input=None) -> ConfigFlowResult:
        menu = ["calendars", "access", "add_tablet"]
        tablets = self.config_entry.options.get(OPT_TABLETS)
        if tablets and self.config_entry.options.get(OPT_ACCESS) == ACCESS_PAIRING:
            menu.append("pair_tablet")
        if tablets:
            menu.append("remove_tablet")
        return self.async_show_menu(step_id="init", menu_options=menu)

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
            req = mgr.approve(user_input["code"])
            if req:
                return self.async_abort(reason="paired", description_placeholders={
                    "name": mgr.tablets.get(req["tablet"], req["tablet"]), "ip": req["ip"]})
            self._code_tries += 1
            if self._code_tries >= MAX_CODE_TRIES:
                return self.async_abort(reason="too_many_tries")
            errors["code"] = "bad_code"
        waiting = mgr.pending_list()
        lines = "\n".join(f"- {mgr.tablets.get(r['tablet'], r['tablet'])} at {r['ip']}" for r in waiting)
        return self.async_show_form(
            step_id="pair_tablet", errors=errors,
            description_placeholders={"waiting": lines or "- none right now. Open the screensaver on the tablet first."},
            data_schema=vol.Schema({vol.Required("code"): selector.TextSelector()}),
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

    async def async_step_add_tablet(self, user_input=None) -> ConfigFlowResult:
        opts = self._opts()
        errors = {}
        if user_input is not None:
            name = user_input["name"].strip()
            slug = _slug(name)
            if not slug or slug == DEFAULT_KEY:
                errors["name"] = "invalid_name"
            elif slug in opts[OPT_TABLETS]:
                errors["name"] = "already_exists"
            else:
                opts[OPT_TABLETS][slug] = name
                return self.async_create_entry(data=opts)
        return self.async_show_form(step_id="add_tablet", errors=errors, data_schema=vol.Schema({
            vol.Required("name"): selector.TextSelector(),
        }))

    async def async_step_remove_tablet(self, user_input=None) -> ConfigFlowResult:
        opts = self._opts()
        if user_input is not None:
            slug = user_input["tablet"]
            opts[OPT_TABLETS].pop(slug, None)
            mgr = self._mgr()
            if mgr:
                mgr.remove_tablet_data(slug)
            return self.async_create_entry(data=opts)
        return self.async_show_form(step_id="remove_tablet", data_schema=vol.Schema({
            vol.Required("tablet"): selector.SelectSelector(selector.SelectSelectorConfig(
                options=[selector.SelectOptionDict(value=s, label=n) for s, n in opts[OPT_TABLETS].items()],
                mode=selector.SelectSelectorMode.LIST)),
        }))
