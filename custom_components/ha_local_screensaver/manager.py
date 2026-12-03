"""Settings, tablet status and photo handling for HA Local Screensaver."""
from __future__ import annotations

import copy
import hashlib
import logging
import os
import shutil
import tempfile
from collections.abc import Callable
from datetime import datetime, timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import (
    DEFAULT_FOLDER,
    DEFAULT_KEY,
    DEFAULT_SETTINGS,
    OPT_CALENDARS,
    OPT_TABLETS,
    PHOTO_EXTENSIONS,
    PHOTO_MAX_SIZE,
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
        self.cache_dir = os.path.join(tempfile.gettempdir(), "ha_local_screensaver_cache")

    # ---------------- setup ----------------
    @property
    def tablets(self) -> dict[str, str]:
        return dict(self.entry.options.get(OPT_TABLETS, {}))

    @property
    def calendars(self) -> list[str]:
        return list(self.entry.options.get(OPT_CALENDARS, []))

    async def async_load(self) -> None:
        data = await self._store.async_load() or {}
        self.default.update(data.get("default", {}))
        self.tablet_settings = data.get("tablets", {})
        self.custom = data.get("custom", {})
        for slug in self.tablets:
            self.status.setdefault(slug, {"last_seen": None, "showing": False})
            self.tablet_counters.setdefault(slug, {"reload": 0, "next": 0})
        await self.hass.async_add_executor_job(self._prepare_media)
        self._unsub_timer = async_track_time_interval(self.hass, self._check_showing, timedelta(seconds=5))

    def async_unload(self) -> None:
        if self._unsub_timer:
            self._unsub_timer()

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

    @callback
    def _save(self) -> None:
        self._store.async_delay_save(
            lambda: {"default": self.default, "tablets": self.tablet_settings, "custom": self.custom}, 1
        )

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
        }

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
        stat = os.stat(src)
        key = hashlib.sha1(f"{src}|{stat.st_mtime}|{stat.st_size}".encode()).hexdigest()
        os.makedirs(self.cache_dir, exist_ok=True)
        dest = os.path.join(self.cache_dir, key + ".jpg")
        if os.path.isfile(dest):
            return dest
        try:
            from PIL import Image, ImageOps  # imported here so HA starts even if Pillow is slow to load

            with Image.open(src) as im:
                im = ImageOps.exif_transpose(im)
                im.thumbnail(PHOTO_MAX_SIZE)
                if im.mode != "RGB":
                    im = im.convert("RGB")
                tmp = dest + ".tmp"
                im.save(tmp, "JPEG", quality=85, optimize=True)
                os.replace(tmp, dest)
            return dest
        except Exception as err:  # noqa: BLE001 - a bad photo must never break the page
            _LOGGER.debug("Could not resize %s: %s", src, err)
            return src

    # ---------------- calendar + weather ----------------
    async def async_agenda(self, days: int) -> dict:
        cache_key = f"agenda:{days}:{','.join(self.calendars)}"
        cached = self._data_cache.get(cache_key)
        if cached and (dt_util.utcnow() - cached[0]).total_seconds() < 60:
            return cached[1]
        cals = self.calendars or sorted(self.hass.states.async_entity_ids("calendar"))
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
