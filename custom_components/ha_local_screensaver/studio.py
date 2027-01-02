"""0.9.0 Screensaver Studio (beta): edit a screensaver on the screensaver itself, from an HA sidebar panel.

- Each person (each browser tab) has a session: a draft of one screensaver, kept apart from the dashboard's
  Screensaver Editor and from every other session. The editor's own entities do the work (their pick lists, number
  ranges and conversions) with studio_ctx.STUDIO pointing them at the session's draft.
- Soft lock: one session edits a screensaver at a time. Others see it read-only ("Kaleb is editing Front Lobby") and
  can Take over. A lock lets go after LOCK_IDLE seconds without a heartbeat.
- Save does what the editor's Save does (only changed settings become the screensaver's own), plus settings reset to
  the Default and changes to its message template.
- The panel draws the real screensaver page in a frame (?editor=<session token>&studio=1), sized like the devices
  that show it: each screensaver page reports its screen size when it checks in.
Admins only while it's a beta (the panel and every command).
"""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime
import logging
import secrets
import time
import uuid

import voluptuous as vol

from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import async_get_platforms
from homeassistant.util import dt as dt_util

from .const import (OWN_FOLDERS, DEFAULT_KEY, DOMAIN, EDITOR_KEY, LIVE_FIELDS, LOGO_HEADER, LOOK_FIELDS, NO_TEMPLATE, TABLET_PREFIX,
                    TEMPLATES_KEY, VERSION)
from .studio_ctx import STUDIO

_LOGGER = logging.getLogger(__name__)

PANEL_URL = "screensaver-studio"
STATIC_URL = "/ha_local_screensaver_studio"
LOCK_IDLE = 180              # a lock lets go after 3 minutes without a heartbeat (a tab left open, a closed laptop)
SESSION_IDLE = 4 * 3600      # sessions nobody has touched for 4 hours are dropped
SHOW_SECONDS = 120           # Show on a screen: 2 minutes, like the editor's Preview on

# The settings sidebar (0.9.1): sections, each in parts; a part shows only when it applies ("when"), and "#" rows
# are sub-headings. Screen holds the general settings (what the background is); Message is the message itself.
MSG_BOARD, COLOR, PHOTOS = "Message board", "Color", "Photos"
SECTIONS = [
    ("screen", "Screen", [
        ("background", None, ["background"], None),
        ("photos", "Photos", ["photo_folder", "photo_order", "photo_interval", "photo_edge_fade", "photo_corner_radius",
                              "photo_sync"], ("background", PHOTOS)),
        ("color", "Color background", ["color_bg", "color_bg2", "color_bg_style"], ("background", COLOR)),
        ("board", "Message board", ["board_empty", "#Default message", "board_default", "board_default_content"],
         ("background", MSG_BOARD)),
    ]),
    ("message", "Message", [
        ("says", "What it says", ["message_text", "message_content", "message_ends", "message_calendar",
                                  "message_rotate", "message_fade"], None),
        ("card", "As a card over photos", ["message_card", "message_card_always"], ("background!", MSG_BOARD)),
        ("look", "How it looks", ["message_template", "#Card look", "card_look", "#Board background", "board_color",
                                  "board_color2", "board_style", "#Text", "message_font", "message_content_font",
                                  "message_size", "message_align", "message_color", "message_color2",
                                  "message_height", "#Header", "header_file", "header_color", "header_size",
                                  "#Footer", "footer_file_follow", "footer_file", "footer_color_follow",
                                  "footer_color", "footer_size", "footer_position"], ("look", None)),
    ]),
    ("clock", "Clock", [("clock", None, ["clock_position", "clock_style", "clock_size", "clock_date", "clock_24h",
                                         "clock_weather"], None)]),
    ("weather", "Weather", [("weather", None, ["weather_entity", "weather_card"], None)]),
    ("calendar", "Calendar", [("calendar", None, ["calendar_add", "calendar_remove", "calendar_style", "agenda_days"],
                               None)]),
    ("logo", "Logo", [("logo", None, ["logo_source", "logo_size", "logo_backing"], None)]),
    ("controls", "Room Controls", [("controls", None, ["controls_text"], None)]),
    ("alarm", "Alarm", []),
    ("cards", "Cards", [("cards", None, ["card_side", "card_look", "card_width"], None)]),
]
# 0.9.5 Templates tab: a template's settings, by the part of the board they change
TPL_SECTIONS = [
    ("background", "Background", [("background", None, ["board_color", "board_color2", "board_style"], None)]),
    ("header", "Header", [("header", None, ["header_file", "header_color", "header_size"], None)]),
    ("title", "Title", [("title", None, ["message_font", "message_size", "message_align", "message_color",
                                         "message_height"], None)]),
    ("content", "Content", [("content", None, ["message_content_font", "message_color2"], None)]),
    ("footer", "Footer", [("footer", None, ["footer_file_follow", "footer_file", "footer_color_follow", "footer_color",
                                            "footer_size", "footer_position"], None)]),
    ("card", "Card look", [("card", None, ["card_look"], None)]),
]
SAMPLE = {"text": "Welcome, Lindgren family", "sub": "Dinner is served in the Cedar Room at 6"}
# hidden sub-settings: shown only when another setting has a value
SHOW_ONLY = {"board_default": ("board_empty", "Default message"), "board_default_content": ("board_empty", "Default message")}
# 0.9.3: Card look is also the screensaver's own cards' look over photos: Modify / Back to the template leave it alone
KEEP_OWN = ("card_look",)
SETTING_DOMAINS = ("select", "number", "switch", "text", "light", "datetime")
CARD_SLOTS = [f"slot_card_{n}" for n in range(1, 6)]
CORNER_SLOTS = {"left": [f"slot_left_{n}" for n in range(1, 4)], "right": [f"slot_right_{n}" for n in range(1, 4)]}
EMPTY = "None"


@dataclass
class Session:
    token: str
    key: str
    user_id: str
    user_name: str
    edits: dict = field(default_factory=dict)
    resets: set = field(default_factory=set)
    tpl_id: str | None = None          # the message template this session is changing (Save applies tpl_edits to it)
    tpl_edits: dict = field(default_factory=dict)
    note: str = ""
    tpl_mode: bool = False             # 0.9.2 Modify › Change the template: look changes go to the template
    kind: str = "screensaver"          # 0.9.5: "template" = a Templates tab session (key "tpl:<id>")
    look_only: bool = False            # 0.9.10: a login with Catalog but not Screensavers: never holds the lock
    tdraft: dict = field(default_factory=dict)   # 0.9.5: the template being edited: {"id", "name", look…}
    sample: dict = field(default_factory=dict)   # 0.9.5: Try it with: {"text", "sub"}
    cards: bool = False                # 0.9.5: show sample cards on the board
    tbase: dict = field(default_factory=dict)    # 0.9.5: a new template's starting look (for changed / undo)
    seen: float = field(default_factory=time.monotonic)
    perms: set = field(default_factory=set)      # 0.9.12: the login's permissions (the Catalog frame checks them)
    samples: bool = False              # 0.9.15: the Message view's Samples switch (Show on a screen follows it)
    user: object = None                # 0.10.0: the login (what its permission groups cover)

    def unsaved(self) -> int:
        return len(self.edits) + len(self.resets - set(self.edits)) + len(self.tpl_edits)


