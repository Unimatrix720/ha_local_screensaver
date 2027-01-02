"""HA Local Screensaver - photo + clock + calendar + weather screensaver for wall tablets."""
from __future__ import annotations

import logging
import re

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.components import persistent_notification
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv, device_registry as dr, entity_registry as er

from .const import (DEFAULT_KEY, DOMAIN, OPT_ALARM_PANEL, OPT_INSTALL_NAME, OPT_SCREENSAVERS, OPT_TABLETS_OLD,
                    PLATFORMS, RENAMED_0410, RENAMED_051, SETTING_NAMES, TEMPLATES_KEY, EDITOR_KEY, MANAGE_KEY, DASH_KEY)
from . import dashboard
from .entity import FIXED_PREFIX, fixed_object_id, screen_keys, tablet_keys
from .manager import ScreensaverManager, slugify
from .views import ALL_VIEWS

_LOGGER = logging.getLogger(__name__)

RESET_SCHEMA = vol.Schema({
    vol.Required("device_id"): cv.string,
    vol.Optional("setting"): vol.In(list(SETTING_NAMES)),
})


def _follow_094(mgr, ent_reg, entry) -> None:
    """0.9.4, once: turn off each screensaver's and the Default's own Footer matches header / Footer color same as
    header switches (the dashboard and the Studio use the Screensaver Editor's and Message Templates')."""
    keep = {f"{k}_{f}" for k in (EDITOR_KEY, TEMPLATES_KEY) for f in ("footer_color_follow", "footer_file_follow")}
    for e in er.async_entries_for_config_entry(ent_reg, entry.entry_id):
        if (e.domain == "switch" and e.unique_id.endswith(("_footer_color_follow", "_footer_file_follow"))
                and e.unique_id not in keep and e.disabled_by is None):
            ent_reg.async_update_entity(e.entity_id, disabled_by=er.RegistryEntryDisabler.INTEGRATION)
    mgr.follow_094 = True
    mgr._save()


