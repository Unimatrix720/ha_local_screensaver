"""Message template export / import (0.5.5).

A template file is plain JSON:
    {"format": "ha_local_screensaver.templates", "version": 1, "templates": [{"name": ..., look fields...}],
     "images": {"Client logo.png": "<base64>"}}
The copy-and-paste code is the same JSON, zlib-compressed and base64-encoded, after "HALS1:".
Starter images ("Category - Name.svg") are referenced by name only (every install has them); any other header or
footer image goes inside the file so the template works on another install.
"""
from __future__ import annotations

import base64
import binascii
import json
import os
import re
import zlib

from .layout import tidy
from .const import (
    BACKGROUND,
    BOARD_EMPTY,
    CALENDAR_STYLE,
    CARD_SIDE,
    CLOCK_STYLE,
    CONTROLS_TEXT_MAX,
    EXPORT_SKIP,
    LOGO_BACKING,
    MESSAGE_CARD,
    MESSAGE_MAX,
    NOT_SHOWN,
    PHOTO_LOOK_MAX,
    PHOTO_ORDER,
    POSITIONS,
    STACK_NUMBERS,
    CORNER_SPOTS,
    TIE_ORDER,
    WEATHER_CARD,
    BOARD_STYLE,
    CARD_LOOK,
    DEFAULT_SETTINGS,
    FOOTER_POSITION,
    LOGO_EXTENSIONS,
    LOGO_HEADER,
    LOOK_FIELDS,
    MESSAGE_ALIGN,
    MESSAGE_FONTS,
    MESSAGE_SIZE,
    SAME_AS_TITLE,
    TEMPLATE_NAME_MAX,
)

FORMAT = "ha_local_screensaver.templates"
CODE_PREFIX = "HALS1:"
MAX_TEXT = 30 * 1024 * 1024          # a pasted code or an uploaded file
MAX_IMAGE = 8 * 1024 * 1024          # one embedded image (decoded)
MAX_IMAGES = 20

CHOICES = {
    "board_style": BOARD_STYLE,
    "message_font": list(MESSAGE_FONTS),
    "message_content_font": [SAME_AS_TITLE] + list(MESSAGE_FONTS),
    "message_size": MESSAGE_SIZE,
    "message_align": MESSAGE_ALIGN,
    "card_look": CARD_LOOK,
    "footer_position": FOOTER_POSITION,
}
COLORS = ("board_color", "board_color2", "message_color", "message_color2", "header_color", "footer_color")
NUMBERS = {"header_size": (3, 40), "footer_size": (3, 30), "message_height": (0, 100)}
CAN_BE_EMPTY = ("board_color2", "message_color2", "header_color", "footer_color")


class TransferError(ValueError):
    """The text isn't a template file or code (the message says why)."""


def safe_image_name(name: str) -> str | None:
    """A plain file name for the Images folder, or None."""
    name = os.path.basename(str(name or "")).strip()
    if not name or name.startswith(".") or not name.lower().endswith(LOGO_EXTENSIONS):
        return None
    if re.search(r'[\\/:*?"<>|\x00-\x1f]', name) or len(name) > 120:
        return None
    return name


def clean_look(t: dict) -> dict:
    """Only the look fields, each checked; anything unknown or out of range falls back to the default."""
    out = {}
    for f in LOOK_FIELDS:
        v, d = t.get(f, DEFAULT_SETTINGS[f]), DEFAULT_SETTINGS[f]
        if f in CHOICES:
            if f == "board_style" and v == "Diagonal":
                v = "Diagonal left to right"          # files from before 0.5.7
            v = v if v in CHOICES[f] else d
        elif f in COLORS:
            v = str(v or "").lower()
            ok = re.fullmatch(r"#[0-9a-f]{6}", v) or (v == "" and f in CAN_BE_EMPTY)
            v = v if ok else d
        elif f in NUMBERS:
            try:
                lo, hi = NUMBERS[f]
                v = max(lo, min(hi, float(v)))
                v = int(v) if v.is_integer() else v
            except (TypeError, ValueError):
                v = d
        elif f in ("footer_color_follow", "footer_file_follow"):
            v = bool(v)
        elif f in ("header_file", "footer_file"):
            v = str(v or "")
            v = v if v == "" or (v == LOGO_HEADER and f == "header_file") or safe_image_name(v) else ""
        out[f] = v
    return out


def build(templates: list[dict], images: dict[str, str]) -> dict:
    return {"format": FORMAT, "version": 1, "templates": templates, "images": images}