class Studio:
    def __init__(self, mgr) -> None:
        self.mgr = mgr
        self.sessions: dict[str, Session] = {}
        self.locks: dict[str, str] = {}               # screensaver key -> session token
        self.shows: dict[str, tuple[str, float]] = {}  # screensaver key -> (session token, until) Show on a screen

    # ---------------- sessions and locks ----------------
    def _tidy(self) -> None:
        now = time.monotonic()
        for tok in [t for t, s in self.sessions.items() if now - s.seen > SESSION_IDLE]:
            self.close(tok)
        for key, tok in list(self.locks.items()):
            s = self.sessions.get(tok)
            if not s or s.key != key or now - s.seen > LOCK_IDLE:
                self.locks.pop(key, None)
        for key, (tok, until) in list(self.shows.items()):
            if until < now or tok not in self.sessions:
                self.shows.pop(key, None)

    def get(self, token: str | None) -> Session | None:
        return self.sessions.get(token or "")

    def open(self, user, key: str, token: str | None = None, look_only: bool = False) -> Session:
        """A session for this tab on screensaver key (a tab that switches screensavers keeps its token; its draft
        of the old one is dropped)."""
        self._tidy()
        s = self.get(token)
        if s and s.user_id != user.id:
            s = None
        if s is None:
            s = Session(secrets.token_urlsafe(18), key, user.id, user.name or "Someone")
            self.sessions[s.token] = s
        elif s.key != key:
            if self.locks.get(s.key) == s.token:
                self.locks.pop(s.key, None)
            s.key, s.edits, s.resets, s.tpl_id, s.tpl_edits, s.note = key, {}, set(), None, {}, ""
            s.tpl_mode = False
        s.seen = time.monotonic()
        s.look_only = look_only
        s.user = user
        if key not in self.locks and not look_only:
            self.locks[key] = s.token
        return s

    def holder(self, key: str) -> Session | None:
        self._tidy()
        return self.get(self.locks.get(key))

    def can_edit(self, s: Session) -> bool:
        h = self.holder(s.key)
        return h is not None and h.token == s.token

    def heartbeat(self, s: Session) -> None:
        s.seen = time.monotonic()
        if s.look_only:
            return
        if s.key not in self.locks or self.holder(s.key) is None:
            self.locks[s.key] = s.token

    def take_over(self, s: Session) -> None:
        old = self.holder(s.key)
        if old and old.token != s.token:
            old.note = f"{s.user_name} took over {self.mgr.screen_label(s.key)}. Your unsaved changes were kept " \
                       "here but can't be saved; reload to see theirs."
        self.locks[s.key] = s.token
        s.seen = time.monotonic()

    def close(self, token: str) -> None:
        s = self.sessions.pop(token, None)
        if s and self.locks.get(s.key) == token:
            self.locks.pop(s.key, None)
        for key, (tok, _u) in list(self.shows.items()):
            if tok == token:
                self.shows.pop(key, None)

    @contextmanager
    def use(self, s: Session):
        """Run code for this session: the editor's draft is the session's."""
        tok = STUDIO.set(s)
        try:
            yield
        finally:
            STUDIO.reset(tok)

    def showing(self, key: str) -> Session | None:
        """Show on a screen: the session whose draft this screensaver's devices show right now."""
        v = self.shows.get(key)
        if v and v[1] > time.monotonic():
            return self.get(v[0])
        return None

    # images and logos the sessions' drafts need cached (the manager asks when it refreshes its caches)
    def looks(self) -> list[dict]:
        out = []
        for s in list(self.sessions.values()):
            with self.use(s):
                out.append(self.mgr.followed(self.mgr.effective(TEMPLATES_KEY)) if s.kind == "template"
                           else self.mgr.look(EDITOR_KEY))
        return out

    def logos(self) -> list[str]:
        out = []
        for s in list(self.sessions.values()):
            if s.kind == "template":
                continue
            with self.use(s):
                if p := self.mgr.get(EDITOR_KEY, "logo_file"):
                    out.append(p)
        return out

    # ---------------- the editor's entities ----------------
    def entities(self, key: str = EDITOR_KEY) -> dict[str, object]:
        out = {}
        for p in async_get_platforms(self.mgr.hass, DOMAIN):
            if p.domain not in SETTING_DOMAINS:
                continue
            for e in p.entities.values():
                if getattr(e, "key", None) == key and getattr(e, "mgr", None) is self.mgr:
                    out[e.field] = e
        return out

    def _field(self, e, s: Session, own: set, tpl: dict | None) -> dict:
        dom = e.entity_id.split(".")[0]
        f = e.field
        d: dict = {"field": f, "name": str(e._attr_name), "type": dom, "available": bool(e.available)}
        if dom == "select":
            d["options"] = list(e.options)
            d["value"] = e.current_option
            u = s.user
            if u is not None and not u.is_admin and f in ("photo_folder", "calendar_add"):   # 0.10.0: their groups'
                from . import access  # noqa: PLC0415
                if f == "photo_folder":
                    d["options"] = [o for o in d["options"] if o == d["value"] or access.covers(self.mgr, u, "folders", o)]
                else:
                    labels = self.mgr.calendar_labels(list(self.mgr.calendars))
                    d["options"] = [o for i, o in enumerate(d["options"]) if i == 0
                                    or access.covers(self.mgr, u, "calendars", labels.get(o, o))]
        elif dom == "number":
            d.update(value=e.native_value, min=e.native_min_value, max=e.native_max_value, step=e.native_step,
                     unit=e.native_unit_of_measurement)
        elif dom == "switch":
            d["value"] = bool(e.is_on)
        elif dom == "text":
            d.update(value=e.native_value or "", max=e.native_max)
        elif dom == "light":
            d.update(type="color", on=bool(e.is_on), value=e._shown(), can_off=f in _can_turn_off())
        elif dom == "datetime":
            v = e.native_value
            d["value"] = v.isoformat() if isinstance(v, datetime) else None
        if f in ("header_file", "footer_file", "logo_source", "message_template"):
            d["pick"] = True                       # 0.9.2: a name and Choose… (the catalog popup)
            d.pop("options", None)                 # 0.9.4: Choose… gets its own list (580 names each, every reply)
            d["file"] = self.mgr.get(e.key, "logo_file" if f == "logo_source" else f) or ""
        d["own"] = f in own
        d["changed"] = f in s.edits or f in s.resets or f in s.tpl_edits
        base = getattr(self, "_from", None)
        if base is not None and f in LOOK_FIELDS and f in s.edits and s.edits[f] == base.get(f) and f not in s.resets:
            d["changed"], d["from_template"] = False, True      # 0.9.2: as the template had it (Modify › Just for…)
        d["reset"] = f in s.resets
        d["live"] = f in LIVE_FIELDS
        if tpl and f in LOOK_FIELDS:
            d["template"] = tpl["name"]
        return d

    def state(self, s: Session) -> dict:
        if s.kind == "template":
            return self.tstate(s)
        mgr = self.mgr
        ents = self.entities()
        with self.use(s):
            tid = mgr.get(EDITOR_KEY, "message_template")
            base = mgr.get(EDITOR_KEY, "message_template_base")
            tpl = None
            if tid in mgr.templates:
                tpl = {"id": tid, "name": mgr.templates[tid]["name"], "used_by": mgr.template_users(tid)}
            else:
                s.tpl_mode = False
            look = {"mode": ("template" if s.tpl_mode else "locked") if tpl else ("modified" if base in mgr.templates
                                                                                  else "own"),
                    "base": {"id": base, "name": mgr.templates[base]["name"]} if not tpl and base in mgr.templates
                    else None,
                    "changed": any(f in s.edits for f in ("message_template", "message_template_base"))}
            own = set(mgr.shown_overrides(s.key)) if s.key != DEFAULT_KEY else set()
            self._from = mgr.template_look(base) if look["mode"] == "modified" else None
            same = [f for f in LOOK_FIELDS if self._from is not None and f in s.edits and s.edits[f] == self._from.get(f)]
            sections = self._sections(ents, s, own, tpl)
            msections = self._msections(ents, s, own, tpl)
            self._from = None
            layout = self._layout(ents)
            pf = mgr.get(EDITOR_KEY, "photo_folder") or ""
            # 0.9.17: the picked folder is gone (moved, renamed, NAS away): say so in Screen › Photos
            folder_missing = pf if pf and mgr.get(EDITOR_KEY, "background") == PHOTOS and pf not in mgr.folders \
                and not mgr.index.get(pf) else None
            own_folder = pf.split("/")[-2:-1] == [OWN_FOLDERS]
            follow = {"footer_file": mgr.get(EDITOR_KEY, "footer_file_follow"),
                      "footer_color": mgr.get(EDITOR_KEY, "footer_color_follow"),
                      "partner": mgr.footer_partner(mgr.look(EDITOR_KEY).get("header_file"))}
        holder = self.holder(s.key)
        return {"key": s.key, "name": mgr.screen_label(s.key), "is_default": s.key == DEFAULT_KEY,
                "token": s.token, "can_edit": bool(holder and holder.token == s.token), "look_only": s.look_only,
                "locked_by": holder.user_name if holder and holder.token != s.token else None,
                "unsaved": s.unsaved() - len(same) - (1 if "message_template_base" in s.edits else 0), "note": s.note or None, "sections": sections, "layout": layout,
                "msections": msections,
                "template": tpl, "look": look, "follow": follow, "fonts": _fonts(),
                "showing": bool(self.showing(s.key) is s), "sizes": self.sizes(s.key), "version": VERSION,
                "folder_missing": folder_missing, "own_folder": own_folder}

    def _sections(self, ents: dict, s: Session, own: set, tpl: dict | None) -> list[dict]:
        mgr = self.mgr
        val = {f: mgr.get(EDITOR_KEY, f) for f in ("background", "board_empty", "message_card")}
        out = []
        for sid, title, parts in SECTIONS:
            plist = []
            for pid, ptitle, fields, when in parts:
                shown, why = True, None
                if when and when[0] == "background":
                    shown = val["background"] == when[1]
                    why = f"Used when Background is {when[1]}"
                    # 0.9.20: the message board falls back to photos when there's no message
                    if pid == "photos" and not shown and val["background"] == MSG_BOARD and val["board_empty"] == PHOTOS:
                        shown = True
                        ptitle = "Photos · when there's no message"
                elif when and when[0] == "background!":
                    shown = val["background"] != when[1]
                    why = f"Not used while Background is {when[1]} (the message fills the screen)"
                elif when and when[0] == "look":
                    shown = val["background"] == MSG_BOARD or val["message_card"] == "Rotate"
                    why = "Used on the Message board, or by a message card set to Rotate"
                rows = []
                for f in fields:
                    if f.startswith("#"):
                        rows.append({"heading": f[1:]})
                        continue
                    if f not in ents:
                        continue
                    if f in SHOW_ONLY and mgr.get(EDITOR_KEY, SHOW_ONLY[f][0]) != SHOW_ONLY[f][1]:
                        continue
                    row = self._field(ents[f], s, own, tpl if sid == "message" else None)
                    if sid == "message" and f in KEEP_OWN and tpl:
                        row["value"] = mgr.template_look(tpl["id"]).get(f)   # the template's (the board's cards)
                    if sid == "cards" and f == "card_look":
                        row["plain"] = True                  # the cards' own look, not the template's
                    rows.append(row)
                rows = [r for i, r in enumerate(rows) if "heading" not in r or (
                    i + 1 < len(rows) and "heading" not in rows[i + 1])]   # no heading without settings under it
                plist.append({"id": pid, "title": ptitle, "shown": shown, "why": None if shown else why,
                              "fields": rows})
            out.append({"id": sid, "title": title, "parts": plist})
        return out

    def _msections(self, ents: dict, s: Session, own: set, tpl: dict | None) -> list[dict]:
        """0.9.8 Message view: the screensaver's message look, by the part of the board it changes (like Templates)."""
        out = []
        for sid, title, parts in TPL_SECTIONS:
            plist = []
            for pid, ptitle, fields, _when in parts:
                rows = []
                for f in fields:
                    if f not in ents:
                        continue
                    row = self._field(ents[f], s, own, tpl)
                    if f in KEEP_OWN and tpl:
                        row["value"] = self.mgr.template_look(tpl["id"]).get(f)
                    rows.append(row)
                plist.append({"id": "m_" + pid, "title": ptitle, "shown": True, "why": None, "fields": rows})
            out.append({"id": "m_" + sid, "title": title, "parts": plist})
        return out

    def _layout(self, ents: dict) -> dict:
        def slot(f):
            e = ents.get(f)
            return {"slot": f, "label": str(e._attr_name), "item": e.current_option if e else EMPTY,
                    "options": list(e.options) if e else []} if e else None
        clock = ents.get("clock_position")
        return {"cards": [x for f in CARD_SLOTS if (x := slot(f))],
                "corners": {side: [x for f in fs if (x := slot(f))] for side, fs in CORNER_SLOTS.items()},
                "clock": {"value": clock.current_option, "options": list(clock.options)} if clock else None}

    # ---------------- changes ----------------
    async def _apply(self, e, value) -> None:
        dom = e.entity_id.split(".")[0]
        # the dashboard's editor entity doesn't show the session's draft: its state writes are skipped meanwhile
        # (0.9.4: counted, so two changes to one entity at once can't leave it switched off)
        n = e.__dict__.get("_studio_quiet", 0)
        if n == 0:
            e.__dict__["_studio_saved"] = e.__dict__.get("async_write_ha_state")
            e.async_write_ha_state = lambda: None
        e._studio_quiet = n + 1
        try:
            if dom == "select":
                await e.async_select_option(str(value))
            elif dom == "number":
                await e.async_set_native_value(float(value))
            elif dom == "switch":
                await (e.async_turn_on() if value else e.async_turn_off())
            elif dom == "text":
                await e.async_set_value(str(value or ""))
            elif dom == "light":
                if value in (None, False, "off"):
                    await e.async_turn_off()
                else:
                    h = str(value).lstrip("#")
                    await e.async_turn_on(rgb_color=(int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)))
            elif dom == "datetime":
                if value:
                    await e.async_set_value(dt_util.parse_datetime(str(value)))
            else:
                raise ValueError(f"Can't change {e.field}")
        finally:
            e._studio_quiet -= 1
            if e._studio_quiet == 0:
                saved = e.__dict__.pop("_studio_saved", None)
                if saved is None:
                    e.__dict__.pop("async_write_ha_state", None)
                else:
                    e.async_write_ha_state = saved

    async def set(self, s: Session, f: str, value, target: str | None = None) -> None:
        """Change one setting in the session's draft. A look setting of a screensaver with a message template:
        target "template" changes the template (on Save), "own" makes the look this screensaver's own."""
        self._editable(s)
        e = self.entities().get(f)
        if e is None:
            raise ValueError(f"Unknown setting {f}")
        self._covered_value(s, f, value)             # 0.10.0: only folders / calendars / templates its groups cover
        if target is None and s.tpl_mode and f in LOOK_FIELDS:
            target = "template"                      # 0.9.2 Modify › Change the template
        await self._set(s, e, f, value, target)
        if f == "message_template":
            s.tpl_mode = False
        if f in ("header_file", "footer_file"):
            await self._own_colors(s, f, target)

    def _covered_value(self, s: Session, f: str, value) -> None:
        from . import access  # noqa: PLC0415
        u, mgr = s.user, self.mgr
        if u is None or u.is_admin or value in (None, "", "None"):
            return
        if f in ("photo_folder", "photo_folder_path"):
            access.need(mgr, u, "folders", str(value))
        elif f == "calendar_add":
            cal = mgr.calendar_labels([c for c in mgr.calendars]).get(value, value)
            access.need(mgr, u, "calendars", cal)
        elif f == "message_template" and (tid := mgr.template_id(value)):
            access.need(mgr, u, "templates", tid)

    async def _own_colors(self, s: Session, f: str, target: str | None) -> None:
        """0.9.2: a picture in its own colors ("… (color)", a photo-like file, the screensaver's logo) turns its color
        off; a one-color picture turns it back on (with the last color)."""
        mgr = self.mgr
        with self.use(s):
            look = mgr.look(EDITOR_KEY)
            name = look.get(f) or ""
            cf = f.replace("_file", "_color")
            on = bool(look.get(cf))
            e = self.entities().get(cf)
        if not name or e is None or (cf == "footer_color" and look.get("footer_color_follow")):
            return
        own = name == LOGO_HEADER or "(color)" in name.lower() or not name.lower().endswith(".svg")
        if own and on:
            await self._set(s, e, cf, None, target)
        elif not own and not on:
            with self.use(s):
                last = e._last or e._shown()
            await self._set(s, e, cf, last, target)

    async def _set(self, s: Session, e, f: str, value, target: str | None) -> None:
        mgr = self.mgr
        with self.use(s):
            tid = mgr.get(EDITOR_KEY, "message_template")
            if target == "plain" or f not in LOOK_FIELDS:
                tid = None                                   # not a template setting here (e.g. the cards' look)
            if f in LOOK_FIELDS and tid in mgr.templates and target == "own":
                look = mgr.template_look(tid)
                await self._apply(self.entities()["message_template"], NO_TEMPLATE)
                for lf, lv in look.items():                  # the look stays as it was, now the screensaver's own
                    if lf not in KEEP_OWN:
                        mgr._editor_set(lf, lv)
                mgr._editor_set("message_template_base", tid)   # 0.9.2: remembers where it came from
            elif f in LOOK_FIELDS and tid in mgr.templates:
                if target != "template":
                    raise ValueError("template_choice")
                before = dict(s.edits)
                await self._apply(e, value)
                # 0.9.4: the new value, also when it equals the screensaver's own saved one (the draft drops those)
                new = s.edits[f] if f in s.edits else mgr.effective(s.key).get(f)
                for k in list(s.edits):
                    if k in LOOK_FIELDS and k != f and s.edits.get(k) != before.get(k):
                        s.tpl_edits[k] = s.edits.pop(k)       # goes to the template on Save
                s.tpl_id = tid
                s.tpl_edits[f] = new
                s.edits.pop(f, None)
                if f in before:
                    s.edits[f] = before[f]
                return
            await self._apply(e, value)
            s.resets.discard(f)

    async def modify(self, s: Session, mode: str) -> None:
        """0.9.2 Modify the look: "own" = just for this screensaver (its own copy of the template's look, which
        remembers the template: Back to the template), "template" = changes go to the template (on Save)."""
        self._editable(s)
        mgr = self.mgr
        with self.use(s):
            tid = mgr.get(EDITOR_KEY, "message_template")
            if tid not in mgr.templates:
                raise ValueError("This screensaver doesn't use a template.")
            if mode == "template":
                s.tpl_mode = True
                return
            look = mgr.template_look(tid)
            await self._apply(self.entities()["message_template"], NO_TEMPLATE)
            for lf, lv in look.items():
                if lf not in KEEP_OWN:
                    mgr._editor_set(lf, lv)
            mgr._editor_set("message_template_base", tid)
            s.tpl_mode = False

    async def back_to_template(self, s: Session) -> None:
        """0.9.2: the template this look was modified from again (its own look changes go)."""
        self._editable(s)
        mgr = self.mgr
        with self.use(s):
            base = mgr.get(EDITOR_KEY, "message_template_base")
            if base not in mgr.templates:
                raise ValueError("That template is gone.")
            default = mgr.effective(DEFAULT_KEY)
            for lf in LOOK_FIELDS:
                if lf not in KEEP_OWN:
                    mgr._editor_set(lf, default.get(lf))
                    s.resets.discard(lf)
            await self._apply(self.entities()["message_template"], mgr.templates[base]["name"])
            mgr._editor_set("message_template_base", "")
        s.tpl_mode = False

    def reset(self, s: Session, f: str) -> None:
        """Reset to Default (one setting): the screensaver follows the Default for it again, on Save."""
        self._editable(s)
        mgr = self.mgr
        if s.key == DEFAULT_KEY:
            raise ValueError("The Default has nothing to reset to.")
        with self.use(s):
            s.edits.pop(f, None)
            s.tpl_edits.pop(f, None)
            if f in mgr.overrides(s.key):
                s.resets.add(f)
                default = mgr.effective(DEFAULT_KEY).get(f)
                if mgr.effective(s.key).get(f) != default:
                    s.edits[f] = default                       # the frame shows the Default's value now

    def undo(self, s: Session, f: str) -> None:
        """Tap "changed": this setting goes back to what's saved."""
        self._editable(s)
        fields = [f]
        if f == "message_template":                 # 0.9.2: the template pick with Modify / Back to the template
            fields += ["message_template_base", *LOOK_FIELDS]
            s.tpl_mode = False
        for x in fields:
            s.edits.pop(x, None)
            s.resets.discard(x)
            s.tpl_edits.pop(x, None)
        if not s.tpl_edits:
            s.tpl_id = None

    def reset_all(self, s: Session) -> int:
        """Reset all to Default (on Save): every setting this screensaver has as its own follows the Default."""
        self._editable(s)
        if s.key == DEFAULT_KEY:
            raise ValueError("The Default has nothing to reset to.")
        from .const import NO_RESET_BUTTON  # noqa: PLC0415
        fields = [f for f in self.mgr.shown_overrides(s.key) if f not in NO_RESET_BUTTON]
        for f in fields:
            self.reset(s, f)
        if "message_template_base" in self.mgr.overrides(s.key) or "message_template_base" in s.edits:
            self.reset(s, "message_template_base")     # 0.9.4: no "modified from" left behind
            with self.use(s):
                self.mgr._editor_set("message_template_base", "")
        s.tpl_mode = False
        return len(fields)

    async def move(self, s: Session, item: str, to_slot: str) -> str | None:
        """Card layout (0.9.9): the card stack and each bottom corner are columns without gaps. Dropping on a spot puts
        the item there and moves what was there (and below) down one; on an empty spot it goes right after the last
        one; within its own column it's a reorder. A full column pushes its last card off the screen (returned).
        "remove" takes the item off the screen and the ones below move up."""
        self._editable(s)
        ents = self.entities()
        if to_slot != "remove" and to_slot not in ents:
            raise ValueError("Unknown spot")
        cols = {"cards": [f for f in CARD_SLOTS if f in ents],
                **{side: [f for f in fs if f in ents] for side, fs in CORNER_SLOTS.items()}}
        with self.use(s):
            if to_slot != "remove" and item not in ents[to_slot].options:
                raise ValueError(f"{item} can't go in {ents[to_slot]._attr_name}.")
            now = {c: [ents[f].current_option for f in fs] for c, fs in cols.items()}
            new = {c: [x for x in v if x not in (None, EMPTY) and x != item] for c, v in now.items()}
            dropped = None
            if to_slot != "remove":
                col = next(c for c, fs in cols.items() if to_slot in fs)
                lst = new[col]
                lst.insert(min(cols[col].index(to_slot), len(lst)), item)
                if len(lst) > len(cols[col]):
                    dropped = lst.pop()
            changed = [c for c in cols if new[c] + [EMPTY] * (len(cols[c]) - len(new[c])) != [
                x if x not in (None,) else EMPTY for x in now[c]]]
            for c in changed:                                # the items first, then empty what's left
                for f, x in zip(cols[c], new[c]):
                    if ents[f].current_option != x:
                        await self._apply(ents[f], x)
            for c in changed:
                for f in cols[c][len(new[c]):]:
                    if ents[f].current_option not in (None, EMPTY):
                        await self._apply(ents[f], EMPTY)
        return dropped

    async def clock(self, s: Session, value: str) -> None:
        self._editable(s)
        with self.use(s):
            await self._apply(self.entities()["clock_position"], value)

    def discard(self, s: Session) -> None:
        with self.use(s):
            self.mgr.editor_discard()
        s.resets, s.tpl_id, s.tpl_edits, s.note, s.tpl_mode = set(), None, {}, "", False

    def choices(self, s: Session, kind: str) -> dict:
        """0.9.2 Choose…: what the catalog popup lists (pictures, logos or templates) and what's picked now."""
        mgr = self.mgr
        key = TEMPLATES_KEY if s.kind == "template" else EDITOR_KEY
        with self.use(s):
            look = mgr.followed(mgr.effective(key)) if s.kind == "template" else mgr.look(EDITOR_KEY)
            board = mgr.page_board(look)
            colors = {k: board[k] for k in ("style", "color", "color2", "header_color", "footer_color")}
            if kind in ("header", "footer"):
                return {"kind": kind, "current": look.get(f"{kind}_file") or "", "items": mgr.catalog_images(),
                        "look": colors, "logo": kind == "header"}
            if kind == "logo":
                return {"kind": kind, "current": mgr.get(key, "logo_file") or "",
                        "items": [{"file": f, "name": f, "category": "Logos"} for f in mgr.logo_files], "look": colors}
            if kind == "template":
                tid = s.tdraft.get("id") if s.kind == "template" else mgr.get(EDITOR_KEY, "message_template")
                items = []
                starters = set(mgr.starter_templates)
                from . import access  # noqa: PLC0415
                for t_id, t in mgr.templates.items():
                    if s.user is not None and t_id != tid and not access.covers(mgr, s.user, "templates", t_id):
                        continue                           # 0.10.0: only templates its groups cover
                    b = mgr.page_board(mgr.template_look(t_id))
                    tl = mgr.followed(mgr.template_look(t_id))
                    name = t["name"]
                    cat = name.partition(" - ")[0] if " - " in name and name in starters else "Yours"
                    items.append({"id": t_id, "name": name, "category": cat, "used_by": mgr.template_users(t_id),
                                  "starter": name in starters and not mgr.edit_starters, "shipped": name in starters,
                                  "board": {k: b[k] for k in ("style", "color", "color2", "text_color", "content_color",
                                                               "header_color", "footer_color")},
                                  "header": tl.get("header_file") or "", "footer": tl.get("footer_file") or ""})
                items.sort(key=lambda x: (x["category"] != "Yours", x["category"].lower(), x["name"].lower()))
                return {"kind": kind, "current": mgr.templates[tid]["name"] if tid in mgr.templates else "",
                        "items": items, "look": colors}
        raise ValueError(f"Nothing to choose for {kind}")

    def save(self, s: Session) -> list[str]:
        self._editable(s)
        mgr = self.mgr
        resets = set(s.resets)
        with self.use(s):
            for f in resets:
                s.edits.pop(f, None)
            names = mgr.editor_save()
            for f in resets:
                mgr.reset(s.key, f)
            if s.tpl_id in mgr.templates and s.tpl_edits:
                mgr.templates[s.tpl_id].update(s.tpl_edits)
                names.append(f"template {mgr.templates[s.tpl_id]['name']}")
                mgr._save()
            s.resets, s.tpl_id, s.tpl_edits, s.note = set(), None, {}, ""
        # the dashboard's editor and templates follow the saved screensaver
        mgr._notify(EDITOR_KEY)
        mgr._notify("templates")
        mgr._refresh_images()
        return names

    def save_template(self, s: Session, name: str) -> str:
        """Save as new template: the draft's message look under a new name, picked for this screensaver."""
        self._editable(s)
        mgr = self.mgr
        name = mgr.check_template_name(name, None)
        with self.use(s):
            look = {f: mgr.look(EDITOR_KEY).get(f) for f in LOOK_FIELDS}
            tid = uuid.uuid4().hex[:8]
            mgr.templates[tid] = {"name": name, **look}
            mgr._save()
            mgr._editor_set("message_template", tid)
            for f in LOOK_FIELDS:
                s.edits.pop(f, None)
        mgr._notify_all()
        return name

    def show(self, s: Session, on: bool) -> None:
        if on:
            self.shows[s.key] = (s.token, time.monotonic() + SHOW_SECONDS)
            self.mgr._refresh_images()
        elif self.shows.get(s.key, ("", 0))[0] == s.token:
            self.shows.pop(s.key, None)

    def _editable(self, s: Session) -> None:
        if not self.can_edit(s):
            h = self.holder(s.key)
            raise ValueError(f"locked:{h.user_name if h else 'someone'}")
        s.seen = time.monotonic()

    # ---------------- 0.9.5 Templates tab ----------------
    def starter(self, tid: str | None) -> bool:
        """Ships with the integration (0.9.8: can be changed unless Configure turns that off)."""
        return bool(self.mgr.starter_name(tid))

    def protected(self, tid: str | None) -> bool:
        return self.starter(tid) and not self.mgr.edit_starters

    def _saved_look(self, tid: str | None, base: dict | None = None) -> dict:
        """What a template is saved as (outside any session), or a new one's starting look."""
        tok = STUDIO.set(None)
        try:
            if tid in self.mgr.templates:
                return self.mgr.template_look(tid)
            src = base or self.mgr.effective(DEFAULT_KEY)
            return {f: src.get(f, None) for f in LOOK_FIELDS}
        finally:
            STUDIO.reset(tok)

    def open_template(self, user, tid: str | None, token: str | None = None, copy_of: str | None = None,
                      look_only: bool = False) -> Session:
        """A Templates tab session on template tid (None: a new one, from copy_of's look or the Default's)."""
        self._tidy()
        mgr = self.mgr
        s = self.get(token)
        if s and (s.user_id != user.id or s.kind != "template"):
            s = None
        key = f"tpl:{tid}" if tid in mgr.templates else f"tpl:new:{secrets.token_hex(4)}"
        if s is None:
            s = Session(secrets.token_urlsafe(18), key, user.id, user.name or "Someone", kind="template",
                        sample=dict(SAMPLE))
            self.sessions[s.token] = s
        elif s.key != key or not s.tdraft:
            if self.locks.get(s.key) == s.token:
                self.locks.pop(s.key, None)
            s.key = key
            s.tdraft = {}
        if not s.tdraft or s.tdraft.get("id") != (tid if tid in mgr.templates else None):
            base = self._saved_look(copy_of) if copy_of in mgr.templates else None
            look = self._saved_look(tid if tid in mgr.templates else None, base)
            name = mgr.templates[tid]["name"] if tid in mgr.templates else ""
            s.tdraft = {"id": tid if tid in mgr.templates else None, "name": name, **look}
            s.tbase = dict(look)
        s.seen = time.monotonic()
        s.look_only = look_only
        if look_only and self.locks.get(key) == s.token:
            self.locks.pop(key, None)
        if key not in self.locks and not look_only:
            self.locks[key] = s.token
        mgr._refresh_images()
        return s

    def tstate(self, s: Session) -> dict:
        mgr = self.mgr
        tid = s.tdraft.get("id")
        saved = self._saved_look(tid) if tid in mgr.templates else getattr(s, "tbase", {})
        ents = self.entities(TEMPLATES_KEY)
        changed = [f for f in LOOK_FIELDS if s.tdraft.get(f) != saved.get(f)]
        sections = []
        with self.use(s):
            for sid, title, parts in TPL_SECTIONS:
                plist = []
                for pid, ptitle, fields, _when in parts:
                    rows = []
                    for f in fields:
                        if f not in ents:
                            continue
                        row = self._field(ents[f], s, set(), None)
                        row.update(changed=f in changed, own=False, reset=False, live=False)
                        rows.append(row)
                    plist.append({"id": pid, "title": ptitle, "shown": True, "why": None, "fields": rows})
                sections.append({"id": sid, "title": title, "parts": plist})
            look = mgr.followed(mgr.effective(TEMPLATES_KEY))
            follow = {"footer_file": bool(look.get("footer_file_follow")), "footer_color": bool(
                look.get("footer_color_follow")), "partner": mgr.footer_partner(look.get("header_file"))}
        holder = self.holder(s.key)
        starters = set(mgr.starter_templates)
        return {"kind": "template", "key": s.key, "token": s.token, "id": tid,
                "name": s.tdraft.get("name") or "New template", "is_new": tid not in mgr.templates,
                "starter": self.protected(tid), "shipped": mgr.starter_info(tid),
                "can_reset": self.starter(tid) and mgr.edit_starters and s.tdraft.get("name") in mgr.starter_looks and any(
                    s.tdraft.get(f) != mgr.starter_looks[s.tdraft["name"]].get(f) for f in LOOK_FIELDS),
                "used_by": mgr.template_users(tid) if tid in mgr.templates else [],
                "can_edit": bool(holder and holder.token == s.token), "look_only": s.look_only,
                "locked_by": holder.user_name if holder and holder.token != s.token else None,
                "unsaved": len(changed) if tid in mgr.templates else max(1, len(changed)), "note": s.note or None,
                "sections": sections, "follow": follow, "fonts": _fonts(), "sample": s.sample, "cards": s.cards,
                "templates": sorted(({"id": k, "name": t["name"], "starter": t["name"] in starters and not mgr.edit_starters,
                                      "shipped": t["name"] in starters, "used": len(mgr.template_users(k))}
                                     for k, t in mgr.templates.items()), key=lambda x: x["name"].lower()),
                "showing": any(v[0] == s.token for v in self.shows.values()),
                "sizes": [], "is_default": False, "version": VERSION}

    async def tset(self, s: Session, f: str, value) -> None:
        self._editable(s)
        e = self.entities(TEMPLATES_KEY).get(f)
        if e is None:
            raise ValueError(f"Unknown setting {f}")
        with self.use(s):
            await self._apply(e, value)
        if f in ("header_file", "footer_file"):
            cf = f.replace("_file", "_color")
            name = s.tdraft.get(f) or ""
            ce = self.entities(TEMPLATES_KEY).get(cf)
            if name and ce is not None and not (cf == "footer_color" and s.tdraft.get("footer_color_follow")):
                own = name == LOGO_HEADER or "(color)" in name.lower() or not name.lower().endswith(".svg")
                on = bool(s.tdraft.get(cf))
                with self.use(s):
                    if own and on:
                        await self._apply(ce, None)
                    elif not own and not on:
                        await self._apply(ce, ce._last or ce._shown())

    def treset(self, s: Session) -> None:
        """0.9.8 Reset to original: the draft takes the look the template ships with (Save keeps it)."""
        self._editable(s)
        name = self.mgr.starter_name(s.tdraft.get("id"))
        if not name or not self.mgr.edit_starters:
            raise ValueError("Only templates that ship with the integration can be reset.")
        s.tdraft.update(self.mgr.starter_looks[name])

    def tundo(self, s: Session, f: str) -> None:
        self._editable(s)
        tid = s.tdraft.get("id")
        saved = self._saved_look(tid) if tid in self.mgr.templates else getattr(s, "tbase", {})
        if f in saved:
            s.tdraft[f] = saved[f]

    def tdiscard(self, s: Session) -> None:
        tid = s.tdraft.get("id")
        look = self._saved_look(tid) if tid in self.mgr.templates else getattr(s, "tbase", {})
        s.tdraft = {"id": s.tdraft.get("id"), "name": s.tdraft.get("name", ""), **look}
        s.note = ""

    def tsave(self, s: Session, name: str | None = None, as_new: bool = False, groups=None) -> str:
        """Save (or Save as new…, with a name). Starter templates are protected: only Save as new."""
        self._editable(s)
        mgr = self.mgr
        tid = s.tdraft.get("id")
        new = as_new or tid not in mgr.templates
        if new and s.user is not None and "templates.new" not in s.perms:
            raise ValueError("Making templates isn't available for your login.")
        if not new and self.protected(tid):
            raise ValueError("Default message templates are protected (Configure › Message templates): use Save as new… to keep your changes.")
        look = {f: s.tdraft.get(f) for f in LOOK_FIELDS}
        tok = STUDIO.set(None)
        try:
            nid = mgr.save_template(name if new else mgr.templates[tid]["name"], look, None if new else tid)
        finally:
            STUDIO.reset(tok)
        if new and s.user is not None:                   # 0.10.0: a new template goes into the groups picked
            from . import access  # noqa: PLC0415
            access.add_new(mgr, s.user, "templates", nid, groups)
        if self.locks.get(s.key) == s.token:
            self.locks.pop(s.key, None)
        s.key = f"tpl:{nid}"
        self.locks[s.key] = s.token
        s.tdraft = {"id": nid, "name": mgr.templates[nid]["name"], **self._saved_look(nid)}
        s.note = ""
        return mgr.templates[nid]["name"]

    def trename(self, s: Session, name: str) -> tuple[str, str]:
        self._editable(s)
        tid = s.tdraft.get("id")
        if tid not in self.mgr.templates:
            raise ValueError("Save the template first.")
        if self.starter(tid):
            raise ValueError("Templates that ship with the integration keep their names: use Save as new… for your own copy.")
        tok = STUDIO.set(None)
        try:
            old, new = self.mgr.rename_template(tid, name)
        finally:
            STUDIO.reset(tok)
        s.tdraft["name"] = new
        return old, new

    def tdelete(self, s: Session) -> list[str]:
        self._editable(s)
        tid = s.tdraft.get("id")
        if tid not in self.mgr.templates:
            raise ValueError("This template isn't saved.")
        if self.starter(tid):
            raise ValueError("Templates that ship with the integration can't be deleted (Reset to original puts back their look).")
        tok = STUDIO.set(None)
        try:
            kept = self.mgr.delete_template_keep_look(tid)
        finally:
            STUDIO.reset(tok)
        for k in [k for k, v in self.shows.items() if v[0] == s.token]:
            self.shows.pop(k, None)
        return kept

    def tshow(self, s: Session, on: bool) -> list[str]:
        """Show on a screen: the screensavers that use this template show the draft for 2 minutes."""
        mgr = self.mgr
        tid = s.tdraft.get("id")
        for k in [k for k, v in self.shows.items() if v[0] == s.token]:
            self.shows.pop(k, None)
        if not on:
            return []
        keys = [k for k in mgr.screen_keys() if tid in mgr.templates and mgr.get(k, "message_template") == tid]
        if not keys:
            raise ValueError("No screensaver uses this template yet, so there's no screen to show it on.")
        until = time.monotonic() + SHOW_SECONDS
        for k in keys:
            self.shows[k] = (s.token, until)
        mgr._refresh_images()
        return [mgr.screen_label(k) for k in keys]

    # ---------------- screen sizes ----------------
    def sizes(self, key: str) -> list[dict]:
        """The devices showing this screensaver and their screen sizes (reported by the page, or set by an admin)."""
        mgr = self.mgr
        out = []
        viewers = set(mgr.screen_sizes) | {TABLET_PREFIX + t for t, r in mgr.tablets.items()
                                           if r.get("screen") or r.get("screen_override")}
        for viewer in sorted(viewers):
            shows = (mgr.screen_for_tablet(viewer[len(TABLET_PREFIX):]) if viewer.startswith(TABLET_PREFIX)
                     else viewer)
            if shows != key:
                continue
            w, h, dpr = mgr.screen_size(viewer)
            if w and h:
                out.append({"viewer": viewer, "name": mgr.device_name(viewer), "width": w, "height": h, "dpr": dpr,
                            "override": viewer.startswith(TABLET_PREFIX) and bool(
                                mgr.tablets.get(viewer[len(TABLET_PREFIX):], {}).get("screen_override"))})
        return out


