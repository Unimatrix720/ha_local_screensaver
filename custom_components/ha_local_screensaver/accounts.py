"""Screensaver User and Screensaver Manager logins (0.7.0), the per-install dashboard and Kiosk Mode.

- Configure › Users makes or removes two Home Assistant logins: screensaver_user ("Screensaver User") and
  screensaver_manager ("Screensaver Manager"), regular (non-admin) users, local network only by default. Passwords
  go straight to Home Assistant's own login system; the integration never keeps them.
- The Screensaver dashboard is built per install: Message Templates and Screensavers tabs for both logins (and
  admins), Management only for the Manager and admins. Other non-admin users see no tabs.
- Kiosk Mode (the NemesisRE/kiosk-mode frontend add-on), when its switch is on: for the two logins the tabs stay and
  the rest of Home Assistant's screen is hidden. Admins are never changed, and ?disable_km always works.
- The Manager can set the Screensaver User's password from Management › Access & Pairing with a one-use link.
- Removing the integration deletes both logins.
- Sign out (0.7.2) is a page of its own, so the login never leaves the dashboard for Home Assistant's other pages.
"""
from __future__ import annotations

import copy
import logging
import os
import secrets
import time

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import issue_registry as ir
from homeassistant.util import dt as dt_util

from .const import DASH_KEY, DASH_URL, DOMAIN, MANAGE_KEY

_LOGGER = logging.getLogger(__name__)

ROLES = {"user": ("Screensaver User", "screensaver_user"),
         "manager": ("Screensaver Manager", "screensaver_manager")}
MIN_PASSWORD = 8
LINK_SECONDS = 300            # the Change password link must be opened within 5 minutes
FORM_SECONDS = 600            # and the page then has 10 minutes to save
ISSUE_KIOSK = "kiosk_missing"
ISSUE_GONE = "account_deleted"
SIGN_OUT = "/api/ha_local_screensaver/signout"   # 0.7.2: signs this browser out, then the login screen
KIOSK_HIDE = ("hide_sidebar", "hide_menubutton", "hide_search", "hide_assistant", "hide_notifications",
              "hide_overflow", "block_overflow", "hide_edit_dashboard")
SW_ENABLED = "switch.ha_screensaver_dashboard_kiosk_mode_enabled"
SW_SIDEBAR = "switch.ha_screensaver_dashboard_manager_sidebar"


class AccountError(Exception):
    """A login couldn't be made or changed (the message says why, in plain words)."""


def _provider(hass: HomeAssistant):
    from homeassistant.auth.providers import homeassistant as auth_ha  # noqa: PLC0415
    try:
        return auth_ha.async_get_provider(hass)
    except RuntimeError as err:
        raise AccountError("Home Assistant's own logins (username and password) aren't turned on") from err


def check_password(pw: str | None, again: str | None) -> str | None:
    """An error key, or None when the password is fine."""
    if not pw or len(pw) < MIN_PASSWORD:
        return "password_short"
    if pw != again:
        return "password_mismatch"
    return None


async def async_user(mgr, role: str):
    uid = mgr.accounts.get(role, {}).get("id")
    return await mgr.hass.auth.async_get_user(uid) if uid else None


def _username(user, fallback: str) -> str:
    for cred in user.credentials:
        if cred.auth_provider_type == "homeassistant":
            return cred.data.get("username", fallback)
    return fallback


async def async_create(mgr, role: str, password: str, local_only: bool = True) -> None:
    """Make the login. If anything fails half way, whatever was made is taken away again."""
    from homeassistant.auth.const import GROUP_ID_USER  # noqa: PLC0415

    hass, (name, username) = mgr.hass, ROLES[role]
    if await async_user(mgr, role):
        raise AccountError(f"{name} is already set up")
    provider = _provider(hass)
    if provider.data is None:
        await provider.async_initialize()
    norm = provider.data.normalize_username(username)
    if any(provider.data.normalize_username(u["username"]) == norm for u in provider.data.users):
        raise AccountError(f"Home Assistant already has a login named {username}. Delete it in Settings › People "
                           "first, or this one can't be made")
    user = await hass.auth.async_create_user(name, group_ids=[GROUP_ID_USER], local_only=local_only)
    try:
        await provider.async_add_auth(username, password)
        creds = await provider.async_get_or_create_credentials({"username": username})
        await hass.auth.async_link_user(user, creds)
    except Exception as err:
        await hass.auth.async_remove_user(user)
        raise AccountError(f"{name} couldn't be made: {err}") from err
    mgr.accounts[role] = {"id": user.id}
    ir.async_delete_issue(hass, DOMAIN, f"{ISSUE_GONE}_{role}")
    mgr._save()
    async_changed(mgr)


