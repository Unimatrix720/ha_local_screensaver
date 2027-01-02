"""Web page and data endpoints for the tablets.

Home network only, never through Nabu Casa, a reverse proxy or a tunnel.
Access "Open": any local device may load a screensaver; the address picks which one (?screensaver=gallery).
Access "Pairing": each tablet must be paired once; it then holds a secret in an HttpOnly cookie, and shows the
screensaver picked for it in Home Assistant.
"""
from __future__ import annotations

import hmac
import os
import time
import re
from ipaddress import ip_address
from urllib.parse import quote

from aiohttp import web

from homeassistant.components.http import HomeAssistantView
from homeassistant.core import HomeAssistant
from homeassistant.helpers.network import is_cloud_connection
from homeassistant.util.network import is_local

from .studio_ctx import STUDIO
from .const import ACCESS_PAIRING, COOKIE_MAX_AGE, DEFAULT_KEY, DOMAIN, EDITOR_KEY, MANAGE_KEY, TEMPLATES_KEY, UPLOAD_KINDS, PHOTO_UPLOAD_MAX, MESSAGE_FONTS, VERSION
from . import files, transfer
from .manager import DataUnavailable, tablet_key

NO_STORE = {"Cache-Control": "no-store, max-age=0"}
ZIP_MAX = 64 * 1024 * 1024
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


def _screen_in_address(request: web.Request, mgr) -> str:
    """Open mode: the screensaver named in the address (?screensaver=gallery; the old ?tablet= still works)."""
    raw = request.query.get("screensaver") or request.query.get("tablet") or ""
    slug = _SLUG.sub("", raw.lower())
    return slug if slug and slug in mgr.screensavers else DEFAULT_KEY


class _Base(HomeAssistantView):
    requires_auth = False
    cors_allowed = False

    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass

    def _guard(self, request: web.Request, data: bool = True):
        """Local-only check, and which screen this is: (hass, mgr, (screensaver key, viewer key), error).
        Pairing mode: the tablet is known from its pairing cookie and shows the screensaver picked for it.
        Open mode: the address picks the screensaver."""
        hass = self.hass
        STUDIO.set(None)        # 0.9.0: a keep-alive connection may carry an earlier request's Studio session
        mgr = _manager(hass)
        # 0.9.0: the Studio's frame works away from home too (its token is only given to a signed-in admin)
        if mgr and mgr.studio and (s := mgr.studio.get(request.query.get("editor"))):
            STUDIO.set(s)
            return hass, mgr, (EDITOR_KEY, None), None
        if mgr and mgr.studio and (s := mgr.studio.get(request.query.get("preview"))) and s.kind == "template":
            STUDIO.set(s)                              # 0.9.5: the Templates tab's frame (its pictures and fonts)
            return hass, mgr, (DEFAULT_KEY, None), None
        if not _local_only(hass, request):
            return None, None, None, web.Response(status=404)
        if mgr is None:
            return None, None, None, web.json_response({"error": "not set up"}, status=503, headers=NO_STORE)
        if "editor" in request.query:                 # Screensaver Editor preview link: the token is the key
            if not mgr.editor_token_ok(request.query.get("editor")):
                return None, None, None, web.json_response({"error": "expired"}, status=404, headers=NO_STORE)
            return hass, mgr, (EDITOR_KEY, None), None
        if "preview" in request.query:                # Template preview link (its pictures, Pairing mode too)
            if not _local_only(hass, request) or not mgr.preview_for_token(request.query.get("preview", "")):
                return None, None, None, web.json_response({"error": "expired"}, status=404, headers=NO_STORE)
            return hass, mgr, (DEFAULT_KEY, None), None
        if mgr.access == ACCESS_PAIRING:
            tid = mgr.tablet_from_cookies(request.cookies)
            if tid is None:
                if data:
                    return None, None, None, web.json_response(
                        {"pair": True, "reason": "unpaired"}, status=401, headers=NO_STORE)
                return hass, mgr, (DEFAULT_KEY, None), None
            key = mgr.screen_for_tablet(tid)
            if mgr.studio and (s := mgr.studio.showing(key)):    # 0.9.0 Studio: Show on a screen
                STUDIO.set(s)                                     # 0.9.5: a template's draft: its own screensaver
                return hass, mgr, (key if s.kind == "template" else EDITOR_KEY, tablet_key(tid)), None
            return hass, mgr, (EDITOR_KEY if mgr.editor_showing(key) else key, tablet_key(tid)), None
        key = _screen_in_address(request, mgr)
        if mgr.studio and (s := mgr.studio.showing(key)):        # 0.9.0 Studio: Show on a screen
            STUDIO.set(s)
            return hass, mgr, (key if s.kind == "template" else EDITOR_KEY, key if key != DEFAULT_KEY else None), None
        # Editor preview on: this screensaver's tablets show the editor's draft (and its photos, calendar...)
        return hass, mgr, (EDITOR_KEY if mgr.editor_showing(key) else key, key if key != DEFAULT_KEY else None), None