def _fonts() -> list[dict]:
    """0.9.3 font picker: each Message font's file (and whether it has a bold one)."""
    import os  # noqa: PLC0415
    from .const import MESSAGE_FONTS  # noqa: PLC0415
    d = os.path.join(os.path.dirname(__file__), "www", "fonts")
    return [{"name": n, "file": f, "bold": bool(f) and os.path.isfile(os.path.join(d, f + "-700.woff2"))}
            for n, f in MESSAGE_FONTS.items()]


def _can_turn_off() -> set:
    from .light import CAN_TURN_OFF  # noqa: PLC0415
    return set(CAN_TURN_OFF)


# ---------------- websocket commands (admins only) ----------------
def _studio(hass: HomeAssistant) -> Studio | None:
    mgr = hass.data.get(DOMAIN, {}).get("manager")
    return getattr(mgr, "studio", None)


def _err(conn, msg, err: Exception) -> None:
    text = str(err)
    if text.startswith("locked:"):
        conn.send_error(msg["id"], "locked", f"{text[7:]} is editing this screensaver.")
    elif text == "template_choice":
        conn.send_error(msg["id"], "template_choice", "This look comes from a message template.")
    else:
        conn.send_error(msg["id"], "invalid", text)


# 0.9.14 Management › Activity: what each changing command is called there
TILE_KEYS = ("card_side", "card_width", "show_clock", "clock_over_photo", "clock_above", "clock_date", "clock_24h",
             "clock_size", "order", "show_weather", "show_calendar", "show_message", "message_card", "card_look",
             "controls", "controls_corner", "controls_text", "alarm", "alarm_corner", "corner_radius", "background",
             "message_font", "content_font")


