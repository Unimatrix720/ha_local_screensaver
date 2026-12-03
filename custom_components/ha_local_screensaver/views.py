"""Web page and data endpoints for the tablets. Home network only, no login needed."""
from __future__ import annotations

import os
import re
from ipaddress import ip_address

from aiohttp import web

from homeassistant.components.http import HomeAssistantView
from homeassistant.core import HomeAssistant
from homeassistant.helpers.network import is_cloud_connection
from homeassistant.util.network import is_local

from .const import DEFAULT_KEY, DOMAIN, VERSION

NO_STORE = {"Cache-Control": "no-store, max-age=0"}
_SLUG = re.compile(r"[^a-z0-9_]")


def _manager(hass: HomeAssistant):
    return hass.data.get(DOMAIN, {}).get("manager")


def _local_only(hass: HomeAssistant, request: web.Request) -> bool:
    """True only for devices on the home network (never Nabu Casa or the internet)."""
    if is_cloud_connection(hass):
        return False
    try:
        return is_local(ip_address(request.remote or ""))
    except ValueError:
        return False


def _tablet(request: web.Request, mgr) -> str:
    slug = _SLUG.sub("", (request.query.get("tablet") or "").lower())
    return slug if slug and slug in mgr.tablets else DEFAULT_KEY


class _Base(HomeAssistantView):
    requires_auth = False
    cors_allowed = False

    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass

    def _guard(self, request: web.Request):
        hass = self.hass
        if not _local_only(hass, request):
            return None, None, web.Response(status=404)
        mgr = _manager(hass)
        if mgr is None:
            return None, None, web.json_response({"error": "not set up"}, status=503, headers=NO_STORE)
        return hass, mgr, None


class PageView(_Base):
    url = "/ha_local_screensaver"
    extra_urls = ["/ha_local_screensaver/"]
    name = "ha_local_screensaver:page"

    async def get(self, request: web.Request) -> web.Response:
        hass, _mgr, err = self._guard(request)
        if err:
            return err
        path = os.path.join(os.path.dirname(__file__), "www", "index.html")
        html = await hass.async_add_executor_job(_read, path)
        return web.Response(text=html, content_type="text/html", headers=NO_STORE)


def _read(path: str) -> str:
    with open(path, encoding="utf-8") as f:
        return f.read()


class ConfigView(_Base):
    url = "/api/ha_local_screensaver/config"
    name = "api:ha_local_screensaver:config"

    async def get(self, request: web.Request) -> web.Response:
        _hass, mgr, err = self._guard(request)
        if err:
            return err
        key = _tablet(request, mgr)
        if key != DEFAULT_KEY:
            mgr.seen(key)
        return web.json_response({
            "version": VERSION,
            "tablet": key,
            "settings": mgr.page_settings(key),
            "reload": mgr.counter(key, "reload"),
            "next": mgr.counter(key, "next"),
        }, headers=NO_STORE)


class ByeView(_Base):
    url = "/api/ha_local_screensaver/bye"
    name = "api:ha_local_screensaver:bye"

    async def post(self, request: web.Request) -> web.Response:
        _hass, mgr, err = self._guard(request)
        if err:
            return err
        key = _tablet(request, mgr)
        if key != DEFAULT_KEY:
            mgr.bye(key)
        return web.Response(status=204)


class PhotosView(_Base):
    url = "/api/ha_local_screensaver/photos"
    name = "api:ha_local_screensaver:photos"

    async def get(self, request: web.Request) -> web.Response:
        _hass, mgr, err = self._guard(request)
        if err:
            return err
        key = _tablet(request, mgr)
        photos = await mgr.async_photos(mgr.get(key, "photo_folder"))
        return web.json_response({"photos": photos}, headers=NO_STORE)


class PhotoView(_Base):
    url = "/api/ha_local_screensaver/photo"
    name = "api:ha_local_screensaver:photo"

    async def get(self, request: web.Request) -> web.StreamResponse:
        hass, mgr, err = self._guard(request)
        if err:
            return err
        key = _tablet(request, mgr)
        rel = request.query.get("p", "")
        path = await hass.async_add_executor_job(mgr.photo_file, mgr.get(key, "photo_folder"), rel)
        if not path:
            return web.Response(status=404)
        return web.FileResponse(path, headers={"Cache-Control": "private, max-age=3600"})


class AgendaView(_Base):
    url = "/api/ha_local_screensaver/agenda"
    name = "api:ha_local_screensaver:agenda"

    async def get(self, request: web.Request) -> web.Response:
        _hass, mgr, err = self._guard(request)
        if err:
            return err
        key = _tablet(request, mgr)
        return web.json_response(await mgr.async_agenda(int(mgr.get(key, "agenda_days"))), headers=NO_STORE)


class WeatherView(_Base):
    url = "/api/ha_local_screensaver/weather"
    name = "api:ha_local_screensaver:weather"

    async def get(self, request: web.Request) -> web.Response:
        _hass, mgr, err = self._guard(request)
        if err:
            return err
        key = _tablet(request, mgr)
        return web.json_response(await mgr.async_weather(mgr.weather_entity(key)), headers=NO_STORE)


ALL_VIEWS = [PageView, ConfigView, ByeView, PhotosView, PhotoView, AgendaView, WeatherView]
