"""Settings, screensavers, tablets and photo handling for HA Local Screensaver.

0.4.0 model:
- Screensaver = a named setup (Gallery, Kitchen). Every setting follows the Default until that one setting is
  changed on the screensaver (an "override"); a reset puts it back to following.
- Tablet = a physical device, known once it's paired (Pairing mode). It shows the screensaver picked for it.
"""
from __future__ import annotations

import asyncio
import copy
import base64
import hashlib
import hmac
import io
import json
import logging
import os
import random
import re
import secrets
import shutil
import tempfile
import threading
import time
import uuid
from ipaddress import ip_address
from urllib.parse import urlparse
from collections.abc import Callable
from datetime import datetime, timedelta

from homeassistant.components import persistent_notification
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EVENT_HOMEASSISTANT_STARTED
from homeassistant.core import CoreState, HomeAssistant, callback
from homeassistant.helpers import device_registry as dr, entity_registry as er, issue_registry as ir
from homeassistant.helpers.event import async_call_later, async_track_time_change, async_track_time_interval
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from . import access, accounts, layout, schedules, studio_only, transfer, upkeep
from .studio_ctx import STUDIO
from .const import DASH_KEY, DASH_OFF, DASH_SWITCHES, MANAGE_KEY
from .const import (
    ACCESS_OPEN,
    ACCESS_PAIRING,
    CACHE_FOLDER,
    CACHE_INDEX,
    COOKIE_PREFIX,
    DEFAULT_FOLDER,
    DEFAULT_KEY,
    DEFAULT_PHOTO_SIZE,
    DEFAULT_SETTINGS,
    DOMAIN,
    INSTALL_SETTINGS,
    LAYOUT,
    LOGO_FOLDER,
    LOGO_EXTENSIONS,
    IMAGES_FOLDER,
    BOARD_EMPTY,
    COLOR_NAMES,
    MESSAGE_ALIGN,
    MESSAGE_BOARD,
    MESSAGE_FONTS,
    MESSAGE_SIZE,
    SOLID_COLOR,
    NO_RESET_BUTTON,
    NOT_SHOWN,
    OFFLINE_DEFAULT,
    OLD_LAYOUT_SETTINGS,
    OVER_PHOTO,
    BOTTOM_CORNER,
    BOTTOM_OF_CARDS,
    BOTTOM_LEFT,
    BOTTOM_RIGHT,
    ABOVE_PHOTO,
    TIE_ORDER,
    CARD_NUMBERS,
    CORNER_SPOTS,
    NOT_FOLLOWED,
    OLD_WEATHER_SETTINGS,
    OPT_ACCESS,
    OPT_ALARM_ICONS,
    OPT_ALARM_PANEL,
    OPT_CALENDARS,
    OPT_INSTALL_NAME,
    OPT_PHOTO_LIBRARY,
    OPT_PHOTO_SIZE,
    OPT_SCREENSAVERS,
    PAIR_CODE_GRACE,
    PAIR_MAX_PENDING,
    PHOTO_EXTENSIONS,
    PHOTO_ORIGINAL_MAX_BYTES,
    PHOTO_SIZES,
    UPLOAD_SIZES,
    ORIGINALS_FOLDER,
    OWN_FOLDERS,
    STARTER_FOLDERS,
    STARTER_GENERAL,
    RETIRED_SETTINGS,
    SCHEMA,
    SETTING_NAMES,
    SHOWING_TIMEOUT,
    STARTUP_RETRIES,
    TABLET_PREFIX,
    LOOK_FIELDS,
    NEW_TEMPLATE,
    PREVIEW_SECONDS,
    STARTER_IMAGES,
    TEMPLATE_NAME_MAX,
    TEMPLATES_KEY,
    EDITOR_KEY,
    LIVE_FIELDS,
    EXPORT_SKIP,
    OLD_DIAGONAL,
    PHOTO_UPLOAD_MAX,
    PHOTO_UPLOAD_TYPES,
    OPT_DASHBOARD_PAIRING,
    PAIR_FAIL_MAX,
    PAIR_FAIL_PAUSE,
    BOARD_STYLE,
    NEW_NAME_MAX,
    SAMPLE_COUNT,
    WIZARD_PREVIEW_SECONDS,
    LOGO_HEADER,
    STARTER_TEMPLATES,
    OPT_EDIT_STARTERS,
)

_LOGGER = logging.getLogger(__name__)
STORE_VERSION = 1
WEATHER_ISSUE = "weather"
FOLDER_ISSUE = "photo_folder"
PAIR_ISSUE = "pair_waiting"
OFFLINE_ISSUE = "offline"
MESSAGE_CACHE = 60            # seconds a calendar's current messages are reused
PAIR_WAIT_REPAIR = 300          # seconds a screen shows its code before the repair appears
ADDRESS_WINDOW = 60             # Open mode: addresses that showed a screensaver within this many seconds
FULLY_DOMAIN = "fully_kiosk"
NETWORK_FS = ("cifs", "smb3", "smbfs", "nfs", "nfs4")


def slugify(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", (name or "").lower()).strip("_")


def tablet_key(tid: str) -> str:
    return TABLET_PREFIX + tid


def clean_folder(value: str | None) -> str | None:
    """A photo folder as typed or pasted (/media/Wallpapers, Wallpapers\\Christmas ...) -> 'Wallpapers/Christmas'.
    Returns None for an empty path or one that tries to leave the media folder."""
    path = (value or "").strip().replace("\\", "/")
    for prefix in ("/media/", "media/"):
        if path.lower().startswith(prefix):
            path = path[len(prefix):]
    parts = [p for p in path.split("/") if p and p != "."]
    if not parts or ".." in parts:
        return None
    return "/".join(parts)


IMG_PREFIX = "img:"     # message header/footer images in self.logos (logos use the bare file name)
_HEX = re.compile(r"^#?([0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")


def clean_color(value: str | None) -> str | None:
    """A color box's text as #rrggbb: a #hex code (#abc or #aabbcc, # optional) or a name from COLOR_NAMES."""
    v = (value or "").strip().lower()
    if v in COLOR_NAMES:
        return COLOR_NAMES[v]
    m = _HEX.match(v)
    if not m:
        return None
    h = m.group(1)
    return "#" + (h if len(h) == 6 else "".join(c * 2 for c in h))


DESCRIPTION_MAX = 500        # calendar message content (the board shrinks long text to fit)
_BREAK_TAGS = re.compile(r"(?i)<\s*(br\s*/?|/p|/div|/li|/h[1-6])\s*>")
_TAGS = re.compile(r"<[^>]*>")


def plain_text(html: str) -> str:
    """A calendar description as plain text: Google sends HTML. Tags go, line breaks stay, entities decoded."""
    import html as _html
    text = _TAGS.sub("", _BREAK_TAGS.sub("\n", html or ""))
    text = _html.unescape(text).replace("\r", "").replace("\xa0", " ")
    lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in text.split("\n")]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


_TEMPLATE_LINE = re.compile(r"(?im)^[ \t]*template[ \t]*:[ \t]*(.+?)[ \t]*$\n?")


def _card_look(value: str | None) -> str:
    return {"Light": "light", "Match background": "auto"}.get(value or "", "dark")


def take_template(text: str) -> tuple[str, str]:
    """A calendar description's "template: Wedding" line: (the text without that line, the template name)."""
    m = _TEMPLATE_LINE.search(text or "")
    if not m:
        return text or "", ""
    return (text[:m.start()] + text[m.end():]).strip(), m.group(1).strip()


def split_message(text: str) -> dict:
    """ "Big line | small line" -> {"text": big line, "sub": small line} (no | = all big)."""
    head, _, tail = (text or "").partition("|")
    return {"text": head.strip(), "sub": tail.strip()}


def _unescape_mount(s: str) -> str:
    return re.sub(r"\\([0-7]{3})", lambda m: chr(int(m.group(1), 8)), s)



def _corner(pos: str | None) -> str:
    """Bottom left / right N -> "left" / "right" for the page ("" = not in a corner)."""
    return layout.corner(pos)[0]