async def async_remove(mgr, role: str) -> bool:
    """Delete the login (and its sign-ins everywhere). True if there was one."""
    user = await async_user(mgr, role)
    mgr.accounts.pop(role, None)
    ir.async_delete_issue(mgr.hass, DOMAIN, f"{ISSUE_GONE}_{role}")
    mgr._save()
    if user:
        await mgr.hass.auth.async_remove_user(user)
    async_changed(mgr)
    return user is not None


async def async_set_local_only(mgr, local_only: bool) -> None:
    for role in ROLES:
        if (user := await async_user(mgr, role)) and user.local_only != local_only:
            await mgr.hass.auth.async_update_user(user, local_only=local_only)
    mgr.install["accounts_local_only"] = local_only
    mgr._save()


async def async_set_password(mgr, role: str, password: str, sign_out: bool) -> None:
    user = await async_user(mgr, role)
    if not user:
        raise AccountError(f"{ROLES[role][0]} isn't set up")
    await _provider(mgr.hass).async_change_password(_username(user, ROLES[role][1]), password)
    if sign_out:
        for token in list(user.refresh_tokens.values()):
            mgr.hass.auth.async_remove_refresh_token(token)


async def async_remove_all(hass: HomeAssistant, accounts: dict) -> list[str]:
    """Removing the integration: delete both logins. Returns the names deleted."""
    gone = []
    for role, rec in (accounts or {}).items():
        uid = rec.get("id") if isinstance(rec, dict) else None
        user = await hass.auth.async_get_user(uid) if uid else None
        if user and role in ROLES:
            await hass.auth.async_remove_user(user)
            gone.append(user.name or ROLES[role][0])
    return gone


async def async_status(mgr) -> dict:
    """{role: "Ready (local only)" / "Not set up" / "Turned off in Settings"} for Configure and the sensor."""
    out = {}
    for role, (name, _u) in ROLES.items():
        user = await async_user(mgr, role)
        if not user:
            out[role] = "Not set up"
        elif not user.is_active:
            out[role] = "Turned off in Settings › People"
        else:
            out[role] = "Ready" + (" (home network only)" if user.local_only else " (also from outside)")
    return out


def is_admin(mgr, context) -> bool:
    """The person who pressed / picked is an admin (0.7.1: the Dashboard Management switches don't limit them).
    No user (an automation or script) counts as admin."""
    uid = getattr(context, "user_id", None)
    return uid is None or uid in getattr(mgr, "admin_ids", set())


# ---------------- watching Settings › People ----------------

@callback
def async_listen(mgr) -> list:
    """Rebuild the dashboard when users change (a new admin gets the Management tab; a renamed login still matches
    Kiosk Mode), and raise a Repair when one of the two logins is deleted in Settings."""
    from homeassistant.auth import EVENT_USER_ADDED, EVENT_USER_REMOVED, EVENT_USER_UPDATED  # noqa: PLC0415

    @callback
    def changed(event) -> None:
        uid = event.data.get("user_id")
        if event.event_type == EVENT_USER_REMOVED:
            for role, rec in list(mgr.accounts.items()):
                if rec.get("id") == uid:
                    mgr.accounts.pop(role, None)
                    mgr._save()
                    ir.async_create_issue(
                        mgr.hass, DOMAIN, f"{ISSUE_GONE}_{role}", is_fixable=False,
                        severity=ir.IssueSeverity.WARNING, translation_key=ISSUE_GONE,
                        translation_placeholders={"name": ROLES[role][0]})
        async_changed(mgr)
    return [mgr.hass.bus.async_listen(e, changed) for e in (EVENT_USER_ADDED, EVENT_USER_REMOVED, EVENT_USER_UPDATED)]


@callback
def async_changed(mgr) -> None:
    """Something the dashboard is built from changed: open dashboards reload it, the sensors catch up."""
    mgr.hass.bus.async_fire("lovelace_updated", {"url_path": DASH_URL})
    mgr.hass.async_create_task(async_refresh(mgr))


async def async_refresh(mgr) -> None:
    mgr.account_status = await async_status(mgr)
    users = await mgr.hass.auth.async_get_users()
    mgr.admin_ids = {u.id for u in users if u.is_admin and u.is_active and not u.system_generated}
    mgr.user_names = {u.id: u.name for u in users if u.name}
    mgr._notify(MANAGE_KEY)
    mgr._notify(DASH_KEY)


# ---------------- Kiosk Mode ----------------