class PageView(_Base):
    url = "/ha_local_screensaver"
    extra_urls = ["/ha_local_screensaver/"]
    name = "ha_local_screensaver:page"

    async def get(self, request: web.Request) -> web.Response:
        hass, _mgr, _who, err = self._guard(request, data=False)   # the page itself holds no data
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
        _hass, mgr, who, err = self._guard(request)
        if err:
            return err
        key, viewer = who
        mgr.seen(viewer, request.remote)
        if viewer and "sw" in request.query:              # 0.9.0: the screen size, for the Studio's frame
            q = request.query
            mgr.note_screen(viewer, q.get("sw"), q.get("sh"), q.get("dpr", "1"))
        q = request.query
        if key == EDITOR_KEY and "msgview" in q:          # 0.9.15: the Studio's Message view (message 1 = its own)
            messages = await mgr.async_messages(key, samples=q.get("samples") == "1", first=True)
        else:
            messages = await mgr.async_messages(key)
        settings = mgr.page_settings(key)
        real = key                                        # the screensaver itself (counters, its name)
        if key == EDITOR_KEY:
            if "editor" in request.query:
                real = mgr.ed_key                         # the preview link
            elif viewer and viewer.startswith("tablet:"):
                real = mgr.screen_for_tablet(viewer[len("tablet:"):])
            else:
                real = viewer or DEFAULT_KEY              # Open mode: a screensaver's tablet (Default: no viewer)
        if mgr.previewing(real) and key != EDITOR_KEY:   # Template preview on: the editor's draft, for 2 minutes
            settings, messages = mgr.preview_config(key, settings)
        extra = {"editor": {**mgr.editor_status(), "unsaved": bool(mgr.ed_edits)}} if (
            key == EDITOR_KEY and viewer is None and "editor" in request.query and not STUDIO.get()) else {}
        return web.json_response({
            "version": VERSION,
            "screensaver": real,
            **extra,
            "settings": settings,
            "reload": mgr.counter(real, viewer, "reload"),
            "next": mgr.counter(real, viewer, "next"),
            "alarm": (alarm := mgr.alarm_state(key)),
            "alarm_icon": mgr.alarm_icon(key, alarm),
            "messages": messages,
            "identify": mgr.identify_for(viewer),            # 0.9.10: the Studio's Identify
            "now": int(time.time() * 1000),                  # HA's clock, for Photo sync
        }, headers=NO_STORE)


class ByeView(_Base):
    url = "/api/ha_local_screensaver/bye"
    name = "api:ha_local_screensaver:bye"

    async def post(self, request: web.Request) -> web.Response:
        _hass, mgr, who, err = self._guard(request)
        if err:
            return err
        mgr.bye(who[1])
        return web.Response(status=204)


class PhotosView(_Base):
    url = "/api/ha_local_screensaver/photos"
    name = "api:ha_local_screensaver:photos"

    async def get(self, request: web.Request) -> web.Response:
        _hass, mgr, who, err = self._guard(request)
        if err:
            return err
        key = who[0]
        photos = await mgr.async_photos(mgr.get(key, "photo_folder"))     # from memory, never the NAS
        return web.json_response({"photos": photos}, headers=NO_STORE)


async def _read_body(request: web.Request, limit: int) -> bytes | None:
    """0.9.17: read an upload in pieces (HA caps request.read() at 16 MB; a camera photo can be 20+ MB).
    None if it's bigger than limit."""
    buf = bytearray()
    async for chunk in request.content.iter_chunked(1 << 20):
        buf += chunk
        if len(buf) > limit:
            return None
    return bytes(buf)


class PhotoView(_Base):
    url = "/api/ha_local_screensaver/photo"
    name = "api:ha_local_screensaver:photo"

    async def get(self, request: web.Request) -> web.StreamResponse:
        hass, mgr, who, err = self._guard(request)
        if err:
            return err
        key = who[0]
        rel = request.query.get("p", "")
        path = await hass.async_add_executor_job(mgr.photo_path, mgr.get(key, "photo_folder"), rel)
        if not path:
            return web.Response(status=404)
        return web.FileResponse(path, headers={"Cache-Control": "private, max-age=3600"})


class SyncView(_Base):
    """Photo sync: the photo every screen on this screensaver shows now and next, and when it changes (HA's clock)."""
    url = "/api/ha_local_screensaver/sync"
    name = "api:ha_local_screensaver:sync"

    async def get(self, request: web.Request) -> web.Response:
        _hass, mgr, who, err = self._guard(request)
        if err:
            return err
        return web.json_response(mgr.sync_state(who[0]), headers=NO_STORE)


_LOGO_TYPES = {".png": "image/png", ".svg": "image/svg+xml", ".gif": "image/gif"}


class LogoView(_Base):
    url = "/api/ha_local_screensaver/logo"
    name = "api:ha_local_screensaver:logo"

    async def get(self, request: web.Request) -> web.StreamResponse:
        hass, mgr, who, err = self._guard(request)
        if err:
            return err
        path = mgr.logo_path(who[0])
        if not path:
            return web.Response(status=404)
        ctype = _LOGO_TYPES.get(os.path.splitext(path)[1].lower(), "application/octet-stream")
        return web.FileResponse(path, headers={"Cache-Control": "private, max-age=86400", "Content-Type": ctype,
                                               "Content-Security-Policy": "script-src 'none'"})


class ImageView(_Base):
    """A Message board header or footer image, by the version the page was given (?v=...): the screensaver's own,
    a template's (a calendar event can pick one) or a preview's. Only images already in the cache."""
    url = "/api/ha_local_screensaver/image"
    name = "api:ha_local_screensaver:image"

    async def get(self, request: web.Request) -> web.StreamResponse:
        _hass, mgr, who, err = self._guard(request)
        if err:
            return err
        path = mgr.image_path(request.query.get("v", ""))
        if not path:
            return web.Response(status=404)
        ctype = _LOGO_TYPES.get(os.path.splitext(path)[1].lower(), "application/octet-stream")
        return web.FileResponse(path, headers={"Cache-Control": "private, max-age=86400", "Content-Type": ctype,
                                               "Content-Security-Policy": "script-src 'none'"})


_FONT_FILES = {f"{stem}{weight}.woff2" for stem in MESSAGE_FONTS.values() if stem for weight in ("", "-700")}


class FontView(_Base):
    """The Message fonts, bundled with the integration (www/fonts). The tablet keeps a copy."""
    url = "/ha_local_screensaver/fonts/{file}"
    name = "ha_local_screensaver:fonts"

    async def get(self, request: web.Request, file: str) -> web.StreamResponse:
        _hass, _mgr, _who, err = self._guard(request, data=False)
        if err:
            return err
        path = os.path.join(os.path.dirname(__file__), "www", "fonts", file)
        if file not in _FONT_FILES or not os.path.isfile(path):
            return web.Response(status=404)
        return web.FileResponse(path, headers={"Cache-Control": "public, max-age=2592000", "Content-Type": "font/woff2"})