def _pickers_085(mgr, ent_reg, entry) -> None:
    """0.8.5, once: turn off each screensaver's and the Default's own Message image 1 header / 2 footer pickers (the
    dashboard uses the Screensaver Editor's and Message Templates'). Ones turned back on later stay on."""
    keep = {f"{k}_{f}" for k in (EDITOR_KEY, TEMPLATES_KEY) for f in ("header_file", "footer_file")}
    n = 0
    for e in er.async_entries_for_config_entry(ent_reg, entry.entry_id):
        if (e.domain == "select" and e.unique_id.endswith(("_header_file", "_footer_file")) and e.unique_id not in keep
                and e.disabled_by is None):
            ent_reg.async_update_entity(e.entity_id, disabled_by=er.RegistryEntryDisabler.INTEGRATION)
            n += 1
    mgr.pickers_085 = True
    mgr._save()
    if n:
        _LOGGER.info("Turned off %s per-screensaver Message image pickers (the Screensaver Editor sets them)", n)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    data = hass.data.setdefault(DOMAIN, {})
    dev_reg = dr.async_get(hass)
    ent_reg = er.async_get(hass)
    _migrate_options(hass, entry, dev_reg)

    mgr = ScreensaverManager(hass, entry)
    await mgr.async_load()
    data["manager"] = mgr
    entry.runtime_data = mgr

    # Upgrade from 0.3.0: the panel picked on a device becomes the install's panel in Configure
    if mgr.migrated_alarm_panel and not entry.options.get(OPT_ALARM_PANEL):
        hass.config_entries.async_update_entry(entry, options={**entry.options, OPT_ALARM_PANEL: mgr.migrated_alarm_panel})

    if not data.get("views"):                 # web views can only be registered once per HA run
        for view in ALL_VIEWS:
            hass.http.register_view(view(hass))
        data["views"] = True
    if not hass.services.has_service(DOMAIN, "reset"):
        hass.services.async_register(DOMAIN, "reset", _reset_service(hass), schema=RESET_SCHEMA)
    if not hass.services.has_service(DOMAIN, "set_calendars"):
        hass.services.async_register(DOMAIN, "set_calendars", _calendars_service(hass), schema=CALENDARS_SCHEMA)

    # Devices: the Default, each screensaver, each paired tablet (Pairing mode) and Message templates. Drop the rest.
    keep = {(DOMAIN, k) for k in screen_keys(mgr) + tablet_keys(mgr) + [TEMPLATES_KEY, EDITOR_KEY, MANAGE_KEY, DASH_KEY]}
    for device in dr.async_entries_for_config_entry(dev_reg, entry.entry_id):
        if not (device.identifiers & keep):
            dev_reg.async_remove_device(device.id)
        elif mgr.upgraded and device.name_by_user:
            dev_reg.async_update_device(device.id, name_by_user=None)   # 0.4.0 names: Default / Screensaver / Tablet

    if not mgr.pickers_085:
        _pickers_085(mgr, ent_reg, entry)
    if not mgr.follow_094:
        _follow_094(mgr, ent_reg, entry)

    from . import studio  # noqa: PLC0415
    await studio.async_setup(hass, mgr)          # 0.9.0 Screensaver Studio (beta, admins only)

    before = {e.entity_id for e in er.async_entries_for_config_entry(ent_reg, entry.entry_id)}
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    # Remove entities this version no longer makes (old switches, alarm options without a panel, old reset
    # buttons...), so none sit there as "unavailable"
    for ent in er.async_entries_for_config_entry(ent_reg, entry.entry_id):
        if ent.unique_id not in mgr.made:
            ent_reg.async_remove(ent.entity_id)
    if mgr.upgraded:
        _rename_entity_ids(dev_reg, ent_reg, entry, before)
    if mgr.rename_ids:
        _rename_0410(dev_reg, ent_reg, entry, RENAMED_0410)
    if mgr.rename_ids_051:
        _rename_0410(dev_reg, ent_reg, entry, RENAMED_051)
    if mgr.ids_080:
        await _ids_080(hass, dev_reg, ent_reg, entry, mgr)
    _fixed_ids(dev_reg, ent_reg, entry)

    mgr.start_fully_link()                  # tablet devices exist now: link them to their Fully Kiosk devices
    dashboard.async_apply(hass, mgr)        # the built-in read-only dashboard (never stops the integration)
    from . import studio_only  # noqa: PLC0415
    mgr._so_started = True
    studio_only.start(mgr)                  # 0.10.0b4: Studio only home page / sidebar for group members
    mgr._opts_seen = {k: (dict(v) if isinstance(v, dict) else v) for k, v in entry.options.items()}
    entry.async_on_unload(entry.add_update_listener(_options_updated))
    return True


def _migrate_options(hass: HomeAssistant, entry: ConfigEntry, dev_reg: dr.DeviceRegistry) -> None:
    """0.4.0: "tablets" are now screensavers, and the Default device's own name becomes the Install name."""
    opts = dict(entry.options)
    if OPT_TABLETS_OLD not in opts and OPT_INSTALL_NAME in opts:
        return
    if OPT_TABLETS_OLD in opts:
        opts[OPT_SCREENSAVERS] = {**opts.pop(OPT_TABLETS_OLD), **opts.get(OPT_SCREENSAVERS, {})}
    if OPT_INSTALL_NAME not in opts:
        dev = dev_reg.async_get_device(identifiers={(DOMAIN, DEFAULT_KEY)})
        manual = (dev.name_by_user if dev else None) or ""
        opts[OPT_INSTALL_NAME] = re.sub(r"\b(default|screensaver)\b", "", manual, flags=re.I).strip(" -")
    opts.setdefault(OPT_SCREENSAVERS, {})
    hass.config_entries.async_update_entry(entry, options=opts)