def browse_tiles(mgr, st, user) -> list[dict]:
    """0.9.16 Browse: what each screensaver's tablets show by default, for the Studio to draw small (no live pages):
    its layout, a thumbnail of the first photo in its folder, its board look and its own message."""
    count: dict = {}
    for rec in mgr.tablets.values():
        k = rec.get("screensaver", DEFAULT_KEY)
        count[k] = count.get(k, 0) + 1
    out = []
    from . import access  # noqa: PLC0415
    for k in access.only(mgr, user, "screensavers", mgr.screen_keys()):
        ps = mgr.page_settings(k)
        look = mgr.followed(mgr.look(k))
        tid = mgr.get(k, "message_template")
        folder = mgr.get(k, "photo_folder") or ""
        photos = sorted(mgr.index.get(folder, {}), key=mgr._natural) if ps["background"] == "photos" else []
        b = ps["board"] or {}
        h = st.holder(k) if st else None
        out.append({
            "key": k, "name": mgr.screen_label(k), "default": k == DEFAULT_KEY, "tablets": count.get(k, 0),
            "editing": h.user_name if h and h.user_id != user.id else None,
            "folder": folder, "photo": photos[0] if photos else None,
            "template": mgr.templates[tid]["name"] if tid in mgr.templates else "",
            "text": (mgr.get(k, "message_text") or "").strip(), "sub": (mgr.get(k, "message_content") or "").strip(),
            "board": {x: b.get(x) for x in ("style", "color", "color2", "text_color", "content_color", "header_color",
                                             "footer_color", "align")},
            "header": look.get("header_file") or "", "footer": look.get("footer_file") or "",
            **{x: ps.get(x) for x in TILE_KEYS}})
    return out