class AgendaView(_Base):
    url = "/api/ha_local_screensaver/agenda"
    name = "api:ha_local_screensaver:agenda"

    async def get(self, request: web.Request) -> web.Response:
        _hass, mgr, who, err = self._guard(request)
        if err:
            return err
        try:
            data = await mgr.async_agenda(who[0])
        except DataUnavailable:
            return web.json_response({"error": "unavailable"}, status=503, headers=NO_STORE)
        return web.json_response(data, headers=NO_STORE)


class WeatherView(_Base):
    url = "/api/ha_local_screensaver/weather"
    name = "api:ha_local_screensaver:weather"

    async def get(self, request: web.Request) -> web.Response:
        _hass, mgr, who, err = self._guard(request)
        if err:
            return err
        try:
            data = await mgr.async_weather(mgr.weather_entity(who[0]))
        except DataUnavailable:
            return web.json_response({"error": "unavailable"}, status=503, headers=NO_STORE)
        return web.json_response(data, headers=NO_STORE)


class PairStartView(_Base):
    """The screen asks for a pairing code to show."""
    url = "/api/ha_local_screensaver/pair/start"
    name = "api:ha_local_screensaver:pair_start"

    async def post(self, request: web.Request) -> web.Response:
        _hass, mgr, who, err = self._guard(request, data=False)
        if err:
            return err
        if mgr.access != ACCESS_PAIRING or who[1]:
            return web.json_response({"paired": True}, headers=NO_STORE)    # Open mode, or already paired
        req = mgr.pair_start(request.remote or "")
        return web.json_response({"id": req["id"], "code": req["code"]}, headers=NO_STORE)


class PairStatusView(_Base):
    """The screen checks whether its code was approved; on approval it gets its cookie, once."""
    url = "/api/ha_local_screensaver/pair/status"
    name = "api:ha_local_screensaver:pair_status"

    async def get(self, request: web.Request) -> web.Response:
        _hass, mgr, _who, err = self._guard(request, data=False)
        if err:
            return err
        state, cookie, secret = mgr.pair_collect(request.query.get("id", ""))
        resp = web.json_response({"state": state}, headers=NO_STORE)
        if state == "paired" and cookie and secret:
            resp.set_cookie(cookie, secret, max_age=COOKIE_MAX_AGE, path="/",
                            httponly=True, samesite="Strict", secure=request.secure)
        return resp


class PreviewView(_Base):
    """A template preview link (?preview=<token> on the page): the editor's draft (follows it live) or a Configure
    test. Home network only; no pairing needed (the token is the key), so a manager's computer can open it."""
    url = "/api/ha_local_screensaver/preview"
    name = "api:ha_local_screensaver:preview"

    async def get(self, request: web.Request) -> web.Response:
        mgr = _manager(self.hass)
        STUDIO.set(None)
        s = mgr.studio.get(request.query.get("token")) if mgr and mgr.studio else None
        if s and s.kind == "template":                # 0.9.5: the Studio's Templates tab (away from home too)
            STUDIO.set(s)
            board = mgr.page_board(mgr.effective(TEMPLATES_KEY))
            board["empty"] = "default"
            msg = {"text": s.sample.get("text") or s.tdraft.get("name") or "Your message title",
                   "sub": s.sample.get("sub", "")}
            return web.json_response({"version": VERSION, "name": s.tdraft.get("name", ""), "board": board,
                                      "editor": False, "cards": s.cards, "messages": [msg]}, headers=NO_STORE)
        if not _local_only(self.hass, request):
            return web.Response(status=404)
        found = mgr.preview_for_token(request.query.get("token", "")) if mgr else None
        if not found:
            return web.json_response({"error": "expired"}, status=404, headers=NO_STORE)
        return web.json_response({"version": VERSION, **found, "messages": [mgr.preview_message(found["name"])]},
                                 headers=NO_STORE)


class TemplateExportView(_Base):
    """Download a template file: the template a preview link shows (?token=<preview token>), or a Configure export
    (?token=<export token>). Home network only."""
    url = "/api/ha_local_screensaver/template_export"
    name = "api:ha_local_screensaver:template_export"

    async def get(self, request: web.Request) -> web.Response:
        if not _local_only(self.hass, request):
            return web.Response(status=404)
        mgr = _manager(self.hass)
        data = await mgr.async_export_for_token(request.query.get("token", "")) if mgr else None
        if not data:
            return web.json_response({"error": "expired"}, status=404, headers=NO_STORE)
        fname = transfer.file_name([t["name"] for t in data["templates"]])
        return web.Response(text=transfer.to_file(data), content_type="application/json", headers={
            **NO_STORE, "Content-Disposition": f"attachment; filename*=UTF-8''{quote(fname)}"})


class TemplateImportView(_Base):
    """Import a template file or code into the Message Templates editor (unsaved until Template save). Only with the
    editor's preview token; home network only. A file with several templates: ?pick=<index>."""
    url = "/api/ha_local_screensaver/template_import"
    name = "api:ha_local_screensaver:template_import"

    async def post(self, request: web.Request) -> web.Response:
        if not _local_only(self.hass, request):
            return web.Response(status=404)
        mgr = _manager(self.hass)
        token = request.query.get("token", "")
        if not mgr or not token or not hmac.compare_digest(token, mgr.draft_token):
            return web.json_response({"error": "expired"}, status=404, headers=NO_STORE)
        if (request.content_length or 0) > transfer.MAX_TEXT:
            return web.json_response({"error": "That's too big to be a template file."}, status=413, headers=NO_STORE)
        try:
            parsed = transfer.parse(await request.text())
        except transfer.TransferError as err:
            return web.json_response({"error": str(err)}, status=400, headers=NO_STORE)
        names = [t["name"] for t in parsed["templates"]]
        pick = request.query.get("pick")
        if len(names) > 1 and pick is None:
            return web.json_response({"choose": names}, headers=NO_STORE)
        try:
            idx = int(pick or 0)
        except ValueError:
            idx = 0
        loaded = await mgr.async_import(parsed, [idx], into_draft=True)
        return web.json_response({"loaded": loaded[0] if loaded else None}, headers=NO_STORE)


