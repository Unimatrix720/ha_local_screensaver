"""Settings, tablet status and photo handling for HA Local Screensaver."""
from __future__ import annotations

import asyncio
import copy
import hashlib
import hmac
import json
import logging
import os
import secrets
import shutil
import tempfile
import threading
import time
import uuid
from collections.abc import Callable
from datetime import datetime, timedelta

from homeassistant.components import persistent_notification
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import (
    ACCESS_OPEN,
    ACCESS_PAIRING,
    CACHE_FOLDER,
    CACHE_INDEX,
    CORNER_RADIUS,
    DEFAULT_FOLDER,
    DEFAULT_PHOTO_SIZE,
    DEFAULT_KEY,
    DEFAULT_SETTINGS,
    OPT_ACCESS,
    OPT_ALARM_ICONS,
    OPT_ALARM_PANEL,
    OPT_CALENDARS,
    OPT_PHOTO_SIZE,
    OPT_TABLETS,
    PAIR_CODE_GRACE,
    PAIR_MAX_PENDING,
    PHOTO_EXTENSIONS,
    PHOTO_ORIGINAL_MAX_BYTES,
    PHOTO_SIZES,
    STARTUP_RETRIES,
    SHOWING_TIMEOUT,
)

_LOGGER = logging.getLogger(__name__)
STORE_VERSION = 1