LOGGED = {"save": "Saved {name}", "samples_set": "Changed the sample messages", "samples_clear": "Cleared the sample messages", "ss_new": "Made screensaver {data[name]}", "ss_rename": "Renamed a screensaver to {data[name]}",
          "ss_delete": "Deleted screensaver {key}", "t_import": "Imported templates", "delete": "Deleted {name}",
          "reset_original": "Reset {name} to the original", "rename": "Renamed {name}",
          "d_set": "Devices: changed {field} on {key}", "d_act": "Devices: {value} {key}",
          "s_save": "Schedules: saved {key}", "s_new": "Schedules: made {data[name]}", "s_delete": "Schedules: deleted {key}",
          "s_assign": "Schedules: moved devices to {key}", "s_send": "Schedules: sent levels for {key}",
          "s_all": "Schedules: changed {field}", "u_set": "Users: {field} {on} for {key}", "u_copy": "Users: copied access to {key}",
          "u_new": "Users: made login {data[name]}", "u_login": "Users: changed login {key}", "u_remove": "Users: removed {key} from the Studio",
          "m_set": "Management › {key}: changed {field}", "m_act": "Management › {key}: {value}"}


async def api(hass: HomeAssistant, user, msg: dict) -> dict:
    """Every Studio command; changes are noted in Management › Activity."""
    out = await _api(hass, user, msg)
    cmd = msg.get("cmd", "")
    if cmd in LOGGED and not (cmd == "m_act" and msg.get("value") in ("export", "peek")):
        st = _studio(hass)
        if st is not None:
            from . import studio_manage as sm  # noqa: PLC0415
            s = st.get(msg.get("token")) if msg.get("token") else None
            fields = {"name": (s.tdraft.get("name") if s and s.kind == "template" else
                               st.mgr.screen_label(s.key) if s else ""), "key": msg.get("key") or "",
                      "field": msg.get("field") or "", "value": msg.get("value") or "",
                      "on": "on" if msg.get("on") else "off", "data": _Safe(msg.get("data") or {})}
            try:
                what = LOGGED[cmd].format(**fields)
            except (KeyError, IndexError, ValueError):
                what = cmd
            if cmd == "u_set" or cmd.startswith("u_"):
                names = {u.id: u.name for u in await hass.auth.async_get_users()}
                what = what.replace(str(fields["key"]), names.get(fields["key"], fields["key"])) if fields["key"] else what
            sm.log(st.mgr, getattr(user, "name", "") or "", what)
    return out