class ScreensaverExportView(_Base):
    """Download a screensaver file: the Screensaver Editor's draft (?editor=<preview token>) or a Configure export
    (?token=<export token>). Home network only."""
    url = "/api/ha_local_screensaver/screensaver_export"
    name = "api:ha_local_screensaver:screensaver_export"

    async def get(self, request: web.Request) -> web.Response:
        if not _local_only(self.hass, request):
            return web.Response(status=404)
        mgr = _manager(self.hass)
        data = None
        if mgr and mgr.editor_token_ok(request.query.get("editor")):
            data = await mgr.async_export_screensaver(EDITOR_KEY)
        elif mgr and (e := mgr.exports.get(request.query.get("token", ""))) and e["until"] > time.monotonic():
            data = e["data"] if e["data"].get("format") == transfer.SS_FORMAT else None
        if not data:
            return web.json_response({"error": "expired"}, status=404, headers=NO_STORE)
        fname = transfer.screensaver_file_name(data.get("name", ""))
        return web.Response(text=transfer.to_file(data), content_type="application/json", headers={
            **NO_STORE, "Content-Disposition": f"attachment; filename*=UTF-8''{quote(fname)}"})


class ScreensaverImportView(_Base):
    """Import a screensaver file or code into the Screensaver Editor (unsaved until Editor save). Only with the
    editor's preview token; home network only."""
    url = "/api/ha_local_screensaver/screensaver_import"
    name = "api:ha_local_screensaver:screensaver_import"

    async def post(self, request: web.Request) -> web.Response:
        if not _local_only(self.hass, request):
            return web.Response(status=404)
        mgr = _manager(self.hass)
        if not mgr or not mgr.editor_token_ok(request.query.get("editor")):
            return web.json_response({"error": "expired"}, status=404, headers=NO_STORE)
        if (request.content_length or 0) > transfer.MAX_TEXT:
            return web.json_response({"error": "That's too big to be a screensaver file."}, status=413,
                                     headers=NO_STORE)
        try:
            parsed = transfer.parse_screensaver(await request.text())
        except transfer.TransferError as err:
            return web.json_response({"error": str(err)}, status=400, headers=NO_STORE)
        notes = await mgr.async_import_screensaver(parsed, mgr.ed_key, into_editor=True)
        return web.json_response({"loaded": parsed["name"], "into": mgr.screen_label(mgr.ed_key), "notes": notes},
                                 headers=NO_STORE)


class UploadView(_Base):
    """Upload a logo or a header/footer image from a preview page (0.5.7): ?kind=logo|header|footer&name=<file>
    with the Screensaver Editor's token (?editor=) or the Message Templates editor's (?token=). The picture is saved
    in the Logos / Images folder (a taken name gets " (2)") and picked in that editor's draft (unsaved).
    Home network only."""
    url = "/api/ha_local_screensaver/upload"
    name = "api:ha_local_screensaver:upload"

    async def post(self, request: web.Request) -> web.Response:
        if not _local_or_studio(self.hass, request):
            return web.Response(status=404)
        mgr = _manager(self.hass)
        q = request.query
        kind = q.get("kind", "")
        if _studio_session(mgr, q) is not None and not (
                _studio_can(mgr, q, "catalog.new") and (q.get("pick") == "0" or _studio_can(mgr, q, "screensavers.save"))):
            return web.json_response({"error": "That isn't available for your login."}, status=403, headers=NO_STORE)
        if _editor_for(mgr, q) == EDITOR_KEY:
            key = EDITOR_KEY
        elif mgr and q.get("token") and hmac.compare_digest(q.get("token", ""), mgr.draft_token):
            key = TEMPLATES_KEY
        elif mgr and files.session_ok(mgr, q.get("manage")):
            key = MANAGE_KEY                              # Manage catalog (0.6.6): adds to the library, picks nothing
        else:
            return web.json_response({"error": "expired"}, status=404, headers=NO_STORE)
        if kind not in UPLOAD_KINDS or (kind in ("logo", "photo") and key == TEMPLATES_KEY):
            return web.json_response({"error": "Pick logo, header, footer or photo."}, status=400, headers=NO_STORE)
        if kind == "photo":                              # Add photos: made into a master and saved in the photo folder
            too_big = web.json_response({"error": f"That photo is too big (up to {PHOTO_UPLOAD_MAX // 1024 ** 2} MB)."},
                                        status=413, headers=NO_STORE)
            if (request.content_length or 0) > PHOTO_UPLOAD_MAX:
                return too_big
            body = await _read_body(request, PHOTO_UPLOAD_MAX)    # 0.9.17: past HA's 16 MB request limit (camera photos)
            if body is None:
                return too_big
            if not _folder_ok(mgr, q, q.get("folder"), "save"):
                return web.json_response({"error": "That folder isn't available for your login."}, status=400,
                                         headers=NO_STORE)
            try:
                saved = await mgr.async_add_photo(q.get("name", ""), body, q.get("folder"))
            except ValueError as err:
                return web.json_response({"error": str(err)}, status=400, headers=NO_STORE)
            return web.json_response({"saved": saved, "kind": kind, "folder": mgr.catalog_folder(q.get("folder"))},
                                     headers=NO_STORE)
        if q.get("name", "").lower().endswith(".zip"):     # 0.9.12: a .zip of pictures (Catalog export)
            if (request.content_length or 0) > ZIP_MAX:
                return web.json_response({"error": "That .zip is too big (up to 64 MB)."}, status=413, headers=NO_STORE)
            try:
                out = await files.async_unzip(mgr, "logo" if kind == "logo" else "header", await request.read())
            except ValueError as err:
                return web.json_response({"error": str(err)}, status=400, headers=NO_STORE)
            return web.json_response({"zip": True, **out}, headers=NO_STORE)
        if (request.content_length or 0) > transfer.MAX_IMAGE:
            return web.json_response({"error": "That file is too big (up to 8 MB)."}, status=413, headers=NO_STORE)
        try:
            saved = await mgr.async_upload(kind, q.get("name", ""), await request.read())
        except ValueError as err:
            return web.json_response({"error": str(err)}, status=400, headers=NO_STORE)
        field = {"logo": "logo_file", "header": "header_file", "footer": "footer_file"}[kind]
        if q.get("pick") != "0" and key != MANAGE_KEY:   # the Catalog adds to the library without picking it
            mgr.set(key, field, saved)
        return web.json_response({"saved": saved, "renamed": saved != q.get("name"), "kind": kind}, headers=NO_STORE)


