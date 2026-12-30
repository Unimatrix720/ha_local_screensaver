"""0.8.4: Find boxes, picture previews and template naming.

- Find header image / Find footer image (Screensaver Editor and Message Templates) and Find logo (Screensaver Editor):
  type part of a name and that one pick list only shows the pictures whose names have it (the picture picked now and
  None always stay). Each box clears itself after 10 minutes (entities are shared by everyone on the dashboard).
- Header preview / Footer preview / Logo preview: image entities that draw the picked picture the way the tablet
  shows it: one-color pictures in their Message image color, on Background color 1 (the logo with its Logo style).
- Rename template (Message Templates) and Rename screensaver (Screensaver Editor): right away, from the Name box.
- Management › Message Templates: pick a template, see what uses it, rename it, or remove it (Manager and admins).
"""
from __future__ import annotations

import base64
import hashlib
import html
import io
import os
import re
from datetime import datetime

from homeassistant.components.button import ButtonEntity
from homeassistant.components.image import ImageEntity
from homeassistant.components.select import SelectEntity
from homeassistant.components.sensor import SensorEntity
from homeassistant.components.text import TextEntity, TextMode
from homeassistant.core import callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.event import async_call_later
from homeassistant.util import dt as dt_util

from .const import (DEFAULT_SETTINGS, EDITOR_KEY, IMAGES_FOLDER, LOGO_FOLDER, LOGO_HEADER, MANAGE_KEY,
                    SCREENSAVER_LOGO, TEMPLATE_NAME_MAX, TEMPLATES_KEY)
from .entity import ScreensaverEntity
from .manager import clean_color

M = MANAGE_KEY
FIND_SECONDS = 600            # a Find box clears itself after 10 minutes
FIND_MAX = 40
LOGO_FIND_MIN = 10            # Find logo shows on the dashboard only with more logos than this
FIND_OF = {"header_file": "find_header", "footer_file": "find_footer", "logo_file": "find_logo"}
PREVIEW_MAX_BYTES = 3_000_000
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


# ---------------- Previews ----------------
SIZES = {"header": (800, 200), "footer": (800, 120), "logo": (800, 240)}
DARK_CARD = ("#0a0e16", ".45")
LIGHT_CARD = ("#f4f1ea", ".93")
SHADOWS = {"Shadow": [(0, 2, 7, .85), (0, 0, 2, .6)],
           "Darker shadow": [(0, 1, 2, 1), (0, 0, 5, .9), (0, 0, 13, .75)],
           "Glow": [(0, 0, 2, .7), (0, 0, 5, .65), (0, 0, 9, .6), (0, 0, 14, .55)]}


def preview_args(mgr, key: str, which: str) -> tuple:
    """What a preview draws: (path or None, label, color or None, background, logo style, which)."""
    s = mgr.effective(key)
    bg = clean_color(s.get("board_color")) or DEFAULT_SETTINGS["board_color"]
    style = ""
    if which == "logo":
        name, folder, color = s.get("logo_file") or "", LOGO_FOLDER, None
        style = s.get("logo_backing") or ""
    else:
        name = s.get(f"{which}_file") or ""
        folder = IMAGES_FOLDER
        color = clean_color(s.get(f"{which}_color"))
        if which == "footer" and not color and s.get("header_file"):
            color = clean_color(s.get("header_color"))          # footer color off: the header's color (like the page)
        if name == LOGO_HEADER:
            name, folder, color = s.get("logo_file") or "", LOGO_FOLDER, None
            if not name:
                return None, "Screensaver logo: no Logo source picked", None, bg, "", which
    if not name:
        return None, "Nothing picked", None, bg, "", which
    path = mgr._folder_path(f"{folder}/{name}") if "/" not in name else None
    return path, name, color, bg, style, which


def _message(w: int, h: int, bg: str, text: str) -> str:
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">'
            f'<rect width="{w}" height="{h}" rx="12" fill="{bg}"/>'
            f'<text x="{w / 2}" y="{h / 2}" fill="#d6dbe3" fill-opacity=".8" font-family="Roboto, Arial, sans-serif" '
            f'font-size="24" text-anchor="middle" dominant-baseline="middle">{html.escape(text)}</text></svg>')


def _svg_ratio(data: bytes) -> float:
    head = data[:4000].decode("utf-8", "ignore")
    m = re.search(r'viewBox="\s*[-\d.]+[\s,]+[-\d.]+[\s,]+([\d.]+)[\s,]+([\d.]+)', head)
    if not m:
        m = re.search(r'<svg[^>]*\swidth="([\d.]+)(?:px)?"[^>]*\sheight="([\d.]+)(?:px)?"', head)
    try:
        return float(m.group(1)) / float(m.group(2)) if m else 4.0
    except (ValueError, ZeroDivisionError):
        return 4.0