class _Safe(dict):
    def __missing__(self, k):
        return ""


async def _api(hass: HomeAssistant, user, msg: dict) -> dict:
    """Every Studio command, by name (the websocket handlers and the tests call this)."""
    st = _studio(hass)
    if st is None:
        raise ValueError("HA Local Screensaver isn't set up.")
    mgr = st.mgr
    cmd = msg["cmd"]
    from . import studio_devices as sd  # noqa: PLC0415
    mine = sd.boxes(mgr, user)                       # 0.9.10: only what this login was given (admins: all)
    can = sd.perms(mgr, user)                        # 0.9.11: View / Save / New / Delete per area
    from . import access as access_mod  # noqa: PLC0415
    if cmd == "me":
        return {"boxes": sorted(mine, key=sd.BOXES.index), "perms": sorted(can, key=sd.ALL.index),
                "admin": bool(user and user.is_admin), "name": user.name if user else "", "version": VERSION,
                # 0.10.0b5: Studio only with no dashboards: full screen (HA's kiosk state) and the name menu
                "lock": bool(user and not user.is_admin and access_mod.locked(mgr, user.id)),
                "password": bool(user and any(getattr(c, "auth_provider_type", "") == "homeassistant" for c in getattr(user, "credentials", None) or []))}
    if not mine:
        raise ValueError("The Studio isn't available for your login.")
    if cmd.startswith("d_"):                          # the Devices tab
        sd.need(mgr, user, "devices.view")
        if cmd == "d_list":
            return sd.devices_list(mgr, user)
        if cmd == "d_view":
            return sd.device_view(mgr, user, msg.get("key") or DEFAULT_KEY, msg.get("token"))
        if cmd == "d_set":
            await sd.device_set(mgr, user, msg)
            return sd.devices_list(mgr, user)
        if cmd == "d_act":
            note = await sd.device_act(mgr, user, msg)
            return {**sd.devices_list(mgr, user), "note": note}
        raise ValueError(f"Unknown command {cmd}")
    if cmd.startswith("u_"):                          # the Users tab
        sd.need(mgr, user, "users.view")
        uid, data = msg.get("key") or "", msg.get("data") or {}
        if cmd == "u_list":
            return await sd.users_list(mgr, user)
        if cmd == "u_group":                          # 0.10.0: add to / take out of a permission group
            return await sd.users_group(mgr, user, uid, str(msg.get("field") or ""), bool(msg.get("on")))
        if cmd == "u_groups":                         # 0.10.0b2: Save on the Users page
            return await sd.users_groups(mgr, user, uid, data.get("groups") or [])
        if cmd == "u_new":
            return await sd.users_new(mgr, user, data)
        if cmd == "u_login":
            return await sd.users_login(mgr, user, uid, data)
        if cmd == "u_remove":
            return await sd.users_remove(mgr, user, uid)
        raise ValueError(f"Unknown command {cmd}")
    if cmd.startswith("g_"):                          # 0.10.0 Management › Permission groups
        from . import access  # noqa: PLC0415
        return await access.api(mgr, user, cmd, msg)
    if cmd.startswith("m_"):                          # 0.9.13 the Management tab
        from . import studio_manage as sm  # noqa: PLC0415
        return await sm.api(mgr, can, cmd, msg, user)
    if cmd.startswith(("ss_", "t_")):                 # 0.9.12 make / delete / export / import
        from . import studio_library as sl  # noqa: PLC0415
        return await sl.api(mgr, can, cmd, msg, user)
    if cmd.startswith("s_"):                          # 0.9.11 the Schedules tab
        sd.need(mgr, user, "schedules.view")
        from . import studio_schedules as ss  # noqa: PLC0415
        return await ss.api(mgr, user, can, cmd, msg)
    if cmd in ("tstart", "topen"):
        sd.need(mgr, user, "templates.view")
        if cmd == "topen" and not (msg.get("key") or None):
            sd.need(mgr, user, "templates.new")
    elif cmd in ("start", "open") and not mine & {"screensavers", "catalog"}:
        sd.need(mgr, user, "screensavers.view")
    from . import access  # noqa: PLC0415
    if cmd == "start":
        count = {}
        for rec in mgr.tablets.values():
            count[rec.get("screensaver", DEFAULT_KEY)] = count.get(rec.get("screensaver", DEFAULT_KEY), 0) + 1
        return {"screensavers": [{"key": k, "name": mgr.screen_label(k), "devices": count.get(k, 0),
                                  "editing": (h.user_name if (h := st.holder(k)) and h.user_id != user.id else None)}
                                 for k in access.only(mgr, user, "screensavers", mgr.screen_keys())],
                "templates": [n for n in mgr.template_names() if access.covers(mgr, user, "templates", mgr.template_id(n))],
                "version": VERSION, "groups_new": {k: [{"id": g, "name": mgr.groups[g]["name"]}
                                                       for g in access.eligible(mgr, user, k)] for k in access.KINDS},
                "groups_auto": {k: access.automatic(mgr, k) for k in access.KINDS}}
    if cmd == "browse":                                   # 0.9.16: Screensavers › Browse, drawn tiles
        sd.need(mgr, user, "screensavers.view")
        return {"tiles": browse_tiles(mgr, st, user)}
    if cmd == "tstart":
        return {"templates": sorted(({"id": k, "name": t["name"], "starter": st.protected(k), "shipped": st.starter(k)}
                                     for k, t in mgr.templates.items() if access.covers(mgr, user, "templates", k)),
                                    key=lambda x: x["name"].lower())}
    if cmd == "topen":
        tid = msg.get("key") or None
        if tid and tid not in mgr.templates:
            raise ValueError("That template is gone.")
        if tid:
            access.need(mgr, user, "templates", tid)
        s = st.open_template(user, tid, msg.get("token"), msg.get("value"),
                             look_only=not (access.covers(mgr, user, "templates", tid, "save") if tid
                                            else "templates.new" in can))
        s.perms, s.user = set(can), user
        return st.state(s)
    if cmd == "open":
        key = msg.get("key") or DEFAULT_KEY
        if key not in mgr.screen_keys():
            raise ValueError("That screensaver is gone.")
        if "screensavers.view" in can:
            access.need(mgr, user, "screensavers", key)
        s = st.open(user, key, msg.get("token"), look_only=not access.covers(mgr, user, "screensavers", key, "save"))
        s.perms = set(can)
        mgr._refresh_images()
        return st.state(s)
    s = st.get(msg.get("token"))
    if not s or s.user_id != user.id:
        raise LookupError("expired")
    s.perms = set(can)
    if cmd == "state":
        st.heartbeat(s) if st.can_edit(s) else None
        return st.state(s)
    if cmd == "heartbeat":
        s.seen = time.monotonic()
        if st.holder(s.key) is None and not s.look_only:
            st.locks[s.key] = s.token
        return {"can_edit": st.can_edit(s), "locked_by": (h.user_name if (h := st.holder(s.key)) and h.token != s.token
                                                          else None), "note": s.note or None}
    if s.kind == "template":
        sd.need(mgr, user, "templates.view")
        from . import access  # noqa: PLC0415
        tid = s.tdraft.get("id")
        if cmd == "delete":
            sd.need(mgr, user, "templates.delete")
            access.need(mgr, user, "templates", tid, "delete")
        elif cmd == "save" and (msg.get("on") or tid not in mgr.templates):
            sd.need(mgr, user, "templates.new")           # Save as new… / a new template's first Save
        elif cmd not in ("choices", "close", "sample", "cards", "state", "heartbeat"):
            sd.need(mgr, user, "templates.save")
        return await _tapi(st, s, cmd, msg)
    if cmd == "samples":                                  # 0.9.15: the sample messages, for Sample messages…
        return {"samples": [dict(x) for x in mgr.samples],
                "templates": sorted(({"id": t, "name": v["name"]} for t, v in mgr.templates.items()), key=lambda x: x["name"].lower())}
    if cmd not in ("choices", "close", "samples_on") and "screensavers.save" not in can:   # View / Catalog only
        raise ValueError("That isn't available for your login.")
    if cmd == "take_over":
        st.take_over(s)
    elif cmd == "set":
        await st.set(s, msg["field"], msg.get("value"), msg.get("target"))
    elif cmd == "reset":
        st.reset(s, msg["field"])
    elif cmd == "undo":
        st.undo(s, msg["field"])
    elif cmd == "reset_all":
        st.reset_all(s)
    elif cmd == "modify":
        await st.modify(s, msg.get("value") or "own")
    elif cmd == "back_to_template":
        await st.back_to_template(s)
    elif cmd == "choices":
        return st.choices(s, msg.get("value") or "")
    elif cmd == "move":
        if off := await st.move(s, msg["item"], msg["slot"]):
            return {**st.state(s), "bumped_off": off}
    elif cmd == "clock":
        await st.clock(s, msg["value"])
    elif cmd == "discard":
        st.discard(s)
    elif cmd == "save":
        names = st.save(s)
        return {**st.state(s), "saved": names}
    elif cmd == "save_template":
        name = st.save_template(s, msg.get("name", ""))
        return {**st.state(s), "saved_template": name}
    elif cmd == "show":
        if "samples" in msg:
            s.samples = bool(msg["samples"])
        st.show(s, bool(msg.get("on")))
    elif cmd == "samples_on":                             # 0.9.15: the Samples switch (Show on a screen follows it)
        s.samples = bool(msg.get("on"))
        mgr._notify(EDITOR_KEY)
    elif cmd == "samples_set":                            # 0.9.15: Sample messages… (title, content, template)
        rows = list(msg.get("samples") or [])[:len(mgr.samples)]
        for i, row in enumerate(rows):
            tid = str(row.get("template") or "")
            mgr.samples[i].update(text=str(row.get("text") or "")[:120], sub=str(row.get("sub") or "")[:255],
                                  template=tid if tid in mgr.templates else "")
        mgr._save()
        mgr._notify(EDITOR_KEY)
    elif cmd == "samples_clear":
        mgr.clear_samples()
    elif cmd == "size":
        mgr.set_screen_override(msg["viewer"], msg.get("width"), msg.get("height"))
    elif cmd == "close":
        st.close(s.token)
        return {}
    else:
        raise ValueError(f"Unknown command {cmd}")
    return st.state(s)