class ScreensaverManager:
    """Holds everything the entities and the web page share."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        self._store: Store = Store(hass, STORE_VERSION, "ha_local_screensaver.settings")
        self.default: dict = dict(DEFAULT_SETTINGS)
        self.tablet_settings: dict[str, dict] = {}   # only for tablets with custom settings
        self.custom: dict[str, bool] = {}
        self.status: dict[str, dict] = {}            # last_seen, showing
        self.counters = {"reload": 0, "next": 0}      # bumped by the "all tablets" buttons
        self.tablet_counters: dict[str, dict] = {}
        self.folders: list[str] = [DEFAULT_FOLDER]
        self._listeners: dict[str, list[Callable[[], None]]] = {}
        self._data_cache: dict[str, tuple[datetime, object]] = {}
        self._unsub_timer = None
        self._unsub_cleanup = None
        # Pairing: {slug: {"hash", "paired_at", "ip"}}. Only a hash of each tablet's secret is kept.
        self._pair_store: Store = Store(hass, STORE_VERSION, "ha_local_screensaver.pairing")
        self.paired: dict[str, dict] = {}
        self.pending: dict[str, dict] = {}   # pairing requests waiting for approval, by request id
        # Photo cache: every photo the tablets get is a ready-made copy in the cache folder, made by a rescan.
        # index = {folder: {photo path: {"key": ..., "file": copy name}}}; the tablets' lists come from it.
        self.index: dict[str, dict[str, dict]] = {}
        self.cache_bytes = 0
        self.cache_files = 0
        self.cache_dir = os.path.join(tempfile.gettempdir(), "ha_local_screensaver_cache")   # replaced in async_load
        self.rescan = {"state": "Idle", "done": 0, "total": 0, "last": None}
        self._rescan_lock = asyncio.Lock()
        self._stop = threading.Event()               # set on unload so a running rescan stops
        self.migrated_alarm_panel: str | None = None

    # ---------------- setup ----------------
    @property
    def tablets(self) -> dict[str, str]:
        return dict(self.entry.options.get(OPT_TABLETS, {}))

    @property
    def calendars(self) -> list[str]:
        return list(self.entry.options.get(OPT_CALENDARS, []))

    @property
    def access(self) -> str:
        return ACCESS_PAIRING if self.entry.options.get(OPT_ACCESS) == ACCESS_PAIRING else ACCESS_OPEN

    async def async_load(self) -> None:
        data = await self._store.async_load() or {}
        self.default.update(data.get("default", {}))
        self.tablet_settings = data.get("tablets", {})
        self.custom = data.get("custom", {})
        self.migrated_alarm_panel = self._migrate_alarm_setting()
        for slug in self.tablets:
            self.status.setdefault(slug, {"last_seen": None, "showing": False})
            self.tablet_counters.setdefault(slug, {"reload": 0, "next": 0})
        self.paired = {k: v for k, v in ((await self._pair_store.async_load()) or {}).items() if k in self.tablets}
        await self.hass.async_add_executor_job(self._prepare_media)
        self._unsub_timer = async_track_time_interval(self.hass, self._check_showing, timedelta(seconds=5))
        # Tablets can be served from the cache right away (even if the NAS isn't up yet), then the folders are
        # read once in the background, with a few retries if the photo folder isn't reachable yet.
        self.start_rescan(retries=True)

    async def async_unload(self) -> None:
        self._stop.set()
        if self._unsub_timer:
            self._unsub_timer()
        # Write now instead of waiting for the delayed save, so a reload or restart never loses a change
        await self._store.async_save(self._settings_data())
        await self._pair_store.async_save(self.paired)

    def _media_root(self) -> str | None:
        dirs = self.hass.config.media_dirs or {}
        return dirs.get("local") or next(iter(dirs.values()), None)

    def _prepare_media(self) -> None:
        """Create the default photo folder with a sample photo, find the cache, and list the folders."""
        old_tmp_cache = os.path.join(tempfile.gettempdir(), "ha_local_screensaver_cache")   # used before 0.3.2
        if os.path.isdir(old_tmp_cache):
            shutil.rmtree(old_tmp_cache, ignore_errors=True)
        root = self._media_root()
        if root:
            self.cache_dir = os.path.join(root, CACHE_FOLDER)
        self._load_index()
        if not root:
            return
        default_dir = os.path.join(root, DEFAULT_FOLDER)
        if not os.path.isdir(default_dir):
            try:
                os.makedirs(default_dir, exist_ok=True)
                demo = os.path.join(os.path.dirname(__file__), "demo", "welcome.jpg")
                if os.path.isfile(demo):
                    shutil.copy(demo, os.path.join(default_dir, "welcome.jpg"))
            except OSError as err:
                _LOGGER.warning("Could not create %s: %s", default_dir, err)
        self.folders = self._scan_folders(root)

    def _scan_folders(self, root: str) -> list[str]:
        found: list[str] = []
        for cur, dirs, _files in os.walk(root):
            depth = os.path.relpath(cur, root).count(os.sep)
            dirs[:] = sorted(d for d in dirs if not d.startswith((".", "@", "#")))
            if cur != root and os.path.basename(cur) != CACHE_FOLDER:
                found.append(os.path.relpath(cur, root).replace(os.sep, "/"))
            if depth >= 2:
                dirs[:] = []
        return found or [DEFAULT_FOLDER]

    def folders_in_use(self) -> list[str]:
        """Photo folders picked on the Default device or any custom tablet."""
        used = {self.get(DEFAULT_KEY, "photo_folder")} | {self.get(s, "photo_folder") for s in self.tablets}
        return sorted(f for f in used if f)

    # ---------------- listeners ----------------
    @callback
    def async_add_listener(self, key: str, cb: Callable[[], None]) -> Callable[[], None]:
        self._listeners.setdefault(key, []).append(cb)
        return lambda: self._listeners[key].remove(cb)

    @callback
    def _notify_all(self) -> None:
        for k in [DEFAULT_KEY, *self.tablets]:
            for cb in list(self._listeners.get(k, [])):
                cb()

    @callback
    def _notify(self, key: str) -> None:
        keys = [key]
        if key == DEFAULT_KEY:   # tablets that follow the defaults show the new values too
            keys += [s for s in self.tablets if not self.custom.get(s)]
        for k in keys:
            for cb in list(self._listeners.get(k, [])):
                cb()

    # ---------------- settings ----------------
    def effective(self, key: str) -> dict:
        if key != DEFAULT_KEY and self.custom.get(key) and key in self.tablet_settings:
            merged = dict(self.default)
            merged.update(self.tablet_settings[key])
            return merged
        return self.default

    def get(self, key: str, field: str):
        return self.effective(key).get(field, DEFAULT_SETTINGS[field])

    @callback
    def set(self, key: str, field: str, value) -> None:
        if key == DEFAULT_KEY:
            self.default[field] = value
        else:
            if not self.custom.get(key):          # first change on a tablet: start from the defaults
                self.tablet_settings[key] = copy.deepcopy(self.default)
                self.custom[key] = True
            self.tablet_settings.setdefault(key, copy.deepcopy(self.default))[field] = value
        self._save()
        self._notify(key)
        if field == "photo_folder" and value and value not in self.index:
            self.start_rescan([value])           # a folder no tablet used before: make its copies now

    @callback
    def set_custom(self, key: str, on: bool) -> None:
        if on and not self.custom.get(key):
            self.tablet_settings[key] = copy.deepcopy(self.default)
        if not on:
            self.tablet_settings.pop(key, None)
        self.custom[key] = on
        self._save()
        self._notify(key)

    @callback
    def remove_tablet_data(self, slug: str) -> None:
        self.tablet_settings.pop(slug, None)
        self.custom.pop(slug, None)
        self._save()
        if self.paired.pop(slug, None) is not None:
            self._save_pairing()
        self.pending = {p: r for p, r in self.pending.items() if r["tablet"] != slug}
        persistent_notification.async_dismiss(self.hass, f"ha_local_screensaver_pair_{slug}")

    @callback
    def _save(self) -> None:
        self._store.async_delay_save(self._settings_data, 1)

    def _settings_data(self) -> dict:
        return {"default": self.default, "tablets": self.tablet_settings, "custom": self.custom}

    def _migrate_alarm_setting(self) -> str | None:
        """0.3.0 kept an 'alarm_entity' per device. 0.3.1 has one panel in Configure plus a Show alarm switch.
        Turns each device's old pick into Show alarm on/off and returns the panel to move into Configure."""
        found = None
        dicts = [self.default] + list(self.tablet_settings.values())
        for d in dicts:
            if d.get("alarm_entity") and not found:
                found = d["alarm_entity"]
        moved = False
        for d in dicts:
            if "alarm_entity" in d:
                d["show_alarm"] = bool(d.pop("alarm_entity"))
                moved = True
        if moved:
            self._save()
        return found

    # ---------------- pairing ----------------
    @callback
    def _save_pairing(self) -> None:
        self._pair_store.async_delay_save(lambda: self.paired, 1)

    def is_paired(self, slug: str) -> bool:
        return slug in self.paired

    def check_secret(self, slug: str, secret: str | None) -> bool:
        """True if this browser holds the secret the tablet got when it was paired."""
        rec = self.paired.get(slug)
        if not rec or not secret:
            return False
        digest = hashlib.sha256(secret.encode()).hexdigest()
        return hmac.compare_digest(digest, rec["hash"])

    def _drop_expired(self) -> None:
        now = time.monotonic()
        for pid in [p for p, r in self.pending.items() if r["expires"] < now]:
            self.pending.pop(pid, None)

    @callback
    def pair_start(self, slug: str, ip: str) -> dict:
        """A tablet asks to pair. Returns its request id and the code to show.
        One waiting request per device address: asking again from the same address replaces it (new code),
        but another device asking as the same tablet can't touch it. When the list is full the oldest goes."""
        self._drop_expired()
        for pid in [p for p, r in self.pending.items() if r["ip"] == ip and r["secret"] is None]:
            self.pending.pop(pid, None)
        while len(self.pending) >= PAIR_MAX_PENDING:
            oldest = min(self.pending, key=lambda p: self.pending[p]["created"])
            self.pending.pop(oldest, None)
        used = {r["code"] for r in self.pending.values()}
        code = f"{secrets.randbelow(1_000_000):06d}"
        while code in used:
            code = f"{secrets.randbelow(1_000_000):06d}"
        pid = secrets.token_urlsafe(24)
        now = time.monotonic()
        self.pending[pid] = {"tablet": slug, "code": code, "ip": ip, "created": now,
                             "expires": now + PAIR_CODE_GRACE, "secret": None}
        name = self.tablets.get(slug, slug)
        persistent_notification.async_create(            # same id per tablet: replaced, never stacked
            self.hass,
            (f"A screensaver at {ip} is asking to pair as **{name}**. If that's your tablet, go to "
             "Settings → Devices & services → HA Local Screensaver → Configure → Pair a tablet, "
             "and enter the code shown on its screen. The code stays valid while the tablet shows it."),
            title=f"{name} tablet wants to pair",
            notification_id=f"ha_local_screensaver_pair_{slug}",
        )
        return {"id": pid, "code": code}

    def pending_list(self) -> list[dict]:
        self._drop_expired()
        return [r for r in self.pending.values() if r["secret"] is None]

    @callback
    def approve(self, code: str) -> dict | None:
        """Approve the waiting request with this code. Returns the request, or None if no match."""
        self._drop_expired()
        code = "".join(ch for ch in str(code) if ch.isdigit())
        for req in self.pending.values():
            if req["secret"] is None and hmac.compare_digest(req["code"], code):
                secret = secrets.token_urlsafe(32)          # 256-bit secret, only ever sent to this tablet
                req["secret"] = secret
                req["expires"] = time.monotonic() + 120     # tablet collects it within 2 minutes
                self.paired[req["tablet"]] = {
                    "hash": hashlib.sha256(secret.encode()).hexdigest(),
                    "paired_at": dt_util.utcnow().isoformat(),
                    "ip": req["ip"],
                }
                self._save_pairing()
                persistent_notification.async_dismiss(self.hass, f"ha_local_screensaver_pair_{req['tablet']}")
                self._notify(req["tablet"])
                return req
        return None

    @callback
    def pair_collect(self, pid: str) -> tuple[str, str | None, str | None]:
        """The tablet checks on its request: ('waiting'|'expired'|'paired', slug, secret)."""
        self._drop_expired()
        req = self.pending.get(pid)
        if not req:
            return "expired", None, None
        if req["secret"] is None:
            req["expires"] = time.monotonic() + PAIR_CODE_GRACE     # still on screen: the code stays valid
            return "waiting", req["tablet"], None
        self.pending.pop(pid, None)                        # the secret is handed over only once
        return "paired", req["tablet"], req["secret"]

    @callback
    def clear_pairing_requests(self) -> None:
        """Throw away every waiting request (paired tablets are not affected)."""
        tablets = {r["tablet"] for r in self.pending.values()} | set(self.tablets)
        self.pending = {p: r for p, r in self.pending.items() if r["secret"] is not None}   # keep approved hand-overs
        for slug in tablets:
            persistent_notification.async_dismiss(self.hass, f"ha_local_screensaver_pair_{slug}")

    @callback
    def unpair(self, slug: str) -> None:
        if self.paired.pop(slug, None) is not None:
            self._save_pairing()
            self.tablet_counters.setdefault(slug, {"reload": 0, "next": 0})["reload"] += 1
            self._notify(slug)

    # ---------------- tablet status ----------------
    @callback
    def seen(self, slug: str) -> None:
        if slug not in self.tablets:
            return
        st = self.status.setdefault(slug, {"last_seen": None, "showing": False})
        was = st["showing"]
        st["last_seen"] = dt_util.utcnow()
        st["showing"] = True
        if not was:
            self._notify(slug)

    @callback
    def bye(self, slug: str) -> None:
        st = self.status.get(slug)
        if st and st["showing"]:
            st["showing"] = False
            self._notify(slug)

    @callback
    def _check_showing(self, _now=None) -> None:
        now = dt_util.utcnow()
        for slug, st in self.status.items():
            if st["showing"] and (not st["last_seen"] or (now - st["last_seen"]).total_seconds() > SHOWING_TIMEOUT):
                st["showing"] = False
                self._notify(slug)

    @callback
    def bump(self, key: str, what: str) -> None:
        if key == DEFAULT_KEY:
            self.counters[what] += 1
        else:
            self.tablet_counters.setdefault(key, {"reload": 0, "next": 0})[what] += 1

    def counter(self, key: str, what: str) -> int:
        return self.counters[what] + self.tablet_counters.get(key, {}).get(what, 0)

    # ---------------- what the page gets ----------------
    def page_settings(self, key: str) -> dict:
        s = self.effective(key)
        return {
            "card_side": "left" if s["card_side"] == "Left" else "right",
            "show_clock": bool(s["show_clock"]),
            "show_weather": bool(s["show_weather"]),
            "show_calendar": bool(s["show_calendar"]),
            "clock_over_photo": s["clock_position"] == "Over photo",
            "clock_style": (CLOCK_STYLE_INDEX.get(s["clock_style"], 3)),
            "weather_first": s["card_order"] == "Weather on top",
            "card_width": float(s["card_width"]),
            "interval": float(s["photo_interval"]),
            "days": int(s["agenda_days"]),
            "folder": s["photo_folder"],
            "weather": self.weather_entity(key),
            "alarm": bool(self.alarm_panel and s.get("show_alarm", True)),
            "alarm_corner": s.get("alarm_position", "Bottom corner") != "Card stack",
            "edge_fade": self._edge_fade(s),
            "corner_radius": CORNER_RADIUS.get(s.get("photo_corners", "No radius"), 0.0),
        }

    @staticmethod
    def _edge_fade(s: dict) -> float:
        """Share of the photo's shorter side that fades out (0 for Hard)."""
        edges = s.get("photo_edges", "Hard")
        if edges == "Medium":
            return float(s.get("edge_medium", 3)) / 100
        if edges == "Soft":
            return float(s.get("edge_soft", 10)) / 100
        return 0.0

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
        """State of the alarm panel for this tablet (e.g. armed_away), 'unavailable' if missing, None if hidden."""
        ent = self.alarm_panel
        if not ent or not self.effective(key).get("show_alarm", True):
            return None
        st = self.hass.states.get(ent)
        return st.state if st else "unavailable"

    def weather_entity(self, key: str) -> str:
        ent = self.get(key, "weather_entity")
        if ent and self.hass.states.get(ent):
            return ent
        ids = sorted(self.hass.states.async_entity_ids("weather"))
        return ids[0] if ids else ""

    # ---------------- photos ----------------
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
            for cur, dirs, files in os.walk(base):
                dirs[:] = [d for d in dirs if not d.startswith((".", "@", "#"))]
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
        """The ready-made copy for one photo, or None. Only files listed in the index are ever served."""
        ent = self.index.get(folder, {}).get(rel)
        if not ent:
            return None
        path = os.path.join(self.cache_dir, ent["file"])
        return path if os.path.isfile(path) else None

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
        """Runs in the executor. Returns False if a folder couldn't be read (its old copies are kept)."""
        box = PHOTO_SIZES[self.photo_size]
        tag = f"{box[0]}x{box[1]}"
        os.makedirs(self.cache_dir, exist_ok=True)
        all_ok = True
        self._publish("Scanning folders")
        todo: list[tuple[str, str, str, str, int]] = []
        for folder in folders:
            rels = self._list_photos(folder)
            if rels is None:
                all_ok = False                                  # unreadable: keep serving what we have
                continue
            base = self._folder_path(folder)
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
                if prev and prev["key"] == key and os.path.isfile(os.path.join(self.cache_dir, prev["file"])):
                    keep[rel] = prev                            # unchanged: reuse the copy
                else:
                    todo.append((folder, rel, src, key, st.st_size))
            # Deleted photos drop out now; changed/new ones are added as their copies are made
            replaced = {rel: old[rel] for f, rel, *_ in todo if f == folder and rel in old}
            self.index[folder] = {**keep, **replaced}           # keep showing the old copy until the new one is ready
        self.rescan.update(done=0, total=len(todo))
        last = time.monotonic()
        for n, (folder, rel, src, key, size) in enumerate(todo, 1):
            if self._stop.is_set():
                return True
            made = self._make_copy(src, key, size, box)
            entries = dict(self.index.get(folder, {}))
            prev = entries.get(rel)
            # Keep Photo cache size moving during the rescan (an exact recount runs at the end)
            if made:
                entries[rel] = {"key": key, "file": made}
                self._track(made, +1)
                if prev and prev["file"] != made:
                    self._track(prev["file"], -1)
                    self._remove(prev["file"])
            elif prev:
                entries.pop(rel, None)
                self._track(prev["file"], -1)
                self._remove(prev["file"])
            self.index[folder] = entries
            self.rescan["done"] = n
            if time.monotonic() - last > 2 or n == len(todo):
                last = time.monotonic()
                self._publish(f"Resizing {n} of {len(todo)}")
        if full:
            self.index = {f: v for f, v in self.index.items() if f in folders}
            self._collect_garbage()
        self._save_index()
        self._count_cache()
        return all_ok

    def _make_copy(self, src: str, key: str, size: int, box: tuple[int, int]) -> str | None:
        """Copy small photos as they are; shrink bigger ones to fit the box. Returns the copy's file name."""
        ext = os.path.splitext(src)[1].lower()
        tmp = os.path.join(self.cache_dir, f"{key}.{uuid.uuid4().hex}.tmp")   # unique, then moved into place
        try:
            from PIL import Image, ImageOps  # imported here so HA starts even if Pillow is slow to load

            with Image.open(src) as im:
                w, h = im.size
                turned = im.getexif().get(0x0112, 1) in (5, 6, 7, 8)        # EXIF says rotate 90 degrees
                sw, sh = (h, w) if turned else (w, h)                        # size as it will be shown
                if sw <= box[0] and sh <= box[1]:
                    shutil.copyfile(src, tmp)                                # already small enough
                    name = key + ext
                else:
                    scale = min(box[0] / sw, box[1] / sh)
                    tw, th = max(1, int(sw * scale)), max(1, int(sh * scale))
                    if im.format == "JPEG":
                        im.draft("RGB", (th, tw) if turned else (tw, th))   # decode big JPEGs at reduced size
                    im = ImageOps.exif_transpose(im)
                    im.thumbnail(box, Image.Resampling.LANCZOS)
                    if im.mode != "RGB":
                        im = im.convert("RGB")
                    im.save(tmp, "JPEG", quality=85, optimize=True)
                    name = key + ".jpg"
            os.replace(tmp, os.path.join(self.cache_dir, name))
            return name
        except Exception as err:  # noqa: BLE001 - a bad photo must never stop the rescan
            _LOGGER.debug("Could not copy %s: %s", src, err)
            if size <= PHOTO_ORIGINAL_MAX_BYTES:              # small originals are still fine to show as they are
                try:
                    shutil.copyfile(src, tmp)
                    os.replace(tmp, os.path.join(self.cache_dir, key + ext))
                    return key + ext
                except OSError:
                    pass
            return None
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
        self.cache_files = max(0, self.cache_files + sign)

    def _remove(self, name: str) -> None:
        try:
            os.remove(os.path.join(self.cache_dir, name))
        except OSError:
            pass

    def _collect_garbage(self) -> None:
        """Delete copies no photo points to any more (deleted photos, old sizes, folders no longer used)."""
        used = {e["file"] for f in self.index.values() for e in f.values()}
        for name in os.listdir(self.cache_dir):
            if name != CACHE_INDEX and name not in used and not name.endswith(".tmp"):
                self._remove(name)

    def _count_cache(self) -> None:
        total = files = 0
        for name in os.listdir(self.cache_dir) if os.path.isdir(self.cache_dir) else []:
            if name != CACHE_INDEX:
                try:
                    total += os.path.getsize(os.path.join(self.cache_dir, name))
                    files += 1
                except OSError:
                    pass
        self.cache_bytes, self.cache_files = total, files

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
    async def async_agenda(self, days: int) -> dict:
        cache_key = f"agenda:{days}:{','.join(self.calendars)}"
        cached = self._data_cache.get(cache_key)
        if cached and (dt_util.utcnow() - cached[0]).total_seconds() < 60:
            return cached[1]
        cals = self.calendars                         # none picked = no calendar data is shared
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
            for idx, cal in enumerate(cals):
                for ev in (resp or {}).get(cal, {}).get("events", []):
                    s, e = str(ev.get("start", "")), str(ev.get("end", ""))
                    events.append({
                        "title": ev.get("summary") or "(no title)",
                        "start": s, "end": e,
                        "all_day": len(s) == 10,
                        "cal": idx,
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


class DataUnavailable(Exception):
    """Calendar or weather couldn't be read right now; the tablets keep showing what they have."""
