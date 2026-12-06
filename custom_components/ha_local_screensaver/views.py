"""Web page and data endpoints for the tablets.

Home network only, never through Nabu Casa, a reverse proxy or a tunnel.
Access "Open": any local device may load a tablet's screensaver.
Access "Pairing": each tablet must be paired once; it then holds a secret in an HttpOnly cookie.
"""
from __future__ import annotations

import os
import re
from ipaddress import ip_address

from aiohttp import web

from homeassistant.components.http import HomeAssistantView
from homeassistant.core import HomeAssistant
from homeassistant.helpers.network import is_cloud_connection
from homeassistant.util.network import is_local

from .const import ACCESS_PAIRING, COOKIE_MAX_AGE, COOKIE_PREFIX, DEFAULT_KEY, DOMAIN, VERSION
from .manager import DataUnavailable

NO_STORE = {"Cache-Control": "no-store, max-age=0"}
_SLUG = re.compile(r"[^a-z0-9_]")


def _manager(hass: HomeAssistant):
    return hass.data.get(DOMAIN, {}).get("manager")


_PROXY_HEADERS = ("X-Forwarded-For", "X-Forwarded-Host", "Forwarded", "X-Real-IP",
                  "CF-Connecting-IP", "True-Client-IP", "X-Client-IP")


def _came_through_proxy(request: web.Request) -> bool:
    """True if the request was relayed by a reverse proxy or tunnel rather than sent by the tablet itself."""
    if any(h in request.headers for h in _PROXY_HEADERS):
        return True
    transport = request.transport
    peer = transport.get_extra_info("peername") if transport else None
    if peer and request.remote and peer[0] != request.remote:
        return True                     # HA swapped in a forwarded address: it came via a trusted proxy
    return False


def _local_only(hass: HomeAssistant, request: web.Request) -> bool:
    """True only for devices on the home network talking to HA directly."""
    if is_cloud_connection(hass) or _came_through_proxy(request):
        return False
    try:
        return is_local(ip_address(request.remote or ""))
    except ValueError:
        return False


def _cookie_name(slug: str) -> str:
    return COOKIE_PREFIX + slug


def _tablet(request: web.Request, mgr) -> str:
    slug = _SLUG.sub("", (request.query.get("tablet") or "").lower())
    return slug if slug and slug in mgr.tablets else DEFAULT_KEY


class _Base(HomeAssistantView):
    requires_auth = False
    cors_allowed = False

    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass

    def _guard(self, request: web.Request, data: bool = True):
        """Local-only check, plus (for data endpoints in Pairing mode) the tablet's pairing cookie."""
        hass = self.hass
        if not _local_only(hass, request):
            return None, None, web.Response(status=404)
        mgr = _manager(hass)
        if mgr is None:
            return None, None, web.json_response({"error": "not set up"}, status=503, headers=NO_STORE)
        if data and mgr.access == ACCESS_PAIRING:
            key = _tablet(request, mgr)
            if key == DEFAULT_KEY:
                return None, None, web.json_response(
                    {"pair": True, "reason": "tablet"}, status=401, headers=NO_STORE)
            if not mgr.check_secret(key, request.cookies.get(_cookie_name(key))):
                return None, None, web.json_response(
                    {"pair": True, "reason": "unpaired"}, status=401, headers=NO_STORE)
        return hass, mgr, None


class PageView(_Base):
    url = "/ha_local_screensaver"
    extra_urls = ["/ha_local_screensaver/"]
    name = "ha_local_screensaver:page"

    async def get(self, request: web.Request) -> web.Response:
        hass, _mgr, err = self._guard(request, data=False)   # the page itself holds no data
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
            "alarm": (alarm := mgr.alarm_state(key)),
            "alarm_icon": mgr.alarm_icon(key, alarm),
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
        photos = await mgr.async_photos(mgr.get(key, "photo_folder"))     # from memory, never the NAS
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
        path = await hass.async_add_executor_job(mgr.photo_path, mgr.get(key, "photo_folder"), rel)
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
        try:
            data = await mgr.async_agenda(int(mgr.get(key, "agenda_days")))
        except DataUnavailable:
            return web.json_response({"error": "unavailable"}, status=503, headers=NO_STORE)
        return web.json_response(data, headers=NO_STORE)


class WeatherView(_Base):
    url = "/api/ha_local_screensaver/weather"
    name = "api:ha_local_screensaver:weather"

    async def get(self, request: web.Request) -> web.Response:
        _hass, mgr, err = self._guard(request)
        if err:
            return err
        key = _tablet(request, mgr)
        try:
            data = await mgr.async_weather(mgr.weather_entity(key))
        except DataUnavailable:
            return web.json_response({"error": "unavailable"}, status=503, headers=NO_STORE)
        return web.json_response(data, headers=NO_STORE)


class PairStartView(_Base):
    """The tablet asks for a pairing code to show on its screen."""
    url = "/api/ha_local_screensaver/pair/start"
    name = "api:ha_local_screensaver:pair_start"

    async def post(self, request: web.Request) -> web.Response:
        _hass, mgr, err = self._guard(request, data=False)
        if err:
            return err
        if mgr.access != ACCESS_PAIRING:
            return web.json_response({"paired": True}, headers=NO_STORE)    # nothing to do in Open mode
        key = _tablet(request, mgr)
        if key == DEFAULT_KEY:
            return web.json_response({"error": "tablet"}, status=400, headers=NO_STORE)
        if mgr.check_secret(key, request.cookies.get(_cookie_name(key))):
            return web.json_response({"paired": True}, headers=NO_STORE)
        req = mgr.pair_start(key, request.remote or "")
        return web.json_response({"id": req["id"], "code": req["code"], "name": mgr.tablets.get(key, key)},
                                 headers=NO_STORE)


class PairStatusView(_Base):
    """The tablet checks whether its code was approved; on approval it gets its cookie, once."""
    url = "/api/ha_local_screensaver/pair/status"
    name = "api:ha_local_screensaver:pair_status"

    async def get(self, request: web.Request) -> web.Response:
        _hass, mgr, err = self._guard(request, data=False)
        if err:
            return err
        state, slug, secret = mgr.pair_collect(request.query.get("id", ""))
        resp = web.json_response({"state": state}, headers=NO_STORE)
        if state == "paired" and slug and secret:
            resp.set_cookie(_cookie_name(slug), secret, max_age=COOKIE_MAX_AGE, path="/",
                            httponly=True, samesite="Strict", secure=request.secure)
        return resp


ALL_VIEWS = [PageView, ConfigView, ByeView, PhotosView, PhotoView, AgendaView, WeatherView,
             PairStartView, PairStatusView]