def _studio_session(mgr, q):
    """0.9.2: a Screensaver Studio session's token (?editor=): the Catalog works for it away from home too (the token
    is only given to a signed-in admin)."""
    return mgr.studio.get(q.get("editor")) if mgr and getattr(mgr, "studio", None) and q.get("editor") else None


def _local_or_studio(hass, request) -> bool:
    return _local_only(hass, request) or _studio_session(_manager(hass), request.query) is not None


def _studio_can(mgr, q, perm: str) -> bool:
    """0.9.12: a Studio session whose login has this permission."""
    s = _studio_session(mgr, q)
    return s is not None and perm in s.perms


def _folder_ok(mgr, q, folder: str | None, level: str = "view") -> bool:
    """0.10.0: a Studio session may only use photo folders its login's groups cover (admins: all)."""
    s = _studio_session(mgr, q)
    u = getattr(s, "user", None) if s else None
    if u is None or u.is_admin:
        return True
    from . import access  # noqa: PLC0415
    return access.covers(mgr, u, "folders", mgr.catalog_folder(folder), level)


def _folders_for(mgr, q, folders: list) -> list:
    s = _studio_session(mgr, q)
    u = getattr(s, "user", None) if s else None
    if u is None or u.is_admin:
        return list(folders)
    from . import access  # noqa: PLC0415
    return [f for f in folders if access.covers(mgr, u, "folders", f)]


def _manage_ok(hass, request, perm: str) -> bool:
    """Manage catalog (one-use link session, home network) or a Studio session with the permission."""
    mgr, q = _manager(hass), request.query
    if mgr and _studio_session(mgr, q) is not None:
        return _studio_can(mgr, q, perm)
    return bool(mgr and _local_only(hass, request) and files.session_ok(mgr, q.get("manage")))


def _editor_for(mgr, q) -> str | None:
    """Which editor a Catalog / preview request belongs to, by its token: the Screensaver Editor or Message
    Templates (None = no valid token). A Studio session's token: its draft."""
    STUDIO.set(None)
    if s := _studio_session(mgr, q):
        STUDIO.set(s)
        return EDITOR_KEY
    if mgr and mgr.editor_token_ok(q.get("editor")):
        return EDITOR_KEY
    if mgr and q.get("token") and hmac.compare_digest(q.get("token", ""), mgr.draft_token):
        return TEMPLATES_KEY
    return None


class CatalogView(_Base):
    """Catalog (0.5.9): the header/footer pictures, logos (Screensaver Editor) and the photos in a folder
    (Screensaver Editor, ?folder=). With an editor's token; home network only."""
    url = "/api/ha_local_screensaver/catalog"
    name = "api:ha_local_screensaver:catalog"

    async def get(self, request: web.Request) -> web.Response:
        if not _local_or_studio(self.hass, request):
            return web.Response(status=404)
        mgr = _manager(self.hass)
        if mgr and "manage" in request.query:             # Manage catalog (0.6.6)
            if not files.session_ok(mgr, request.query.get("manage")):
                return web.json_response({"error": "expired"}, status=404, headers=NO_STORE)
            return web.json_response(_manage_catalog(mgr, request.query.get("folder")), headers=NO_STORE)
        key = _editor_for(mgr, request.query)
        if not key:
            return web.json_response({"error": "expired"}, status=404, headers=NO_STORE)
        shown = mgr.look(key) if key == EDITOR_KEY else mgr.followed(mgr.effective(TEMPLATES_KEY))
        look = mgr.page_board(shown)
        out = {"editor": "screensaver" if key == EDITOR_KEY else "template", "images": mgr.catalog_images(),
               "look": {k: look[k] for k in ("style", "color", "color2", "header_color", "footer_color")},
               "header": shown.get("header_file"), "footer": shown.get("footer_file")}
        if key == EDITOR_KEY:
            q = request.query
            folder = mgr.catalog_folder(q.get("folder"))
            folders = _folders_for(mgr, q, [*mgr.folders, *([folder] if folder not in mgr.folders else [])])
            if not _folder_ok(mgr, q, folder):                # 0.10.0: only folders its groups cover
                folder = folders[0] if folders else ""
            out.update(logos=list(mgr.logo_files), logo=mgr.get(key, "logo_file"), folders=folders,
                       folder=folder, photos=mgr.catalog_photos(folder) if folder else [],
                       screensaver=mgr.screen_label(mgr.ed_key))
        if (s := _studio_session(mgr, request.query)) is not None:     # 0.9.12: what this login may do here
            can = {p.split(".")[1]: True for p in s.perms if p.startswith("catalog.")}
            can["use"] = "screensavers.save" in s.perms and not s.look_only
            out["can"] = can
            if can.get("save") or can.get("delete"):
                m = _manage_catalog(mgr, out.get("folder"))
                out.update(images=m["images"], logos=m["logos"], folder_users=m["folder_users"])
                if can.get("delete"):
                    out.update(trash=m["trash"], keep_days=m["keep_days"])
        else:
            out["template"] = mgr.draft.get("name") or "New template"
        return web.json_response(out, headers=NO_STORE)