def to_code(data: dict) -> str:
    raw = json.dumps(data, separators=(",", ":"), ensure_ascii=False).encode()
    return CODE_PREFIX + base64.b64encode(zlib.compress(raw, 9)).decode()


def to_file(data: dict) -> str:
    return json.dumps(data, indent=1, ensure_ascii=False)


def _decode(text: str, what: str) -> dict:
    """A file's JSON or a copy-and-paste code -> the JSON data (not checked yet)."""
    text = (text or "").strip()
    if not text:
        raise TransferError(f"Paste a {what} code or a {what} file's text.")
    if len(text) > MAX_TEXT:
        raise TransferError(f"That's too big to be a {what} file.")
    try:
        if text.startswith(CODE_PREFIX):
            raw = zlib.decompress(base64.b64decode(re.sub(r"\s+", "", text[len(CODE_PREFIX):])),
                                  bufsize=MAX_TEXT)
            data = json.loads(raw.decode())
        else:
            data = json.loads(text)
    except (ValueError, binascii.Error, zlib.error, UnicodeDecodeError) as err:
        raise TransferError(f"That isn't a {what} code or file (it couldn't be read).") from err
    if not isinstance(data, dict):
        raise TransferError(f"That isn't an HA Local Screensaver {what} code or file.")
    return data


def _images(raw) -> dict[str, bytes]:
    images = {}
    for name, b64 in list((raw or {}).items())[:MAX_IMAGES] if isinstance(raw, dict) else []:
        name = safe_image_name(name)
        if not name or not isinstance(b64, str):
            continue
        try:
            blob = base64.b64decode(b64, validate=True)
        except (binascii.Error, ValueError):
            continue
        if 0 < len(blob) <= MAX_IMAGE:
            images[name] = blob
    return images


def parse(text: str) -> dict:
    """A template file's JSON or a copy-and-paste code -> {"templates": [...], "images": {...}} (checked)."""
    data = _decode(text, "template")
    if not isinstance(data, dict) or data.get("format") != FORMAT or not isinstance(data.get("templates"), list):
        raise TransferError("That isn't an HA Local Screensaver template code or file.")
    templates = []
    for t in data["templates"]:
        if isinstance(t, dict) and str(t.get("name") or "").strip():
            name = re.sub(r"\s+", " ", str(t["name"])).strip()[:TEMPLATE_NAME_MAX]
            templates.append({"name": name, **clean_look(t)})
    if not templates:
        raise TransferError("There are no templates in it.")
    return {"templates": templates, "images": _images(data.get("images"))}


def unique_name(name: str, taken: set[str]) -> str:
    """The name, or "Name (2)", "Name (3)"... when it's taken (case ignored)."""
    low = {t.casefold() for t in taken}
    if name.casefold() not in low:
        return name
    n = 2
    while True:
        cand = f"{name[:TEMPLATE_NAME_MAX - 5]} ({n})"
        if cand.casefold() not in low:
            return cand
        n += 1


def file_name(names: list[str]) -> str:
    base = names[0] if len(names) == 1 else "Message templates"
    base = re.sub(r'[\\/:*?"<>|]+', " ", base).strip() or "Template"
    return f"{base}.template.json"


# ---------------- Screensaver files (0.5.6) ----------------
# {"format": "ha_local_screensaver.screensaver", "version": 1, "name": "Lobby", "settings": {...},
#  "template": {"name", look...} or null, "images": {name: base64}, "logo": {"name", "data": base64} or null}
# settings: every setting but EXPORT_SKIP; message_template by name (the template itself rides along).
SS_FORMAT = "ha_local_screensaver.screensaver"
SS_CHOICES = {
    "card_side": CARD_SIDE, "card_look": CARD_LOOK, "background": BACKGROUND, "board_empty": BOARD_EMPTY,
    "clock_style": CLOCK_STYLE, "weather_card": WEATHER_CARD, "calendar_style": CALENDAR_STYLE,
    "photo_order": PHOTO_ORDER, "logo_backing": LOGO_BACKING, "message_card": MESSAGE_CARD,
    # 0.6.8 numbered corners; 0.6.7 files' Bottom left / right corner and old card numbers 6-7 are put right by
    # layout.tidy in clean_settings
    **{f: [NOT_SHOWN, *special, *STACK_NUMBERS, *CORNER_SPOTS] for f, (_n, special, _i) in POSITIONS.items()},
}
SS_NUMBERS = {"photo_interval": (10, 600), "card_width": (20, 50), "agenda_days": (1, 14),
              "photo_edge_fade": (0, PHOTO_LOOK_MAX), "photo_corner_radius": (0, PHOTO_LOOK_MAX),
              "logo_size": (3, 20), "message_rotate": (3, 60), "message_fade": (0, 3), "clock_size": (50, 200)}