async def async_kiosk_installed(hass: HomeAssistant) -> bool:
    """Kiosk Mode is loaded as a dashboard resource, an extra module, or sits in HACS's folder."""
    try:
        from homeassistant.components.lovelace.const import LOVELACE_DATA  # noqa: PLC0415
        res = getattr(hass.data.get(LOVELACE_DATA), "resources", None)
        if res is not None:
            if hasattr(res, "loaded") and not res.loaded:
                await res.async_load()
                res.loaded = True
            if any("kiosk-mode" in str(r.get("url", "")) for r in res.async_items()):
                return True
    except Exception as err:  # noqa: BLE001
        _LOGGER.debug("Looking for Kiosk Mode in the resources: %s", err)
    try:
        from homeassistant.components.frontend import DATA_EXTRA_MODULE_URL  # noqa: PLC0415
        urls = getattr(hass.data.get(DATA_EXTRA_MODULE_URL), "urls", ())
        if any("kiosk-mode" in u for u in urls):
            return True
    except Exception:  # noqa: BLE001
        pass
    return await hass.async_add_executor_job(
        os.path.isfile, hass.config.path("www", "community", "kiosk-mode", "kiosk-mode.js"))


async def async_check_kiosk(mgr) -> None:
    """Repair while Kiosk Mode integration is on but Kiosk Mode isn't installed."""
    mgr.kiosk_installed = await async_kiosk_installed(mgr.hass)
    if mgr.dash.get("kiosk_mode") and not mgr.kiosk_installed:
        ir.async_create_issue(mgr.hass, DOMAIN, ISSUE_KIOSK, is_fixable=False, severity=ir.IssueSeverity.WARNING,
                              translation_key=ISSUE_KIOSK, learn_more_url="https://github.com/NemesisRE/kiosk-mode")
    else:
        ir.async_delete_issue(mgr.hass, DOMAIN, ISSUE_KIOSK)
    mgr._notify(DASH_KEY)


# ---------------- the per-install dashboard ----------------

def build(cfg: dict, info: dict) -> dict:
    """The shipped dashboard plus, for this install: who sees which tab, the Sign out tile and Kiosk Mode.
    info: admins [ids], user / manager {"id", "name"} or None, kiosk (bool). With neither login set up, the
    dashboard is the shipped one, unchanged."""
    user, manager = info.get("user"), info.get("manager")
    cfg = copy.deepcopy(cfg)
    admins = list(info.get("admins") or [])
    _admins_see_all(cfg, admins, info.get("admin_names") or [])
    _admin_only(cfg, admins)
    if not user and not manager:
        return cfg
    logins = [a for a in (user, manager) if a]
    everyone = admins + [a["id"] for a in logins]
    managers = admins + ([manager["id"]] if manager else [])
    for view in cfg.get("views", []):
        if view.get("path") == ADMIN_VIEW:
            continue                                   # admins only (_admin_only)
        who = managers if str(view.get("path", "")).startswith("management") else everyone
        view["visible"] = [{"user": i} for i in who]
        if view.get("path") in ("message-templates", "screensavers", "management") and view.get("sections") is not None:
            view["sections"].append(_sign_out([a["id"] for a in logins]))
    if info.get("kiosk"):
        on = f'is_state("{SW_ENABLED}", "on")'
        settings = []
        if user:
            settings.append({"users": [user["name"]], **{k: "{{ %s }}" % on for k in KIOSK_HIDE}})
        if manager:
            side = "{{ %s and is_state(\"%s\", \"off\") }}" % (on, SW_SIDEBAR)
            settings.append({"users": [manager["name"]], **{k: "{{ %s }}" % on for k in KIOSK_HIDE},
                             "hide_sidebar": side, "hide_menubutton": side})
        cfg = {"kiosk_mode": {"user_settings": settings}, **cfg}
    return cfg


def _admins_see_all(node, admins: list[str], names: list[str]) -> None:
    """0.7.1: the Dashboard Management switches only limit non-admins. Every visibility condition on one of them
    becomes "the switch is on, or you're an admin", and the pairing codes show for admins (markdown templates know
    the viewer's name as `user`)."""
    if isinstance(node, list):
        for x in node:
            _admins_see_all(x, admins, names)
        return
    if not isinstance(node, dict):
        return
    vis = node.get("visibility")
    if isinstance(vis, list) and admins:
        node["visibility"] = [
            {"condition": "or", "conditions": [c, {"condition": "user", "users": admins}]}
            if isinstance(c, dict) and str(c.get("entity", "")).startswith("switch.ha_screensaver_dashboard_")
            and "kiosk" not in c.get("entity", "") else c for c in vis]
    if node.get("type") == "markdown" and "'show_codes')" in str(node.get("content", "")):
        who = "user in " + str(list(names)).replace("'", '"')
        node["content"] = node["content"].replace(
            "state_attr('sensor.ha_screensaver_management_pairing_requests', 'show_codes')",
            f"(state_attr('sensor.ha_screensaver_management_pairing_requests', 'show_codes') or {who})")
    for k, v in node.items():
        if k != "visibility":
            _admins_see_all(v, admins, names)


