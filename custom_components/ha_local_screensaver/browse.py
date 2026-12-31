"""0.8.4: Find boxes and template naming.

- Find header image / Find footer image (Screensaver Editor and Message Templates) and Find logo (Screensaver Editor):
  type part of a name and that one pick list only shows the pictures whose names have it (the picture picked now and
  None always stay). Each box clears itself after 10 minutes (entities are shared by everyone on the dashboard).
- (The 0.8.4 Header / Footer / Logo preview pictures were removed in 0.8.5: the Catalog shows pictures, full size.)
- Rename template (Message Templates) and Rename screensaver (Screensaver Editor): right away, from the Name box.
- Management › Message Templates: pick a template, see what uses it, rename it, or remove it (Manager and admins).
"""
from __future__ import annotations

import re

from homeassistant.components.button import ButtonEntity
from homeassistant.components.select import SelectEntity
from homeassistant.components.sensor import SensorEntity
from homeassistant.components.text import TextEntity, TextMode
from homeassistant.core import callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.event import async_call_later

from .const import EDITOR_KEY, MANAGE_KEY, SCREENSAVER_LOGO, TEMPLATE_NAME_MAX, TEMPLATES_KEY
from .entity import ScreensaverEntity

M = MANAGE_KEY
FIND_SECONDS = 600            # a Find box clears itself after 10 minutes
FIND_MAX = 40
LOGO_FIND_MIN = 10            # Find logo shows on the dashboard only with more logos than this
FIND_OF = {"header_file": "find_header", "footer_file": "find_footer", "logo_file": "find_logo"}
NONE = "None"


# ---------------- Find ----------------
def query(mgr, key: str, field: str) -> str:
    """The Find text for a pick list (header_file / footer_file / logo_file), lower case; "" = show everything."""
    return (mgr.find.get((key, FIND_OF.get(field, "")), "") or "").strip().casefold()


def narrow(mgr, key: str, field: str, labels: list[str], keep: list[str]) -> list[str]:
    """The pick list's labels with Find applied: matching ones, plus `keep` (None and the current pick)."""
    q = query(mgr, key, field)
    if not q:
        return labels
    return [lbl for lbl in labels if q in lbl.casefold() or lbl in keep]


def _all_labels(mgr, field: str) -> list[str]:
    if field == "logo_file":
        return list(mgr.logo_files)
    from .select import image_labels  # noqa: PLC0415
    return ([SCREENSAVER_LOGO] if field == "header_file" else []) + list(image_labels(list(mgr.image_files)))


class FindText(ScreensaverEntity, TextEntity):
    """Find header image / Find footer image / Find logo: narrows one pick list while text is in it."""
    _attr_icon = "mdi:magnify"
    _attr_native_min = 0
    _attr_native_max = FIND_MAX
    _attr_mode = TextMode.TEXT
    _unsub = None

    def __init__(self, mgr, key, field, name, target: str) -> None:
        super().__init__(mgr, key, field, name)
        self.target = target                        # header_file / footer_file / logo_file

    @property
    def available(self) -> bool:
        return self.target != "logo_file" or len(self.mgr.logo_files) > LOGO_FIND_MIN

    @property
    def native_value(self) -> str:
        return self.mgr.find.get((self.key, self.field), "")

    @property
    def extra_state_attributes(self) -> dict:
        q = query(self.mgr, self.key, self.target)
        labels = _all_labels(self.mgr, self.target)
        return {"matches": len([lbl for lbl in labels if q in lbl.casefold()]) if q else len(labels),
                "total": len(labels), "searching": bool(q)}

    async def async_set_value(self, value: str) -> None:
        value = re.sub(r"\s+", " ", value or "").strip()[:FIND_MAX]
        self._set(value)
        if self._unsub:
            self._unsub()
            self._unsub = None
        if value:
            @callback
            def clear(_now) -> None:
                self._unsub = None
                self._set("")
            self._unsub = async_call_later(self.mgr.hass, FIND_SECONDS, clear)

    @callback
    def _set(self, value: str) -> None:
        if value:
            self.mgr.find[(self.key, self.field)] = value
        else:
            self.mgr.find.pop((self.key, self.field), None)
        self.mgr._notify(self.key)                # the pick list and this box redraw

    async def async_will_remove_from_hass(self) -> None:
        if self._unsub:
            self._unsub()
            self._unsub = None


# ---------------- Rename on the editing pages ----------------
class TemplateRename(ScreensaverEntity, ButtonEntity):
    """Rename template (Message Templates): the template being edited gets the name in the Name box, right away."""
    _attr_icon = "mdi:rename"

    async def async_press(self) -> None:
        mgr = self.mgr
        try:
            mgr.rename_template(mgr.draft.get("id"), mgr.t_new_name)
        except ValueError as err:
            raise ServiceValidationError(str(err)) from err


# ---------------- Management › Message Templates ----------------
def _template_names(mgr) -> dict[str, str]:
    return {t["name"]: tid for tid, t in sorted(mgr.templates.items(), key=lambda x: x[1]["name"].lower())}


def picked_template(mgr) -> str:
    names = _template_names(mgr)
    tid = mgr.m.get("mt_pick")
    return tid if tid in mgr.templates else next(iter(names.values()), "")