def _rename_entity_ids(dev_reg, ent_reg, entry: ConfigEntry, before: set[str]) -> None:
    """After the upgrade every entity ID follows its device's new name, e.g. switch.hall_screensaver_clock_visible
    becomes switch.screensaver_hall_clock_visible."""
    for ent in er.async_entries_for_config_entry(ent_reg, entry.entry_id):
        if ent.entity_id not in before or not ent.device_id or not ent.original_name:
            continue
        device = dev_reg.async_get(ent.device_id)
        if not device or not device.name:
            continue
        domain = ent.entity_id.split(".", 1)[0]
        new_id = f"{domain}.{slugify(device.name)}_{slugify(ent.original_name)}"
        if new_id != ent.entity_id and not ent_reg.async_get(new_id):
            ent_reg.async_update_entity(ent.entity_id, new_entity_id=new_id)


RENAMED_FILE = "ha_local_screensaver_renamed.txt"


async def _ids_080(hass: HomeAssistant, dev_reg, ent_reg, entry: ConfigEntry, mgr) -> None:
    """0.8.0, once: every entity ID moves to the ha_screensaver_ scheme (entity.object_id), keeping its history and
    settings. IDs renamed by hand (not starting the way Home Assistant or an older version made them) and IDs
    already taken are left alone. The list of renames goes to /config/ha_local_screensaver_renamed.txt and a
    notification says so."""
    renamed = []
    for ent in er.async_entries_for_config_entry(ent_reg, entry.entry_id):
        want = mgr.want_ids.get(ent.unique_id)
        if not want or ent.entity_id == want:
            continue
        device = dev_reg.async_get(ent.device_id) if ent.device_id else None
        key = next((i[1] for i in (device.identifiers if device else ()) if i[0] == DOMAIN), None)
        if key is None:
            continue
        auto = {slugify(device.name or ""), *OLD_FIXED_IDS.get(key, ())}
        if key.startswith("tablet:"):
            name = mgr.tablets.get(key[7:], {}).get("name", key[7:])
            auto |= {slugify(f"Tablet {name}"), slugify(f"Device {name}")}
        elif key not in FIXED_PREFIX:
            auto.add(slugify(f"Screensaver {mgr.screensavers.get(key, key)}"))
        else:
            auto |= {slugify(f"{n} {mgr.install_name}") for n in OLD_FIXED_NAMES.get(key, ())}
        obj = ent.entity_id.split(".", 1)[1]
        if not any(a and (obj == a or obj.startswith(a + "_")) for a in auto) or ent_reg.async_get(want):
            continue
        ent_reg.async_update_entity(ent.entity_id, new_entity_id=want)
        renamed.append((ent.entity_id, want))
    mgr.ids_080 = False
    mgr._save()
    if not renamed:
        return
    body = ("HA Local Screensaver 0.8.0 renamed its entity IDs to start with ha_screensaver_.\n"
            "Update any automation, script or dashboard that uses an old ID. Old -> new:\n\n"
            + "\n".join(f"{o} -> {n}" for o, n in sorted(renamed)) + "\n")

    def write() -> None:
        with open(hass.config.path(RENAMED_FILE), "w", encoding="utf-8") as f:
            f.write(body)
    try:
        await hass.async_add_executor_job(write)
        where = f"The full list (old → new) is in `/config/{RENAMED_FILE}`."
    except OSError:
        where = "The list couldn't be written to /config."
    sample = "\n".join(f"- `{o}` → `{n}`" for o, n in sorted(renamed)[:8])
    persistent_notification.async_create(
        hass, f"**{len(renamed)} entity IDs** now start with `ha_screensaver_` (0.8.0). History and settings are "
        f"kept. Update any automation, script or dashboard that uses an old ID; the built-in Screensaver dashboard is "
        f"already updated. {where}\n\n{sample}" + ("\n- …" if len(renamed) > 8 else ""),
        title="Screensaver entity IDs renamed", notification_id="ha_local_screensaver_ids_080")


OLD_FIXED_IDS = {EDITOR_KEY: ("screensaver_editor",), TEMPLATES_KEY: ("message_templates",),
                 MANAGE_KEY: ("management", "screensaver_management"), DASH_KEY: ("dashboard_management",),
                 DEFAULT_KEY: ("default_screensaver",)}
