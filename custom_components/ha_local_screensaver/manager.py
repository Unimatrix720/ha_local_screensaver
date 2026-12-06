"""Settings, tablet status and photo handling for HA Local Screensaver."""
from __future__ import annotations

import copy
import hashlib
import hmac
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
    CACHE_MAX_AGE_DAYS,
    CACHE_MAX_BYTES,
    DEFAULT_FOLDER,
    DEFAULT_KEY,
    DEFAULT_SETTINGS,
    OPT_ACCESS,
    OPT_ALARM_ICONS,
    OPT_ALARM_PANEL,
    OPT_CALENDARS,
    OPT_TABLETS,
    PAIR_CODE_MINUTES,
    PAIR_MAX_PENDING,
    PHOTO_EXTENSIONS,
    PHOTO_MAX_SIZE,
    PHOTO_ORIGINAL_MAX_BYTES,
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
        self._photo_cache: dict[str, tuple[datetime, list[str]]] = {}
        self._data_cache: dict[str, tuple[datetime, object]] = {}
        self._unsub_timer = None
        self._unsub_cleanup = None
        # Pairing: {slug: {"hash", "paired_at", "ip"}}. Only a hash of each tablet's secret is kept.
        self._pair_store: Store = Store(hass, STORE_VERSION, "ha_local_screensaver.pairing")
        self.paired: dict[str, dict] = {}
        self.pending: dict[str, dict] = {}   # pairing requests waiting for approval, by request id
        # Photo cache bookkeeping (resizing runs in executor threads)
        self._resize_locks: dict[str, threading.Lock] = {}
        self._resize_locks_guard = threading.Lock()
        self.cache_bytes = 0
        self.cache_files = 0
        self.cache_dir = os.path.join(tempfile.gettempdir(), "ha_local_screensaver_cache")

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
        # Cache cleanup at startup (in the background) and every 6 hours
        self.entry.async_create_background_task(self.hass, self.async_clean_cache(), "ha_local_screensaver cache cleanup")
        self._unsub_cleanup = async_track_time_interval(self.hass, self._scheduled_cleanup, timedelta(hours=6))

    async def async_unload(self) -> None:
        if self._unsub_timer:
            self._unsub_timer()
        if self._unsub_cleanup:
            self._unsub_cleanup()
        # Write now instead of waiting for the delayed save, so a reload or restart never loses a change
        await self._store.async_save(self._settings_data())
        await self._pair_store.async_save(self.paired)

    async def _scheduled_cleanup(self, _now=None) -> None:
        await self.async_clean_cache()

    def _media_root(self) -> str | None:
        dirs = self.hass.config.media_dirs or {}
        return dirs.get("local") or next(iter(dirs.values()), None)

    def _prepare_media(self) -> None:
        """Create the default photo folder with a sample photo, and list the folders."""
        root = self._media_root()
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
            if cur != root:
                found.append(os.path.relpath(cur, root).replace(os.sep, "/"))
            if depth >= 2:
                dirs[:] = []
        return found or [DEFAULT_FOLDER]

    async def async_refresh_folders(self) -> None:
        root = self._media_root()
        if root:
            self.folders = await self.hass.async_add_executor_job(self._scan_folders, root)

    # ---------------- listeners ----------------
    @callback
    def async_add_listener(self, key: str, cb: Callable[[], None]) -> Callable[[], None]:
        self._listeners.setdefault(key, []).append(cb)
        return lambda: self._listeners[key].remove(cb)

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
        for d in dicts:
            if "alarm_entity" in d:
                d["show_alarm"] = bool(d.pop("alarm_entity"))
        if found or any("show_alarm" in d for d in dicts):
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
    def pair_start(self, slug: str, ip: str) -> dict | None:
        """A tablet asks to pair. Returns its request id and the code to show, or None if too busy."""
        self._drop_expired()
        # One waiting request per tablet and per address: a new one replaces the old
        for pid in [p for p, r in self.pending.items() if r["tablet"] == slug or r["ip"] == ip]:
            self.pending.pop(pid, None)
        if len(self.pending) >= PAIR_MAX_PENDING:
            return None
        used = {r["code"] for r in self.pending.values()}
        code = f"{secrets.randbelow(1_000_000):06d}"
        while code in used:
            code = f"{secrets.randbelow(1_000_000):06d}"
        pid = secrets.token_urlsafe(24)
        expires_in = PAIR_CODE_MINUTES * 60
        self.pending[pid] = {"tablet": slug, "code": code, "ip": ip,
                             "expires": time.monotonic() + expires_in, "secret": None}
        name = self.tablets.get(slug, slug)
        persistent_notification.async_create(
            self.hass,
            (f"A screensaver at {ip} is asking to pair as **{name}**. If that's your tablet, go to "
             "Settings → Devices & services → HA Local Screensaver → Configure → Pair a tablet, "
             f"and enter the code shown on its screen. The code expires in {PAIR_CODE_MINUTES} minutes."),
            title=f"{name} tablet wants to pair",
            notification_id=f"ha_local_screensaver_pair_{slug}",
        )
        return {"id": pid, "code": code, "expires_in": expires_in}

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
            return "waiting", req["tablet"], None
        self.pending.pop(pid, None)                        # the secret is handed over only once
        return "paired", req["tablet"], req["secret"]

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
        }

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
        return path

    def _list_photos(self, folder: str) -> list[str]:
        base = self._folder_path(folder)
        if not base or not os.path.isdir(base):
            return []
        out: list[str] = []
        for cur, dirs, files in os.walk(base):
            dirs[:] = [d for d in dirs if not d.startswith((".", "@", "#"))]
            if os.path.relpath(cur, base).count(os.sep) >= 3:
                dirs[:] = []
            for f in files:
                if f.lower().endswith(PHOTO_EXTENSIONS) and not f.startswith("."):
                    out.append(os.path.relpath(os.path.join(cur, f), base).replace(os.sep, "/"))
        return sorted(out)

    async def async_photos(self, folder: str, max_age: int = 60) -> list[str]:
        cached = self._photo_cache.get(folder)
        if cached and (dt_util.utcnow() - cached[0]).total_seconds() < max_age:
            return cached[1]
        photos = await self.hass.async_add_executor_job(self._list_photos, folder)
        self._photo_cache[folder] = (dt_util.utcnow(), photos)
        return photos

    def photo_file(self, folder: str, rel: str) -> str | None:
        """Return a resized copy of one photo (made once, then reused). Runs in the executor."""
        base = self._folder_path(folder)
        if not base:
            return None
        src = os.path.realpath(os.path.join(base, rel))
        if os.path.commonpath([src, base]) != base or not os.path.isfile(src):
            return None
        if not src.lower().endswith(PHOTO_EXTENSIONS):
            return None
        try:
            stat = os.stat(src)
        except OSError:
            return None                                       # NAS went away mid-request
        key = hashlib.sha1(f"{src}|{stat.st_mtime}|{stat.st_size}".encode()).hexdigest()
        os.makedirs(self.cache_dir, exist_ok=True)
        dest = os.path.join(self.cache_dir, key + ".jpg")
        if self._use_cached(dest):
            return dest
        # Only one thread resizes a given photo; others wait and then reuse its result
        with self._resize_locks_guard:
            lock = self._resize_locks.setdefault(key, threading.Lock())
        with lock:
            try:
                if self._use_cached(dest):
                    return dest
                return self._resize(src, dest, stat.st_size)
            finally:
                with self._resize_locks_guard:
                    self._resize_locks.pop(key, None)

    @staticmethod
    def _use_cached(dest: str) -> bool:
        if not os.path.isfile(dest):
            return False
        try:
            os.utime(dest)                                    # mark as recently used for cleanup
        except OSError:
            pass
        return True

    def _resize(self, src: str, dest: str, size: int) -> str | None:
        tmp = f"{dest}.{uuid.uuid4().hex}.tmp"                # unique per attempt, then moved into place
        try:
            from PIL import Image, ImageOps  # imported here so HA starts even if Pillow is slow to load

            with Image.open(src) as im:
                im = ImageOps.exif_transpose(im)
                im.thumbnail(PHOTO_MAX_SIZE)
                if im.mode != "RGB":
                    im = im.convert("RGB")
                im.save(tmp, "JPEG", quality=85, optimize=True)
            os.replace(tmp, dest)
            return dest
        except Exception as err:  # noqa: BLE001 - a bad photo must never break the page
            _LOGGER.debug("Could not resize %s: %s", src, err)
            # Small originals are still fine to send; big ones are skipped so the tablet doesn't choke
            return src if size <= PHOTO_ORIGINAL_MAX_BYTES else None
        finally:
            if os.path.exists(tmp):
                try:
                    os.remove(tmp)
                except OSError:
                    pass

    # ---------------- photo cache cleanup ----------------
    async def async_clean_cache(self, clear_all: bool = False) -> None:
        await self.hass.async_add_executor_job(self._clean_cache, clear_all)
        self._notify(DEFAULT_KEY)

    def _clean_cache(self, clear_all: bool = False) -> None:
        """Remove leftovers, copies unused for 30 days, then oldest-used until under the size limit.
        Only touches the integration's own cache folder, never the original photos."""
        if not os.path.isdir(self.cache_dir):
            self.cache_bytes = self.cache_files = 0
            return
        now = time.time()
        files = []
        for name in os.listdir(self.cache_dir):
            path = os.path.join(self.cache_dir, name)
            try:
                st = os.stat(path)
            except OSError:
                continue
            stale_tmp = name.endswith(".tmp") and now - st.st_mtime > 3600
            too_old = now - st.st_mtime > CACHE_MAX_AGE_DAYS * 86400
            if clear_all or stale_tmp or too_old:
                try:
                    os.remove(path)
                except OSError:
                    pass
                continue
            if name.endswith(".jpg"):
                files.append((st.st_mtime, st.st_size, path))
        total = sum(f[1] for f in files)
        files.sort()                                          # oldest-used first
        while files and total > CACHE_MAX_BYTES:
            _m, size, path = files.pop(0)
            try:
                os.remove(path)
                total -= size
            except OSError:
                pass
        self.cache_bytes, self.cache_files = total, len(files)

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
                _LOGGER.debug("Calendar read failed: %s", err)
                resp = {}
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
            _LOGGER.debug("Forecast read failed: %s", err)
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