async def _tapi(st: Studio, s: Session, cmd: str, msg: dict) -> dict:
    """0.9.5: the Templates tab's commands."""
    out: dict = {}
    if cmd == "take_over":
        st.take_over(s)
    elif cmd == "set":
        await st.tset(s, msg["field"], msg.get("value"))
    elif cmd == "undo":
        st.tundo(s, msg["field"])
    elif cmd == "discard":
        st.tdiscard(s)
    elif cmd == "save":
        out["saved"] = st.tsave(s, msg.get("name"), bool(msg.get("on")), msg.get("groups"))
    elif cmd == "reset_original":
        st.treset(s)
    elif cmd == "rename":
        out["renamed"] = list(st.trename(s, msg.get("name", "")))
    elif cmd == "delete":
        tid = s.tdraft.get("id")
        kept = st.tdelete(s)
        if tid:
            from . import access  # noqa: PLC0415
            access.forget(st.mgr, "templates", tid)
        st.close(s.token)
        return {"deleted": True, "kept": kept}
    elif cmd == "show":
        out["shown_on"] = st.tshow(s, bool(msg.get("on")))
    elif cmd == "sample":
        s.sample = {"text": str(msg.get("value") or "")[:120], "sub": str(msg.get("sub") or "")[:255]}
    elif cmd == "cards":
        s.cards = bool(msg.get("on"))
    elif cmd == "choices":
        return st.choices(s, msg.get("value") or "")
    elif cmd == "close":
        st.close(s.token)
        return {}
    elif cmd not in ("state", "heartbeat"):
        raise ValueError(f"Unknown command {cmd}")
    if cmd == "heartbeat":
        s.seen = time.monotonic()
        if st.holder(s.key) is None and not s.look_only:
            st.locks[s.key] = s.token
        return {"can_edit": st.can_edit(s), "locked_by": (h.user_name if (h := st.holder(s.key)) and
                                                          h.token != s.token else None), "note": s.note or None}
    return {**st.state(s), **out}