OLD_FIXED_NAMES = {EDITOR_KEY: ("Screensaver Editor",), TEMPLATES_KEY: ("Message Templates",),
                   MANAGE_KEY: ("Screensaver Management",), DASH_KEY: ("Dashboard Management",),
                   DEFAULT_KEY: ("Default Screensaver",)}


def _fixed_ids(dev_reg, ent_reg, entry: ConfigEntry) -> None:
    """0.5.11: Screensaver Editor and Message Templates entities get their fixed IDs (no install name), e.g.
    select.screensaver_editor_unimatrix_background -> select.screensaver_editor_background. These two devices exist
    for dashboards, so their IDs are kept fixed even after a rename by hand (renamed back at the next start)."""
    for ent in er.async_entries_for_config_entry(ent_reg, entry.entry_id):
        device = dev_reg.async_get(ent.device_id) if ent.device_id else None
        key = next((i[1] for i in (device.identifiers if device else ()) if i[0] == DOMAIN), None)
        if key not in FIXED_PREFIX or not ent.original_name:
            continue
        domain = ent.entity_id.split(".", 1)[0]
        fixed = f"{domain}.{fixed_object_id(key, ent.original_name)}"
        if ent.entity_id != fixed and not ent_reg.async_get(fixed):
            ent_reg.async_update_entity(ent.entity_id, new_entity_id=fixed)


def _rename_0410(dev_reg, ent_reg, entry: ConfigEntry, renamed: dict) -> None:
    """0.4.10 renamed the message settings so title and content sit side by side, 0.5.1 the header / footer settings
    (Message image 1 header / 2 footer); their entity IDs (and their reset buttons') follow the new names once, e.g.
    text.screensaver_lobby_message_text_1_title."""
    for ent in er.async_entries_for_config_entry(ent_reg, entry.entry_id):
        device = dev_reg.async_get(ent.device_id) if ent.device_id else None
        if not device or not device.name:
            continue
        uid = ent.unique_id
        for field, name in renamed.items():
            if uid.endswith(f"_reset_{field}"):
                name += " reset"
            elif not (uid.endswith(f"_{field}") or uid.endswith(f"_{field}_light")):
                continue
            domain = ent.entity_id.split(".", 1)[0]
            new_id = f"{domain}.{slugify(device.name)}_{slugify(name)}"
            if new_id != ent.entity_id and not ent_reg.async_get(new_id):
                ent_reg.async_update_entity(ent.entity_id, new_entity_id=new_id)
            break


def _reset_service(hass: HomeAssistant):
    async def handle(call: ServiceCall) -> None:
        mgr = hass.data.get(DOMAIN, {}).get("manager")
        device = dr.async_get(hass).async_get(call.data["device_id"])
        key = next((i[1] for i in (device.identifiers if device else ()) if i[0] == DOMAIN), None)
        if mgr is None or key is None or key not in mgr.screensavers:
            raise ServiceValidationError("Pick a screensaver device (not the Default or a tablet).")
        mgr.reset(key, call.data.get("setting"))
    return handle


CALENDARS_SCHEMA = vol.Schema({
    vol.Required("device_id"): cv.string,
    vol.Optional("calendars", default=[]): vol.All(cv.ensure_list, [cv.entity_id]),
})


def _calendars_service(hass: HomeAssistant):
    """Set calendars (0.5.8): the calendars a screensaver (or the Default) shows, in color order. Only calendars
    picked in Configure > Calendars are used."""
    async def handle(call: ServiceCall) -> None:
        mgr = hass.data.get(DOMAIN, {}).get("manager")
        device = dr.async_get(hass).async_get(call.data["device_id"])
        key = next((i[1] for i in (device.identifiers if device else ()) if i[0] == DOMAIN), None)
        if mgr is None or key not in mgr.screen_keys():
            raise ServiceValidationError("Pick the Default Screensaver or a screensaver device.")
        pool = set(mgr.calendars)
        mgr.set(key, "calendars_on", [c for c in dict.fromkeys(call.data["calendars"]) if c in pool])
    return handle