ADMIN_VIEW = "management-dashboard"
ADMIN_ENTITIES = ("switch.ha_screensaver_management_device_kiosk_mode",      # 0.8.2: Kiosk Mode, admins only
                  "select.ha_screensaver_management_full_brightness_mode",   # 0.8.3: screen brightness, admins only
                  "number.ha_screensaver_management_step_full_brightness")
ADMIN_MARK = "<!-- admins -->"         # markdown cards for admins only


def _admin_only(cfg: dict, admins: list[str]) -> None:
    """0.8.1: the Dashboard page (Rebuild dashboard, Get YAML, logins) and the tiles that open it are for admins
    only, whatever the switches say."""
    if not admins:
        return
    cond = {"condition": "user", "users": admins}

    def walk(node) -> None:
        if isinstance(node, list):
            for x in node:
                walk(x)
            return
        if not isinstance(node, dict):
            return
        if (node.get("tap_action") or {}).get("navigation_path") == ADMIN_VIEW or \
                node.get("entity") in ADMIN_ENTITIES or ADMIN_MARK in str(node.get("content", "")):
            node["visibility"] = [c for c in node.get("visibility") or [] if c != cond] + [cond]
        for v in node.values():
            walk(v)

    for view in cfg.get("views", []):
        if view.get("path") == ADMIN_VIEW:
            view["visible"] = [{"user": i} for i in admins]
        else:
            walk(view)


def _sign_out(ids: list[str]) -> dict:
    return {"type": "grid", "visibility": [{"condition": "user", "users": ids}], "cards": [
        {"type": "tile", "entity": "sensor.ha_screensaver_management_status", "name": "Sign out", "icon": "mdi:logout",
         "color": "grey", "hide_state": True, "vertical": False,
         "tap_action": {"action": "url", "url_path": SIGN_OUT},
         "icon_tap_action": {"action": "url", "url_path": SIGN_OUT},
         "grid_options": {"columns": "full"}},
        {"type": "markdown", "text_only": True,
         "content": "Signs you out of this browser."}]}


async def async_info(mgr) -> dict:
    """What build() needs, from Settings › People now."""
    users = await mgr.hass.auth.async_get_users()
    admins = [u for u in users if u.is_admin and u.is_active and not u.system_generated]
    out = {"admins": [u.id for u in admins], "admin_names": [u.name for u in admins if u.name],
           "kiosk": bool(mgr.dash.get("kiosk_mode"))}
    for role in ROLES:
        user = await async_user(mgr, role)
        out[role] = {"id": user.id, "name": user.name} if user else None
    return out


# ---------------- the Change password link (Manager -> Screensaver User) ----------------

def new_password_link(mgr) -> None:
    from homeassistant.helpers.event import async_call_later  # noqa: PLC0415
    mgr.pw_link = {"token": secrets.token_urlsafe(24), "until": time.monotonic() + LINK_SECONDS,
                   "until_utc": dt_util.utcnow().timestamp() + LINK_SECONDS}
    async_call_later(mgr.hass, LINK_SECONDS + 1, lambda _now: mgr._notify(MANAGE_KEY))


def password_link(mgr) -> str | None:
    lk = getattr(mgr, "pw_link", {})
    if not lk.get("token") or time.monotonic() > lk.get("until", 0):
        return None
    return f"/api/ha_local_screensaver/password?token={lk['token']}"


def claim_password_link(mgr, token: str) -> str | None:
    """Opening the link uses it up; the page gets a form key of its own (not in the address)."""
    lk = getattr(mgr, "pw_link", {})
    if not token or not lk.get("token") or time.monotonic() > lk.get("until", 0) \
            or not secrets.compare_digest(token, lk["token"]):
        return None
    mgr.pw_link = {}
    form = secrets.token_urlsafe(24)
    mgr.pw_forms[form] = time.monotonic() + FORM_SECONDS
    mgr._notify(MANAGE_KEY)
    return form


def form_ok(mgr, form: str | None) -> str | None:
    """The page's form key while it's still good (it's dropped once the password is saved)."""
    now = time.monotonic()
    for f, until in list(mgr.pw_forms.items()):
        if until < now:
            mgr.pw_forms.pop(f, None)
    return next((f for f in mgr.pw_forms if form and secrets.compare_digest(f, form)), None)