def build_preview(path: str | None, label: str, color: str | None, bg: str, style: str, which: str) -> bytes:
    """Executor: the preview as an SVG (the picture inside as a data link)."""
    w, h = SIZES[which]
    if not path:
        return _message(w, h, bg, label).encode()
    if not os.path.isfile(path):
        return _message(w, h, bg, f"File not found: {label}").encode()
    try:
        if os.path.getsize(path) > PREVIEW_MAX_BYTES and path.lower().endswith(".svg"):
            return _message(w, h, bg, f"Too large to preview: {label}").encode()
        if path.lower().endswith(".svg"):
            with open(path, "rb") as f:
                data = f.read()
            mime, ratio = "image/svg+xml", _svg_ratio(data)
        else:
            from PIL import Image  # noqa: PLC0415
            with Image.open(path) as im:
                im.draft("RGB", (1200, 600))
                im = im.convert("RGBA")
                im.thumbnail((1200, 600))
                ratio = im.width / max(1, im.height)
                buf = io.BytesIO()
                im.save(buf, "PNG")
            data, mime = buf.getvalue(), "image/png"
    except Exception:  # noqa: BLE001 - a bad file shows a note, never an error
        return _message(w, h, bg, f"Can't read: {label}").encode()
    pad = 20
    card = which == "logo" and style in ("Dark card", "Light card")
    inner_w, inner_h = w - 2 * pad - (32 if card else 0), h - 2 * pad - (32 if card else 0)
    if which == "logo":
        inner_h *= .7                              # the logo is a corner piece: not the whole box
    iw, ih = (inner_w, inner_w / ratio) if inner_w / ratio <= inner_h else (inner_h * ratio, inner_h)
    x, y = (w - iw) / 2, (h - ih) / 2
    href = f"data:{mime};base64,{base64.b64encode(data).decode()}"
    defs, filt = "", ""
    if color:
        defs += (f'<filter id="tint" x="0" y="0" width="1" height="1"><feFlood flood-color="{color}"/>'
                 '<feComposite in2="SourceAlpha" operator="in"/></filter>')
        filt = ' filter="url(#tint)"'
    elif which == "logo" and style in SHADOWS:
        drops = "".join(f'<feDropShadow dx="{dx}" dy="{dy}" stdDeviation="{b / 2}" flood-color="#000" '
                        f'flood-opacity="{o}"/>' for dx, dy, b, o in SHADOWS[style])
        defs += f'<filter id="sh" x="-20%" y="-40%" width="140%" height="180%">{drops}</filter>'
        filt = ' filter="url(#sh)"'
    back = ""
    if card:
        fill, op = DARK_CARD if style == "Dark card" else LIGHT_CARD
        back = (f'<rect x="{x - 16:.1f}" y="{y - 16:.1f}" width="{iw + 32:.1f}" height="{ih + 32:.1f}" rx="14" '
                f'fill="{fill}" fill-opacity="{op}"/>')
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="{w}" '
           f'height="{h}" viewBox="0 0 {w} {h}"><defs>{defs}</defs><rect width="{w}" height="{h}" rx="12" '
           f'fill="{bg}"/>{back}<image x="{x:.1f}" y="{y:.1f}" width="{iw:.1f}" height="{ih:.1f}" '
           f'preserveAspectRatio="xMidYMid meet" href="{href}" xlink:href="{href}"{filt}/></svg>')
    return svg.encode()


class PreviewImage(ScreensaverEntity, ImageEntity):
    """Header preview / Footer preview / Logo preview: the picked picture the way the tablet draws it."""
    _attr_content_type = "image/svg+xml"
    _attr_icon = "mdi:image-search-outline"

    def __init__(self, mgr, key, which: str, name: str) -> None:
        ScreensaverEntity.__init__(self, mgr, key, f"{which}_preview", name)
        ImageEntity.__init__(self, mgr.hass)
        self.which = which
        self._sig = ""
        self._when = dt_util.utcnow()

    def _args(self) -> tuple:
        return preview_args(self.mgr, self.key, self.which)

    @property
    def image_last_updated(self) -> datetime | None:
        args = self._args()
        sig = hashlib.sha1(repr((args, len(self.mgr.image_files), len(self.mgr.logo_files))).encode()).hexdigest()
        if sig != self._sig:
            self._sig, self._when = sig, dt_util.utcnow()
        return self._when

    @property
    def extra_state_attributes(self) -> dict:
        path, label, color, _bg, style, _w = self._args()
        return {"picture": label if path else None, "color": color, "logo_style": style or None}

    async def async_image(self) -> bytes | None:
        return await self.hass.async_add_executor_job(build_preview, *self._args())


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
    if platform == "image":
        return ([PreviewImage(mgr, k, w, f"{w.capitalize()} preview") for k in (EDITOR_KEY, TEMPLATES_KEY)
                 for w in ("header", "footer")] + [PreviewImage(mgr, EDITOR_KEY, "logo", "Logo preview")])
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