async def _options_updated(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """0.6.2: changes that don't add or remove devices or entities apply without a restart (calendars, alarm icons,
    one alarm panel to another, photo library, photo size, dashboard pairing, renaming a screensaver)."""
    mgr = getattr(entry, "runtime_data", None)
    if mgr is not None and await mgr.async_apply_options():
        return
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if ok:
        dashboard.async_remove(hass)
        from . import studio  # noqa: PLC0415
        studio.async_unload(hass)
        await entry.runtime_data.async_unload()
        hass.data[DOMAIN].pop("manager", None)
    return ok


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Deleted from Settings (0.6.3): remove what the integration keeps for itself, so nothing is left behind and a
    later install starts fresh: its saved settings and templates, the pairing records, the photo cache (the resized
    copies, which can be several GB), its repairs and notifications. Your own files stay: the photos, Screensaver
    Logos and Screensaver Images (headers and footers) in the media folder."""
    import os
    import shutil
    import tempfile

    from homeassistant.components import persistent_notification
    from homeassistant.helpers import issue_registry as ir
    from homeassistant.helpers.storage import Store

    from .const import CACHE_FOLDER
    from .manager import STORE_VERSION

    settings = await Store(hass, STORE_VERSION, "ha_local_screensaver.settings").async_load() or {}
    from .studio_only import restore_all                 # 0.10.0b4: Studio only home pages and sidebars go back
    await restore_all(hass, settings.get("studio_only_applied") or {})
    trash = [r for r in settings.get("trash", []) if isinstance(r, dict)]
    if trash:                                            # Trash is your files: left alone, but say where it is
        places = sorted({os.path.dirname(r.get("trash", "")) for r in trash if r.get("trash")})
        persistent_notification.async_create(
            hass, f"HA Local Screensaver was removed with {len(trash)} file{'s' if len(trash) != 1 else ''} still in "
            "its Trash. They were left alone (they're your files). Delete these hidden folders if you don't need "
            "them:\n\n" + "\n".join(f"- `{p}`" for p in places),
            title="Screensaver Trash left behind", notification_id="ha_local_screensaver_trash")
    from .accounts import async_remove_all
    try:                                                 # 0.7.0: the Screensaver User / Manager logins go too
        gone = await async_remove_all(hass, settings.get("accounts") or {})
    except Exception:  # noqa: BLE001
        gone = []
    if gone:
        persistent_notification.async_create(
            hass, "HA Local Screensaver was removed, so its logins were deleted too: " + ", ".join(gone) + ".",
            title="Screensaver logins deleted", notification_id="ha_local_screensaver_logins")
    for name in ("ha_local_screensaver.settings", "ha_local_screensaver.pairing"):
        await Store(hass, STORE_VERSION, name).async_remove()
    dirs = [os.path.join(tempfile.gettempdir(), "ha_local_screensaver_cache")]
    media = hass.config.media_dirs or {}
    root = media.get("local") or next(iter(media.values()), None)
    if root:
        dirs.append(os.path.join(root, CACHE_FOLDER))
    dirs.append(hass.config.path(".cache", "ha_local_screensaver"))     # 0.9.17: where the copies live now

    def wipe() -> None:
        for d in dirs:
            if os.path.basename(d.rstrip(os.sep)) in (CACHE_FOLDER, "ha_local_screensaver", "ha_local_screensaver_cache") \
                    and os.path.isdir(d):
                shutil.rmtree(d, ignore_errors=True)
    await hass.async_add_executor_job(wipe)
    reg = ir.async_get(hass)
    for issue in [i for i in reg.issues.values() if i.domain == DOMAIN]:
        ir.async_delete_issue(hass, DOMAIN, issue.issue_id)
    persistent_notification.async_dismiss(hass, "ha_local_screensaver_pair")
    data = hass.data.get(DOMAIN, {})
    for key in [k for k in data if k != "views"]:     # web views stay registered until HA restarts
        data.pop(key, None)