@websocket_api.websocket_command({vol.Required("type"): "ha_local_screensaver/studio", vol.Required("cmd"): str,
                                  vol.Optional("token"): str, vol.Optional("key"): str, vol.Optional("field"): str,
                                  vol.Optional("value"): vol.Any(None, str, int, float, bool),
                                  vol.Optional("target"): str, vol.Optional("item"): str, vol.Optional("slot"): str,
                                  vol.Optional("name"): str, vol.Optional("on"): bool, vol.Optional("viewer"): str,
                                  vol.Optional("width"): vol.Any(None, int), vol.Optional("height"): vol.Any(None, int),
                                  vol.Optional("sub"): str, vol.Optional("data"): dict})
@websocket_api.async_response
async def ws_studio(hass: HomeAssistant, conn, msg: dict) -> None:
    try:
        conn.send_result(msg["id"], await api(hass, conn.user, msg))
    except LookupError:
        conn.send_error(msg["id"], "expired", "This Studio page has timed out: reload it.")
    except ValueError as err:
        _err(conn, msg, err)


async def async_setup(hass: HomeAssistant, mgr) -> None:
    """The Studio for this manager, its websocket command and the sidebar panel (admins only)."""
    data = hass.data.setdefault(f"{DOMAIN}_studio", {})
    if data.get("studio"):                           # 0.9.12: a reload (new / deleted screensaver) keeps the sessions
        mgr.studio = data["studio"]
        mgr.studio.mgr = mgr
    else:
        mgr.studio = data["studio"] = Studio(mgr)
    if not data.get("ws"):
        websocket_api.async_register_command(hass, ws_studio)
        data["ws"] = True
    if not data.get("static"):
        import os  # noqa: PLC0415
        from homeassistant.components.http import StaticPathConfig  # noqa: PLC0415
        try:
            await hass.http.async_register_static_paths([StaticPathConfig(
                STATIC_URL, os.path.join(os.path.dirname(__file__), "www", "studio"), False)])
            data["static"] = True
        except (AttributeError, RuntimeError) as err:      # no HTTP server (tests without http)
            _LOGGER.debug("Studio files not served: %s", err)
    try:
        from homeassistant.components import frontend, panel_custom  # noqa: PLC0415
        if PANEL_URL not in hass.data.get(frontend.DATA_PANELS, {}):
            await panel_custom.async_register_panel(
                hass, frontend_url_path=PANEL_URL, webcomponent_name="screensaver-studio",
                sidebar_title="Screensaver Studio", sidebar_icon="mdi:monitor-edit",
                module_url=f"{STATIC_URL}/studio.js?v={VERSION}", require_admin=False, config={"version": VERSION})
    except Exception as err:  # noqa: BLE001 - the panel is extra: the integration works without it
        _LOGGER.warning("Couldn't add the Screensaver Studio panel: %s", err)


@callback
def async_unload(hass: HomeAssistant) -> None:
    try:
        from homeassistant.components import frontend  # noqa: PLC0415
        frontend.async_remove_panel(hass, PANEL_URL)
    except Exception:  # noqa: BLE001
        pass