class TemplatePick(ScreensaverEntity, SelectEntity):
    """Management › Message Templates: the template to rename or remove."""
    _attr_icon = "mdi:palette-swatch-variant"

    @property
    def options(self) -> list[str]:
        return list(_template_names(self.mgr)) or [NONE]

    @property
    def current_option(self) -> str:
        tid = picked_template(self.mgr)
        return self.mgr.templates[tid]["name"] if tid else NONE

    async def async_select_option(self, option: str) -> None:
        self.mgr.m["mt_pick"] = _template_names(self.mgr).get(option, "")
        self.mgr.m["mt_remove_confirm"] = False            # a new pick needs a new confirmation
        self.mgr._notify(M)


class TemplateRenameTo(ScreensaverEntity, TextEntity):
    """Management › Message Templates: the new name for Rename template."""
    _attr_icon = "mdi:rename"
    _attr_native_min = 0
    _attr_native_max = TEMPLATE_NAME_MAX
    _attr_mode = TextMode.TEXT

    @property
    def native_value(self) -> str:
        return self.mgr.m.get("mt_rename_to", "")

    async def async_set_value(self, value: str) -> None:
        self.mgr.m["mt_rename_to"] = (value or "").strip()[:TEMPLATE_NAME_MAX]
        self.mgr._notify(M)


def is_screensaver_user(mgr, context) -> bool:
    uid = getattr(context, "user_id", None)
    return bool(uid) and uid == (mgr.accounts.get("user") or {}).get("id")


class TemplateManageButton(ScreensaverEntity, ButtonEntity):
    """Management › Message Templates: Rename template / Remove template (Manager and admins)."""

    def __init__(self, mgr, key, field, name, icon) -> None:
        super().__init__(mgr, key, field, name)
        self._attr_icon = icon

    async def async_press(self) -> None:
        from .manage import _done, _fail  # noqa: PLC0415
        mgr = self.mgr
        tid = picked_template(mgr)
        if not tid:
            _fail(mgr, "templates", "There are no templates yet.")
        if self.field == "mt_rename_go":
            try:
                mgr.rename_template(tid, mgr.m.get("mt_rename_to", ""))
            except ValueError as err:
                _fail(mgr, "templates", str(err))
            mgr.m["mt_rename_to"] = ""
            _done(mgr, "templates", mgr.t_note)
            return
        if is_screensaver_user(mgr, self._context):
            _fail(mgr, "templates", "Only a Manager or an admin can remove templates.")
        if not mgr.m.get("mt_remove_confirm"):
            _fail(mgr, "templates", "Turn on Template remove confirm first (it turns off by itself after a minute).")
        name, users = mgr.templates[tid]["name"], mgr.template_users(tid)
        mgr.m.update(mt_remove_confirm=False, mt_pick="")
        mgr.remove_template(tid)
        back = f" {', '.join(users)} went back to {'its' if len(users) == 1 else 'their'} own look." if users else ""
        _done(mgr, "templates", f"Removed template {name}.{back} Calendar events with “template: {name}” now "
                                "show the screensaver's own look.")


class TemplatesSensor(ScreensaverEntity, SensorEntity):
    """Message templates: how many, and what uses each (the picked one's for the Remove warning)."""
    _attr_icon = "mdi:palette-swatch-variant"
    _unrecorded_attributes = frozenset({"templates", "picked_used_by"})    # 0.8.5: dashboard only

    @property
    def native_value(self) -> int:
        return len(self.mgr.templates)

    @property
    def extra_state_attributes(self) -> dict:
        mgr = self.mgr
        tid = picked_template(mgr)
        rows = [{"name": t["name"], "used_by": mgr.template_users(k)}
                for k, t in sorted(mgr.templates.items(), key=lambda x: x[1]["name"].lower())]
        return {"templates": rows, "picked": mgr.templates[tid]["name"] if tid else None,
                "picked_used_by": mgr.template_users(tid) if tid else []}


def entities(mgr, platform: str) -> list:
    if platform == "text":
        return ([FindText(mgr, k, "find_header", "Find header image", "header_file") for k in (EDITOR_KEY, TEMPLATES_KEY)]
                + [FindText(mgr, k, "find_footer", "Find footer image", "footer_file") for k in (EDITOR_KEY, TEMPLATES_KEY)]
                + [FindText(mgr, EDITOR_KEY, "find_logo", "Find logo", "logo_file"),
                   TemplateRenameTo(mgr, M, "mt_rename_to", "Template rename to")])
    if platform == "button":
        return [TemplateRename(mgr, TEMPLATES_KEY, "template_rename", "Rename template"),
                TemplateManageButton(mgr, M, "mt_rename_go", "Rename template", "mdi:rename"),
                TemplateManageButton(mgr, M, "mt_remove_go", "Remove template", "mdi:delete")]
    if platform == "select":
        return [TemplatePick(mgr, M, "mt_pick", "Template")]
    if platform == "switch":
        from .manage import ConfirmSwitch  # noqa: PLC0415
        return [ConfirmSwitch(mgr, M, "mt_remove_confirm", "Template remove confirm")]
    if platform == "sensor":
        return [TemplatesSensor(mgr, M, "message_templates", "Message templates")]
    return []