class CatalogFileView(_Base):
    """A Catalog picture: ?kind=image|logo|photo&name=...(&folder=). Photos come as small thumbnails."""
    url = "/api/ha_local_screensaver/catalog_file"
    name = "api:ha_local_screensaver:catalog_file"

    async def get(self, request: web.Request) -> web.StreamResponse:
        if not _local_or_studio(self.hass, request):
            return web.Response(status=404)
        mgr = _manager(self.hass)
        q = request.query
        kind = q.get("kind", "")
        if mgr and "manage" in q and files.session_ok(mgr, q.get("manage")):
            key = MANAGE_KEY
        elif kind == "trash" and _studio_can(mgr, q, "catalog.delete"):
            key = MANAGE_KEY
        else:
            key = _editor_for(mgr, q)
        if not key or (kind in ("logo", "photo") and key == TEMPLATES_KEY) or (kind == "trash" and key != MANAGE_KEY):
            return web.Response(status=404)
        folder = mgr.catalog_folder(q.get("folder")) if kind == "photo" else ""
        if kind == "photo" and not _folder_ok(mgr, q, folder):
            return web.Response(status=404)
        if kind == "trash":
            path = await self.hass.async_add_executor_job(files.trash_file, mgr, q.get("name", ""))
        else:
            path = await self.hass.async_add_executor_job(mgr.catalog_file, kind, q.get("name", ""), folder,
                                                          q.get("full") == "1")
        if not path:
            return web.Response(status=404)
        ctype = _LOGO_TYPES.get(os.path.splitext(path)[1].lower()) or (
            "image/jpeg" if path.lower().endswith((".jpg", ".jpeg")) else "image/webp" if path.lower().endswith(".webp")
            else "application/octet-stream")
        return web.FileResponse(path, headers={"Cache-Control": "private, max-age=3600", "Content-Type": ctype,
                                               "Content-Security-Policy": "script-src 'none'"})


class CatalogUseView(_Base):
    """Use a Catalog picture: ?kind=header|footer|logo&name=... (set in that editor's draft, unsaved)."""
    url = "/api/ha_local_screensaver/catalog_use"
    name = "api:ha_local_screensaver:catalog_use"

    async def post(self, request: web.Request) -> web.Response:
        if not _local_or_studio(self.hass, request):
            return web.Response(status=404)
        mgr = _manager(self.hass)
        key = _editor_for(mgr, request.query)
        if not key:
            return web.json_response({"error": "expired"}, status=404, headers=NO_STORE)
        try:
            mgr.catalog_use(key, request.query.get("kind", ""), request.query.get("name", ""))
        except ValueError as err:
            return web.json_response({"error": str(err)}, status=400, headers=NO_STORE)
        return web.json_response({"ok": True}, headers=NO_STORE)


def _manage_catalog(mgr, folder: str | None) -> dict:
    """The Manage catalog's lists: what can be deleted, what can't and why, the photos in a folder, and Trash."""
    img_users, logo_users = files.image_users(mgr), files.logo_users(mgr)
    folder = mgr.catalog_folder(folder)
    look = mgr.page_board(mgr.look(DEFAULT_KEY))
    images = [dict(i, users=img_users.get(i["file"], [])) for i in mgr.catalog_images()]
    return {"editor": "manage", "images": images, "header": "", "footer": "", "logo": "",
            "look": {k: look[k] for k in ("style", "color", "color2", "header_color", "footer_color")},
            "logos": [{"file": f, "users": logo_users.get(f, [])} for f in mgr.logo_files],
            "folders": list(mgr.folders), "folder": folder, "photos": mgr.catalog_photos(folder),
            "folder_users": files.folder_users(mgr, folder), "trash": files.trash_list(mgr),
            "keep_days": int(mgr.install.get("trash_keep_days", 30))}


class ManageClaimView(_Base):
    """Open the Manage catalog link (0.6.6): the link is used up and the page gets its own session."""
    url = "/api/ha_local_screensaver/manage_claim"
    name = "api:ha_local_screensaver:manage_claim"

    async def post(self, request: web.Request) -> web.Response:
        if not _local_only(self.hass, request):
            return web.Response(status=404)
        mgr = _manager(self.hass)
        sess = files.claim(mgr, request.query.get("token", "")) if mgr else None
        if not sess:
            return web.json_response({"error": "expired"}, status=404, headers=NO_STORE)
        return web.json_response({"session": sess}, headers=NO_STORE)


async def _manage_body(request: web.Request) -> dict:
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        body = {}
    return body if isinstance(body, dict) else {}


class ManageDeleteView(_Base):
    """Manage catalog > Delete selected: move to Trash. ?manage=&kind=image|logo|photo&folder=&allow_in_use=1,
    body {"names": [...]}."""
    url = "/api/ha_local_screensaver/manage_delete"
    name = "api:ha_local_screensaver:manage_delete"

    async def post(self, request: web.Request) -> web.Response:
        if not _local_or_studio(self.hass, request):
            return web.Response(status=404)
        mgr = _manager(self.hass)
        q = request.query
        if not _manage_ok(self.hass, request, "catalog.delete"):
            return web.json_response({"error": "expired"}, status=404, headers=NO_STORE)
        if q.get("kind") == "photo" and not _folder_ok(mgr, q, q.get("folder", ""), "delete"):
            return web.json_response({"error": "That folder isn't available for your login."}, status=400,
                                     headers=NO_STORE)
        body = await _manage_body(request)
        try:
            out = await files.async_delete(mgr, q.get("kind", ""), list(body.get("names") or []), q.get("folder", ""),
                                           q.get("allow_in_use") == "1")
        except ValueError as err:
            return web.json_response({"error": str(err)}, status=400, headers=NO_STORE)
        return web.json_response(out, headers=NO_STORE)