SS_BOOLS = ("clock_24h", "clock_weather", "photo_sync", "clock_date", "message_card_always")
OLD_CORNERS = ("Bottom corner", "Bottom of cards")   # files from before 0.6.7 (see _old_corner)
SS_TEXT = {"controls_text": CONTROLS_TEXT_MAX, "board_default": MESSAGE_MAX, "board_default_content": MESSAGE_MAX}
SS_FIELDS = tuple(f for f in DEFAULT_SETTINGS if f not in EXPORT_SKIP)


def clean_settings(raw: dict) -> dict:
    """A screensaver file's settings, each checked. A setting that's missing or not valid is left out (so the
    screensaver keeps its own)."""
    out: dict = {}
    raw = dict(raw)
    side = raw.get("card_side", "Right")
    for f in ("logo_position", "alarm_position", "controls_position"):
        if raw.get(f) in OLD_CORNERS:                 # before 0.6.7: the photo side's / card side's corner
            photo, cards = ("Bottom left corner", "Bottom right corner") if side != "Left" else \
                ("Bottom right corner", "Bottom left corner")
            raw[f] = photo if raw[f] == "Bottom corner" else cards
    look = clean_look(raw)
    for f in SS_FIELDS:
        if f not in raw:
            continue
        v = raw[f]
        if f in LOOK_FIELDS:
            out[f] = look[f]
        elif f in SS_CHOICES:
            if v in SS_CHOICES[f]:
                out[f] = v
        elif f in SS_NUMBERS:
            try:
                lo, hi = SS_NUMBERS[f]
                v = max(lo, min(hi, float(v)))
                out[f] = int(v) if v.is_integer() else round(v, 2)
            except (TypeError, ValueError):
                pass
        elif f in SS_BOOLS:
            if isinstance(v, bool):
                out[f] = v
        elif f in SS_TEXT:
            if isinstance(v, str):
                out[f] = v.strip()[:SS_TEXT[f]]
        elif f == "logo_file":
            name = str(v or "")
            if name == "" or safe_image_name(name):
                out[f] = name
        elif f == "weather_entity":
            if isinstance(v, str) and (v == "" or re.fullmatch(r"weather\.[a-z0-9_]+", v)):
                out[f] = v
        elif f == "message_template":
            if isinstance(v, str):
                out[f] = re.sub(r"\s+", " ", v).strip()[:TEMPLATE_NAME_MAX]
    pos = {i: out[f"{i}_position"] for i in TIE_ORDER if f"{i}_position" in out}
    if pos:
        out.update({f"{i}_position": v for i, v in tidy(pos, side).items()})
    return out


def build_screensaver(name: str, settings: dict, template: dict | None, images: dict[str, str],
                      logo: dict | None) -> dict:
    return {"format": SS_FORMAT, "version": 1, "name": name, "settings": settings, "template": template,
            "images": images, "logo": logo}


def parse_screensaver(text: str) -> dict:
    """A screensaver file's JSON or code -> {"name", "settings", "template", "images", "logo": (name, bytes)}."""
    data = _decode(text, "screensaver")
    if data.get("format") == FORMAT:
        raise TransferError("That's a template file. Import it under Message templates (or Import template).")
    if data.get("format") != SS_FORMAT or not isinstance(data.get("settings"), dict):
        raise TransferError("That isn't an HA Local Screensaver screensaver code or file.")
    settings = clean_settings(data["settings"])
    if not settings:
        raise TransferError("There are no settings in it.")
    template = None
    t = data.get("template")
    if isinstance(t, dict) and settings.get("message_template"):
        template = {"name": settings["message_template"], **clean_look(t)}
    logo = None
    lg = data.get("logo")
    if isinstance(lg, dict) and (name := safe_image_name(lg.get("name"))) and name == settings.get("logo_file"):
        blob = _images({name: lg.get("data")}).get(name)
        logo = (name, blob) if blob else None
    name = re.sub(r"\s+", " ", str(data.get("name") or "Screensaver")).strip()[:TEMPLATE_NAME_MAX]
    return {"name": name, "settings": settings, "template": template, "images": _images(data.get("images")),
            "logo": logo}


def screensaver_file_name(name: str) -> str:
    base = re.sub(r'[\\/:*?"<>|]+', " ", name or "").strip() or "Screensaver"
    return f"{base}.screensaver.json"
