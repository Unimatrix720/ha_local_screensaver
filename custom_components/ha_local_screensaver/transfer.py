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

from .const import (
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


def parse(text: str) -> dict:
    """A template file's JSON or a copy-and-paste code -> {"templates": [...], "images": {...}} (checked)."""
    text = (text or "").strip()
    if not text:
        raise TransferError("Paste a template code or a template file's text.")
    if len(text) > MAX_TEXT:
        raise TransferError("That's too big to be a template file.")
    try:
        if text.startswith(CODE_PREFIX):
            raw = zlib.decompress(base64.b64decode(re.sub(r"\s+", "", text[len(CODE_PREFIX):])),
                                  bufsize=MAX_TEXT)
            data = json.loads(raw.decode())
        else:
            data = json.loads(text)
    except (ValueError, binascii.Error, zlib.error, UnicodeDecodeError) as err:
        raise TransferError("That isn't a template code or file (it couldn't be read).") from err
    if not isinstance(data, dict) or data.get("format") != FORMAT or not isinstance(data.get("templates"), list):
        raise TransferError("That isn't an HA Local Screensaver template code or file.")
    templates = []
    for t in data["templates"]:
        if isinstance(t, dict) and str(t.get("name") or "").strip():
            name = re.sub(r"\s+", " ", str(t["name"])).strip()[:TEMPLATE_NAME_MAX]
            templates.append({"name": name, **clean_look(t)})
    if not templates:
        raise TransferError("There are no templates in it.")
    images = {}
    for name, b64 in list((data.get("images") or {}).items())[:MAX_IMAGES]:
        name = safe_image_name(name)
        if not name or not isinstance(b64, str):
            continue
        try:
            blob = base64.b64decode(b64, validate=True)
        except (binascii.Error, ValueError):
            continue
        if 0 < len(blob) <= MAX_IMAGE:
            images[name] = blob
    return {"templates": templates, "images": images}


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