class CatalogRenameView(_Base):
    """0.9.12 Studio Catalog › Rename: ?editor=&kind=image|logo&name=<file>&to=<new name>. Catalog › Save."""
    url = "/api/ha_local_screensaver/catalog_rename"
    name = "api:ha_local_screensaver:catalog_rename"

    async def post(self, request: web.Request) -> web.Response:
        mgr, q = _manager(self.hass), request.query
        if not _studio_can(mgr, q, "catalog.save"):
            return web.json_response({"error": "That isn't available for your login."}, status=403, headers=NO_STORE)
        try:
            new = await mgr.async_rename_picture(q.get("kind", ""), q.get("name", ""), q.get("to", ""))
        except ValueError as err:
            return web.json_response({"error": str(err)}, status=400, headers=NO_STORE)
        return web.json_response({"renamed": new}, headers=NO_STORE)


class CatalogZipView(_Base):
    """0.9.12 Studio Catalog › Export: ?editor=&kind=image|logo&names=<json list> → a .zip. Catalog › Save."""
    url = "/api/ha_local_screensaver/catalog_zip"
    name = "api:ha_local_screensaver:catalog_zip"

    async def get(self, request: web.Request) -> web.Response:
        mgr, q = _manager(self.hass), request.query
        if not _studio_can(mgr, q, "catalog.save"):
            return web.json_response({"error": "That isn't available for your login."}, status=403, headers=NO_STORE)
        import json  # noqa: PLC0415
        try:
            names = [str(n) for n in json.loads(q.get("names", "[]"))]
        except (ValueError, TypeError):
            names = []
        try:
            blob = await files.async_zip(mgr, q.get("kind", ""), names)
        except ValueError as err:
            return web.json_response({"error": str(err)}, status=400, headers=NO_STORE)
        fname = "Screensaver logos.zip" if q.get("kind") == "logo" else "Screensaver pictures.zip"
        return web.Response(body=blob, content_type="application/zip", headers={
            **NO_STORE, "Content-Disposition": f"attachment; filename*=UTF-8''{quote(fname)}"})


class ManageTrashView(_Base):
    """Manage catalog > Trash: ?manage=&action=restore|purge (or ping to keep the page's session), body {"ids": [...]}."""
    url = "/api/ha_local_screensaver/manage_trash"
    name = "api:ha_local_screensaver:manage_trash"

    async def post(self, request: web.Request) -> web.Response:
        if not _local_or_studio(self.hass, request):
            return web.Response(status=404)
        mgr = _manager(self.hass)
        q = request.query
        if not _manage_ok(self.hass, request, "catalog.delete"):
            return web.json_response({"error": "expired"}, status=404, headers=NO_STORE)
        action = q.get("action", "")
        if action == "ping":
            return web.json_response({"ok": True}, headers=NO_STORE)
        ids = [i for i in (await _manage_body(request)).get("ids") or [] if isinstance(i, str)]
        if action == "restore":
            return web.json_response(await files.async_restore(mgr, ids), headers=NO_STORE)
        if action == "purge":
            return web.json_response({"deleted": await files.async_purge(mgr, ids)}, headers=NO_STORE)
        return web.json_response({"error": "Pick restore or purge."}, status=400, headers=NO_STORE)


class DashboardYamlView(_Base):
    """The Screensaver dashboard as a paste-ready YAML file (0.6.0): the same file the built-in sidebar dashboard
    reads. Paste it into a normal dashboard's Raw configuration if the built-in one ever can't load. It holds no
    secrets (it's the same as on GitHub), so no sign-in is needed; home network only."""
    url = "/api/ha_local_screensaver/dashboard.yaml"
    name = "api:ha_local_screensaver:dashboard_yaml"

    async def get(self, request: web.Request) -> web.Response:
        if not _local_only(self.hass, request):
            return web.Response(status=404)
        from homeassistant.util.yaml import dump, load_yaml_dict  # noqa: PLC0415

        from .dashboard import async_built, yaml_path  # noqa: PLC0415

        def read() -> tuple[bytes, dict] | None:
            try:
                with open(yaml_path(), "rb") as f:
                    raw = f.read()
                return raw, load_yaml_dict(yaml_path())
            except Exception:  # noqa: BLE001
                return None
        got = await self.hass.async_add_executor_job(read)
        if got is None:
            return web.Response(status=404)
        body, cfg = got
        mgr = _manager(self.hass)
        if mgr and (mgr.accounts or mgr.dash.get("kiosk_mode")):     # 0.7.0: made for this install
            built = await async_built(mgr, cfg)
            if built is not cfg:
                head = b"".join(ln + b"\n" for ln in body.split(b"\n") if ln.startswith(b"#"))
                body = head + b"# Made for this install (tabs by login, Kiosk Mode): paste it on this install only.\n" \
                    + (await self.hass.async_add_executor_job(dump, built)).encode()
        return web.Response(body=body, content_type="text/plain", charset="utf-8", headers={
            **NO_STORE, "Content-Disposition": 'inline; filename="screensaver_dashboard.yaml"'})