class ScreensaverManager:
    """Holds everything the entities and the web page share."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        self._store: Store = Store(hass, STORE_VERSION, "ha_local_screensaver.settings")
        self.default: dict = copy.deepcopy(DEFAULT_SETTINGS)
        self.screens: dict[str, dict] = {}           # {screensaver slug: {setting: value}} - only changed settings
        self.known_calendars: list[str] = []
        self.status: dict[str, dict] = {}            # {viewer key: {"last_seen", "showing"}}
        self.counters: dict[str, dict] = {}          # {device key: {"reload": n, "next": n}}
        self.folders: list[str] = [DEFAULT_FOLDER]
        self._listeners: dict[str, list[Callable[[], None]]] = {}
        self._override_listeners: list[Callable[[], None]] = []
        self._data_cache: dict[str, tuple[datetime, object]] = {}
        self._unsubs: list[Callable[[], None]] = []
        # Paired tablets: {id: {"name", "screensaver", "cookie", "hash", "paired_at", "ip"}}. Only a hash of each
        # tablet's secret is kept.
        self._pair_store: Store = Store(hass, STORE_VERSION, "ha_local_screensaver.pairing")
        self.tablets: dict[str, dict] = {}
        # Pairing requests waiting for approval, by request id. Kept outside the manager so they survive the reload
        # that adds a newly paired tablet's device.
        self.pending: dict[str, dict] = hass.data.setdefault(DOMAIN, {}).setdefault("pending", {})
        # Photo cache: every photo the tablets get is a ready-made copy in the cache folder, made by a rescan.
        # index = {folder: {photo path: {"key": ..., "file": copy name}}}; the tablets' lists come from it.
        self.index: dict[str, dict[str, dict]] = {}
        self.cache_bytes = 0
        self.cache_files = 0
        self.direct_files = 0           # 0.10.0b4: photos served straight from their folder (no copy)
        self.cache_dir = os.path.join(tempfile.gettempdir(), "ha_local_screensaver_cache")   # replaced in async_load
        self._starter_done = False
        self.rescan = {"state": "Idle", "done": 0, "total": 0, "last": None}
        self._rescan_lock = asyncio.Lock()
        self._stop = threading.Event()               # set on unload so a running rescan stops
        self.migrated_alarm_panel: str | None = None
        self._legacy_alarm: str | None = None
        self.upgraded = False                        # True on the first start after updating to 0.4.0
        self.rename_ids = False                      # True on the first start after updating to 0.4.10
        self.made: set[str] = set()                  # unique IDs of the entities made this run
        self.checkin: dict[str, bool] = {}           # 0.8.0: {viewer key: check-in alerts on}
        self.offline: dict[str, int] = {}            # {viewer key: minutes without a check-in before the repair}
        self.seen_once: set[str] = set()             # Open mode: screensavers that have had a screen at least once
        self.started = dt_util.utcnow()
        self._offline_issue_text: str | None = ""
        self.logos: dict[str, dict] = {}             # {logo file name: {"file": cached copy, "sig": source stamp}}
        self.logo_files: list[str] = []              # images in /media/Screensaver Logos (the Logo source list)
        self.logo_errors: dict[str, str] = {}        # {logo file name: why it couldn't be used}
        self.image_files: list[str] = []             # images in /media/Screensaver Images (Message header/footer)
        self.sync_anchor: dict[str, int] = {}        # Photo sync: {screensaver key: ms when its slot 0 began}
        self.install: dict = dict(INSTALL_SETTINGS)  # nightly rescan on/off and time (whole install)
        self.unreadable: set[str] = set()            # photo folders the last rescan couldn't read
        self.mounts: list[tuple[str, str, str]] = []  # network storage under /media: (folder, source, type)
        self._nightly_unsub: Callable[[], None] | None = None
        self.fully: dict[str, dict] = {}             # {tablet id: matched Fully Kiosk device: id, name, ssl}
        self._pair_issue_text: str | None = ""        # "" = not checked yet this run (clears a leftover repair)
        # Message templates (0.5.0): {id: {"name", look fields...}}, shared by the whole install
        self.templates: dict[str, dict] = {}
        self._draft: dict = {}                       # the dashboard editor's unsaved template (see draft)
        self.draft_token = secrets.token_urlsafe(12)  # Template preview link (changes when HA restarts)
        self.previews: dict[str, dict] = {}          # Configure test links: {token: {"look", "name", "until"}}
        self.preview_on: dict | None = None          # {"key": screensaver, "until": utc}: its tablets show the draft
        self._preview_unsub: Callable[[], None] | None = None
        self.starter_copied: list[str] = []          # starter images copied once (a deleted one stays deleted)
        self.starter_templates: list[str] = []       # starter templates added once (by name)
        self.starter_looks: dict[str, dict] = {}     # 0.9.8: each starter template's look as it ships now
        self.starter_base: dict[str, dict] = {}      # 0.9.8: the shipped look each starter last matched (unedited = same)
        self.studio_access: dict[str, list[str]] = {}   # 0.9.11: {HA user id: ["area.level", …]}; admins always everything
        self.studio_made: list[str] = []             # 0.9.11: HA user ids made in the Studio's Users tab
        self.groups: dict[str, dict] = {}             # 0.10.0: permission groups (access.py)
        self.so_applied: dict[str, dict] = {}         # 0.10.0b4: Studio only changes made per person (studio_only.py)
        self._so_started = False
        self.activity_log: list[dict] = []           # 0.9.14: Management › Activity (newest first)
        self.identify: dict[str, tuple[str, float]] = {}  # 0.9.10: {tablet key: (name, until)} Identify on the screen
        self.starter_image_names: set[str] = set()   # the starter images that come with the integration
        self.exports: dict[str, dict] = {}           # Configure export download links: {token: {"data", "until"}}
        self.rename_ids_051 = False
        # Screensaver Editor (0.5.6): the screensaver it edits and the changes not saved yet (only what differs)
        self._ed_key = DEFAULT_KEY
        self._ed_edits: dict = {}
        self.studio = None                           # 0.9.0 Screensaver Studio (studio.Studio), set up in __init__
        self.screen_sizes: dict[str, dict] = {}      # 0.9.0: viewer -> {"w", "h", "dpr"} as each page reports it
        # ed_note (a property): e.g. unsaved changes thrown away by picking another screensaver; kept in hass.data so
        # 0.8.4's "Renamed X to Y" survives the reloads a rename makes
        self.ed_token = secrets.token_urlsafe(12)    # Screensaver preview link (changes when HA restarts)
        self.ed_show_samples = True                  # 0.9.15: Show on a screen includes the sample messages (the Studio sets it)
        self.ed_show: dict | None = None             # {"key", "until"}: that screensaver's tablets show the editor's draft
        self._ed_show_unsub: Callable[[], None] | None = None
        self.pair_form = {"code": "", "name": "", "screensaver": DEFAULT_KEY}   # dashboard pairing (0.5.7)
        self.pair_fails: list[float] = []
        self.pair_note = hass.data.get(DOMAIN, {}).pop("pair_note", "")   # result of the last dashboard pairing
        self.new_rooms: dict[str, str] = {}          # Add rooms from calendars: {slug: name} for the options
        self.t_new_name = ""                         # New template page (0.5.10): name, Start fresh / Copy, just made
        self.t_new_copy = False
        self.preview_cards = False                   # Preview cards: sample calendar + Room Controls on the preview page
        self.dash = {f: f not in DASH_OFF for f, _n, _i in DASH_SWITCHES}   # Dashboards device (0.6.0)
        self.accounts: dict = {}         # 0.7.0 logins: {"user"/"manager": {"id": HA user id}} (never passwords)
        self.pw_link: dict = {}          # the one-use Change password link
        self.pw_forms: dict = {}         # its open page's form key -> until
        self.kiosk_installed = False
        self.account_status: dict = {}
        self.ids_080 = False
        self.want_ids: dict = {}
        schedules.load(self, {})
        upkeep.load(self, {})            # 0.8.2 Device Upkeep         # 0.8.0: unique ID -> its entity ID in the ha_screensaver_ scheme
        self.admin_ids: set = set()      # 0.7.1: kept current by accounts.async_refresh
        self.user_names: dict = {}       # 0.8.1: user id -> name (who is editing), kept current the same way
        self.activity: dict = {}         # 0.8.1: entity id -> last change by a person (activity.py)
        self.last_by = ("", 0.0)
        self.online: dict[str, dict] = {}            # online calendars added here: {Remote Calendar entry id: {"name"}}
        self.trash: list[dict] = []                   # Trash (0.6.6): deleted pictures and photos, see files.py
        self.manage_link: dict = {}                   # the one-use Manage catalog link (token, until)
        self.manage_sessions: dict[str, float] = {}   # open Manage catalog pages (session -> last seen)
        self.dash_state = {"state": "Off", "error": ""}       # the built-in dashboard: Loaded / Off / Failed
        # Management picks (0.6.0): kept outside the manager so they survive the reload an option change makes
        self.m: dict = hass.data.setdefault(DOMAIN, {}).setdefault("manage", {
            "tablet": "", "request": "", "rename": "", "rename_to": "", "remove": "", "confirm": False,
            "alarm_mode": "", "note": "", "page": "", "at": None, "reload": ""})
        self.t_created = ""
        self.ed_new_copy = False                     # New screensaver start: Copy (True) or Start fresh
        self.created = hass.data.get(DOMAIN, {}).pop("created", "")   # name of the screensaver just made here
        self.ed_new_name = ""                        # New screensaver name (Add screensaver / Save as new screensaver)
        self.t_note = ""                             # 0.8.4: Message Templates: the last rename
        self.find: dict[tuple[str, str], str] = {}   # 0.8.4: Find header / footer image, Find logo: (key, field) -> text
        # Sample messages for the editor's previews: [{"text", "sub", "template"}] (0.5.7)
        self.samples: list[dict] = [{"text": "", "sub": "", "template": ""} for _ in range(SAMPLE_COUNT)]

    @property
    def ed_note(self) -> str:
        if s := STUDIO.get():
            return s.note
        return self.hass.data.get(DOMAIN, {}).get("ed_note", "")

    @ed_note.setter
    def ed_note(self, value: str) -> None:
        if s := STUDIO.get():
            s.note = value
            return
        self.hass.data.setdefault(DOMAIN, {})["ed_note"] = value

    # 0.9.5: inside a Studio template session, the Message Templates draft is the session's own
    @property
    def draft(self) -> dict:
        s = STUDIO.get()
        return s.tdraft if s and s.kind == "template" else self._draft

    @draft.setter
    def draft(self, value: dict) -> None:
        s = STUDIO.get()
        if s and s.kind == "template":
            s.tdraft = value
        else:
            self._draft = value

    # 0.9.0: inside a Screensaver Studio session, the editor's screensaver and draft are the session's own
    @property
    def ed_key(self) -> str:
        s = STUDIO.get()
        return s.key if s else self._ed_key

    @ed_key.setter
    def ed_key(self, value: str) -> None:
        if s := STUDIO.get():
            s.key = value
        else:
            self._ed_key = value

    @property
    def ed_edits(self) -> dict:
        s = STUDIO.get()
        return s.edits if s else self._ed_edits

    @ed_edits.setter
    def ed_edits(self, value: dict) -> None:
        if s := STUDIO.get():
            s.edits = value
        else:
            self._ed_edits = value

    # ---------------- setup ----------------
    @property
    def screensavers(self) -> dict[str, str]:
        return dict(self.entry.options.get(OPT_SCREENSAVERS, {}))

    @property
    def calendars(self) -> list[str]:
        return list(self.entry.options.get(OPT_CALENDARS, []))

    @property
    def photo_library(self) -> str:
        return clean_folder(self.entry.options.get(OPT_PHOTO_LIBRARY)) or DEFAULT_FOLDER

    @property
    def access(self) -> str:
        return ACCESS_PAIRING if self.entry.options.get(OPT_ACCESS) == ACCESS_PAIRING else ACCESS_OPEN

    @property
    def install_name(self) -> str:
        return (self.entry.options.get(OPT_INSTALL_NAME) or "").strip()

    def screen_keys(self) -> list[str]:
        return [DEFAULT_KEY, *self.screensavers]

    def device_name(self, key: str) -> str:
        if key == TEMPLATES_KEY:
            return f"Message Templates {self.install_name}".strip()
        if key == MANAGE_KEY:
            return f"Screensaver Management {self.install_name}".strip()
        if key == DASH_KEY:
            return f"Dashboard Management {self.install_name}".strip()
        if key == EDITOR_KEY:
            return f"Screensaver Editor {self.install_name}".strip()
        if key == DEFAULT_KEY:
            return f"Default Screensaver {self.install_name}".strip()
        if key.startswith(TABLET_PREFIX):
            rec = self.tablets.get(key[len(TABLET_PREFIX):], {})
            return f"Device {rec.get('name', key[len(TABLET_PREFIX):])}"
        return f"Screensaver {self.screensavers.get(key, key)}"

    def screen_label(self, key: str) -> str:
        """The screensaver's own name (Gallery 1), or 'Default' for the Default."""
        if key == EDITOR_KEY:
            key = self.ed_key
        return "Default" if key == DEFAULT_KEY else self.screensavers.get(key, key)

    async def async_load(self) -> None:
        data = await self._store.async_load() or {}
        self.default.update(data.get("default", {}))
        if data.get("schema", 1) < SCHEMA:
            self._migrate_from_03(data)
        else:
            self.screens = {k: v for k, v in data.get("screens", {}).items() if k in self.screensavers}
            self.known_calendars = list(data.get("known_calendars", []))
        for s in [self.default, *self.screens.values()]:      # 0.3.4 pickers: dropped, sliders start at 0
            for old in RETIRED_SETTINGS:
                s.pop(old, None)
        self._migrate_weather_card()
        for s in [self.default, *self.screens.values()]:      # 0.5.7: Message rotate tops out at 1 minute
            if isinstance(s.get("message_rotate"), (int, float)) and s["message_rotate"] > 60:
                s["message_rotate"] = 60
        self._migrate_message_board()
        self.install.update({k: v for k, v in data.get("install", {}).items() if k in INSTALL_SETTINGS})
        self.migrated_alarm_panel = self._migrate_alarm_setting()
        if data.get("layout", 1) < 3:
            self._migrate_layout()
        self.rename_ids = data.get("layout", 1) < 4           # 0.4.10: new names, new entity IDs (once)
        if data.get("layout", 1) < 5:
            self._migrate_header_colors(set(data.get("default", {})))
        self.templates = {k: v for k, v in data.get("templates", {}).items() if isinstance(v, dict) and v.get("name")}
        self.starter_copied = list(data.get("starter_copied", []))
        self.starter_templates = list(data.get("starter_templates", []))
        self.starter_base = {k: v for k, v in data.get("starter_base", {}).items() if isinstance(v, dict)}
        self.studio_access = {k: list(v) for k, v in data.get("studio_access", {}).items() if isinstance(v, list)}
        if not data.get("perms_0911"):                  # 0.9.11: 0.9.10's boxes become View / Save / New / Delete
            from .studio_devices import migrate_boxes  # noqa: PLC0415
            self.studio_access = migrate_boxes(self.studio_access)
        self.studio_made = [str(x) for x in data.get("studio_made", [])]
        access.load(self, data)                         # 0.10.0 permission groups
        studio_only.load(self, data)                    # 0.10.0b4: whose home page / sidebar the Studio changed
        self.activity_log = [x for x in data.get("activity_log", []) if isinstance(x, dict)][:300]
        if not data.get("perms_0912"):                  # 0.9.12: Catalog could upload before it had New: it keeps that
            for uid, p in self.studio_access.items():
                if "catalog.view" in p:
                    self.studio_access[uid] = list(dict.fromkeys([*p, "catalog.save", "catalog.new"]))
        self.preview_cards = bool(data.get("preview_cards", False))
        self.dash.update({k: bool(v) for k, v in data.get("dash", {}).items() if k in self.dash})
        for new in ("devices", "device_schedules"):        # 0.8.0: split from Screensavers and tablets
            if data.get("dash") and new not in data["dash"]:
                self.dash[new] = bool(data["dash"].get("screens", True))
        self.online = {k: dict(v) for k, v in data.get("online", {}).items() if isinstance(v, dict)}
        schedules.load(self, data)                      # 0.8.0 Device Schedules
        upkeep.load(self, data)                         # 0.8.2 Device Upkeep
        self.ids_080 = data.get("ids", 0) < 80          # 0.8.0: entity IDs move to the ha_screensaver_ scheme once
        self.accounts = {k: {"id": str(v["id"])} for k, v in data.get("accounts", {}).items()
                         if isinstance(v, dict) and v.get("id")}
        self.trash = [dict(r) for r in data.get("trash", []) if isinstance(r, dict) and r.get("id")]
        for i, smp in enumerate(data.get("samples", [])[:SAMPLE_COUNT]):
            if isinstance(smp, dict):
                self.samples[i].update({k: str(smp.get(k) or "") for k in ("text", "sub", "template")})
        self._migrate_diagonal()
        if data.get("layout", 1) < 8:
            self._migrate_corners()
        if data.get("layout", 1) < 9:
            self._migrate_slots()
        pick = self.hass.data.get(DOMAIN, {}).pop("editor_pick", None)   # a screensaver just added from the editor
        if pick in self.screensavers:
            self.ed_key = pick
        self.rename_ids_051 = bool(data) and data.get("layout", 1) < 6   # 0.5.1: header/footer IDs (once)
        await self._add_starter_templates()
        self.new_draft()
        self.offline = {k: v for k, v in data.get("offline", {}).items()}
        self.checkin = {k: bool(v) for k, v in data.get("checkin", {}).items()}
        for k, v in list(self.offline.items()):         # 0.8.0: 0 (never) becomes alerts off, 30 minutes kept
            if int(v) <= 0:
                self.checkin.setdefault(k, False)
                self.offline[k] = OFFLINE_DEFAULT
        self.seen_once = set(data.get("seen_once", []))
        self.pickers_085 = bool(data.get("pickers_085"))     # 0.8.5: per-screensaver image pickers turned off once
        self.follow_094 = bool(data.get("follow_094"))       # 0.9.4: per-screensaver footer switches turned off once
        if not data.get("colorbg_091"):
            self._migrate_color_bg()
        self._sync_calendars()
        self._opts_seen = copy.deepcopy(dict(self.entry.options))   # what the entities were made for (0.6.2)
        await self._load_tablets()
        if self.studio_access:                          # 0.10.0: each user's grid becomes their own group
            names = {u.id: u.name for u in await self.hass.auth.async_get_users()}
            access.migrate(self, names)
            self._save()
        for key in self.screensavers:
            self.screens.setdefault(key, {})
        await self.hass.async_add_executor_job(self._prepare_media)
        if self._starter_done:                              # 0.9.20: the Default moves from the top folder to General
            self.install["starter_folders"] = True
            if self.get(DEFAULT_KEY, "photo_folder") == DEFAULT_FOLDER:
                self.set(DEFAULT_KEY, "photo_folder", f"{DEFAULT_FOLDER}/{STARTER_GENERAL}")
            self._save()
        self._unsubs.append(async_track_time_interval(self.hass, self._check_showing, timedelta(seconds=5)))
        self._unsubs.append(async_track_time_interval(self.hass, self._weather_tick, timedelta(seconds=60)))
        self._unsubs.append(async_track_time_interval(self.hass, self._offline_tick, timedelta(seconds=60)))
        self._unsubs.append(async_track_time_interval(self.hass, self._refresh_online, timedelta(minutes=15)))
        self._unsubs.append(async_track_time_interval(self.hass, self._trash_tick, timedelta(hours=6)))
        self.hass.async_create_task(self._trash_tick())
        self._unsubs += accounts.async_listen(self)
        self.hass.async_create_task(accounts.async_refresh(self))
        self._schedule_nightly()
        if self.hass.state is CoreState.running:
            self.hass.async_create_task(self.async_check_weather())
            self.hass.async_create_task(accounts.async_check_kiosk(self))
            schedules.start(self)
            upkeep.start(self, restarted=False)          # an integration reload: no after-restart refresh
        else:
            self._unsubs.append(self.hass.bus.async_listen_once(
                EVENT_HOMEASSISTANT_STARTED, lambda _e: self.hass.async_create_task(self.async_check_weather())))
            self._unsubs.append(self.hass.bus.async_listen_once(
                EVENT_HOMEASSISTANT_STARTED, lambda _e: self.hass.async_create_task(accounts.async_check_kiosk(self))))
            self._unsubs.append(self.hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STARTED,
                                                                lambda _e: schedules.start(self)))
            self._unsubs.append(self.hass.bus.async_listen_once(
                EVENT_HOMEASSISTANT_STARTED, lambda _e: upkeep.start(self, restarted=True)))
        self._save()
        # Tablets can be served from the cache right away (even if the NAS isn't up yet), then the folders are
        # read once in the background, with a few retries if the photo folder isn't reachable yet.
        self.start_rescan(retries=True)

    def _migrate_from_03(self, data: dict) -> None:
        """0.3.x kept a full copy of every setting for a tablet with Custom settings on. Keep only the settings that
        differ from the Default; everything else goes back to following. Calendars picked in Configure are shown."""
        self.upgraded = True
        old_settings, custom = data.get("tablets", {}), data.get("custom", {})
        self.screens = {}
        default = dict(self.default)
        if "alarm_entity" in default:                       # 0.3.0 alarm pick (see _migrate_alarm_setting)
            default["show_alarm"] = bool(default["alarm_entity"])
        for slug in self.screensavers:
            own = dict(old_settings.get(slug, {})) if custom.get(slug) else {}
            if "alarm_entity" in own:
                self._legacy_alarm = self._legacy_alarm or own["alarm_entity"]
                own["show_alarm"] = bool(own.pop("alarm_entity"))
            self.screens[slug] = {k: v for k, v in own.items()
                                  if (k in DEFAULT_SETTINGS or k in OLD_WEATHER_SETTINGS or k in OLD_LAYOUT_SETTINGS)
                                  and k not in RETIRED_SETTINGS and default.get(k) != v}
        self.default["calendars_on"] = self.calendars
        self.known_calendars = self.calendars

    def _migrate_message_board(self) -> None:
        """0.4.9: "title | content" in one box becomes Message title + Message content (and the same for Message
        default); Background fill becomes Background style."""
        for own in [self.default, *self.screens.values()]:
            for title, content in (("message_text", "message_content"), ("board_default", "board_default_content")):
                if "|" in (own.get(title) or "") and not own.get(content):
                    parts = split_message(own[title])
                    own[title], own[content] = parts["text"], parts["sub"]
            if own.get("background") == "Solid color":           # 0.4.10 names
                own["background"] = "Color"
            if own.get("board_empty") == "Header and footer only":
                own["board_empty"] = "Color"
            fill = own.pop("board_fill", None)
            if fill is not None and "board_style" not in own:
                own["board_style"] = "Solid" if fill == "Solid" else "Radial"
        for own in self.screens.values():                   # same as the Default's now: follow it
            if own.get("board_style") == self.default.get("board_style", DEFAULT_SETTINGS["board_style"]):
                own.pop("board_style", None)

    async def _add_starter_templates(self) -> None:
        """0.5.1: the starter templates ("Holiday - Halloween", "Event - Wedding", "Venue - Logo"...), each added once.
        A template with that name already there is left alone, and one removed later isn't added again."""
        def read() -> list[dict]:
            try:
                with open(os.path.join(os.path.dirname(__file__), STARTER_TEMPLATES), encoding="utf-8") as f:
                    return json.load(f)
            except (OSError, ValueError) as err:
                _LOGGER.warning("Could not read the starter templates: %s", err)
                return []
        done = set(self.starter_templates)
        shipped = await self.hass.async_add_executor_job(read)
        for t in shipped:
            name = t.get("name")
            if (tid := self.template_id(name)) and name in done:
                # settings added in a later version (0.5.2: Card look, Message height): fill in what's missing
                for f in LOOK_FIELDS:
                    if f not in self.templates[tid] and f in t:
                        self.templates[tid][f] = t[f]
            if not name or name in done:
                continue
            done.add(name)
            if self.template_id(name):
                continue
            self.templates[uuid.uuid4().hex[:8]] = {"name": name, **{
                f: t.get(f, DEFAULT_SETTINGS[f]) for f in LOOK_FIELDS}}
        self.starter_templates = sorted(done)
        # 0.9.8: starters can be changed (Configure option). One not changed since it last matched what shipped takes
        # a newer shipped look by itself; a changed one keeps yours (Reset to original takes the new one).
        self.starter_looks = {t["name"]: {f: t.get(f, DEFAULT_SETTINGS[f]) for f in LOOK_FIELDS}
                              for t in shipped if t.get("name")}
        for name, ship in self.starter_looks.items():
            tid = self.template_id(name)
            if not tid:
                continue
            cur = {f: self.templates[tid].get(f, DEFAULT_SETTINGS[f]) for f in LOOK_FIELDS}
            base = self.starter_base.get(name)
            if base is None:                                # first time: matching what ships = not changed; {} = changed
                base = ship if cur == ship else {}         # (a different look we can't trace: never replaced)
            if base and cur == base and base != ship:
                self.templates[tid].update(ship)
                base = ship
            self.starter_base[name] = base

    def _migrate_header_colors(self, stored_default: set[str]) -> None:
        """0.5.0 draws header/footer images in the Message header/footer color (gold). Images picked before keep
        their own colors (the color is turned off where one is set)."""
        for own in [self.default, *self.screens.values()]:
            for which in ("header", "footer"):
                had = f"{which}_color" in (stored_default if own is self.default else own)
                if own.get(f"{which}_file") and not had:
                    own[f"{which}_color"] = ""

    def _migrate_weather_card(self) -> None:
        """0.4.2: Weather visible + Weather current only become one Weather card select. A screensaver keeps its own
        value only if it differs from the Default's."""
        def card(show, current_only) -> str:
            return "Off" if not show else ("Current" if current_only else "Current and forecast")
        d = self.default
        d_show, d_cur = d.get("show_weather", True), d.get("weather_current_only", False)
        if any(k in d for k in OLD_WEATHER_SETTINGS):
            d["weather_card"] = card(d_show, d_cur)
        for own in self.screens.values():
            if any(k in own for k in OLD_WEATHER_SETTINGS):
                own["weather_card"] = card(own.get("show_weather", d_show), own.get("weather_current_only", d_cur))
            for k in OLD_WEATHER_SETTINGS:
                own.pop(k, None)
            if own.get("weather_card") == d.get("weather_card", DEFAULT_SETTINGS["weather_card"]):
                own.pop("weather_card", None)
        for k in OLD_WEATHER_SETTINGS:
            d.pop(k, None)

    def _migrate_corners(self) -> None:
        """0.6.7: Bottom corner (the photo side's corner) and Bottom of cards (the card side's) become fixed screen
        corners, Bottom left / Bottom right, worked out from each screensaver's own card side, so screens look the
        same. A screensaver following the Default but on the other card side gets its own value if it differs."""
        fields = ("logo_position", "alarm_position", "controls_position")

        def fix(val, side):
            photo, cards = (BOTTOM_LEFT, BOTTOM_RIGHT) if side != "Left" else (BOTTOM_RIGHT, BOTTOM_LEFT)
            return {BOTTOM_CORNER: photo, BOTTOM_OF_CARDS: cards}.get(val, val)
        d_side = self.default.get("card_side", DEFAULT_SETTINGS["card_side"])
        d_old = {f: self.default.get(f, DEFAULT_SETTINGS[f]) for f in fields}
        d_new = {f: fix(v, d_side) for f, v in d_old.items()}
        for f in fields:
            if f in self.default:
                self.default[f] = d_new[f]
        for own in self.screens.values():
            side = own.get("card_side", d_side)
            for f in fields:
                old = own.get(f, d_old[f])
                new = fix(old, side)
                if f in own or new != d_new[f]:
                    own[f] = new
        for f in fields:
            if f in self.ed_edits:
                self.ed_edits[f] = fix(self.ed_edits[f], self.effective(self.ed_key).get("card_side", d_side))

    def _migrate_slots(self) -> None:
        """0.6.8: positions become Card 1-5 and Bottom left / right 1-3 (numbered from the corner), worked out so
        each screen looks the same. A screensaver following the Default gets its own value only where it differs."""
        fields = {i: f"{i}_position" for i in TIE_ORDER}

        def pos_of(s: dict) -> dict:
            return {i: s.get(f, DEFAULT_SETTINGS[f]) for i, f in fields.items()}
        d_side = self.default.get("card_side", DEFAULT_SETTINGS["card_side"])
        d_old = pos_of(self.default)
        d_new = layout.tidy(d_old, d_side)
        for i, f in fields.items():
            if f in self.default or d_new[i] != DEFAULT_SETTINGS[f]:
                self.default[f] = d_new[i]
        for own in self.screens.values():
            new = layout.tidy({**d_old, **{i: own[f] for i, f in fields.items() if f in own}},
                              own.get("card_side", d_side))
            for i, f in fields.items():
                if f in own or new[i] != d_new[i]:
                    own[f] = new[i]
        if any(f in self.ed_edits for f in fields.values()):
            eff = self.effective(self.ed_key)
            new = layout.tidy({**pos_of(eff), **{i: self.ed_edits[f] for i, f in fields.items()
                                                 if f in self.ed_edits}}, eff.get("card_side", d_side))
            for i, f in fields.items():
                if f in self.ed_edits:
                    self.ed_edits[f] = new[i]

    def positions(self, key: str) -> dict:
        """item -> position for a screensaver (the editor: with its unsaved changes)."""
        s = self.effective(key)
        return {i: s.get(f"{i}_position", DEFAULT_SETTINGS[f"{i}_position"]) for i in TIE_ORDER}

    def free_card(self, key: str) -> str:
        """The first empty Card slot (Card 5 if all are taken)."""
        used = set(self.positions(key).values())
        return next((n for n in CARD_NUMBERS if n not in used), CARD_NUMBERS[-1])

    @callback
    def set_slot(self, key: str, slot: str, item: str | None) -> None:
        """Card layout: put an item in a slot (Card 2, Bottom left 1). Whatever was in the slot comes off the
        screen, and the item leaves its old place (one place each). item None: empty the slot."""
        hidden_alarm = False
        for other, val in self.positions(key).items():
            if val == slot and other != item:
                self.set(key, f"{other}_position", NOT_SHOWN)
                hidden_alarm = other == "alarm" and not self.alarm_panel
        if item:
            self.set(key, f"{item}_position", slot)
        if hidden_alarm:      # no alarm panel yet: keep the alarm's place for later, in the next free corner spot
            used = set(self.positions(key).values())
            side = layout.corner(slot)[0] or "left"
            spots = sorted(CORNER_SPOTS, key=lambda p: (layout.corner(p)[0] != side, layout.corner(p)[1]))
            self.set(key, "alarm_position", next((p for p in spots if p not in used), NOT_SHOWN))

    def _migrate_layout(self) -> None:
        """0.4.5: the visible switches, Card order and the Card stack / Bottom corner pickers become one position pick
        list per item (Not shown, its special place, or 1-7). A screensaver keeps only what differs from the Default."""
        old_defaults = {"show_clock": True, "clock_position": "Over photo", "show_calendar": True,
                        "card_order": "Weather on top", "show_alarm": True, "alarm_position": "Bottom corner",
                        "controls_visible": False, "controls_position": "Bottom corner",
                        "weather_card": "Current and forecast"}
        old_keys = set(old_defaults)

        def convert(s: dict) -> dict:
            weather_first = s["card_order"] != "Calendar on top"
            return {
                "clock_position": NOT_SHOWN if not s["show_clock"] else
                OVER_PHOTO if s["clock_position"] == "Over photo" else "1",
                "weather_position": NOT_SHOWN if s["weather_card"] == "Off" else ("1" if weather_first else "2"),
                "calendar_position": NOT_SHOWN if not s["show_calendar"] else ("2" if weather_first else "1"),
                "weather_card": "Current and forecast" if s["weather_card"] == "Off" else s["weather_card"],
                "alarm_position": NOT_SHOWN if not s["show_alarm"] else
                BOTTOM_CORNER if s["alarm_position"] != "Card stack" else "7",
                "controls_position": NOT_SHOWN if not s["controls_visible"] else
                BOTTOM_CORNER if s["controls_position"] != "Card stack" else "7",
            }
        d_old = {**old_defaults, **{k: v for k, v in self.default.items() if k in old_keys}}
        new_default = convert(d_old)
        for slug, own in self.screens.items():
            if not any(k in own for k in old_keys):
                continue
            eff = {**d_old, **{k: v for k, v in own.items() if k in old_keys}}
            new = convert(eff)
            for k in old_keys:
                own.pop(k, None)
            own.update({k: v for k, v in new.items() if v != new_default[k]})
        for k in old_keys:
            self.default.pop(k, None)
        self.default.update(new_default)

    def _sync_calendars(self) -> None:
        """Calendars added in Configure start on for the Default only while it shows none yet (a venue adding 30
        room calendars doesn't put them all on the Default); a removed one drops out everywhere. Lists keep their
        order (it sets the colors on each screen)."""
        cals = self.calendars
        added = [c for c in cals if c not in self.known_calendars]
        own_default = [c for c in self.default.get("calendars_on", []) if c in cals]
        self.default["calendars_on"] = own_default or [c for c in cals if c in added]
        for own in self.screens.values():
            if "calendars_on" in own:
                own["calendars_on"] = [c for c in own["calendars_on"] if c in cals]
        self.known_calendars = cals

    async def _load_tablets(self) -> None:
        raw = (await self._pair_store.async_load()) or {}
        if raw.get("schema") == SCHEMA:
            self.tablets = dict(raw.get("tablets", {}))
        else:   # 0.3.x: pairing was per screensaver ({slug: {...}}) with the cookie hals_<slug>
            self.tablets = {}
            for slug, rec in raw.items():
                if not isinstance(rec, dict) or "hash" not in rec:
                    continue
                self.tablets[slug] = {
                    "name": self.screensavers.get(slug, slug), "screensaver": slug if slug in self.screensavers
                    else DEFAULT_KEY, "cookie": COOKIE_PREFIX + slug, "hash": rec["hash"],
                    "paired_at": rec.get("paired_at"), "ip": rec.get("ip")}
            self._save_pairing()
        for rec in self.tablets.values():
            if rec.get("screensaver") not in self.screen_keys():
                rec["screensaver"] = DEFAULT_KEY

    async def async_unload(self) -> None:
        self._stop.set()
        if self._nightly_unsub:
            self._nightly_unsub()
            self._nightly_unsub = None
        for unsub in self._unsubs:
            unsub()
        self._unsubs.clear()
        # Write now instead of waiting for the delayed save, so a reload or restart never loses a change
        await self._store.async_save(self._settings_data())
        await self._pair_store.async_save(self._pairing_data())

    def _media_root(self) -> str | None:
        dirs = self.hass.config.media_dirs or {}
        return dirs.get("local") or next(iter(dirs.values()), None)

    def _prepare_media(self) -> None:
        """Create the default photo folder with a sample photo, find the cache, and list the folders."""
        old_tmp_cache = os.path.join(tempfile.gettempdir(), "ha_local_screensaver_cache")   # used before 0.3.2
        if os.path.isdir(old_tmp_cache):
            shutil.rmtree(old_tmp_cache, ignore_errors=True)
        root = self._media_root()
        # 0.9.17: the copies live in /config/.cache, which Home Assistant backups leave out (they can be remade);
        # the old cache in the media folder (backed up with Media) is moved there, so screens keep showing photos
        # while the new copies are made
        self.cache_dir = self.hass.config.path(".cache", "ha_local_screensaver")
        if root and os.path.isdir(old := os.path.join(root, CACHE_FOLDER)):
            self._move_old_cache(old)
        self._load_index()
        if not root:
            return
        self.mounts = self._read_mounts(root)
        try:
            os.makedirs(os.path.join(root, LOGO_FOLDER), exist_ok=True)
        except OSError as err:
            _LOGGER.warning("Could not create %s: %s", LOGO_FOLDER, err)
        try:
            os.makedirs(os.path.join(root, IMAGES_FOLDER), exist_ok=True)
        except OSError as err:
            _LOGGER.warning("Could not create %s: %s", IMAGES_FOLDER, err)
        self._migrate_logo_paths(root)
        self._copy_starter_images(root)
        self.logo_files = self._scan_logos(root)
        self.image_files = self._scan_logos(root, IMAGES_FOLDER)
        default_dir = os.path.join(root, DEFAULT_FOLDER)
        if self.photo_library == DEFAULT_FOLDER and not os.path.isdir(default_dir):
            try:
                os.makedirs(os.path.join(default_dir, STARTER_GENERAL), exist_ok=True)
                demo = os.path.join(os.path.dirname(__file__), "demo", "welcome.jpg")
                if os.path.isfile(demo):
                    shutil.copy(demo, os.path.join(default_dir, STARTER_GENERAL, "welcome.jpg"))
            except OSError as err:
                _LOGGER.warning("Could not create %s: %s", default_dir, err)
        self._starter_done = self._make_starter_folders(root)
        self.folders = self._scan_folders(root)

    def _make_starter_folders(self, root: str) -> bool:
        """Executor, 0.9.20: the default library gets General, Seasonal/<season> and Screensavers, once (a folder
        deleted later isn't made again). Photos loose in the library's top folder move into General, so screensavers
        on General keep them. Only /media/Screensaver; nothing else is ever touched. True = done just now."""
        if self.install.get("starter_folders") or self.photo_library != DEFAULT_FOLDER:
            return False
        base = os.path.join(root, DEFAULT_FOLDER)
        try:
            for sub in STARTER_FOLDERS:
                os.makedirs(os.path.join(base, sub), exist_ok=True)
            general = os.path.join(base, STARTER_GENERAL)
            for name in sorted(os.listdir(base)):
                src = os.path.join(base, name)
                if name.startswith(".") or not os.path.isfile(src) or not name.lower().endswith(PHOTO_EXTENSIONS):
                    continue
                stem, ext = os.path.splitext(name)
                dest, n = os.path.join(general, name), 2
                while os.path.exists(dest):
                    dest, n = os.path.join(general, f"{stem} ({n}){ext}"), n + 1
                shutil.move(src, dest)
        except OSError as err:
            _LOGGER.warning("Could not make the starter photo folders: %s", err)
            return False
        return True

    def _copy_starter_images(self, root: str) -> None:
        """Executor: put the starter headers/footers ("Category - Name.svg") in the Images folder, each once. A file
        already there is never overwritten, and one deleted later isn't copied again."""
        src_dir = os.path.join(os.path.dirname(__file__), STARTER_IMAGES)
        done = set(self.starter_copied)
        try:
            names = sorted(n for n in os.listdir(src_dir) if n.endswith(".svg"))
        except OSError:
            return
        self.starter_image_names = set(names)
        for name in names:
            if name in done:
                continue
            dest = os.path.join(root, IMAGES_FOLDER, name)
            try:
                if not os.path.exists(dest):
                    shutil.copyfile(os.path.join(src_dir, name), dest)
            except OSError as err:
                _LOGGER.warning("Could not copy the starter image %s: %s", name, err)
                continue
            done.add(name)
        self.starter_copied = sorted(done)

    @staticmethod
    def _scan_logos(root: str, folder: str = LOGO_FOLDER) -> list[str]:
        """The images in the Logos folder (or the Images folder for the message header and footer)."""
        try:
            with os.scandir(os.path.join(root, folder)) as it:
                names = [e.name for e in it if e.is_file() and not e.name.startswith(".")
                         and e.name.lower().endswith(LOGO_EXTENSIONS)]
        except OSError:
            return []
        return sorted(names, key=str.lower)

    def _migrate_logo_paths(self, root: str) -> None:
        """0.4.5 kept a path under /media; 0.4.6 picks a file in the Logos folder. Copy it there (a file already
        there with that name is kept) and keep just the file name."""
        for own in [self.default, *self.screens.values()]:
            old = own.get("logo_file") or ""
            if "/" not in old:
                continue
            name = os.path.basename(old)
            dest = os.path.join(root, LOGO_FOLDER, name)
            src = self._folder_path(old)
            try:
                if src and os.path.isfile(src) and not os.path.exists(dest):
                    shutil.copyfile(src, dest)
            except OSError as err:
                _LOGGER.warning("Could not copy the logo %s into %s: %s", old, LOGO_FOLDER, err)
            own["logo_file"] = name

    def _scan_folders(self, root: str) -> list[str]:
        """The Photo folder choices: the photo library and its subfolders (2 levels), never the rest of /media."""
        lib = self.photo_library
        base = self._folder_path(lib)
        found: list[str] = [lib]
        if not base or not os.path.isdir(base):
            return found
        for cur, dirs, _files in os.walk(base):
            depth = os.path.relpath(cur, base).count(os.sep) if cur != base else -1
            dirs[:] = sorted((d for d in dirs if not d.startswith((".", "@", "#")) and d not in (CACHE_FOLDER, LOGO_FOLDER)),
                             key=str.lower)
            if cur != base and os.path.relpath(cur, base) != OWN_FOLDERS:   # Screensavers/ itself isn't a choice
                found.append(os.path.relpath(cur, root).replace(os.sep, "/"))
            if depth >= 1:
                dirs[:] = []
        return found

    @staticmethod
    def _read_mounts(root: str) -> list[tuple[str, str, str]]:
        """Network storage mounted inside the media folder (Settings > System > Storage), longest path first."""
        out = []
        real_root = os.path.realpath(root)
        try:
            with open("/proc/mounts", encoding="utf-8") as f:
                lines = f.read().splitlines()
        except OSError:
            return out
        for line in lines:
            parts = line.split()
            if len(parts) < 3 or parts[2] not in NETWORK_FS:
                continue
            src, mnt = _unescape_mount(parts[0]), _unescape_mount(parts[1])
            rel = os.path.relpath(mnt, real_root)
            if rel == "." or rel.startswith(".."):
                continue
            out.append((rel.replace(os.sep, "/"), src, parts[2]))
        return sorted(out, key=lambda m: -len(m[0]))

    def photo_share(self, folder: str, host: str | None) -> dict:
        """Where to copy photos for a folder: the NAS share if the folder is on network storage, otherwise HA's
        media share (Samba add-on)."""
        folder = folder or ""
        for mnt, src, fstype in self.mounts:
            if folder == mnt or folder.startswith(mnt + "/"):
                rest = folder[len(mnt):].strip("/")
                if fstype.startswith("nfs"):
                    server, _, export = src.partition(":")
                    path = "/".join(p for p in (export.strip("/"), rest) if p)
                    return {"windows": None, "mac": f"nfs://{server}/{path}", "ha_path": f"/media/{folder}",
                            "nas": f"{server}:/{path}", "on_nas": True}
                server_share = src.lstrip("/").strip("/")
                path = "/".join(p for p in (server_share, rest) if p)
                return {"windows": "\\\\" + path.replace("/", "\\"), "mac": f"smb://{path}",
                        "ha_path": f"/media/{folder}", "nas": None, "on_nas": True}
        if not host:
            return {"windows": None, "mac": None, "ha_path": f"/media/{folder}", "nas": None, "on_nas": False}
        path = "/".join(p for p in ("media", folder) if p)
        return {"windows": "\\\\" + host + "\\" + path.replace("/", "\\"), "mac": f"smb://{host}/{path}",
                "ha_path": f"/media/{folder}", "nas": None, "on_nas": False}

    def folders_in_use(self) -> list[str]:
        """Photo folders shown by the Default or any screensaver."""
        return sorted({f for k in self.screen_keys() if (f := self.get(k, "photo_folder"))})

    # ---------------- listeners ----------------
    @callback
    def async_add_listener(self, key: str, cb: Callable[[], None]) -> Callable[[], None]:
        self._listeners.setdefault(key, []).append(cb)
        return lambda: self._listeners[key].remove(cb)

    @callback
    def async_add_override_listener(self, cb: Callable[[], None]) -> Callable[[], None]:
        """Called whenever a screensaver's changed settings change (reset buttons come and go)."""
        self._override_listeners.append(cb)
        return lambda: self._override_listeners.remove(cb)

    @callback
    def _notify_all(self) -> None:
        for cbs in list(self._listeners.values()):
            for cb in list(cbs):
                cb()

    @callback
    def _notify(self, key: str) -> None:
        if key in (EDITOR_KEY, TEMPLATES_KEY) and STUDIO.get():
            return              # a Studio session's draft: the dashboard's editor entities don't show it
        for cb in list(self._listeners.get(key, [])):
            cb()
        if key != MANAGE_KEY:                           # the Management device shows install-wide state
            for cb in list(self._listeners.get(MANAGE_KEY, [])):
                cb()

    # ---------------- settings ----------------
    def effective(self, key: str) -> dict:
        """The settings a screensaver shows: the Default's, with its own changes on top. (The Message templates
        device: its draft.)"""
        if key == EDITOR_KEY:                    # the Screensaver Editor: the screensaver it edits, with its changes
            out = {**self.effective(self.ed_key), **self.ed_edits}
            if STUDIO.get() and out.get("message_template") in self.templates:
                out.update({f: v for f, v in self.template_look(out["message_template"]).items()
                            if f != "card_look"})   # 0.9.2: the Studio shows the template's look (0.9.3: not the
                #                                     card look, which is also the cards' look over photos)
            return out
        merged = {**DEFAULT_SETTINGS, **self.default}
        if key == TEMPLATES_KEY:
            return {**merged, **self.draft}
        if key == DEFAULT_KEY:
            return merged
        for field in NOT_FOLLOWED:
            merged[field] = DEFAULT_SETTINGS[field]
        merged.update(self.screens.get(key, {}))
        return merged

    def get(self, key: str, field: str):
        return self.effective(key).get(field, DEFAULT_SETTINGS[field])

    def overrides(self, key: str) -> dict:
        return {} if key == DEFAULT_KEY else dict(self.screens.get(key, {}))

    def shown_overrides(self, key: str) -> list[str]:
        """Changed settings that have an entity right now (the alarm ones only while an alarm panel is set)."""
        hidden = () if self.alarm_panel else ("alarm_position",)
        return [f for f in self.overrides(key) if f in SETTING_NAMES and f not in hidden]

    @callback
    def set(self, key: str, field: str, value) -> None:
        if key == EDITOR_KEY:
            self._editor_set(field, value)
            return
        if key == TEMPLATES_KEY:                 # the dashboard editor's draft: nothing shows until Save
            self.draft[field] = value
            self._notify(TEMPLATES_KEY)
            if field in ("header_file", "footer_file"):
                self._refresh_images()
            return
        if field == "message_template" and key != EDITOR_KEY and self.get(key, "message_template_base"):
            self.set(key, "message_template_base", "")    # 0.9.2: picking a template ends "modified from"
        if key == DEFAULT_KEY:
            self.default[field] = value
        else:
            own = self.screens.setdefault(key, {})
            follows = DEFAULT_SETTINGS[field] if field in NOT_FOLLOWED else self.effective(DEFAULT_KEY)[field]
            if value == follows or (field in NOT_FOLLOWED and not value):
                own.pop(field, None)              # same as what it follows: keep following
            else:
                own[field] = value
        if field in ("message_text", "message_content") and not value and not (
                self._own(key).get("message_text") or self._own(key).get("message_content")):
            self._own(key).pop("message_ends", None) if key != DEFAULT_KEY else self.default.update(message_ends="")
        self._changed(field)
        if field in ("logo_file", "logo_position") and self.get(key, "logo_file"):
            self.hass.async_create_task(self.async_update_logo(self.get(key, "logo_file")))
        if field in ("background", "header_file", "footer_file", "message_template"):
            self._refresh_images()
        if field == "photo_folder" and value and value not in self.index:
            self.start_rescan([value])           # a folder no screensaver used before: make its copies now

    @callback
    def set_calendar(self, key: str, calendar: str, on: bool) -> None:
        """Calendar add / remove: added ones go at the end (the next color), only calendars from the pool."""
        shown = [c for c in self.get(key, "calendars_on") or [] if c != calendar] + ([calendar] if on else [])
        self.set(key, "calendars_on", [c for c in shown if c in self.calendars])

    def calendar_label(self, cal: str) -> str:
        st = self.hass.states.get(cal)
        return (st.attributes.get("friendly_name") if st else None) or cal.split(".", 1)[-1].replace("_", " ").title()

    def calendar_labels(self, cals: list[str]) -> dict[str, str]:
        """Pick list label -> calendar (the entity ID added when two calendars share a name)."""
        names = [self.calendar_label(c) for c in cals]
        return {(n if names.count(n) == 1 else f"{n} ({c})"): c for n, c in zip(names, cals)}

    @callback
    def add_rooms(self, cals: list[str]) -> tuple[list[str], list[str]]:
        """Configure > Add rooms from calendars: one screensaver per calendar, named after it, showing just that
        calendar in Now and next. Returns (added names, skipped names); the caller saves the options (reload)."""
        added, skipped, new = [], [], {}
        taken = set(self.screensavers)
        for cal in cals:
            name = self.calendar_label(cal)[:NEW_NAME_MAX].strip()
            slug = slugify(name)
            if not slug or slug == DEFAULT_KEY or slug in taken:
                skipped.append(name)
                continue
            taken.add(slug)
            new[slug] = name
            self.screens[slug] = {"calendars_on": [cal], "calendar_style": "Now and next",
                                  **({} if self.get(DEFAULT_KEY, "calendar_position") != NOT_SHOWN
                                     else {"calendar_position": self.free_card(DEFAULT_KEY)})}
            added.append(name)
        self.known_calendars = sorted(set(self.known_calendars) | set(cals))   # not new: stay off the Default
        self._save()
        self.new_rooms = new
        return added, skipped

    @callback
    def reset(self, key: str, field: str | None = None) -> None:
        """Make one setting (or all of them) follow the Default again."""
        own = self.screens.get(key)
        if key == DEFAULT_KEY or own is None:
            return
        if field is None:
            for f in [f for f in own if f not in NO_RESET_BUTTON]:   # messages stay: they're cleared, not reset
                own.pop(f)
        else:
            own.pop(field, None)
        self._changed(field)

    @callback
    def _changed(self, field: str | None) -> None:
        self._save()
        self._notify_all()
        for cb in list(self._override_listeners):
            cb()
        if field in (None, "weather_entity", "weather_position", "clock_weather"):
            self.hass.async_create_task(self.async_check_weather())
        if field in (None, "photo_folder"):
            self.check_folders()

    # ---------------- install-wide settings (nightly rescan) ----------------
    @callback
    def set_install(self, field: str, value) -> None:
        self.install[field] = value
        self._save()
        self._schedule_nightly()
        self._notify(DEFAULT_KEY)

    @callback
    def _schedule_nightly(self) -> None:
        if self._nightly_unsub:
            self._nightly_unsub()
            self._nightly_unsub = None
        if not self.install.get("nightly_rescan"):
            return
        try:
            hour, minute = (int(x) for x in str(self.install.get("nightly_rescan_time", "03:00")).split(":")[:2])
        except ValueError:
            hour, minute = 3, 0
        self._nightly_unsub = async_track_time_change(self.hass, self._nightly, hour=hour, minute=minute, second=0)

    @callback
    def _nightly(self, _now=None) -> None:
        self.start_rescan()

    @callback
    def remove_screensaver_data(self, slug: str) -> None:
        if self.ed_key == slug:
            self.ed_key, self.ed_edits = DEFAULT_KEY, {}
        self.screens.pop(slug, None)
        self.status.pop(slug, None)
        self.counters.pop(slug, None)
        moved = False
        for rec in self.tablets.values():
            if rec.get("screensaver") == slug:
                rec["screensaver"] = DEFAULT_KEY          # its tablets show the Default until you pick another
                moved = True
        self._save()
        if moved:
            self._save_pairing()

    @callback
    def _save(self) -> None:
        self._store.async_delay_save(self._settings_data, 1)
        if self._so_started:                              # 0.10.0b4: groups may have changed who is Studio only
            studio_only.schedule(self)

    @callback
    def _save_quiet(self) -> None:
        """Save without re-checking Studio only (used by the Studio only check itself)."""
        self._store.async_delay_save(self._settings_data, 1)

    def _settings_data(self) -> dict:
        return {"schema": SCHEMA, "layout": LAYOUT, "default": self.default, "screens": self.screens,
                "known_calendars": self.known_calendars, "install": self.install, "offline": self.offline,
                "checkin": self.checkin,
                "seen_once": sorted(self.seen_once), "templates": self.templates,
                "starter_copied": self.starter_copied, "starter_templates": self.starter_templates,
                "starter_base": self.starter_base, "studio_access": self.studio_access,
                "perms_0911": True, "perms_0912": True, "studio_made": self.studio_made,
                "activity_log": self.activity_log,
                "samples": self.samples, "preview_cards": self.preview_cards,
                "dash": self.dash, "online": self.online, "trash": self.trash, "accounts": self.accounts,
                "ids": 0 if self.ids_080 else 80, "pickers_085": True, "colorbg_091": True,
                "follow_094": True, **schedules.save_data(self), **upkeep.save_data(self),
                **access.save_data(self), **studio_only.save_data(self)}

    def _migrate_alarm_setting(self) -> str | None:
        """0.3.0 kept an 'alarm_entity' per device. 0.3.1 has one panel in Configure plus a Show alarm switch.
        Turns each device's old pick into Show alarm on/off and returns the panel to move into Configure."""
        found = None
        dicts = [self.default] + list(self.screens.values())
        for d in dicts:
            if d.get("alarm_entity") and not found:
                found = d["alarm_entity"]
        found = found or self._legacy_alarm
        moved = False
        for d in dicts:
            if "alarm_entity" in d:
                d["show_alarm"] = bool(d.pop("alarm_entity"))
                moved = True
        if moved:
            self._save()
        return found

    # ---------------- Trash (0.6.6) ----------------
    async def _trash_tick(self, _now=None) -> None:
        """Anything in Trash longer than Trash keep days is deleted for good."""
        from . import files  # noqa: PLC0415
        if self.trash:
            await files.async_purge(self, older_than_days=int(self.install.get("trash_keep_days", 30)))

    @callback
    def _notify_manage(self) -> None:
        self._notify(MANAGE_KEY)

    # ---------------- online calendars (0.6.5) ----------------
    def online_calendars(self) -> dict[str, str]:
        """{Remote Calendar entry id: its calendar entity (or "")} for the online calendars added here that still
        exist (one deleted in Settings drops out)."""
        ent_reg = er.async_get(self.hass)
        out = {}
        for entry_id in list(self.online):
            if self.hass.config_entries.async_get_entry(entry_id) is None:
                continue
            out[entry_id] = next((e.entity_id for e in er.async_entries_for_config_entry(ent_reg, entry_id)
                                  if e.domain == "calendar"), "")
        return out

    @callback
    def _refresh_online(self, _now=None) -> None:
        """Remote Calendar reads a link once a day on its own; the online calendars added here are read every 15
        minutes so a change in Google Calendar shows up soon."""
        ids = [e for e in self.online_calendars().values() if e]
        if ids and self.hass.services.has_service("homeassistant", "update_entity"):
            self.hass.async_create_task(self.hass.services.async_call(
                "homeassistant", "update_entity", {"entity_id": ids}, blocking=False))

    # ---------------- option changes without a restart (0.6.2) ----------------
    def _live_change(self, old: dict, new: dict) -> bool:
        """True when every changed option can be applied without remaking entities or devices."""
        for k in set(old) | set(new):
            a, b = old.get(k), new.get(k)
            if a == b:
                continue
            if k in (OPT_CALENDARS, OPT_ALARM_ICONS, OPT_PHOTO_LIBRARY, OPT_PHOTO_SIZE, OPT_DASHBOARD_PAIRING,
                     OPT_EDIT_STARTERS):
                continue
            if k == OPT_ALARM_PANEL and a and b:            # one panel to another (none <-> panel adds settings)
                continue
            if k == OPT_SCREENSAVERS and set(a or {}) == set(b or {}):   # renamed only
                continue
            return False
        return True

    async def async_apply_options(self) -> bool:
        """Called when the options change (Configure or the Management tab). Applies what it can right away and
        returns True; returns False when the integration has to reload (new or removed devices or entities)."""
        old, new = self._opts_seen, copy.deepcopy(dict(self.entry.options))
        if not self._live_change(old, new):
            return False
        self._opts_seen = new
        if old.get(OPT_CALENDARS) != new.get(OPT_CALENDARS):
            self._sync_calendars()
            self._save()
        if old.get(OPT_SCREENSAVERS) != new.get(OPT_SCREENSAVERS):
            for slug, name in (new.get(OPT_SCREENSAVERS) or {}).items():
                if (old.get(OPT_SCREENSAVERS) or {}).get(slug) != name:
                    self._rename_device(slug, (old.get(OPT_SCREENSAVERS) or {}).get(slug, slug))
        if (old.get(OPT_PHOTO_LIBRARY) != new.get(OPT_PHOTO_LIBRARY)
                or old.get(OPT_PHOTO_SIZE) != new.get(OPT_PHOTO_SIZE)):
            self.start_rescan()                             # new folder list / copies made at the new size
        self._notify_all()
        for cb in list(self._override_listeners):
            cb()
        return True

    @callback
    def _rename_device(self, slug: str, old_name: str) -> None:
        """Rename screensaver: its device takes the new name and its entity IDs follow it
        (select.ha_screensaver_screensaver_hall_background -> ..._screensaver_main_hall_background)."""
        dev_reg = dr.async_get(self.hass)
        device = dev_reg.async_get_device(identifiers={(DOMAIN, slug)})
        if not device:
            return
        new_dev = self.device_name(slug)
        dev_reg.async_update_device(device.id, name=new_dev)
        old_prefix = f"ha_screensaver_screensaver_{slugify(old_name)}_"
        new_prefix = f"ha_screensaver_screensaver_{slugify(self.screensavers.get(slug, slug))}_"
        if old_prefix != new_prefix:
            # after the entities have taken the device's new name (their names follow it), move their IDs
            self.hass.async_create_task(self._rename_ids(device.id, old_prefix, new_prefix))

    async def _rename_ids(self, device_id: str, old_prefix: str, new_prefix: str) -> None:
        await asyncio.sleep(0.2)
        ent_reg = er.async_get(self.hass)
        for ent in er.async_entries_for_device(ent_reg, device_id, include_disabled_entities=True):
            domain, obj = ent.entity_id.split(".", 1)
            if obj.startswith(old_prefix):
                new_id = f"{domain}.{new_prefix}{obj[len(old_prefix):]}"
                if not ent_reg.async_get(new_id):
                    ent_reg.async_update_entity(ent.entity_id, new_entity_id=new_id)

    # ---------------- pairing ----------------
    def _pairing_data(self) -> dict:
        return {"schema": SCHEMA, "tablets": self.tablets}

    @callback
    def _save_pairing(self) -> None:
        self._pair_store.async_delay_save(self._pairing_data, 1)

    def tablet_from_cookies(self, cookies) -> str | None:
        """The paired tablet this browser is, from its pairing cookie, or None."""
        for tid, rec in self.tablets.items():
            secret = cookies.get(rec["cookie"])
            if secret and hmac.compare_digest(hashlib.sha256(secret.encode()).hexdigest(), rec["hash"]):
                return tid
        return None

    def _drop_expired(self) -> None:
        now = time.monotonic()
        dropped = False
        for pid in [p for p, r in self.pending.items() if r["expires"] < now]:
            self.pending.pop(pid, None)
            dropped = True
        if not self.pending_list():
            persistent_notification.async_dismiss(self.hass, "ha_local_screensaver_pair")
        if dropped:
            self._notify(EDITOR_KEY)

    @callback
    def pair_start(self, ip: str) -> dict:
        """A screen asks to pair. Returns its request id and the code to show.
        One waiting request per device address: asking again from the same address replaces it (new code).
        When the list is full the oldest goes."""
        self._drop_expired()
        first = None
        for pid in [p for p, r in self.pending.items() if r["ip"] == ip and r["secret"] is None]:
            first = self.pending.pop(pid, {}).get("first", first)   # same screen asking again: keeps its wait time
        while len(self.pending) >= PAIR_MAX_PENDING:
            oldest = min(self.pending, key=lambda p: self.pending[p]["created"])
            self.pending.pop(oldest, None)
        used = {r["code"] for r in self.pending.values()}
        code = f"{secrets.randbelow(1_000_000):06d}"
        while code in used:
            code = f"{secrets.randbelow(1_000_000):06d}"
        pid = secrets.token_urlsafe(24)
        now = time.monotonic()
        self.pending[pid] = {"code": code, "ip": ip, "created": now, "expires": now + PAIR_CODE_GRACE,
                             "secret": None, "cookie": None, "tablet": None, "first": first or now}
        persistent_notification.async_create(            # one notification, replaced, never stacked
            self.hass,
            (f"A screen at {ip} is asking to pair. If that's your tablet, go to Settings → Devices & services → "
             "HA Local Screensaver → Configure → Pair a tablet, enter the code shown on its screen, name the "
             "tablet and pick its screensaver. The code stays valid while the tablet shows it."),
            title="A tablet wants to pair",
            notification_id="ha_local_screensaver_pair",
        )
        self._notify(EDITOR_KEY)                          # Pairing waiting (Screensaver Editor)
        return {"id": pid, "code": code}

    @property
    def dashboard_pairing(self) -> bool:
        return self.access == ACCESS_PAIRING and bool(self.entry.options.get(OPT_DASHBOARD_PAIRING))

    @callback
    def dashboard_pair(self) -> str:
        """Pair tablet (Screensaver Editor): approve the waiting tablet with the typed code, name and screensaver.
        Raises ValueError saying what's wrong. Too many wrong codes pause it for 5 minutes."""
        if not self.dashboard_pairing:
            raise ValueError("Pairing from the dashboard is turned off (Tablet access and pairing on the Dashboard "
                             "Management device, or Configure > Access).")
        now = time.monotonic()
        self.pair_fails = [t for t in self.pair_fails if now - t < PAIR_FAIL_PAUSE]
        if len(self.pair_fails) >= PAIR_FAIL_MAX:
            raise ValueError("Too many wrong codes. Wait 5 minutes, then try again.")
        form = self.pair_form
        name = re.sub(r"\s+", " ", form["name"]).strip()
        tid = slugify(name)
        if not tid:
            raise ValueError("Type a tablet name (letters or numbers) in Pairing tablet name first.")
        if tid in self.tablets:
            raise ValueError(f"There is already a tablet named {self.tablets[tid]['name']}.")
        if not "".join(ch for ch in form["code"] if ch.isdigit()):
            raise ValueError("Type the 6-digit code shown on the tablet in Pairing code first.")
        req = self.approve(form["code"], name, form["screensaver"])
        if not req:
            self.pair_fails.append(now)
            raise ValueError("That code doesn't match a tablet waiting to pair. Check the code on the tablet's screen.")
        self.pair_fails = []
        note = (f"Paired Tablet {name} ({req['ip']}) to {self.screen_label(self.screen_for_tablet(tid))}. "
                "It starts its screensaver in a few seconds.")
        self.hass.data.setdefault(DOMAIN, {})["pair_note"] = note
        self.pair_form = {"code": "", "name": "", "screensaver": DEFAULT_KEY}
        persistent_notification.async_dismiss(self.hass, "ha_local_screensaver_pair")
        self.hass.config_entries.async_schedule_reload(self.entry.entry_id)    # adds its device
        return note

    def pending_list(self) -> list[dict]:
        return [r for r in self.pending.values() if r["secret"] is None]

    def tablet_id_for(self, name: str) -> str:
        return slugify(name)

    @callback
    def approve(self, code: str, name: str, screensaver: str) -> dict | None:
        """Approve the waiting request with this code as a new tablet. Returns the request, or None if no match."""
        self._drop_expired()
        code = "".join(ch for ch in str(code) if ch.isdigit())
        tid = self.tablet_id_for(name)
        for req in self.pending.values():
            if req["secret"] is None and hmac.compare_digest(req["code"], code):
                secret = secrets.token_urlsafe(32)          # 256-bit secret, only ever sent to this tablet
                cookie = f"{COOKIE_PREFIX}t_{tid}"
                req.update(secret=secret, cookie=cookie, tablet=tid, expires=time.monotonic() + 120)
                self.tablets[tid] = {
                    "name": name.strip(), "screensaver": screensaver if screensaver in self.screen_keys()
                    else DEFAULT_KEY, "cookie": cookie, "hash": hashlib.sha256(secret.encode()).hexdigest(),
                    "paired_at": dt_util.utcnow().isoformat(), "ip": req["ip"], "address": req["ip"],
                    "address_changed": dt_util.utcnow().isoformat()}
                if not self.fully_at(req["ip"]):            # 0.9.14: no Fully Kiosk at its address: Uses Fully off
                    self.tablets[tid]["no_fully"] = True
                vk = tablet_key(tid)                        # 0.8.0: a new device starts with the New Devices check-in
                self.checkin[vk] = self.new_checkin_on()
                self.offline[vk] = self.new_checkin_minutes()
                upkeep.new_device(self, vk)                 # 0.8.2: and the New Devices page refresh
                self._save()
                self._save_pairing()
                self._drop_expired()
                return req
        return None

    @callback
    def pair_collect(self, pid: str) -> tuple[str, str | None, str | None]:
        """The screen checks on its request: ('waiting'|'expired'|'paired', cookie name, secret)."""
        self._drop_expired()
        req = self.pending.get(pid)
        if not req:
            return "expired", None, None
        if req["secret"] is None:
            req["expires"] = time.monotonic() + PAIR_CODE_GRACE     # still on screen: the code stays valid
            return "waiting", None, None
        self.pending.pop(pid, None)                        # the secret is handed over only once
        return "paired", req["cookie"], req["secret"]

    @callback
    def clear_pairing_requests(self) -> None:
        """Throw away every waiting request (paired tablets are not affected)."""
        for pid in [p for p, r in self.pending.items() if r["secret"] is None]:   # keep approved hand-overs
            self.pending.pop(pid, None)
        persistent_notification.async_dismiss(self.hass, "ha_local_screensaver_pair")
        self.check_pair_waiting()
        self._notify(EDITOR_KEY)

    @callback
    def unpair(self, tid: str) -> None:
        if self.tablets.pop(tid, None) is not None:
            self.status.pop(tablet_key(tid), None)
            self.offline.pop(tablet_key(tid), None)
            self._save_pairing()
            self.hass.config_entries.async_schedule_reload(self.entry.entry_id)   # its device goes away

    @callback
    def set_tablet_screensaver(self, tid: str, key: str) -> None:
        rec = self.tablets.get(tid)
        if rec and key in self.screen_keys() and rec.get("screensaver") != key:
            rec["screensaver"] = key
            self._save_pairing()
            self._notify(tablet_key(tid))

    def screen_for_tablet(self, tid: str) -> str:
        key = self.tablets.get(tid, {}).get("screensaver", DEFAULT_KEY)
        return key if key in self.screen_keys() else DEFAULT_KEY

    # ---------------- status (Page showing / Last seen) ----------------
    # The viewer is the paired tablet (Pairing) or the screensaver in the address (Open).
    @callback
    def seen(self, viewer: str | None, ip: str | None = None) -> None:
        if not viewer:
            return
        st = self.status.setdefault(viewer, {"last_seen": None, "showing": False})
        was = st["showing"]
        now = dt_util.utcnow()
        st["last_seen"] = now
        st["showing"] = True
        changed = not was
        if ip and viewer.startswith(TABLET_PREFIX):
            rec = self.tablets.get(viewer[len(TABLET_PREFIX):])
            if rec is not None and rec.get("address") != ip:     # new DHCP lease etc.: written only on change
                rec["address"] = ip
                rec["address_changed"] = now.isoformat()
                self._save_pairing()
                self.link_fully()
                changed = True
        elif ip:
            if viewer not in self.seen_once:
                self.seen_once.add(viewer)
                self._save()
            seen_from = st.setdefault("addresses", {})
            changed = changed or ip not in seen_from
            seen_from[ip] = now
        if changed:
            self._notify(viewer)

    # ---------------- 0.9.0: screen sizes (for the Studio's frame) ----------------
    @callback
    def note_screen(self, viewer: str | None, css_w, css_h, dpr) -> None:
        """A screensaver page's screen size (its CSS size and pixel ratio), sent with its check-in. Kept in memory;
        a paired device's is saved with it when it changes."""
        try:
            css_w, css_h, dpr = int(float(css_w)), int(float(css_h)), round(float(dpr), 2)
        except (TypeError, ValueError):
            return
        if not viewer or not (100 <= css_w <= 10000 and 100 <= css_h <= 10000 and 0.5 <= dpr <= 6):
            return
        info = {"w": round(css_w * dpr), "h": round(css_h * dpr), "dpr": dpr}
        if self.screen_sizes.get(viewer) == info:
            return
        self.screen_sizes[viewer] = info
        if viewer.startswith(TABLET_PREFIX) and (rec := self.tablets.get(viewer[len(TABLET_PREFIX):])) is not None:
            if rec.get("screen") != [info["w"], info["h"], dpr]:
                rec["screen"] = [info["w"], info["h"], dpr]
                self._save_pairing()

    def screen_size(self, viewer: str) -> tuple[int, int, float]:
        """(width, height, pixel ratio) in real pixels: an admin's override, else what the page reported."""
        info = self.screen_sizes.get(viewer) or {}
        w, h, dpr = info.get("w"), info.get("h"), info.get("dpr", 1)
        if viewer.startswith(TABLET_PREFIX):
            rec = self.tablets.get(viewer[len(TABLET_PREFIX):]) or {}
            if not w and rec.get("screen"):
                w, h, dpr = rec["screen"]
            if ov := rec.get("screen_override"):
                w, h = ov
        return w or 0, h or 0, dpr or 1

    @callback
    def set_screen_override(self, viewer: str, width, height) -> None:
        """An admin's own size for a device that reports the wrong one (None clears it)."""
        if not viewer.startswith(TABLET_PREFIX) or (rec := self.tablets.get(viewer[len(TABLET_PREFIX):])) is None:
            raise ValueError("Sizes can be set for paired devices only.")
        if width and height:
            if not (100 <= int(width) <= 16000 and 100 <= int(height) <= 16000):
                raise ValueError("Use a size between 100 and 16000 pixels.")
            rec["screen_override"] = [int(width), int(height)]
            self.screen_sizes.setdefault(viewer, {"w": int(width), "h": int(height), "dpr": 1})
        else:
            rec.pop("screen_override", None)
        self._save_pairing()

    def tablet_address(self, tid: str) -> str | None:
        rec = self.tablets.get(tid) or {}
        return rec.get("address") or rec.get("ip")

    def recent_addresses(self, viewer: str) -> list[str]:
        """Open mode: the addresses that showed this screensaver in the last minute."""
        def order(a: str):
            try:
                return (0, int(ip_address(a)))
            except ValueError:
                return (1, a)
        return sorted(self.status.get(viewer, {}).get("addresses", {}), key=order)

    # ---------------- Fully Kiosk: link each paired tablet to its Fully Kiosk Browser device ----------------
    def remote_link(self, tid: str) -> str | None:
        """Fully's Remote Admin page on the tablet (port 2323)."""
        addr = self.tablet_address(tid)
        if not addr:
            return None
        host = f"[{addr}]" if ":" in addr else addr
        return f"{'https' if self.fully.get(tid, {}).get('ssl') else 'http'}://{host}:2323"

    def _fully_devices(self) -> list[tuple[str, dr.DeviceEntry, bool]]:
        """(address, device, ssl) for every Fully Kiosk Browser device in HA."""
        out = []
        dev_reg = dr.async_get(self.hass)
        for fentry in self.hass.config_entries.async_entries(FULLY_DOMAIN):
            ssl = bool(fentry.data.get("ssl"))
            for dev in dr.async_entries_for_config_entry(dev_reg, fentry.entry_id):
                addr = urlparse(dev.configuration_url or "").hostname or fentry.data.get("host")
                if addr:
                    out.append((addr, dev, ssl))
        return out

    @callback
    def link_fully(self) -> None:
        """Match tablets to Fully devices by address: the tablet device shows "Connected via <Fully device>"
        and its Visit link opens Fully's Remote Admin. The devices stay separate."""
        if self.access != ACCESS_PAIRING:
            return
        dev_reg = dr.async_get(self.hass)
        fully = self._fully_devices()
        for tid in self.tablets:
            rec = self.tablets[tid]
            # 0.9.10: a Fully device picked by hand sticks; else any of its addresses (Wi-Fi and Ethernet) matches
            pin, addrs = rec.get("fully_pin"), {a for a in [self.tablet_address(tid), *rec.get("addrs", [])] if a}
            match = next(((d, ssl) for a, d, ssl in fully if (d.id == pin if pin else a in addrs)), None)
            info = {"id": match[0].id, "name": match[0].name_by_user or match[0].name, "ssl": match[1]} if match else {}
            if self.fully.get(tid, {}) != info:
                self.fully[tid] = info
                self._notify(tablet_key(tid))
            ours = dev_reg.async_get_device(identifiers={(DOMAIN, tablet_key(tid))})
            if not ours:
                continue
            via, url = info.get("id"), self.remote_link(tid)
            if ours.via_device_id != via or ours.configuration_url != url:
                dev_reg.async_update_device(ours.id, via_device_id=via, configuration_url=url)

    def fully_at(self, ip: str | None) -> str | None:
        """0.9.14: the name of the Fully Kiosk device in Home Assistant at this address, if there is one."""
        if not ip:
            return None
        d = next((d for a, d, _ssl in self._fully_devices() if a == ip), None)
        return (d.name_by_user or d.name) if d else None

    @callback
    def start_fully_link(self) -> None:
        self.link_fully()

        @callback
        def changed(event) -> None:
            dev = dr.async_get(self.hass).async_get(event.data.get("device_id", ""))
            if dev is None or not any(i[0] == DOMAIN for i in dev.identifiers):   # not one of ours: re-check
                self.link_fully()

        self._unsubs.append(self.hass.bus.async_listen(dr.EVENT_DEVICE_REGISTRY_UPDATED, changed))

    @callback
    def bye(self, viewer: str | None) -> None:
        st = self.status.get(viewer or "")
        if st and st["showing"]:
            st["showing"] = False
            self._notify(viewer)

    @callback
    def _check_showing(self, _now=None) -> None:
        now = dt_util.utcnow()
        for viewer, st in self.status.items():
            changed = False
            if st["showing"] and (not st["last_seen"] or (now - st["last_seen"]).total_seconds() > SHOWING_TIMEOUT):
                st["showing"] = False
                changed = True
            seen_from = st.get("addresses")
            if seen_from:
                for ip in [a for a, t in seen_from.items() if (now - t).total_seconds() > ADDRESS_WINDOW]:
                    seen_from.pop(ip)
                    changed = True
            if changed:
                self._notify(viewer)
        self.check_pair_waiting()
        self._expire_messages()

    @callback
    def check_pair_waiting(self) -> None:
        """Repair while a screen has shown its pairing code for over 5 minutes without being approved."""
        lines = []
        if self.access == ACCESS_PAIRING:
            mono = time.monotonic()
            before = bool(self.pending_list())
            for pid in [p for p, r in self.pending.items() if r["expires"] < mono]:
                self.pending.pop(pid, None)                       # stopped asking: its request is gone
            if before and not self.pending_list():
                persistent_notification.async_dismiss(self.hass, "ha_local_screensaver_pair")
            for r in sorted(self.pending_list(), key=lambda r: r.get("first", r["created"])):
                waited = mono - r.get("first", r["created"])
                if waited > PAIR_WAIT_REPAIR:
                    mins = int(waited // 60)
                    lines.append(f"- {r['ip']}, waiting {mins} minute{'s' if mins != 1 else ''}")
        text = "\n".join(lines) or None
        if text == self._pair_issue_text:
            return
        self._pair_issue_text = text
        if text is None:
            ir.async_delete_issue(self.hass, DOMAIN, PAIR_ISSUE)
        else:
            ir.async_create_issue(self.hass, DOMAIN, PAIR_ISSUE, is_fixable=False,
                                  severity=ir.IssueSeverity.WARNING, translation_key="pair_waiting",
                                  translation_placeholders={"screens": text})

    @callback
    def bump(self, key: str, what: str) -> None:
        """Page reload / Photo next: the Default's act on every screen, a screensaver's on the screens showing it,
        a tablet's on that tablet."""
        if what == "next" and key.startswith(TABLET_PREFIX) and self.synced(self.screen_for_tablet(key[len(TABLET_PREFIX):])):
            return                                   # synced: Photo next is on the screensaver, not the tablet
        self.counters.setdefault(key, {"reload": 0, "next": 0})[what] += 1
        if what == "next":
            for k in (self.screen_keys() if key == DEFAULT_KEY else [key]):
                if self.synced(k):
                    self._sync_advance(k)

    # ---------------- Photo sync: every screen on a screensaver shows the same photo at the same moment ----------------
    def synced(self, key: str) -> bool:
        return key in self.screen_keys() and bool(self.get(key, "photo_sync"))

    @staticmethod
    def _natural(path: str):
        """A to Z by folder then name, case-insensitive, numbers as numbers (matches the page's Sequential order)."""
        return [[int(x) if x.isdigit() else x.lower() for x in re.split(r"(\d+)", part)] for part in path.split("/")]

    def _sync_slot(self, key: str, now_ms: int) -> tuple[int, int]:
        interval = max(5, int(float(self.get(key, "photo_interval")) * 1000))
        anchor = self.sync_anchor.get(key, 0)
        return (now_ms - anchor) // interval, interval

    def _sync_photo(self, key: str, photos: list[str], slot: int) -> str | None:
        if not photos:
            return None
        n = len(photos)
        cycle, pos = divmod(slot, n)
        if self.get(key, "photo_order") == "Random":
            return self._sync_round(key, photos, cycle)[pos]
        return photos[pos]

    def _sync_round(self, key: str, photos: list[str], cycle: int) -> list[str]:
        """Photo sync, Random: one shuffled round per cycle, the same on every screen. 0.9.16: a round never starts
        with the photo that ended the one before (3 or more photos)."""
        folder = self.get(key, "photo_folder")

        def raw(c: int) -> list[str]:
            order = list(photos)
            random.Random(f"{key}|{folder}|{c}").shuffle(order)
            return order
        order = raw(cycle)
        if len(order) >= 3 and cycle > 0 and order[0] == raw(cycle - 1)[-1]:
            order[0], order[1] = order[1], order[0]    # the last one of a round is never moved, so this stays consistent
        return order

    def sync_state(self, key: str) -> dict:
        """What every screen on this screensaver shows now and next, with HA's clock (ms) to line them up."""
        now = int(time.time() * 1000)
        photos = sorted(self.index.get(self.get(key, "photo_folder"), {}), key=self._natural)
        slot, interval = self._sync_slot(key, now)
        anchor = self.sync_anchor.get(key, 0)
        return {"now": now, "interval": interval,
                "current": {"p": self._sync_photo(key, photos, slot), "start": anchor + slot * interval},
                "next": {"p": self._sync_photo(key, photos, slot + 1), "start": anchor + (slot + 1) * interval}}

    def _sync_advance(self, key: str) -> None:
        """Photo next on a synced screensaver: the next photo starts now on every screen."""
        now = int(time.time() * 1000)
        slot, interval = self._sync_slot(key, now)
        self.sync_anchor[key] = now - (slot + 1) * interval

    # ---------------- Logo ----------------
    def logos_in_use(self) -> list[str]:
        """Logos shown as a logo, and every screensaver's logo while any template or screensaver uses Screensaver
        logo as its Message header (a calendar event can pick such a template any time)."""
        looks = [*self.templates.values(), self.draft, *(self.effective(k) for k in self.screen_keys())]
        any_header = any(s.get("header_file") == LOGO_HEADER for s in looks)
        out = {p for k in [*self.screen_keys(), EDITOR_KEY] if (p := self.get(k, "logo_file"))
               and (any_header or self.get(k, "logo_position") != NOT_SHOWN)}
        if self.studio:
            out |= set(self.studio.logos())         # 0.9.0: each Studio session's draft
        return sorted(out)

    def _make_logo(self, path: str, folder: str = LOGO_FOLDER) -> str | None:
        """Executor: a cached copy of the logo, bitmaps shrunk to fit 2400 x 800 px (shape and transparency kept).
        path = the file name in the Logos folder (or, with folder=IMAGES_FOLDER, a message header/footer image in the
        Images folder; those are kept under "img:<name>"). None if it can't be read; the reason goes in logo_errors."""
        key = path if folder == LOGO_FOLDER else IMG_PREFIX + path
        src = self._folder_path(f"{folder}/{path}") if path and "/" not in path else None
        ext = os.path.splitext(path)[1].lower()
        if not src or ext not in LOGO_EXTENSIONS or not os.path.isfile(src):
            self.logo_errors[key] = f"file not found in {folder}"
            return None
        try:
            st = os.stat(src)
        except OSError:
            self.logo_errors[key] = "file can't be read"
            return None
        sig = f"{st.st_mtime_ns}|{st.st_size}|{LOGO_BOX}"
        prev = self.logos.get(key)
        if prev and prev["sig"] == sig and os.path.isfile(os.path.join(self.cache_dir, prev["file"])):
            return prev["file"]
        os.makedirs(self.cache_dir, exist_ok=True)
        vector = ext == ".svg"
        name = "logo_" + hashlib.sha1(f"{key}|{sig}".encode()).hexdigest() + (".svg" if vector else ".png")
        dest = os.path.join(self.cache_dir, name)
        try:
            if vector:
                if st.st_size > 2_000_000:
                    _LOGGER.info("Logo %s is a large SVG (%d MB); a PNG may load faster on the tablets",
                                 path, st.st_size // 1_000_000)
                shutil.copyfile(src, dest)
            else:
                _shrink_logo(src, dest)
        except Exception as err:  # noqa: BLE001 - a bad logo must never stop anything else
            _LOGGER.warning("Could not read the logo %s: %s", path, err)
            self.logo_errors[key] = f"couldn't read the image ({err.__class__.__name__})"
            return None
        if prev and prev["file"] != name:
            self._remove(prev["file"])
        self.logos[key] = {"file": name, "sig": sig}
        self.logo_errors.pop(key, None)
        return name

    async def async_update_logo(self, path: str, folder: str = LOGO_FOLDER) -> None:
        if path:
            await self.hass.async_add_executor_job(self._make_logo, path, folder)
        self._notify_all()

    def images_in_use(self) -> list[str]:
        """Message header/footer images: those of the screensavers that show the Message board, of every template
        (a calendar event can pick any), and of the editor's draft."""
        looks = [self.look(k) for k in self.screen_keys() if self.get(k, "background") == MESSAGE_BOARD]
        looks += [*self.templates.values(), self.draft, self.look(EDITOR_KEY)]
        if self.studio:
            looks += self.studio.looks()           # 0.9.0: each Studio session's draft
        looks = [self.followed(s) for s in looks]
        return sorted({n for s in looks for n in (s.get("header_file"), s.get("footer_file")) if n and n != LOGO_HEADER})

    @callback
    def _refresh_images(self) -> None:
        for name in self.images_in_use():
            self.hass.async_create_task(self.async_update_logo(name, IMAGES_FOLDER))
        for path in self.logos_in_use():
            self.hass.async_create_task(self.async_update_logo(path))

    def image_path(self, v: str) -> str | None:
        """A header/footer image's cached copy, by the version the page was given (only images already cached)."""
        if not v or not re.fullmatch(r"[0-9a-f]{12}", v):
            return None
        for ent in self.logos.values():           # header/footer images and logos (Screensaver logo header)
            if ent.get("file") and ent["file"][5:17] == v:
                path = os.path.join(self.cache_dir, ent["file"])
                return path if os.path.isfile(path) else None
        return None

    def _page_image(self, s: dict, which: str) -> dict | None:
        name = s.get(f"{which}_file") or ""
        ent = self.logos.get(s.get("logo_file") or "") if name == LOGO_HEADER else self.logos.get(IMG_PREFIX + name)
        return {"v": ent["file"][5:17], "size": float(s.get(f"{which}_size", 10))} if ent else None

    def page_board(self, s: dict) -> dict:
        """What the page needs for the Message board / Solid color background. The look part (colors, style, fonts,
        size, align, header, footer) can also come with a message that picked its own template."""
        s = self.followed(s)
        empty = s.get("board_empty")
        default = {"text": (s.get("board_default") or "").strip(), "sub": (s.get("board_default_content") or "").strip()}
        return {
            "style": {"Solid": "solid", "Top to bottom": "vertical", "Diagonal left to right": "diagonal",
                      "Diagonal right to left": "diagonal2", OLD_DIAGONAL: "diagonal"}.get(
                s.get("board_style"), "radial"),
            "color": clean_color(s.get("board_color")) or DEFAULT_SETTINGS["board_color"],
            "color2": clean_color(s.get("board_color2")),     # None = off: one color
            "text_color": clean_color(s.get("message_color")) or DEFAULT_SETTINGS["message_color"],
            "content_color": clean_color(s.get("message_color2")),    # None = same as the title
            "size": MESSAGE_SIZE.index(s["message_size"]) if s.get("message_size") in MESSAGE_SIZE else 2,
            "align": (s.get("message_align") if s.get("message_align") in MESSAGE_ALIGN else "Center").lower(),
            "rotate": max(3, min(60, float(s.get("message_rotate") or 10))),
            "empty": {BOARD_EMPTY[0]: "photos", BOARD_EMPTY[2]: "default"}.get(empty, "frame"),
            "default": default if (default["text"] or default["sub"]) else None,
            "header": self._page_image(s, "header"),
            "footer": self._page_image(s, "footer"),
            "header_color": clean_color(s.get("header_color")),   # None = the image's own colors
            "footer_color": clean_color(s.get("footer_color")),
            "height": max(0.0, min(100.0, float(s.get("message_height", 47)))),   # where the title sits
            "footer_pos": "bottom" if s.get("footer_position") == "At the bottom" else "under",
            "card_look": _card_look(s.get("card_look")),
            "font": MESSAGE_FONTS.get(s.get("message_font"), ""),
            "cfont": None if s.get("message_content_font") not in MESSAGE_FONTS
            else MESSAGE_FONTS[s["message_content_font"]],
        }

    def _solid_board(self, s: dict) -> dict:
        """0.9.1: the Color background draws with its own colors and style, never a template's."""
        b = self.page_board(s)
        own = self.page_board({**s, "board_color": s.get("color_bg"), "board_color2": s.get("color_bg2"),
                               "board_style": s.get("color_bg_style")})
        b.update(style=own["style"], color=own["color"], color2=own["color2"])
        return b

    # ---------------- Message templates ----------------
    def look(self, key: str, template: str | None = None) -> dict:
        """A screensaver's settings with its Message template's look on top (or another template's, by id)."""
        s = self.effective(key)
        tid = template if template is not None else s.get("message_template")
        if key != TEMPLATES_KEY and tid in self.templates:
            s.update(self.template_look(tid))
        return self.followed(s)

    def footer_partner(self, header: str | None) -> str | None:
        """0.9.2: the footer that goes with a header ("Venue - Welcome header (color).svg" -> "… footer (color).svg"),
        if that file is there."""
        if not header or header == LOGO_HEADER:
            return None
        m = list(re.finditer(r"\bheader\b", header, re.IGNORECASE))
        if not m:
            return None
        w = m[-1]
        word = "Footer" if w.group(0)[0].isupper() else "footer"
        cand = header[:w.start()] + word + header[w.end():]
        return cand if cand in self.image_files else None

    def followed(self, s: dict) -> dict:
        """0.9.2 Footer color same as header / Footer matches header: the footer the screen shows."""
        if not (s.get("footer_color_follow") or s.get("footer_file_follow")):
            return s
        s = dict(s)
        if s.get("footer_color_follow"):
            s["footer_color"] = s.get("header_color") or ""
        if s.get("footer_file_follow") and (p := self.footer_partner(s.get("header_file"))):
            s["footer_file"] = p
        return s

    def template_look(self, tid: str) -> dict:
        t = self.templates.get(tid, {})
        out = {f: t.get(f, DEFAULT_SETTINGS[f]) for f in LOOK_FIELDS}
        if (s := STUDIO.get()) and s.tpl_edits and s.tpl_id == tid:
            out.update(s.tpl_edits)            # a Studio session changing this template (until its Save)
        if s and s.kind == "template" and tid and s.tdraft.get("id") == tid:
            out.update({f: s.tdraft[f] for f in LOOK_FIELDS if f in s.tdraft})   # 0.9.5: Show on a screen
        return out

    def template_names(self) -> list[str]:
        return sorted((t["name"] for t in self.templates.values()), key=str.lower)

    def template_id(self, name: str | None) -> str | None:
        n = (name or "").strip().casefold()
        return next((tid for tid, t in self.templates.items() if t["name"].casefold() == n), None) if n else None

    @callback
    def new_draft(self, tid: str | None = None) -> None:
        """Load a template into the editor (or start a new one from the Default's look)."""
        if tid in self.templates:
            self.draft = {"id": tid, "name": self.templates[tid]["name"], **self.template_look(tid)}
        else:
            base = self.effective(DEFAULT_KEY)
            self.draft = {"id": None, "name": "", **{f: base[f] for f in LOOK_FIELDS}}
        self._notify(TEMPLATES_KEY)

    def template_status(self) -> dict:
        """Message Templates: Saved / Unsaved changes / Not saved yet, what's unsaved, and the New template page's
        name check and the template just made (like the Screensaver Editor's Status)."""
        tid = self.draft.get("id")
        if tid in self.templates:
            saved = {"name": self.templates[tid]["name"], **self.template_look(tid)}
            unsaved = [("Template name" if f == "name" else SETTING_NAMES.get(f, f)) for f in ("name", *LOOK_FIELDS)
                       if self.draft.get(f) != saved.get(f)]
            state = "Unsaved changes" if unsaved else "Saved"
        else:
            unsaved, state = [], "Not saved yet"
        try:
            new_name = self.check_template_name(self.t_new_name, None) if self.t_new_name.strip() else ""
            new_error = ""
        except ValueError as err:
            new_name, new_error = "", str(err)
        return {"state": state, "template": self.draft.get("name") or "New template", "unsaved": unsaved,
                "created": self.t_created or None, "new_name": new_name or None, "new_name_error": new_error or None,
                "note": self.t_note or None, "used_by": self.template_users(tid) if tid in self.templates else []}

    def template_users(self, tid: str) -> list[str]:
        """0.8.4: the screensavers that show this template (their own pick, or following the Default's)."""
        return [self.screen_label(k) for k in self.screen_keys() if self.get(k, "message_template") == tid]

    @callback
    def rename_template(self, tid: str | None, name: str) -> tuple[str, str]:
        """0.8.4 Rename template: right away, not with Save. Screensavers keep it (they use its ID); calendar events
        pick templates by name, so the note says to update their template: lines. Returns (old, new)."""
        if tid not in self.templates:
            raise ValueError("Pick a saved template first (a new one is made with Create).")
        name = self.check_template_name(name, tid)
        old = self.templates[tid]["name"]
        if name == old:
            raise ValueError(f"It's already named {old}.")
        self.templates[tid]["name"] = name
        if self.draft.get("id") == tid:
            self.draft["name"] = name
        self.t_new_name, self.t_created = "", ""
        self.t_note = (f"Renamed {old} to {name}. Calendar events with “template: {old}” need updating to "
                       f"“template: {name}”.")
        self._save()
        self._notify_all()
        return old, name

    @callback
    def create_template(self) -> str:
        """Create template (New template page): Start fresh (the Default's look) or a copy of the template being
        edited (unsaved changes included), under the typed name. The editor opens the new one. ValueError if the name
        is missing or taken."""
        name = self.check_template_name(self.t_new_name, None)
        if self.t_new_copy:
            look = {f: self.draft.get(f, DEFAULT_SETTINGS[f]) for f in LOOK_FIELDS}
        else:
            base = self.effective(DEFAULT_KEY)
            look = {f: base[f] for f in LOOK_FIELDS}
        tid = self.save_template(name, look)
        self.new_draft(tid)
        self.t_new_name, self.t_created = "", name
        self._notify(TEMPLATES_KEY)
        self._refresh_images()
        return name

    @callback
    def pick_draft_again(self) -> None:
        """Template discard changes: the saved look again (or a fresh New)."""
        self.new_draft(self.draft.get("id"))
        self._refresh_images()

    @callback
    def pick_draft(self, option: str) -> None:
        self.t_created = self.t_note = ""
        self.new_draft(None if option == NEW_TEMPLATE else self.template_id(option))
        self._refresh_images()

    def check_template_name(self, name: str, tid: str | None) -> str:
        """The cleaned name, or a ValueError saying why it can't be used."""
        name = re.sub(r"\s+", " ", (name or "")).strip()[:TEMPLATE_NAME_MAX]
        if not name:
            raise ValueError("Give the template a name first (Template name).")
        if name.casefold() in (NEW_TEMPLATE.casefold(), "none"):
            raise ValueError(f"“{name}” can't be used as a template name.")
        other = self.template_id(name)
        if other and other != tid:
            raise ValueError(f"There is already a template named “{name}”.")
        return name

    @property
    def edit_starters(self) -> bool:
        """0.9.8 Configure > Message templates > Edit default message templates (on unless turned off)."""
        return bool(self.entry.options.get(OPT_EDIT_STARTERS, True))

    def starter_name(self, tid: str | None) -> str | None:
        t = self.templates.get(tid or "")
        return t["name"] if t and t["name"] in self.starter_looks and t["name"] in set(self.starter_templates) else None

    def starter_info(self, tid: str | None) -> dict:
        """{"starter", "edited", "newer"}: ships with the integration; changed from what it last matched; a newer
        shipped look is waiting (Reset to original takes it)."""
        name = self.starter_name(tid)
        if not name:
            return {"starter": False, "edited": False, "newer": False}
        cur = {f: self.templates[tid].get(f, DEFAULT_SETTINGS[f]) for f in LOOK_FIELDS}
        base, ship = self.starter_base.get(name, self.starter_looks[name]), self.starter_looks[name]
        return {"starter": True, "edited": cur != ship, "newer": bool(base) and cur != base and base != ship}

    @callback
    def save_template(self, name: str, look: dict, tid: str | None = None) -> str:
        """Add a template (tid None) or change one. Raises ValueError for a missing or taken name."""
        tid = tid if tid in self.templates else None
        name = self.check_template_name(name, tid)
        tid = tid or uuid.uuid4().hex[:8]
        self.templates[tid] = {"name": name, **{f: look.get(f, DEFAULT_SETTINGS[f]) for f in LOOK_FIELDS}}
        if (sn := self.starter_name(tid)) and {f: self.templates[tid][f] for f in LOOK_FIELDS} == self.starter_looks[sn]:
            self.starter_base[sn] = self.starter_looks[sn]       # reset to what ships: takes new versions again
        self._save()
        self._notify_all()
        self._refresh_images()
        return tid

    @callback
    def save_draft(self, as_new: bool = False) -> str:
        tid = self.save_template(self.draft.get("name", ""), self.draft, None if as_new else self.draft.get("id"))
        self.new_draft(tid)
        return tid

    @callback
    def delete_template_keep_look(self, tid: str) -> list[str]:
        """0.9.5 Studio Delete: the screensavers (and the Default) that picked this template keep its look as their
        own, so their screens don't change; then the template goes. Returns the names that kept it."""
        if tid not in self.templates:
            raise ValueError("That template is already gone.")
        look = self.template_look(tid)
        kept = []
        for key in self.screen_keys():
            own = self.default if key == DEFAULT_KEY else self.screens.get(key, {})
            if own.get("message_template") != tid:
                continue
            for f, v in look.items():
                if f != "card_look":            # also its cards' look over photos: left alone (as Modify does)
                    self.set(key, f, v)
            kept.append(self.screen_label(key))
        self.remove_template(tid)
        return kept

    @callback
    def remove_template(self, tid: str) -> None:
        """Only from Configure. Screensavers that used it go back to their own look."""
        if self.templates.pop(tid, None) is None:
            return
        for own in [self.default, *self.screens.values()]:
            if own.get("message_template") == tid:
                own.pop("message_template", None) if own is not self.default else own.update(message_template="")
        if self.draft.get("id") == tid:
            self.draft["id"] = None
        self._changed("message_template")

    # ---------------- Template export / import (0.5.5) ----------------
    async def async_export(self, items: list[dict]) -> dict:
        """[{"name", look...}] -> a template file's data. Custom header/footer images go inside the file (starter
        images and Screensaver logo by name only)."""
        templates = [{"name": t.get("name") or "Template", **transfer.clean_look(t)} for t in items]
        wanted = {n for t in templates for n in (t["header_file"], t["footer_file"])
                  if n and n != LOGO_HEADER and n not in self.starter_image_names}
        root = self._media_root()

        def read() -> dict[str, str]:
            out = {}
            for name in sorted(wanted):
                path = os.path.join(root, IMAGES_FOLDER, name) if root else ""
                try:
                    if path and os.path.getsize(path) <= transfer.MAX_IMAGE:
                        with open(path, "rb") as f:
                            out[name] = base64.b64encode(f.read()).decode()
                except OSError:
                    pass
            return out
        return transfer.build(templates, await self.hass.async_add_executor_job(read) if wanted else {})

    def export_items(self, tids: list[str] | None) -> list[dict]:
        """Saved templates by id (None = all), sorted by name."""
        ids = list(self.templates) if tids is None else [t for t in tids if t in self.templates]
        items = [{"name": self.templates[t]["name"], **self.template_look(t)} for t in ids]
        return sorted(items, key=lambda t: t["name"].lower())

    def add_export(self, data: dict) -> str:
        """A download link for Configure's export (an hour)."""
        now = time.monotonic()
        self.exports = {t: e for t, e in self.exports.items() if e["until"] > now}
        token = secrets.token_urlsafe(12)
        self.exports[token] = {"data": data, "until": now + WIZARD_PREVIEW_SECONDS}
        return token

    async def async_export_for_token(self, token: str) -> dict | None:
        """What a download link exports: a Configure export, or the template a preview link shows."""
        if (e := self.exports.get(token or "")) and e["until"] > time.monotonic():
            return e["data"]
        if token and hmac.compare_digest(token, self.draft_token):
            return await self.async_export([{"name": self.draft.get("name") or "Template",
                                             **{f: self.draft.get(f) for f in LOOK_FIELDS if f in self.draft}}])
        if (p := self.previews.get(token or "")) and p["until"] > time.monotonic():
            return await self.async_export([{"name": p["name"] or "Template", **p["look"]}])
        return None

    async def async_import(self, parsed: dict, pick: list[int] | None = None, into_draft: bool = False) -> list[str]:
        """Add templates from a parsed file (all, or the ones picked). Into the draft: only the first one, unsaved.
        Images in the file go into the Images folder (an existing file is never replaced). Never replaces or
        removes a saved template: a name that's taken gets " (2)"."""
        templates = parsed["templates"]
        chosen = [templates[i] for i in (pick if pick is not None else range(len(templates))) if 0 <= i < len(templates)]
        if not chosen:
            return []
        if into_draft:
            chosen = chosen[:1]
        root = self._media_root()
        images = parsed.get("images") or {}

        def write() -> list[str]:
            added = []
            for name, blob in images.items():
                path = os.path.join(root, IMAGES_FOLDER, name)
                try:
                    if not os.path.exists(path):
                        os.makedirs(os.path.dirname(path), exist_ok=True)
                        with open(path, "wb") as f:
                            f.write(blob)
                        added.append(name)
                except OSError as err:
                    _LOGGER.warning("Could not save the imported image %s: %s", name, err)
            return added
        if root and images:
            new = await self.hass.async_add_executor_job(write)
            self.image_files = sorted(set(self.image_files) | set(new), key=str.lower)
        taken = {t["name"] for t in self.templates.values()}
        names = []
        for t in chosen:
            name = transfer.unique_name(t["name"], taken)
            taken.add(name)
            look = {f: t[f] for f in LOOK_FIELDS}
            if into_draft:
                self.draft = {"id": None, "name": name, **look}
                self._notify(TEMPLATES_KEY)
            else:
                self.templates[uuid.uuid4().hex[:8]] = {"name": name, **look}
            names.append(name)
        if not into_draft:
            self._save()
        self._notify_all()                       # new templates and images show in the pick lists
        self._refresh_images()
        return names

    def preview_message(self, name: str) -> dict:
        return {"text": name or "Your message title",
                "sub": "This is the message content. A calendar event's description shows here."}

    def add_wizard_preview(self, name: str, look: dict, token: str | None = None) -> str:
        """Configure's test link: the unsaved template, for an hour."""
        now = time.monotonic()
        self.previews = {t: p for t, p in self.previews.items() if p["until"] > now}
        token = token or secrets.token_urlsafe(12)
        self.previews[token] = {"name": name, "look": dict(look), "until": now + WIZARD_PREVIEW_SECONDS}
        for n in (look.get("header_file"), self.followed(look).get("footer_file")):
            if n and n != LOGO_HEADER:
                self.hass.async_create_task(self.async_update_logo(n, IMAGES_FOLDER))
        return token

    def preview_for_token(self, token: str) -> dict | None:
        """What a preview link shows: {"name", "board"} (the draft follows the editor live)."""
        if token and hmac.compare_digest(token, self.draft_token):
            name, s = self.draft.get("name", ""), self.effective(TEMPLATES_KEY)
        elif (p := self.previews.get(token or "")) and p["until"] > time.monotonic():
            name, s = p["name"], {**self.effective(DEFAULT_KEY), **p["look"]}
        else:
            return None
        board = self.page_board(s)
        board["empty"] = "default"
        return {"name": name, "board": board, "editor": bool(token and hmac.compare_digest(token, self.draft_token)),
                "cards": self.preview_cards}

    @callback
    def set_preview_on(self, key: str | None) -> None:
        """Template preview on: the screensaver's tablets show the draft for 2 minutes, then go back."""
        if self._preview_unsub:
            self._preview_unsub()
            self._preview_unsub = None
        self.preview_on = None
        if key in self.screen_keys():
            self.preview_on = {"key": key, "until": dt_util.utcnow() + timedelta(seconds=PREVIEW_SECONDS)}

            @callback
            def done(_now) -> None:
                self._preview_unsub = None
                self.preview_on = None
                self._notify(TEMPLATES_KEY)
            self._preview_unsub = async_call_later(self.hass, PREVIEW_SECONDS, done)
        self._refresh_images()
        self._notify(TEMPLATES_KEY)

    def previewing(self, key: str) -> bool:
        p = self.preview_on
        return bool(p and p["key"] == key and p["until"] > dt_util.utcnow())

    # ---------------- Screensaver Editor (0.5.6) ----------------
    @callback
    def _editor_set(self, field: str, value) -> None:
        """A change on the Screensaver Editor: kept as a draft until Editor save (the quick message goes straight to
        the screensaver)."""
        if field in LIVE_FIELDS:
            self.set(self.ed_key, field, value)
            return
        if value == self.effective(self.ed_key).get(field):
            self.ed_edits.pop(field, None)         # back to what's saved: nothing to save
        else:
            self.ed_edits[field] = value
        if field == "message_template" and self.effective(EDITOR_KEY).get("message_template_base"):
            self._editor_set("message_template_base", "")   # 0.9.2: picking a template ends "modified from"
        self.ed_note = ""
        self._notify(EDITOR_KEY)
        if field == "photo_folder" and value and value not in self.index:
            self.start_rescan([value])           # so the preview has its photos
        if field in ("logo_file", "logo_position", "background", "header_file", "footer_file", "message_template"):
            self._refresh_images()

    @callback
    def pick_editor(self, key: str) -> None:
        """Load a screensaver (or the Default) into the editor. Unsaved changes are thrown away (and it says so)."""
        if key not in self.screen_keys() or key == self.ed_key:
            return
        self.ed_note = (f"Unsaved changes on {self.screen_label(self.ed_key)} were thrown away."
                        if self.ed_edits else "")
        self.ed_key = key
        self.ed_edits = {}
        self._notify(EDITOR_KEY)
        self._refresh_images()

    @callback
    def editor_save(self) -> list[str]:
        """Editor save: only the settings changed in the editor become the screensaver's own (the rest keep following
        the Default). Saving the Default changes every screen that follows it. Returns the names saved."""
        edits, self.ed_edits = dict(self.ed_edits), {}
        for field, value in edits.items():
            self.set(self.ed_key, field, value)
        self.ed_note = ""
        self._notify(EDITOR_KEY)
        return [SETTING_NAMES.get(f, f) for f in edits if f != "message_template_base"]

    @callback
    def editor_discard(self) -> None:
        self.ed_edits = {}
        self.ed_note = ""
        self._notify(EDITOR_KEY)
        self._refresh_images()

    @callback
    def editor_reset(self) -> None:
        """Editor reset to default: the screensaver follows the Default for everything (its message stays)."""
        self.ed_edits = {}
        self.ed_note = ""
        if self.ed_key != DEFAULT_KEY:
            self.reset(self.ed_key)
        self._notify(EDITOR_KEY)

    def editor_status(self) -> dict:
        """Unsaved changes, and which settings the edited screensaver has as its own (the rest follow the Default)."""
        own, follows = [], 0
        if self.ed_key != DEFAULT_KEY:
            own = [f for f in self.shown_overrides(self.ed_key) if f not in NOT_FOLLOWED]
            follows = len([f for f in SETTING_NAMES if f not in NOT_FOLLOWED
                           and (self.alarm_panel or f != "alarm_position")]) - len(own)
        try:
            new_name = self.check_new_name(self.ed_new_name)[0] if self.ed_new_name.strip() else ""
            new_error = ""
        except ValueError as err:
            new_name, new_error = "", str(err)
        return {"screensaver": self.screen_label(self.ed_key), "created": self.created or None,
                "new_name": new_name or None, "new_name_error": new_error or None,
                "unsaved": sorted(SETTING_NAMES.get(f, f) for f in self.ed_edits),
                "own": sorted(SETTING_NAMES[f] for f in own), "follows_default": follows, "note": self.ed_note or None}

    @callback
    def set_editor_show(self, key: str | None) -> None:
        """Editor preview on: that screensaver's tablets show the editor's draft for 2 minutes, then go back."""
        if self._ed_show_unsub:
            self._ed_show_unsub()
            self._ed_show_unsub = None
        self.ed_show = None
        if key in self.screen_keys():
            self.ed_show = {"key": key, "until": dt_util.utcnow() + timedelta(seconds=PREVIEW_SECONDS)}

            @callback
            def done(_now) -> None:
                self._ed_show_unsub = None
                self.ed_show = None
                self._notify(EDITOR_KEY)
            self._ed_show_unsub = async_call_later(self.hass, PREVIEW_SECONDS, done)
        self._notify(EDITOR_KEY)

    def editor_showing(self, key: str) -> bool:
        p = self.ed_show
        return bool(p and p["key"] == key and p["until"] > dt_util.utcnow())

    def editor_token_ok(self, token: str | None) -> bool:
        return bool(token) and hmac.compare_digest(token, self.ed_token)

    # ---------------- 0.5.7: new screensavers from the editor, color swap, sample messages, uploads ----------------
    def _migrate_color_bg(self) -> None:
        """0.9.1, once: the Color background gets its own colors. Screensavers (and the Default) showing Color copy
        the colors they show now (the board's, or their template's), so nothing changes on screen."""
        pairs = (("color_bg", "board_color"), ("color_bg2", "board_color2"), ("color_bg_style", "board_style"))
        if self.get(DEFAULT_KEY, "background") == SOLID_COLOR:
            look = self.look(DEFAULT_KEY)
            for new, old in pairs:
                if look.get(old) != DEFAULT_SETTINGS[new]:
                    self.default[new] = look.get(old)
        dflt = {new: self.default.get(new, DEFAULT_SETTINGS[new]) for new, _o in pairs}
        for key, own in self.screens.items():
            if self.get(key, "background") != SOLID_COLOR:
                continue
            look = self.look(key)
            for new, old in pairs:
                if look.get(old) != dflt[new]:
                    own[new] = look.get(old)

    def _migrate_diagonal(self) -> None:
        """Diagonal became Diagonal left to right (0.5.7 adds Diagonal right to left)."""
        for d in [self.default, *self.screens.values(), *self.templates.values()]:
            if d.get("board_style") == OLD_DIAGONAL:
                d["board_style"] = BOARD_STYLE[3]

    def check_new_name(self, name: str) -> tuple[str, str]:
        """(clean name, slug) for a new screensaver, or a ValueError saying why it can't be used (same rules as
        Configure > Add screensaver)."""
        name = re.sub(r"\s+", " ", name or "").strip()[:NEW_NAME_MAX]
        slug = slugify(name)
        if not slug or slug == DEFAULT_KEY:
            raise ValueError("Type a name with letters or numbers in New screensaver name first.")
        if slug in self.screensavers:
            raise ValueError(f"There is already a screensaver named {self.screensavers[slug]}.")
        return name, slug

    def check_rename(self, slug: str, name: str) -> str:
        """0.8.4: the clean new name for a screensaver, or a ValueError (the Default keeps its name)."""
        if slug not in self.screensavers:
            raise ValueError("The Default keeps its name: pick a screensaver to rename.")
        name = re.sub(r"\s+", " ", name or "").strip()[:NEW_NAME_MAX]
        if not slugify(name) or slugify(name) == DEFAULT_KEY:
            raise ValueError("Type the new name (letters or numbers) first.")
        clash = next((n for k, n in self.screensavers.items() if k != slug and
                      (n.lower() == name.lower() or k == slugify(name))), None)
        if clash:
            raise ValueError(f"There is already a screensaver named {clash}.")
        if name == self.screensavers[slug]:
            raise ValueError(f"It's already named {name}.")
        return name

    @callback
    def rename_screensaver(self, slug: str, name: str) -> tuple[str, str]:
        """0.8.4: rename a screensaver (Screensaver Editor or Management). Its devices keep it: they point at its ID,
        not its name. Applied without a reload (the device gets the new name). Returns (old, new)."""
        name = self.check_rename(slug, name)
        old = self.screensavers[slug]
        opts = dict(self.entry.options)
        opts[OPT_SCREENSAVERS] = {**self.screensavers, slug: name}
        self.hass.config_entries.async_update_entry(self.entry, options=opts)
        return old, name

    @callback
    def editor_rename(self) -> str:
        """0.8.4 Rename (Screensaver Editor): the screensaver being edited gets the name in the Name box."""
        if self.ed_edits:
            raise ValueError("Save or discard the unsaved changes first, then rename.")
        old, name = self.rename_screensaver(self.ed_key, self.ed_new_name)
        self.ed_new_name = ""
        self.ed_note = f"Renamed {old} to {name}. Its devices keep it."
        self._notify(EDITOR_KEY)
        return name

    @callback
    def add_screensaver(self, copy: bool) -> str:  # noqa: C901
        """Add screensaver (follows the Default) or Save as new screensaver (a copy of what's in the editor, unsaved
        changes included; the screensaver being edited isn't changed). The integration reloads to make the device;
        the editor opens the new one. Raises ValueError for a missing or taken name."""
        name, slug = self.check_new_name(self.ed_new_name)
        own: dict = {}
        if copy:
            draft, base = self.effective(EDITOR_KEY), self.effective(DEFAULT_KEY)
            own = {f: draft[f] for f in SETTING_NAMES if f not in NOT_FOLLOWED and draft.get(f) != base.get(f)}
        self.screens[slug] = own
        self.ed_edits, self.ed_new_name, self.ed_note = {}, "", ""
        self._save()
        self.hass.data.setdefault(DOMAIN, {})["editor_pick"] = slug
        self.hass.data[DOMAIN]["created"] = name
        opts = dict(self.entry.options)
        opts[OPT_SCREENSAVERS] = {**self.screensavers, slug: name}
        self.hass.config_entries.async_update_entry(self.entry, options=opts)   # reloads the integration
        return name

    @callback
    def swap_colors(self, key: str) -> None:
        """Background colors swap (Screensaver Editor, Message Templates): Color 1 and Color 2 trade places."""
        s = self.effective(key)
        c1, c2 = s.get("board_color") or "", s.get("board_color2") or ""
        if not c2:
            raise ValueError("Background color 2 is off: there's only one color. Turn Color 2 on first.")
        self.set(key, "board_color", c2)
        self.set(key, "board_color2", c1)

    @callback
    def set_sample(self, i: int, field: str, value: str) -> None:
        self.samples[i][field] = value
        self._save()
        self._notify(EDITOR_KEY)

    @callback
    def clear_samples(self) -> None:
        """Clear sample messages (0.6.8): the three samples' titles, contents and templates."""
        for smp in self.samples:
            smp.update(text="", sub="", template="")
        self._save()
        self._notify(EDITOR_KEY)

    def sample_messages(self) -> list[dict] | None:
        """The sample messages (with their templates' looks) for the editor's previews, or None if none are typed."""
        out = []
        for n, smp in enumerate(self.samples, 1):
            if not (smp["text"].strip() or smp["sub"].strip()):
                continue
            msg = {"text": smp["text"].strip(), "sub": smp["sub"].strip(), "kind": "sample", "n": n}
            if smp["template"] in self.templates:
                msg["look"] = self.page_board(self.look(EDITOR_KEY, smp["template"]))
                msg.update(tid=smp["template"], template=self.templates[smp["template"]]["name"])
            out.append(msg)
        return out or None

    # ---------------- Catalog (0.5.9): browse headers/footers, logos and photos; use, upload, remove ----------------
    def catalog_images(self) -> list[dict]:
        """Header/footer pictures: starters by category ("Category - Name"), your own under Yours (first)."""
        out = []
        for f in self.image_files:
            stem = os.path.splitext(f)[0]
            starter = f in self.starter_image_names
            cat, _, name = stem.partition(" - ") if starter and " - " in stem else ("Yours", "", stem)
            out.append({"file": f, "name": name or stem, "category": cat, "starter": starter})
        return sorted(out, key=lambda x: (x["category"] != "Yours", x["category"].lower(), x["name"].lower()))

    def catalog_photos(self, folder: str) -> list[str]:
        return sorted(self.index.get(folder, {}), key=self._natural)

    def catalog_file(self, kind: str, name: str, folder: str = "", full: bool = False) -> str | None:
        """The file a Catalog picture shows: an image or logo from its media folder (by plain name), or a photo's
        small thumbnail (made from its cached copy; full=True: the photo itself, for the full-size view, 0.8.5).
        None if it isn't one."""
        if kind in ("image", "logo"):
            files = self.image_files if kind == "image" else self.logo_files
            if name not in files or "/" in name or "\\" in name:
                return None
            path = self._folder_path(f"{IMAGES_FOLDER if kind == 'image' else LOGO_FOLDER}/{name}")
            return path if path and os.path.isfile(path) else None
        if kind == "photo":
            src = self.photo_path(folder, name)
            if not src:
                return None
            if full:
                return src
            ent = self.index.get(folder, {}).get(name) or {}
            stem = ent["key"] if ent.get("direct") else os.path.splitext(os.path.basename(src))[0]   # 0.10.0b4
            thumb = os.path.join(self.cache_dir, "thumb_" + stem + ".jpg")
            if not os.path.isfile(thumb):
                from PIL import Image                     # noqa: PLC0415
                try:
                    with Image.open(src) as im:
                        im.thumbnail((480, 480))
                        im.convert("RGB").save(thumb + ".tmp", "JPEG", quality=80)
                    os.replace(thumb + ".tmp", thumb)
                except Exception:  # noqa: BLE001 - a photo Pillow can't shrink: send the copy itself
                    return src
            return thumb
        return None

    @callback
    def catalog_use(self, key: str, kind: str, name: str) -> None:
        """Use a Catalog picture in that editor's draft (unsaved): header, footer or logo."""
        if kind == "logo" and key == EDITOR_KEY and name in self.logo_files:
            self.set(key, "logo_file", name)
        elif kind in ("header", "footer") and (name in self.image_files or (kind == "header" and name == LOGO_HEADER)):
            self.set(key, f"{kind}_file", name)
        else:
            raise ValueError("That picture can't be used there.")

    async def async_own_folder(self, key: str) -> str:
        """0.9.17: a screensaver's own photo folder, <library>/Screensavers/<its name> (made if it isn't there)."""
        root, lib = self._media_root(), self.photo_library
        if not root or not lib:
            raise ValueError("The photo library isn't available.")
        name = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', " ", self.screen_label(key)).strip(" .")[:60] or key
        folder = f"{lib}/{OWN_FOLDERS}/{name}"
        await self.hass.async_add_executor_job(lambda: os.makedirs(os.path.join(root, folder), exist_ok=True))
        self.folders = await self.hass.async_add_executor_job(self._scan_folders, root)
        self.index.setdefault(folder, {})
        return folder

    def catalog_folder(self, folder: str | None) -> str:
        """A photo folder the Catalog may show: one of the library's, or the edited screensaver's."""
        own = self.get(EDITOR_KEY, "photo_folder")
        return folder if folder and (folder in self.folders or folder in self.index or folder == own) else own

    async def async_remove_photo(self, folder: str, rel: str) -> None:
        """Catalog > Photos > Remove: deletes the photo from its folder (every screen using it), then rescans it."""
        if rel not in self.index.get(folder, {}):
            raise ValueError("That photo isn't in the folder any more.")
        base = self._folder_path(folder)
        path = os.path.realpath(os.path.join(base, rel)) if base else ""
        if not base or os.path.commonpath([path, os.path.realpath(base)]) != os.path.realpath(base):
            raise ValueError("That photo can't be removed.")

        def remove() -> None:
            try:
                os.remove(path)
            except FileNotFoundError:
                pass
            except OSError as err:
                raise ValueError(f"Couldn't remove it ({err.strerror}).") from err
        await self.hass.async_add_executor_job(remove)
        self.index.get(folder, {}).pop(rel, None)          # gone from the tablets now; the rescan tidies the copy
        self._notify_all()
        self.start_rescan([folder])

    async def async_add_photo(self, filename: str, blob: bytes, folder: str | None = None) -> str:
        """Add photos (Catalog / Studio upload), 0.9.17: made into a **master** and saved in the photo folder; the
        original isn't kept (unless Keep the originals is on). The master keeps the photo's shape, colour profile and
        detail: a JPEG that already fits the Upload size (and is upright) is kept byte for byte with its hidden data
        (GPS etc.) taken out; anything else is turned upright, shrunk to the Upload size if bigger, and saved once as a
        JPEG at quality 95 with full colour detail. HEIC needs pillow-heif (used when it's installed)."""
        stem, ext = os.path.splitext(os.path.basename(filename or ""))
        ext = ext.lower()
        if ext not in PHOTO_UPLOAD_TYPES:
            raise ValueError("Pick JPG, PNG, WebP or HEIC photos.")
        if ext in (".heic", ".heif") and not heic_ok():
            raise ValueError("HEIC photos (iPhone) can't be read on this Home Assistant. On the iPhone, share them "
                             "as JPEG (or set Camera › Formats › Most Compatible), then upload again.")
        if not blob or len(blob) > PHOTO_UPLOAD_MAX:
            raise ValueError(f"That photo is too big (up to {PHOTO_UPLOAD_MAX // (1024 * 1024)} MB).")
        folder = self.catalog_folder(folder)
        path = self._folder_path(folder) if folder else None
        if not path:
            raise ValueError("The photo folder isn't available.")
        limit = UPLOAD_SIZES.get(str(self.install.get("upload_size") or "4K"), 3840)
        keep = bool(self.install.get("keep_originals"))
        stem = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', " ", stem).strip()[:100] or "Photo"
        final = await self.hass.async_add_executor_job(make_master, blob, ext, path, stem, limit, keep)
        self.start_rescan([folder])
        return final

    async def async_upload(self, kind: str, filename: str, blob: bytes) -> str:
        """Save an uploaded logo (Screensaver Logos) or header/footer image (Screensaver Images) and return the name
        it got (a taken name gets " (2)"; nothing is replaced). Raises ValueError if it isn't a usable picture."""
        name = transfer.safe_image_name(filename)
        if not name:
            raise ValueError("Pick a PNG, SVG, JPG, WebP or GIF file (a plain file name).")
        if not blob or len(blob) > transfer.MAX_IMAGE:
            raise ValueError(f"That file is too big (up to {transfer.MAX_IMAGE // (1024 * 1024)} MB).")
        root = self._media_root()
        if not root:
            raise ValueError("Home Assistant's media folder isn't available.")
        folder = LOGO_FOLDER if kind == "logo" else IMAGES_FOLDER

        def write() -> str:
            ext = os.path.splitext(name)[1].lower()
            if ext == ".svg":
                head = blob[:2000].lstrip().lower()
                if not (head.startswith(b"<svg") or head.startswith(b"<?xml")) or b"<svg" not in blob[:20000].lower():
                    raise ValueError("That isn't an SVG picture.")
            else:
                from PIL import Image                 # noqa: PLC0415 - checked only on upload
                try:
                    with Image.open(io.BytesIO(blob)) as im:
                        im.verify()
                except Exception as err:  # noqa: BLE001
                    raise ValueError("That file isn't a picture that can be read.") from err
            os.makedirs(os.path.join(root, folder), exist_ok=True)
            stem, ext2 = os.path.splitext(name)
            final, n = name, 2
            while os.path.exists(os.path.join(root, folder, final)):
                final = f"{stem} ({n}){ext2}"
                n += 1
            with open(os.path.join(root, folder, final), "wb") as f:
                f.write(blob)
            return final
        final = await self.hass.async_add_executor_job(write)
        if kind == "logo":
            self.logo_files = sorted({*self.logo_files, final}, key=str.lower)
        else:
            self.image_files = sorted({*self.image_files, final}, key=str.lower)
        self._notify_all()
        return final

    async def async_rename_picture(self, kind: str, name: str, to: str) -> str:
        """0.9.12 Studio Catalog › Rename: a header/footer (kind image) or logo file gets a new name (same type);
        every screensaver and template that uses it follows. The pictures that ship with the integration keep
        their names. Returns the new file name."""
        if kind not in ("image", "logo"):
            raise ValueError("Only headers, footers and logos can be renamed.")
        files = self.image_files if kind == "image" else self.logo_files
        if name not in files:
            raise ValueError("That picture is gone.")
        if kind == "image" and name in self.starter_image_names:
            raise ValueError("Pictures that ship with the integration keep their names.")
        ext = os.path.splitext(name)[1]
        stem = re.sub(r"\s+", " ", os.path.splitext(str(to or "").strip())[0] if str(to or "").lower().endswith(
            ext.lower()) else str(to or "")).strip()
        new = transfer.safe_image_name(stem + ext) if stem else None
        if not new:
            raise ValueError("Type a name (letters, numbers, spaces).")
        if new == name:
            return name
        if new.lower() in {f.lower() for f in files if f != name}:
            raise ValueError(f"There is already a picture named {os.path.splitext(new)[0]}.")
        folder = self._folder_path(IMAGES_FOLDER if kind == "image" else LOGO_FOLDER)
        if not folder:
            raise ValueError("Home Assistant's media folder isn't available.")

        def move() -> None:
            os.rename(os.path.join(folder, name), os.path.join(folder, new))
        try:
            await self.hass.async_add_executor_job(move)
        except OSError as err:
            raise ValueError(f"Couldn't rename it: {err}") from None
        fields = ("header_file", "footer_file") if kind == "image" else ("logo_file",)
        looks = [self.default, *self.screens.values(), *self.templates.values(), self.draft]
        if self.studio:
            for sess in self.studio.sessions.values():
                looks += [sess.edits, sess.tpl_edits, sess.tdraft]
        for look in looks:
            for f in fields:
                if look.get(f) == name:
                    look[f] = new
        if kind == "image":
            self.image_files = sorted({*(f for f in self.image_files if f != name), new}, key=str.lower)
            self.logos.pop(IMG_PREFIX + name, None)
        else:
            self.logo_files = sorted({*(f for f in self.logo_files if f != name), new}, key=str.lower)
            self.logos.pop(name, None)
        self._save()
        self._refresh_images()
        self._notify_all()
        return new

    # ---------------- Screensaver export / import (0.5.6) ----------------
    async def async_export_screensaver(self, key: str) -> dict:
        """A screensaver's look and layout as a file's data (the editor's draft for EDITOR_KEY). Its logo, its
        Message template and any custom header/footer images go inside; photo folder, calendars and the message
        itself stay behind (they only mean something on this install)."""
        s = self.effective(key)
        settings = {f: s.get(f, DEFAULT_SETTINGS[f]) for f in DEFAULT_SETTINGS if f not in EXPORT_SKIP}
        tid = settings.pop("message_template", "")
        template = None
        if tid in self.templates:
            template = {"name": self.templates[tid]["name"], **transfer.clean_look(self.template_look(tid))}
            settings["message_template"] = template["name"]
        else:
            settings["message_template"] = ""
        wanted = {n for look in (settings, template or {}) for n in (look.get("header_file"), look.get("footer_file"))
                  if n and n != LOGO_HEADER and n not in self.starter_image_names}
        root = self._media_root()
        logo = settings.get("logo_file") or ""

        def read(folder: str, name: str) -> str | None:
            path = os.path.join(root, folder, name) if root else ""
            try:
                if path and os.path.getsize(path) <= transfer.MAX_IMAGE:
                    with open(path, "rb") as f:
                        return base64.b64encode(f.read()).decode()
            except OSError:
                pass
            return None

        def read_all() -> tuple[dict, str | None]:
            return ({n: b for n in sorted(wanted) if (b := read(IMAGES_FOLDER, n))},
                    read(LOGO_FOLDER, logo) if logo else None)
        images, logo_data = await self.hass.async_add_executor_job(read_all)
        return transfer.build_screensaver(self.screen_label(key), settings, template, images,
                                          {"name": logo, "data": logo_data} if logo_data else None)

    def add_screensaver_export(self, data: dict) -> str:
        """A download link for Configure's screensaver export (an hour)."""
        return self.add_export(data)

    async def async_import_screensaver(self, parsed: dict, key: str, into_editor: bool = True) -> list[str]:
        """Apply a screensaver file to a screensaver: into the editor (unsaved, the default) or saved right away
        (Configure). Returns notes for anything that couldn't be used as-is."""
        notes: list[str] = []
        settings = dict(parsed["settings"])
        root = self._media_root()

        def write() -> tuple[list[str], bool]:
            added = []
            for name, blob in parsed.get("images", {}).items():
                path = os.path.join(root, IMAGES_FOLDER, name)
                try:
                    if not os.path.exists(path):
                        os.makedirs(os.path.dirname(path), exist_ok=True)
                        with open(path, "wb") as f:
                            f.write(blob)
                        added.append(name)
                except OSError as err:
                    _LOGGER.warning("Could not save the imported image %s: %s", name, err)
            logo_ok = False
            if parsed.get("logo"):
                name, blob = parsed["logo"]
                path = os.path.join(root, LOGO_FOLDER, name)
                try:
                    if not os.path.exists(path):          # an existing logo with that name is kept
                        os.makedirs(os.path.dirname(path), exist_ok=True)
                        with open(path, "wb") as f:
                            f.write(blob)
                    logo_ok = True
                except OSError as err:
                    _LOGGER.warning("Could not save the imported logo %s: %s", name, err)
            return added, logo_ok
        added, logo_ok = (await self.hass.async_add_executor_job(write)) if root else ([], False)
        self.image_files = sorted(set(self.image_files) | set(added), key=str.lower)
        logo = settings.get("logo_file") or ""
        if logo and logo_ok and logo not in self.logo_files:
            self.logo_files = sorted({*self.logo_files, logo}, key=str.lower)
        if logo and logo not in self.logo_files:
            settings.pop("logo_file")
            notes.append(f"The logo {logo} wasn't in the file and isn't on this install: kept the current logo.")
        # Its Message template: the one on this install with that name, or added from the file
        name = settings.pop("message_template", "")
        if name:
            tid = self.template_id(name)
            if tid:
                if parsed.get("template"):
                    notes.append(f"A template named {name} is already here: used that one (it wasn't changed).")
            elif parsed.get("template"):
                look = parsed["template"]
                tid = uuid.uuid4().hex[:8]
                self.templates[tid] = {"name": name, **{f: look[f] for f in LOOK_FIELDS}}
                self._save()
                notes.append(f"Added the template {name}.")
            else:
                notes.append(f"The template {name} isn't on this install: kept the current template.")
            if tid:
                settings["message_template"] = tid
        else:
            settings["message_template"] = ""
        # Weather: the same entity, else this install's only one, else keep what's picked
        wx = settings.get("weather_entity") or ""
        if wx and not self._weather_exists(wx):
            choices = self.weather_choices()
            if len(choices) == 1:
                settings["weather_entity"] = choices[0]
                notes.append(f"Weather {wx} isn't on this install: used {choices[0]}.")
            else:
                settings.pop("weather_entity")
                current = self.get(EDITOR_KEY if into_editor else key, "weather_entity") or "none"
                notes.append(f"Weather {wx} isn't on this install: kept {current}. Pick one under Weather from.")
        if into_editor:
            if key != self.ed_key:
                self.pick_editor(key)
            for field, value in settings.items():
                self._editor_set(field, value)
        else:
            for field, value in settings.items():
                self.set(key, field, value)
        self._notify_all()
        self._refresh_images()
        return notes

    def logo_path(self, key: str) -> str | None:
        ent = self.logos.get(self.get(key, "logo_file") or "")
        if not ent:
            return None
        path = os.path.join(self.cache_dir, ent["file"])
        return path if os.path.isfile(path) else None

    def page_logo(self, key: str, s: dict) -> dict:
        pos, path = s.get("logo_position", NOT_SHOWN), s.get("logo_file") or ""
        ent = self.logos.get(path)
        if pos == NOT_SHOWN or not ent:
            return {"show": False}
        return {"show": True, "card": not _corner(pos), "corner": _corner(pos), "v": ent["file"][5:17],
                "size": float(s.get("logo_size", 7)), "backing": {
                    "None": "none", "Shadow": "shadow", "Darker shadow": "shadow2", "Glow": "glow",
                    "Light card": "light"}.get(s.get("logo_backing"), "dark")}

    # ---------------- Messages: the quick text and the message calendar, the screensaver's own then the Default's ----
    def _own(self, key: str) -> dict:
        if key == EDITOR_KEY:                    # a copy: the edited screensaver's own, with the editor's changes
            return {**self._own(self.ed_key), **self.ed_edits}
        return self.default if key == DEFAULT_KEY else self.screens.get(key, {})

    @callback
    def _expire_messages(self) -> None:
        now = dt_util.utcnow()
        for key in self.screen_keys():
            own = self._own(key)
            ends = dt_util.parse_datetime(own.get("message_ends") or "")
            if ends and ends <= now:
                if key == DEFAULT_KEY:
                    own.update(message_ends="", message_text="", message_content="")
                else:
                    own.pop("message_ends", None)
                    own.pop("message_text", None)
                    own.pop("message_content", None)
                self._changed("message_text")

    async def _calendar_messages(self, cal: str) -> list[dict]:
        cached = self._data_cache.get("msg:" + cal)
        now = dt_util.utcnow()
        if cached and (now - cached[0]).total_seconds() < MESSAGE_CACHE:
            return cached[1]
        out: list[dict] = []
        try:
            resp = await self.hass.services.async_call(
                "calendar", "get_events",
                {"entity_id": cal, "start_date_time": now.isoformat(),
                 "end_date_time": (now + timedelta(minutes=1)).isoformat()},
                blocking=True, return_response=True)
            evs = (resp or {}).get(cal, {}).get("events", [])
            today = dt_util.now().date()
            for ev in sorted(evs, key=lambda e: str(e.get("start", ""))):
                s, e = str(ev.get("start", "")), str(ev.get("end", ""))
                if len(s) == 10:                                         # all day
                    if not (s <= today.isoformat() < e):
                        continue
                else:
                    st, en = dt_util.parse_datetime(s), dt_util.parse_datetime(e)
                    if not st or not en or not (st <= now < en):
                        continue
                text = (ev.get("summary") or "").strip()
                if text:
                    sub, template = take_template(plain_text(ev.get("description") or ""))
                    out.append({"text": text, "sub": sub[:DESCRIPTION_MAX], "template": template})
        except Exception as err:  # noqa: BLE001 - a calendar hiccup only hides its messages for now
            _LOGGER.debug("Message calendar read failed: %s", err)
            if cached:
                return cached[1]
        self._data_cache["msg:" + cal] = (now, out)
        return out

    async def async_messages(self, key: str, samples: bool | None = None, first: bool = False) -> list[dict]:
        """Messages showing right now: the screensaver's own (text, then calendar), then the Default's.
        The editor (0.9.15): the sample messages come after these, when they're on (samples; None: the Studio's
        Show setting). first: the Studio's Message view, where message 1 is always the edited screensaver's own
        (a placeholder when nothing is typed). Each message says where it's from (kind, template)."""
        if not first and self.get(key, "message_position") == NOT_SHOWN and self.get(key, "background") != MESSAGE_BOARD:
            return []
        now = dt_util.utcnow()
        out: list[dict] = []
        edits_default = key == EDITOR_KEY and self.ed_key == DEFAULT_KEY
        for src in ([key, DEFAULT_KEY] if key != DEFAULT_KEY and not edits_default else [key]):
            own = self._own(src)
            text = (own.get("message_text") or "").strip()
            sub = (own.get("message_content") or "").strip()
            ends = dt_util.parse_datetime(own.get("message_ends") or "")
            if (text or sub) and (first and src == key or not ends or ends > now):
                out.append({"text": text, "sub": sub, "kind": "own" if src == key else "default"})
            elif first and src == key:
                out.append({"text": "", "sub": "", "kind": "placeholder"})
            if cal := own.get("message_calendar"):
                for m in await self._calendar_messages(cal):
                    msg = {"text": m["text"], "sub": m["sub"], "kind": "calendar"}
                    shows_look = first or self.get(key, "background") == MESSAGE_BOARD or self.get(key, "message_card") == "Rotate"
                    if (tid := self.template_id(m.get("template"))) and shows_look:
                        msg["look"] = self.page_board(self.look(key, tid))   # this event's own template
                        msg.update(tid=tid, template=self.templates[tid]["name"])
                    out.append(msg)
        if samples is None:                      # a Studio session's Show follows its Samples switch
            samples = getattr(ss, "samples", True) if (ss := STUDIO.get()) else self.ed_show_samples
        if key != EDITOR_KEY:                    # a screen needs just the words and the look
            return [{k: v for k, v in m.items() if k in ("text", "sub", "look")} for m in out]
        if samples:
            out += self.sample_messages() or []
        return out

    def preview_config(self, key: str, settings: dict) -> tuple[dict, list[dict]]:
        """Template preview on: this screensaver's tablets show the editor's draft on the Message board."""
        s = {**self.effective(key), **{f: self.draft[f] for f in LOOK_FIELDS if f in self.draft}}
        board = self.page_board(s)
        board["empty"] = "default"
        settings = {**settings, "background": "board", "board": board, "show_message": False,
                    "message_font": board["font"], "content_font": board["cfont"]}
        return settings, [self.preview_message(self.draft.get("name", ""))]

    # ---------------- Offline repair: a screen that stopped checking in ----------------
    def viewer_keys(self) -> list[str]:
        return ([tablet_key(t) for t in self.tablets] if self.access == ACCESS_PAIRING
                else list(self.screensavers))

    def offline_minutes(self, viewer: str) -> int:
        return int(self.offline.get(viewer, self.new_checkin_minutes()))

    def checkin_on(self, viewer: str) -> bool:
        """Check-in alerts (0.8.0): a Repair when this device (Open mode: screensaver) stops checking in."""
        return bool(self.checkin.get(viewer, self.new_checkin_on()))

    def new_checkin_on(self) -> bool:
        return bool(self.install.get("checkin_on", True))

    def new_checkin_minutes(self) -> int:
        return int(self.install.get("checkin_minutes", OFFLINE_DEFAULT))

    @callback
    def set_checkin(self, viewer: str, on: bool) -> None:
        self.checkin[viewer] = bool(on)
        self._save()
        self._notify(viewer)
        self._notify(MANAGE_KEY)
        self._offline_tick()

    @callback
    def set_new_checkin(self, on: bool | None = None, minutes: int | None = None) -> None:
        if on is not None:
            self.install["checkin_on"] = bool(on)
        if minutes is not None:
            self.install["checkin_minutes"] = int(minutes)
        self._save()
        self._notify(MANAGE_KEY)

    def late(self) -> list[str]:
        """Viewers whose check-in is late (in the Repair)."""
        return list(getattr(self, "_late", []))

    @callback
    def set_offline(self, viewer: str, minutes: int) -> None:
        self.offline[viewer] = int(minutes)
        self._save()
        self._notify(viewer)
        self._notify(MANAGE_KEY)
        self._offline_tick()

    @callback
    def _offline_tick(self, _now=None) -> None:
        now = dt_util.utcnow()
        lines, late = [], []
        for viewer in self.viewer_keys():
            mins = self.offline_minutes(viewer)
            if mins <= 0 or not self.checkin_on(viewer):
                continue
            last = self.status.get(viewer, {}).get("last_seen")
            if last is None and (viewer.startswith(TABLET_PREFIX) or viewer in self.seen_once):
                last = self.started                                    # not back since HA started
            if last is None or (now - last).total_seconds() <= mins * 60:
                continue
            late.append(viewer)
            gone = int((now - last).total_seconds() // 60)
            ago = f"{gone} minute{'s' if gone != 1 else ''}"
            lines.append(f"- {self.device_name(viewer)}: not seen since Home Assistant started ({ago} ago)"
                         if last == self.started else f"- {self.device_name(viewer)}: last seen {ago} ago")
        text = "\n".join(lines) or None
        if late != getattr(self, "_late", []):
            self._late = late
            self._notify(MANAGE_KEY)
        if text == self._offline_issue_text:
            return
        self._offline_issue_text = text
        if text is None:
            ir.async_delete_issue(self.hass, DOMAIN, OFFLINE_ISSUE)
        else:
            ir.async_create_issue(self.hass, DOMAIN, OFFLINE_ISSUE, is_fixable=False,
                                  severity=ir.IssueSeverity.WARNING, translation_key="offline",
                                  translation_placeholders={"screens": text})

    def identify_for(self, viewer: str | None) -> dict | None:
        """0.9.10 Identify: the tablet's name, big, for the seconds left."""
        rec = self.identify.get(viewer or "")
        if not rec:
            return None
        left = rec[1] - time.monotonic()
        if left <= 0:
            self.identify.pop(viewer, None)
            return None
        return {"name": rec[0], "s": round(left, 1)}

    def counter(self, screen: str, viewer: str | None, what: str) -> int:
        keys = {DEFAULT_KEY, screen} | ({viewer} if viewer else set())
        return sum(self.counters.get(k, {}).get(what, 0) for k in keys)

    # ---------------- what the page gets ----------------
    def controls_label(self, key: str) -> str:
        text = (self.get(key, "controls_text") or "").strip()
        if text:
            return text
        key = self.ed_key if key == EDITOR_KEY else key
        return "Room Controls" if key == DEFAULT_KEY else f"{self.screen_label(key)} Controls"

    def page_settings(self, key: str) -> dict:
        s = self.look(key)                       # with its Message template's look
        return {
            "card_side": "left" if s["card_side"] == "Left" else "right",
            "show_clock": s["clock_position"] != NOT_SHOWN,
            "show_weather": s["weather_position"] != NOT_SHOWN,
            "weather_mode": {"Current": "current", "Forecast": "forecast"}.get(s["weather_card"], "both"),
            "clock_weather": bool(s.get("clock_weather")),
            "show_calendar": s["calendar_position"] != NOT_SHOWN,
            "clock_over_photo": s["clock_position"] in (OVER_PHOTO, ABOVE_PHOTO),
            "clock_above": s["clock_position"] == ABOVE_PHOTO,
            "clock_date": bool(s.get("clock_date", True)),
            "clock_size": max(0.5, min(2.0, float(s.get("clock_size", 100)) / 100)),
            "message_always": bool(s.get("message_card_always")),
            "clock_style": (CLOCK_STYLE_INDEX.get(s["clock_style"], 3)),
            "clock_24h": bool(s.get("clock_24h")),
            "order": self.stack_order(s),
            "calendar_style": "nownext" if s.get("calendar_style") == "Now and next" else "agenda",
            "screen_label": "" if (self.ed_key if key == EDITOR_KEY else key) == DEFAULT_KEY else self.screen_label(key),
            "show_message": s["message_position"] != NOT_SHOWN and s.get("background") != MESSAGE_BOARD,
            "background": {MESSAGE_BOARD: "board", SOLID_COLOR: "solid"}.get(s.get("background"), "photos"),
            "board": self._solid_board(s) if s.get("background") == SOLID_COLOR else self.page_board(s),
            "card_look": _card_look(self.effective(key).get("card_look")),   # its own: photos, no template
            "message_fade": max(0.0, min(3.0, float(s.get("message_fade", 0.8)))),
            "message_card": "rotate" if s.get("message_card") == "Rotate" else "list",
            "message_font": MESSAGE_FONTS.get(s.get("message_font"), ""),
            # None = same font as the title
            "content_font": None if s.get("message_content_font") not in MESSAGE_FONTS
            else MESSAGE_FONTS[s["message_content_font"]],
            "logo": self.page_logo(key, s),
            "photo_sync": bool(s.get("photo_sync")),
            "card_width": float(s["card_width"]),
            "interval": float(s["photo_interval"]),
            "photo_order": {"Sequential, continue": "continue", "Sequential, from start": "start"}.get(
                s.get("photo_order"), "random"),
            "days": int(s["agenda_days"]),
            "folder": s["photo_folder"],
            "weather": self.weather_entity(key),
            "alarm": bool(self.alarm_panel and s["alarm_position"] != NOT_SHOWN),
            "alarm_corner": _corner(s["alarm_position"]),
            "edge_fade": float(s.get("photo_edge_fade", 0)) / 100,
            "corner_radius": float(s.get("photo_corner_radius", 0)) / 100,
            "controls": s["controls_position"] != NOT_SHOWN,
            "controls_corner": _corner(s["controls_position"]),
            "corners": layout.corner_order({i: s.get(f"{i}_position") for i in TIE_ORDER},
                                           bool(self.alarm_panel)),
            "controls_text": self.controls_label(key),
        }

    @staticmethod
    def stack_order(s: dict) -> dict:
        """CSS order in the card stack for each item: its number, ties broken by TIE_ORDER. Items not in the stack
        (Not shown or a special place) get 0 and aren't used there."""
        out = {}
        for i, item in enumerate(TIE_ORDER):
            val = s.get(f"{item}_position")
            out[item] = int(val) * 10 + i if val and val.isdigit() else 0
        return out

    @property
    def alarm_panel(self) -> str:
        """The install's alarm panel from Configure -> Alarm ("" = none)."""
        return self.entry.options.get(OPT_ALARM_PANEL) or ""

    def alarm_icon(self, key: str, state: str | None) -> str | None:
        """The icon picked for this state in Configure -> Alarm, or None for the automatic one."""
        if not state or not self.page_settings(key)["alarm"]:
            return None
        return (self.entry.options.get(OPT_ALARM_ICONS, {}).get(self.alarm_panel) or {}).get(state)

    def alarm_state(self, key: str) -> str | None:
        """State of the alarm panel for this screen (e.g. armed_away), 'unavailable' if missing, None if hidden."""
        ent = self.alarm_panel
        if not ent or self.effective(key).get("alarm_position") == NOT_SHOWN:
            return None
        st = self.hass.states.get(ent)
        return st.state if st else "unavailable"

    # ---------------- weather: picked automatically if there's only one, repair if none ----------------
    def weather_entity(self, key: str) -> str:
        ent = self.get(key, "weather_entity")
        return ent if ent and self.hass.states.get(ent) else ""

    def weather_choices(self) -> list[str]:
        """Weather entities that are switched on (from the entity registry, plus any without a registry entry)."""
        reg = er.async_get(self.hass)
        found = {e.entity_id for e in reg.entities.values() if e.domain == "weather" and not e.disabled_by}
        for eid in self.hass.states.async_entity_ids("weather"):
            ent = reg.async_get(eid)
            if ent is None or not ent.disabled_by:
                found.add(eid)
        return sorted(found)

    def _weather_exists(self, ent: str) -> bool:
        if self.hass.states.get(ent):
            return True
        reg_ent = er.async_get(self.hass).async_get(ent)
        return bool(reg_ent and not reg_ent.disabled_by)      # still loading (e.g. at startup): it exists

    @callback
    def _weather_tick(self, _now=None) -> None:
        self.hass.async_create_task(self.async_check_weather())

    async def async_check_weather(self) -> None:
        """Fill in the Default's weather when there's exactly one; raise or clear the weather repair."""
        if self.hass.state is not CoreState.running:
            return
        choices = self.weather_choices()
        if not self.default.get("weather_entity") and len(choices) == 1:
            self.default["weather_entity"] = choices[0]
            self._save()
            self._notify_all()
        missing = []
        for key in self.screen_keys():
            s = self.effective(key)
            ent = s.get("weather_entity")
            needed = s.get("weather_position") != NOT_SHOWN or s.get("clock_weather")
            if needed and (not ent or not self._weather_exists(ent)):
                missing.append(self.device_name(key))
        if not missing:
            ir.async_delete_issue(self.hass, DOMAIN, WEATHER_ISSUE)
            return
        several = not self.default.get("weather_entity") and len(choices) > 1
        ir.async_create_issue(
            self.hass, DOMAIN, WEATHER_ISSUE, is_fixable=False, severity=ir.IssueSeverity.WARNING,
            translation_key="pick_weather" if several else "no_weather",
            translation_placeholders={"screensavers": ", ".join(missing), "default": self.device_name(DEFAULT_KEY)},
        )

    # ---------------- photos ----------------
    @callback
    def check_folders(self) -> None:
        """Repair while a photo folder in use couldn't be read by the last rescan (typo, or the NAS is offline)."""
        bad = {}
        for key in self.screen_keys():
            folder = self.get(key, "photo_folder")
            if folder in self.unreadable:
                bad.setdefault(folder, []).append(self.device_name(key))
        if not bad:
            ir.async_delete_issue(self.hass, DOMAIN, FOLDER_ISSUE)
            return
        lines = "\n".join(f"- {f} ({', '.join(names)})" for f, names in sorted(bad.items()))
        ir.async_create_issue(
            self.hass, DOMAIN, FOLDER_ISSUE, is_fixable=False, severity=ir.IssueSeverity.WARNING,
            translation_key="missing_folder", translation_placeholders={"folders": lines})

    def _folder_path(self, folder: str) -> str | None:
        root = self._media_root()
        if not root:
            return None
        path = os.path.realpath(os.path.join(root, folder))
        if os.path.commonpath([path, os.path.realpath(root)]) != os.path.realpath(root):
            return None                                       # never outside the media folder
        if os.path.basename(path) == CACHE_FOLDER:
            return None                                       # the cache is not a photo folder
        return path

    def _list_photos(self, folder: str) -> list[str] | None:
        """Photo paths in a folder (3 levels deep), or None if the folder can't be read (e.g. NAS offline)."""
        base = self._folder_path(folder)
        if not base or not os.path.isdir(base):
            return None
        out: list[str] = []
        try:
            own = OWN_FOLDERS in folder.split("/")
            for cur, dirs, files in os.walk(base):
                # 0.9.17: screensavers' own folders never show up in another folder's rotation
                dirs[:] = [d for d in dirs if not d.startswith((".", "@", "#")) and (own or d != OWN_FOLDERS)]
                if os.path.relpath(cur, base).count(os.sep) >= 3:
                    dirs[:] = []
                for f in files:
                    if f.lower().endswith(PHOTO_EXTENSIONS) and not f.startswith("."):
                        out.append(os.path.relpath(os.path.join(cur, f), base).replace(os.sep, "/"))
        except OSError:
            return None
        return sorted(out)

    async def async_photos(self, folder: str) -> list[str]:
        """The photos ready to show for a folder (from memory; never touches the NAS)."""
        return sorted(self.index.get(folder, {}))

    def photo_path(self, folder: str, rel: str) -> str | None:
        """The ready-made copy for one photo, or None. Only photos listed in the index are ever served."""
        ent = self.index.get(folder, {}).get(rel)
        if not ent:
            return None
        if ent.get("direct"):                            # 0.10.0b4: served from the library itself
            if not (fp := self._folder_path(folder)):
                return None
            base = os.path.realpath(fp)
            path = os.path.realpath(os.path.join(base, rel))
            if not path.startswith(base + os.sep):
                return None
            try:
                st = os.stat(path)
            except OSError:
                return None
            tag = f"{max(PHOTO_SIZES[self.photo_size])}sq"
            if hashlib.sha1(f"{folder}/{rel}|{st.st_mtime_ns}|{st.st_size}|{tag}".encode()).hexdigest() != ent["key"]:
                self._stale(folder)                      # changed on disk since the rescan: look at it again now
            return path
        path = os.path.join(self.cache_dir, ent["file"])
        return path if os.path.isfile(path) else None

    def _stale(self, folder: str) -> None:
        """0.10.0b4 (executor): a photo served from its folder changed since the last rescan (replaced over Samba,
        say). Rescan that folder now, at most once a minute, so a big replacement gets its copy."""
        now = time.monotonic()
        seen = self.__dict__.setdefault("_stale_at", {})
        if now - seen.get(folder, -1e9) < 60:
            return
        seen[folder] = now
        self.hass.loop.call_soon_threadsafe(self.start_rescan, [folder])

    @property
    def photo_size(self) -> str:
        size = self.entry.options.get(OPT_PHOTO_SIZE, DEFAULT_PHOTO_SIZE)
        return size if size in PHOTO_SIZES else DEFAULT_PHOTO_SIZE

    # ---------------- rescan: read the folders and make the copies ----------------
    @callback
    def start_rescan(self, folders: list[str] | None = None, retries: bool = False) -> None:
        """Rescan in the background (one at a time). folders=None means every folder in use, plus cleanup."""
        self.entry.async_create_background_task(
            self.hass, self._async_rescan(folders, retries), "ha_local_screensaver rescan")

    async def async_rescan(self, folders: list[str] | None = None, retries: bool = False) -> None:
        await self._async_rescan(folders, retries)

    async def _async_rescan(self, folders: list[str] | None, retries: bool) -> None:
        async with self._rescan_lock:
            root = self._media_root()
            if root:
                self.folders = await self.hass.async_add_executor_job(self._scan_folders, root)
                self.mounts = await self.hass.async_add_executor_job(self._read_mounts, root)
                # 0.8.4: an upload that lands while the folders are read stays in the list
                before_logos, before_images = set(self.logo_files), set(self.image_files)
                logos = await self.hass.async_add_executor_job(self._scan_logos, root)
                self.logo_files = sorted({*logos, *(set(self.logo_files) - before_logos)}, key=str.lower)
                images = await self.hass.async_add_executor_job(self._scan_logos, root, IMAGES_FOLDER)
                self.image_files = sorted({*images, *(set(self.image_files) - before_images)}, key=str.lower)
            full = folders is None
            todo = self.folders_in_use() if full else folders
            for delay in (0, *(STARTUP_RETRIES if retries else ())):
                if delay:
                    self._set_rescan("Waiting for photo folder")
                    await asyncio.sleep(delay)
                if self._stop.is_set():
                    return
                ok = await self.hass.async_add_executor_job(self._rescan_sync, todo, full)
                if ok:
                    break
            self.rescan.update(state="Idle", last=dt_util.utcnow())
            self.check_folders()
            self._notify_all()

    @callback
    def _set_rescan(self, state: str) -> None:
        self.rescan["state"] = state
        self._notify_all()

    def _publish(self, state: str | None = None) -> None:
        """Called from the rescan thread: hand progress to the event loop."""
        if state:
            self.rescan["state"] = state
        self.hass.loop.call_soon_threadsafe(self._notify_all)

    def _rescan_sync(self, folders: list[str], full: bool) -> bool:
        """Runs in the executor. Returns False if a folder couldn't be read (its old copies are kept).
        One copy per photo (0.9.19, back from 0.9.17's copy per screen size): its long side at most the Photo size
        (4K = 3840 px, portrait or landscape), shape kept. Photos that already fit are copied as they are."""
        long = max(PHOTO_SIZES[self.photo_size])
        box, tag = (long, long), f"{long}sq"
        os.makedirs(self.cache_dir, exist_ok=True)
        all_ok = True
        self._publish("Scanning folders")
        remote = self._remote_roots()                       # 0.10.0b4: NAS / network shares always get copies
        todo: list[tuple[str, str, str, str, int, bool]] = []
        for folder in folders:
            rels = self._list_photos(folder)
            if rels is None:
                all_ok = False                                  # unreadable: keep serving what we have
                self.unreadable.add(folder)
                continue
            self.unreadable.discard(folder)
            base = self._folder_path(folder)
            local = not self._on_remote(base, remote)
            old = self.index.get(folder, {})
            keep: dict[str, dict] = {}
            for rel in rels:
                src = os.path.join(base, rel)
                try:
                    st = os.stat(src)
                except OSError:
                    continue
                key = hashlib.sha1(f"{folder}/{rel}|{st.st_mtime_ns}|{st.st_size}|{tag}".encode()).hexdigest()
                prev = old.get(rel)
                if prev and prev["key"] == key and prev.get("direct") and local:
                    keep[rel] = prev                            # unchanged, still served from its folder
                elif prev and prev["key"] == key and prev.get("file") and os.path.isfile(os.path.join(self.cache_dir, prev["file"])):
                    if local and "nd" not in prev and self._direct_ok(src, box):
                        self._track(prev["file"], -1)       # 0.10.0b4: a copy that isn't needed: serve the photo itself
                        self._remove(prev["file"])
                        keep[rel] = {"key": key, "file": "", "direct": True}
                    else:
                        keep[rel] = {**prev, "nd": True} if local and "nd" not in prev else prev   # reuse the copy
                else:
                    todo.append((folder, rel, src, key, st.st_size, local))
            # Deleted photos drop out now; changed/new ones are added as their copies are made
            replaced = {rel: old[rel] for f, rel, *_ in todo if f == folder and rel in old}
            self.index[folder] = {**keep, **replaced}           # keep showing the old copy until the new one is ready
        self.rescan.update(done=0, total=len(todo))
        last = time.monotonic()
        for n, (folder, rel, src, key, size, local) in enumerate(todo, 1):
            if self._stop.is_set():
                return True
            entries = dict(self.index.get(folder, {}))
            prev = entries.get(rel)
            old_files = [f for f in [prev.get("file"), *(m["file"] for m in (prev.get("more") or {}).values())] if f] if prev else []
            if local and self._direct_ok(src, box):         # 0.10.0b4: fits already: no copy, served from its folder
                made, entries[rel] = "", {"key": key, "file": "", "direct": True}
            else:
                made, _asis = self._make_copy(src, key, size, box)
                if made:                                    # (0.9.17's extra sizes, "more", go with the old copy)
                    entries[rel] = {"key": key, "file": made, **({"nd": True} if local else {})}
                    self._track(made, +1)
                else:
                    entries.pop(rel, None)
            for f in old_files:
                if f != made:
                    self._track(f, -1)
                    self._remove(f)
            self.index[folder] = entries
            self.rescan["done"] = n
            if time.monotonic() - last > 2 or n == len(todo):
                last = time.monotonic()
                self._publish(f"Resizing {n} of {len(todo)}")
        if full:
            self.index = {f: v for f, v in self.index.items() if f in folders}
            for path in self.logos_in_use():
                self._make_logo(path)
            for name in self.images_in_use():
                self._make_logo(name, IMAGES_FOLDER)
            self._collect_garbage()
        self._save_index()
        self._count_cache()
        return all_ok

    @staticmethod
    def _remote_roots() -> list[str]:
        """0.10.0b4: folders that are network shares (NAS over SMB/CIFS or NFS, and other network file systems).
        Photos there always get a copy on the HA box, so the tablets never wait on the NAS."""
        roots = []
        try:
            with open("/proc/mounts", encoding="utf-8") as f:
                for line in f:
                    parts = line.split()
                    if len(parts) >= 3 and (parts[2] in ("cifs", "smb3", "smbfs", "nfs", "nfs4", "9p", "davfs")
                                            or parts[2].startswith("fuse.")):
                        roots.append(parts[1].replace("\\040", " "))
        except OSError:
            pass
        return roots

    @staticmethod
    def _on_remote(path: str, roots: list[str]) -> bool:
        real = os.path.realpath(path)
        return any(real == r or real.startswith(r.rstrip("/") + "/") for r in roots)

    @staticmethod
    def _direct_ok(src: str, box: tuple[int, int]) -> bool:
        """0.10.0b4: can the tablets show this photo as it is? A type every browser shows, no bigger than the Photo
        size, and upright (no EXIF turn). Only reads the header."""
        if os.path.splitext(src)[1].lower() not in (".jpg", ".jpeg", ".png", ".webp", ".gif"):
            return False
        try:
            from PIL import Image  # noqa: PLC0415
            with Image.open(src) as im:
                w, h = im.size
                turn = im.getexif().get(0x0112, 1)
        except Exception:  # noqa: BLE001
            return False
        return turn in (0, 1) and w <= box[0] and h <= box[1]

    def _make_copy(self, src: str, key: str, size: int, box: tuple[int, int]) -> tuple[str | None, bool]:
        """Copy small photos as they are; shrink bigger ones to fit the box (shape kept, never cropped).
        Returns (the copy's file name, copied as it is)."""
        ext = os.path.splitext(src)[1].lower()
        tmp = os.path.join(self.cache_dir, f"{key}.{uuid.uuid4().hex}.tmp")   # unique, then moved into place
        try:
            from PIL import Image, ImageOps  # imported here so HA starts even if Pillow is slow to load

            with Image.open(src) as im:
                w, h = im.size
                turned = im.getexif().get(0x0112, 1) in (5, 6, 7, 8)        # EXIF says rotate 90 degrees
                sw, sh = (h, w) if turned else (w, h)                        # size as it will be shown
                if sw <= box[0] and sh <= box[1] and ext in (".jpg", ".jpeg", ".png", ".webp", ".gif"):
                    shutil.copyfile(src, tmp)                                # already small enough
                    name, asis = key + ext, True
                else:
                    scale = min(box[0] / sw, box[1] / sh, 1)
                    tw, th = max(1, int(sw * scale)), max(1, int(sh * scale))
                    if im.format == "JPEG":
                        im.draft("RGB", (th, tw) if turned else (tw, th))   # decode big JPEGs at reduced size
                    icc = im.info.get("icc_profile")
                    im = ImageOps.exif_transpose(im)
                    im.thumbnail(box, Image.Resampling.LANCZOS)
                    if im.mode != "RGB":
                        im = im.convert("RGB")
                    # 0.9.17: high quality, full colour detail, the photo's own colour profile
                    im.save(tmp, "JPEG", quality=92, subsampling=0, optimize=True, **({"icc_profile": icc} if icc else {}))
                    name, asis = key + ".jpg", False
            os.replace(tmp, os.path.join(self.cache_dir, name))
            return name, asis
        except Exception as err:  # noqa: BLE001 - a bad photo must never stop the rescan
            _LOGGER.debug("Could not copy %s: %s", src, err)
            if size <= PHOTO_ORIGINAL_MAX_BYTES:              # small originals are still fine to show as they are
                try:
                    shutil.copyfile(src, tmp)
                    os.replace(tmp, os.path.join(self.cache_dir, key + ext))
                    return key + ext, True
                except OSError:
                    pass
            return None, False
        finally:
            if os.path.exists(tmp):
                self._remove(os.path.basename(tmp))

    def _track(self, name: str, sign: int) -> None:
        """Add (+1) or take away (-1) one copy from the running cache-size total."""
        try:
            size = os.path.getsize(os.path.join(self.cache_dir, name))
        except OSError:
            return
        self.cache_bytes = max(0, self.cache_bytes + sign * size)
        if not name.startswith("logo_"):                  # cached_photos: photos only (not logos / header images)
            self.cache_files = max(0, self.cache_files + sign)

    def _remove(self, name: str) -> None:
        try:
            os.remove(os.path.join(self.cache_dir, name))
        except OSError:
            pass

    def _collect_garbage(self) -> None:
        """Delete copies no photo points to any more (deleted photos, old sizes, folders no longer used)."""
        used = {e["file"] for f in self.index.values() for e in f.values() if e.get("file")} | {
            v["file"] for v in self.logos.values()}
        stems = {os.path.splitext(u)[0] for u in used} | {
            e["key"] for f in self.index.values() for e in f.values() if e.get("direct")}   # 0.10.0b4
        for name in os.listdir(self.cache_dir):
            if name.startswith("thumb_") and name[6:-4] in stems:
                continue                                  # a Catalog thumbnail of a copy still in use
            if name != CACHE_INDEX and name not in used and not name.endswith(".tmp"):
                self._remove(name)

    def _count_cache(self) -> None:
        total = files = 0
        for name in os.listdir(self.cache_dir) if os.path.isdir(self.cache_dir) else []:
            if name != CACHE_INDEX:
                try:
                    total += os.path.getsize(os.path.join(self.cache_dir, name))
                    files += not name.startswith(("logo_", "thumb_"))
                except OSError:
                    pass
        self.cache_bytes, self.cache_files = total, files
        self.direct_files = sum(1 for f in self.index.values() for e in f.values() if e.get("direct"))

    def _move_old_cache(self, old: str) -> None:
        """0.9.17: the cache moves from <media>/.screensaver_cache to /config/.cache (not in backups)."""
        try:
            os.makedirs(os.path.dirname(self.cache_dir), exist_ok=True)
            if not os.path.exists(self.cache_dir):
                shutil.move(old, self.cache_dir)
            else:
                shutil.rmtree(old, ignore_errors=True)
        except OSError as err:
            _LOGGER.warning("Could not move the old photo cache: %s", err)
            shutil.rmtree(old, ignore_errors=True)

    def _load_index(self) -> None:
        try:
            with open(os.path.join(self.cache_dir, CACHE_INDEX), encoding="utf-8") as f:
                data = json.load(f)
            self.index = data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            self.index = {}
        self._count_cache()

    def _save_index(self) -> None:
        path = os.path.join(self.cache_dir, CACHE_INDEX)
        tmp = path + f".{uuid.uuid4().hex}.tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.index, f)
            os.replace(tmp, path)
        except OSError as err:
            _LOGGER.warning("Could not save the photo cache index: %s", err)

    async def async_rebuild_cache(self) -> None:
        """Delete every copy and make them again (the original photos are never touched)."""
        async with self._rescan_lock:
            def wipe() -> None:
                if os.path.isdir(self.cache_dir):
                    for name in os.listdir(self.cache_dir):
                        self._remove(name)
                self.index = {}
                self._count_cache()
            await self.hass.async_add_executor_job(wipe)
            self._notify_all()
        self.start_rescan()

    # ---------------- calendar + weather ----------------
    def calendars_for(self, key: str) -> list[str]:
        """The calendars this screensaver shows, in the order picked in Configure (which sets their colors)."""
        pool = set(self.calendars)
        return [c for c in (self.get(key, "calendars_on") or []) if c in pool]

    async def async_agenda(self, key: str) -> dict:
        days = int(self.get(key, "agenda_days"))
        cals = self.calendars_for(key)                 # none switched on = no calendar data is shared
        cache_key = f"agenda:{days}:{','.join(cals)}"  # screensavers showing the same calendars share one read
        cached = self._data_cache.get(cache_key)
        if cached and (dt_util.utcnow() - cached[0]).total_seconds() < 60:
            return cached[1]
        start = dt_util.start_of_local_day()
        end = start + timedelta(days=days)
        events: list[dict] = []
        if cals:
            try:
                resp = await self.hass.services.async_call(
                    "calendar", "get_events",
                    {"entity_id": cals, "start_date_time": start.isoformat(), "end_date_time": end.isoformat()},
                    blocking=True, return_response=True,
                )
            except Exception as err:  # noqa: BLE001
                # Don't cache or hand out an empty agenda: the tablets keep what they have and try again
                _LOGGER.debug("Calendar read failed: %s", err)
                raise DataUnavailable("calendar") from err
            for cal in cals:
                color = cals.index(cal)                 # colors in the order this screen lists its calendars
                for ev in (resp or {}).get(cal, {}).get("events", []):
                    s, e = str(ev.get("start", "")), str(ev.get("end", ""))
                    events.append({
                        "title": ev.get("summary") or "(no title)",
                        "start": s, "end": e,
                        "all_day": len(s) == 10,
                        "cal": color,
                    })
        result = {"events": events, "days": days}
        self._data_cache[cache_key] = (dt_util.utcnow(), result)
        return result

    async def async_weather(self, ent: str) -> dict:
        if not ent:
            return {}
        cached = self._data_cache.get("wx:" + ent)
        if cached and (dt_util.utcnow() - cached[0]).total_seconds() < 300:
            return cached[1]
        st = self.hass.states.get(ent)
        if not st:
            return {}
        forecast: list = []
        try:
            resp = await self.hass.services.async_call(
                "weather", "get_forecasts", {"entity_id": ent, "type": "daily"},
                blocking=True, return_response=True,
            )
            forecast = (resp or {}).get(ent, {}).get("forecast", [])
        except Exception as err:  # noqa: BLE001
            # Keep handing out the last good weather; with none yet, the tablets keep what they show
            _LOGGER.debug("Forecast read failed: %s", err)
            if cached:
                return cached[1]
            raise DataUnavailable("weather") from err
        if st.state in ("unavailable", "unknown"):
            if cached:
                return cached[1]
            raise DataUnavailable("weather")
        result = {
            "state": st.state,
            "temperature": st.attributes.get("temperature"),
            "unit": st.attributes.get("temperature_unit", ""),
            "forecast": [
                {k: f.get(k) for k in ("datetime", "condition", "temperature", "templow")} for f in forecast[:7]
            ],
        }
        self._data_cache["wx:" + ent] = (dt_util.utcnow(), result)
        return result


CLOCK_STYLE_INDEX = {"Shadow": 1, "Darker shadow": 2, "Glow": 3, "Panel": 4}
LOGO_BOX = (2400, 800)          # bitmap logos are shrunk to fit this (20 % of a 4K screen is about 430 px tall)
LOGO_MAX_PIXELS = 400_000_000   # logos may be bigger than Pillow's photo safety limit (print artwork)
_logo_lock = threading.Lock()


def _shrink_logo(src: str, dest: str) -> None:
    """Shrink a bitmap logo to fit LOGO_BOX and save it as PNG, keeping transparency; odd color modes converted."""
    from PIL import Image, ImageOps
    with _logo_lock:                                  # the pixel limit is global in Pillow: change it briefly
        old = Image.MAX_IMAGE_PIXELS
        Image.MAX_IMAGE_PIXELS = LOGO_MAX_PIXELS
        try:
            im = Image.open(src)
            if im.format == "JPEG":
                im.draft("RGB", LOGO_BOX)             # decode big JPEGs at a reduced size
            im.load()
        finally:
            Image.MAX_IMAGE_PIXELS = old
    with im:
        im = ImageOps.exif_transpose(im)
        if im.mode not in ("RGB", "RGBA", "L", "LA"):
            im = im.convert("RGBA" if ("transparency" in im.info or im.mode in ("P", "PA", "La")) else "RGB")
        if im.width > LOGO_BOX[0] or im.height > LOGO_BOX[1]:
            im.thumbnail(LOGO_BOX, Image.Resampling.LANCZOS)
        im.save(dest, "PNG")


class DataUnavailable(Exception):
    """Calendar or weather couldn't be read right now; the tablets keep showing what they have."""


def heic_ok() -> bool:
    """HEIC (iPhone photos) can be read: pillow-heif is installed (it isn't a requirement of the integration)."""
    try:
        from pillow_heif import register_heif_opener  # noqa: PLC0415
    except ImportError:
        return False
    register_heif_opener()
    return True


def strip_jpeg_metadata(data: bytes) -> bytes:
    """A JPEG without its hidden data (EXIF incl. GPS, XMP, comments), losslessly: the picture isn't touched and the
    colour profile (ICC, APP2) and Adobe colour info (APP14) stay. Unknown layouts come back unchanged."""
    if data[:2] != b"\xff\xd8":
        return data
    out, i, n = bytearray(b"\xff\xd8"), 2, len(data)
    while i + 4 <= n:
        if data[i] != 0xFF:
            return data
        marker = data[i + 1]
        if marker == 0xDA:                       # start of the picture data: the rest as it is
            out += data[i:]
            return bytes(out)
        if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
            out += data[i:i + 2]
            i += 2
            continue
        seg_len = int.from_bytes(data[i + 2:i + 4], "big")
        seg = data[i:i + 2 + seg_len]
        drop = marker == 0xE1 or marker == 0xFE or (0xE3 <= marker <= 0xED) or marker == 0xEF
        if not drop:
            out += seg
        i += 2 + seg_len
    return data


def make_master(blob: bytes, ext: str, folder_path: str, stem: str, limit: int, keep_original: bool) -> str:
    """Executor: save an uploaded photo as its master (see async_add_photo). limit = longest side (0 = no limit).
    Returns the file name it got (a taken name gets " (2)")."""
    from PIL import Image, ImageOps            # noqa: PLC0415
    if ext in (".heic", ".heif"):
        heic_ok()
    try:
        with Image.open(io.BytesIO(blob)) as im:
            im.load()
            fmt, w, h = im.format, *im.size
            orient = im.getexif().get(0x0112, 1)
            icc = im.info.get("icc_profile")
            fits = not limit or max(w, h) <= limit
            os.makedirs(folder_path, exist_ok=True)
            final, n = f"{stem}.jpg", 2
            while os.path.exists(os.path.join(folder_path, final)):
                final = f"{stem} ({n}).jpg"
                n += 1
            dest = os.path.join(folder_path, final)
            if fmt == "JPEG" and fits and orient in (1, None):
                data = strip_jpeg_metadata(blob)                 # kept byte for byte: no quality change at all
                with open(dest + ".tmp", "wb") as f:
                    f.write(data)
            else:
                im = ImageOps.exif_transpose(im)
                if im.mode not in ("RGB", "L"):
                    im = im.convert("RGBA")
                    bg = Image.new("RGB", im.size, (0, 0, 0))
                    bg.paste(im, mask=im.getchannel("A"))
                    im = bg
                if limit and max(im.size) > limit:
                    im.thumbnail((limit, limit), Image.Resampling.LANCZOS)   # shape kept, never cropped
                im.convert("RGB").save(dest + ".tmp", "JPEG", quality=95, subsampling=0, optimize=True,
                                       **({"icc_profile": icc} if icc else {}))
            os.replace(dest + ".tmp", dest)
    except Exception as err:  # noqa: BLE001 - unreadable, or too many pixels to open safely
        raise ValueError("That file isn't a photo that can be read.") from err
    if keep_original:                                             # Keep the originals: hidden, next to the masters
        odir = os.path.join(folder_path, ORIGINALS_FOLDER)
        os.makedirs(odir, exist_ok=True)
        oname, n = f"{stem}{ext}", 2
        while os.path.exists(os.path.join(odir, oname)):
            oname = f"{stem} ({n}){ext}"
            n += 1
        with open(os.path.join(odir, oname), "wb") as f:
            f.write(blob)
    return final