PW_PAGE = """<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Screensaver User password</title>
<style>body{font-family:system-ui,sans-serif;background:#111;color:#eee;display:flex;justify-content:center;
padding:6vh 16px;margin:0}main{max-width:420px;width:100%}h1{font-size:22px;font-weight:500}
label{display:block;margin:18px 0 6px;font-size:15px}input[type=password]{width:100%;box-sizing:border-box;
font-size:18px;padding:12px;border-radius:8px;border:1px solid #555;background:#222;color:#eee}
.row{display:flex;gap:10px;align-items:center;margin-top:18px}button{margin-top:24px;width:100%;font-size:18px;
padding:12px;border:0;border-radius:8px;background:#3d7bd9;color:#fff}#msg{margin-top:16px;min-height:1.4em}
.err{color:#ff8a80}.ok{color:#9be29b}small{color:#aaa}</style></head><body><main>
<h1>Screensaver User password</h1><p><small>Sets a new password for the <b>Screensaver User</b> login only.
This page works once.</small></p>__BODY__</main></body></html>"""
PW_FORM = """<form id="f"><label for="p1">New password (8 or more characters)</label>
<input id="p1" type="password" autocomplete="new-password" required minlength="8">
<label for="p2">Type it again</label><input id="p2" type="password" autocomplete="new-password" required>
<div class="row"><input id="so" type="checkbox" checked><label for="so" style="margin:0">Sign out Screensaver User
everywhere (every tablet and phone using it must sign in again)</label></div>
<button type="submit">Save password</button><div id="msg" aria-live="polite"></div></form>
<script>const F="__FORM__",m=document.getElementById("msg");
document.getElementById("f").addEventListener("submit",async e=>{e.preventDefault();
const a=p1.value,b=p2.value;m.className="err";
if(a.length<8){m.textContent="Use 8 or more characters.";return}if(a!==b){m.textContent="The two don't match.";return}
m.className="";m.textContent="Saving…";
try{const r=await fetch(location.pathname,{method:"POST",headers:{"Content-Type":"application/json"},
body:JSON.stringify({form:F,password:a,again:b,sign_out:so.checked})});const j=await r.json();
if(r.ok){document.getElementById("f").innerHTML='<p class="ok">Saved. '+(so.checked?"Screensaver User is signed out everywhere.":"")+
" You can close this page.</p>";}else{m.className="err";m.textContent=j.error||"That didn't work."}}
catch(x){m.className="err";m.textContent="Couldn't reach Home Assistant."}});</script>"""


class PasswordView(_Base):
    """The Manager's Change password link (0.7.0): ?token= opens it once (the page gets a form key of its own);
    POST {form, password, again, sign_out} sets the Screensaver User's password. Home network only."""
    url = "/api/ha_local_screensaver/password"
    name = "api:ha_local_screensaver:password"

    async def get(self, request: web.Request) -> web.Response:
        if not _local_only(self.hass, request):
            return web.Response(status=404)
        from . import accounts  # noqa: PLC0415
        mgr = _manager(self.hass)
        form = accounts.claim_password_link(mgr, request.query.get("token", "")) if mgr else None
        body = PW_FORM.replace("__FORM__", form) if form else \
            '<p class="err">This link has expired or was already used. Press <b>Change password</b> on the ' \
            'dashboard for a new one.</p>'
        return web.Response(text=PW_PAGE.replace("__BODY__", body), content_type="text/html", headers={
            **NO_STORE, "Referrer-Policy": "no-referrer", "X-Frame-Options": "DENY"})

    async def post(self, request: web.Request) -> web.Response:
        if not _local_only(self.hass, request):
            return web.Response(status=404)
        from . import accounts  # noqa: PLC0415
        mgr = _manager(self.hass)
        body = await _manage_body(request)
        form = accounts.form_ok(mgr, body.get("form")) if mgr else None
        if not form:
            return web.json_response({"error": "This page has expired. Get a new link on the dashboard."},
                                     status=404, headers=NO_STORE)
        bad = accounts.check_password(body.get("password"), body.get("again"))
        if bad:
            return web.json_response({"error": "Use 8 or more characters." if bad == "password_short"
                                      else "The two don't match."}, status=400, headers=NO_STORE)
        try:
            await accounts.async_set_password(mgr, "user", body["password"], bool(body.get("sign_out", True)))
        except accounts.AccountError as err:
            return web.json_response({"error": str(err)}, status=400, headers=NO_STORE)
        mgr.pw_forms.pop(form, None)
        from .manage import done_note  # noqa: PLC0415
        done_note(mgr, "access", "The Screensaver User password was changed" +
                  (" and it was signed out everywhere." if body.get("sign_out", True) else "."))
        return web.json_response({"ok": True}, headers=NO_STORE)


SIGN_OUT_PAGE = """<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>Signing out</title>
<meta name="viewport" content="width=device-width,initial-scale=1"><style>body{font-family:system-ui,sans-serif;
background:#111;color:#ccc;display:flex;align-items:center;justify-content:center;height:100vh;margin:0}</style>
</head><body><p id="m">Signing out…</p><script>
(async () => {
  let t = null;
  try { t = JSON.parse(localStorage.getItem("hassTokens") || "null"); } catch (e) {}
  if (t && t.refresh_token) {
    const f = new FormData(); f.append("token", t.refresh_token);
    try { await fetch("/auth/revoke", { method: "POST", credentials: "same-origin", body: f }); } catch (e) {}
  }
  try { localStorage.removeItem("hassTokens"); } catch (e) {}
  let back = false;
  try { if (window.opener && window.opener.location.origin === location.origin) {
    window.opener.location.replace("/"); back = true; } } catch (e) {}
  if (back) { window.close(); setTimeout(() => location.replace("/"), 400); }
  else location.replace("/");
})();
</script></body></html>"""


class SignOutView(_Base):
    """Sign out (0.7.2): ends this browser's Home Assistant sign-in (the same as Log out on the profile page), sends
    the dashboard's tab to the login screen and closes itself. It only affects the browser that opens it."""
    url = "/api/ha_local_screensaver/signout"
    name = "api:ha_local_screensaver:signout"

    async def get(self, request: web.Request) -> web.Response:
        return web.Response(text=SIGN_OUT_PAGE, content_type="text/html", headers={
            **NO_STORE, "Referrer-Policy": "no-referrer", "X-Frame-Options": "DENY"})


ALL_VIEWS = [SignOutView, PasswordView, PageView, ConfigView, ByeView, PhotosView, PhotoView, SyncView, LogoView, ImageView, FontView, AgendaView,
             WeatherView, PairStartView, PairStatusView, PreviewView,
             TemplateExportView, TemplateImportView, ScreensaverExportView, ScreensaverImportView, UploadView,
             CatalogView, CatalogFileView, CatalogUseView, DashboardYamlView,
             ManageClaimView, ManageDeleteView, ManageTrashView, CatalogRenameView, CatalogZipView]
