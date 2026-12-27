"""Sensors: last check-in, the photo count, rescan progress, and the photo cache size."""
from __future__ import annotations

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory, UnitOfInformation
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from urllib.parse import urlparse

from homeassistant.helpers.network import NoURLAvailableError, get_url

from .const import ACCESS_PAIRING, DEFAULT_KEY, IMAGES_FOLDER, LOGO_FOLDER, TABLET_PREFIX, TEMPLATES_KEY, EDITOR_KEY
from . import layout, manage
from .entity import ScreensaverEntity, screen_keys, tablet_keys

NO_LOCAL_URL = "Set Home Assistant's local network address in Settings > System > Network"


def local_url(hass) -> str | None:
    try:
        return get_url(hass, allow_internal=True, allow_external=False, allow_cloud=False, prefer_external=False)
    except NoURLAvailableError:
        return None


def viewer_keys(mgr) -> list[str]:
    """Where Last seen / Page showing live: each paired tablet (Pairing), or each screensaver (Open)."""
    return tablet_keys(mgr) if mgr.access == ACCESS_PAIRING else list(mgr.screensavers)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, add: AddEntitiesCallback) -> None:
    mgr = entry.runtime_data
    ents: list[SensorEntity] = [PhotoCount(mgr, key, "photo_count", "Photo count") for key in screen_keys(mgr)]
    ents += [LastSeen(mgr, key, "last_seen", "Last seen") for key in viewer_keys(mgr)]
    ents += [TabletAddress(mgr, key, "address", "Address") for key in tablet_keys(mgr)]
    ents += [FullyRemoteLink(mgr, key, "fully_remote_link", "Fully Kiosk Remote Link") for key in tablet_keys(mgr)]
    ents += [ScreensaverAddress(mgr, key, "address", "Screensaver address") for key in screen_keys(mgr)]
    ents += [PhotoShare(mgr, key, "photo_share", "Photo share") for key in screen_keys(mgr)]
    ents += [CalendarsShown(mgr, key, "calendars_shown", "Calendars shown") for key in screen_keys(mgr) + [EDITOR_KEY]]
    ents += [CardLayout(mgr, key, "card_layout", "Card layout") for key in screen_keys(mgr) + [EDITOR_KEY]]
    ents.append(CacheSize(mgr, DEFAULT_KEY, "cache_size", "Photo cache size"))
    ents.append(RescanStatus(mgr, DEFAULT_KEY, "rescan_status", "Photo rescan status"))
    ents.append(TemplatePreviewLink(mgr, TEMPLATES_KEY, "template_preview_link", "Template preview link"))
    ents.append(TemplateStatus(mgr, TEMPLATES_KEY, "template_status", "Template status"))
    ents += [EditorStatus(mgr, EDITOR_KEY, "editor_status", "Status"),
             EditorPreviewLink(mgr, EDITOR_KEY, "editor_preview_link", "Preview link"),
             PhotoCount(mgr, EDITOR_KEY, "photo_count", "Photo count")]
    # editor pairing: always made (0.6.2), unavailable while dashboard pairing is off
    ents.append(PairWaiting(mgr, EDITOR_KEY, "pair_waiting", "Pairing waiting"))
    ents += manage.entities(mgr, "sensor")
    add(ents)


class LastSeen(ScreensaverEntity, SensorEntity):
    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_icon = "mdi:tablet-dashboard"

    @property
    def native_value(self):
        return self.mgr.status.get(self.key, {}).get("last_seen")

    @property
    def extra_state_attributes(self) -> dict | None:
        if self.key.startswith(TABLET_PREFIX):
            return None                                  # tablets have their own Address sensor
        return {"addresses": ", ".join(self.mgr.recent_addresses(self.key))}   # Open mode: screens showing it now


class TabletAddress(ScreensaverEntity, SensorEntity):
    """The address the tablet last checked in from (updates when it changes, e.g. a new DHCP lease). Pairing
    doesn't depend on it: it's tied to the tablet's cookie."""
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_icon = "mdi:ip-network"

    @property
    def _tid(self) -> str:
        return self.key[len(TABLET_PREFIX):]

    @property
    def native_value(self) -> str | None:
        return self.mgr.tablet_address(self._tid)

    @property
    def extra_state_attributes(self) -> dict:
        rec = self.mgr.tablets.get(self._tid) or {}
        return {"paired_from": rec.get("ip"), "changed": rec.get("address_changed")}


class FullyRemoteLink(ScreensaverEntity, SensorEntity):
    """Fully Kiosk's Remote Admin page on this tablet (port 2323). With the Fully Kiosk Browser integration set up,
    the matching Fully device is named in fully_device (and the tablet device shows "Connected via" it)."""
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_icon = "mdi:open-in-new"

    @property
    def native_value(self) -> str | None:
        return self.mgr.remote_link(self.key[len(TABLET_PREFIX):])

    @property
    def extra_state_attributes(self) -> dict:
        return {"fully_device": self.mgr.fully.get(self.key[len(TABLET_PREFIX):], {}).get("name")}


class PhotoCount(ScreensaverEntity, SensorEntity):
    """Photos ready to show in this screensaver's folder (updates after each rescan; no polling)."""
    _attr_icon = "mdi:image-multiple"
    _attr_native_unit_of_measurement = "photos"

    @property
    def native_value(self) -> int:
        return len(self.mgr.index.get(self.mgr.get(self.key, "photo_folder"), {}))


class RescanStatus(ScreensaverEntity, SensorEntity):
    """Idle, Scanning folders, Resizing 120 of 900, or Waiting for photo folder."""
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_icon = "mdi:image-sync"

    @property
    def native_value(self) -> str:
        return self.mgr.rescan["state"]

    @property
    def extra_state_attributes(self) -> dict:
        r = self.mgr.rescan
        return {"done": r["done"], "total": r["total"], "last_rescan": r["last"].isoformat() if r["last"] else None,
                "photo_size": self.mgr.photo_size}


class ScreensaverAddress(ScreensaverEntity, SensorEntity):
    """The address to put in Fully Kiosk's screensaver URL, built from HA's local network address (so the real
    port is used). Pairing mode: the same plain address everywhere. Open mode: each screensaver's own address."""
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_icon = "mdi:link-variant"

    def _address(self) -> str | None:
        base = local_url(self.hass)
        if not base:
            return None
        url = base.rstrip("/") + "/ha_local_screensaver/"
        if self.mgr.access != ACCESS_PAIRING and self.key != DEFAULT_KEY:
            url += f"?screensaver={self.key}"
        return url

    @property
    def native_value(self) -> str:
        return self._address() or NO_LOCAL_URL

    @property
    def extra_state_attributes(self) -> dict:
        return {"address": self._address()}


class PhotoShare(ScreensaverEntity, SensorEntity):
    """Where to copy photos for this screensaver's folder, to paste into File Explorer. The NAS share when the folder
    is on network storage (Settings > System > Storage), otherwise HA's media share (needs the Samba add-on)."""
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_icon = "mdi:folder-network"

    def _share(self) -> dict:
        base = local_url(self.hass)
        host = urlparse(base).hostname if base else None
        return self.mgr.photo_share(self.mgr.get(self.key, "photo_folder"), host)

    @property
    def native_value(self) -> str:
        s = self._share()
        return (s["windows"] or s["nas"] or (NO_LOCAL_URL if not s["on_nas"] else s["ha_path"]))[:255]

    @property
    def extra_state_attributes(self) -> dict:
        s = self._share()
        out = {"mac": s["mac"], "ha_path": s["ha_path"], "on_nas": s["on_nas"]}
        if self.key == DEFAULT_KEY:                     # where logos go (Logo source) and message header/footer images
            base = local_url(self.hass)
            lg = self.mgr.photo_share(LOGO_FOLDER, urlparse(base).hostname if base else None)
            out.update(logos_share=lg["windows"] or lg["nas"], logos_mac=lg["mac"])
            im = self.mgr.photo_share(IMAGES_FOLDER, urlparse(base).hostname if base else None)
            out.update(images_share=im["windows"] or im["nas"], images_mac=im["mac"])
        return out


class CacheSize(ScreensaverEntity, SensorEntity):
    """Size of the photo copies in the media folder's hidden .screensaver_cache folder."""
    _attr_device_class = SensorDeviceClass.DATA_SIZE
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_native_unit_of_measurement = UnitOfInformation.MEGABYTES
    _attr_suggested_display_precision = 1
    _attr_icon = "mdi:database"

    @property
    def native_value(self) -> float:
        return round(self.mgr.cache_bytes / 1_000_000, 1)

    @property
    def extra_state_attributes(self) -> dict:
        return {"cached_photos": self.mgr.cache_files}


class TemplatePreviewLink(ScreensaverEntity, SensorEntity):
    """Template preview link: open it in any browser on the home network (a manager's computer) to see the template
    being edited with a sample message. It follows the editor live. It changes when Home Assistant restarts."""
    _attr_icon = "mdi:open-in-new"

    def _link(self) -> str | None:
        base = local_url(self.hass)
        return f"{base.rstrip('/')}/ha_local_screensaver/?preview={self.mgr.draft_token}" if base else None

    @property
    def native_value(self) -> str:
        return self._link() or NO_LOCAL_URL

    @property
    def extra_state_attributes(self) -> dict:
        return {"url": self._link()}


class EditorStatus(ScreensaverEntity, SensorEntity):
    """Screensaver Editor: Unsaved changes or Saved, with what's unsaved and which settings the screensaver has as its
    own (the rest follow the Default)."""
    _attr_icon = "mdi:content-save-alert-outline"

    @property
    def native_value(self) -> str:
        return "Unsaved changes" if self.mgr.ed_edits else "Saved"

    @property
    def extra_state_attributes(self) -> dict:
        return self.mgr.editor_status()


class EditorPreviewLink(ScreensaverEntity, SensorEntity):
    """Preview link (Screensaver Editor): the screensaver being edited, with the unsaved changes, in any browser on the
    home network. It follows the editor live and has Download settings / Import settings. Changes when HA restarts."""
    _attr_icon = "mdi:open-in-new"

    def _link(self) -> str | None:
        base = local_url(self.hass)
        return f"{base.rstrip('/')}/ha_local_screensaver/?editor={self.mgr.ed_token}" if base else None

    @property
    def native_value(self) -> str:
        return self._link() or NO_LOCAL_URL

    @property
    def extra_state_attributes(self) -> dict:
        return {"url": self._link()}


class PairWaiting(ScreensaverEntity, SensorEntity):
    """Pairing waiting (Screensaver Editor): how many tablets show a pairing code right now. The codes themselves are
    never shown here: read the code on the tablet, which proves it's the tablet in front of you. Attributes:
    waiting (the screens' addresses), note (the last pairing done here)."""

    @property
    def available(self) -> bool:          # 0.6.2: always made; unavailable while dashboard pairing is off
        return self.mgr.dashboard_pairing
    _attr_icon = "mdi:tablet-cellphone"
    _attr_native_unit_of_measurement = "tablets"

    @property
    def native_value(self) -> int:
        return len(self.mgr.pending_list())

    @property
    def extra_state_attributes(self) -> dict:
        return {"waiting": [f"a screen at {r['ip']}" for r in self.mgr.pending_list()], "note": self.mgr.pair_note or None}


class CalendarsShown(ScreensaverEntity, SensorEntity):
    """Calendars shown (0.5.8): how many calendars this screen shows. Attributes calendars (names, in color order),
    entity_ids, follows_default (no list of its own)."""
    _attr_icon = "mdi:calendar-multiple"
    _attr_native_unit_of_measurement = "calendars"

    @property
    def native_value(self) -> int:
        return len(self.mgr.calendars_for(self.key))

    @property
    def extra_state_attributes(self) -> dict:
        cals = self.mgr.calendars_for(self.key)
        key = self.mgr.ed_key if self.key == EDITOR_KEY else self.key
        follows = key != DEFAULT_KEY and "calendars_on" not in self.mgr.overrides(key) and not (
            self.key == EDITOR_KEY and "calendars_on" in self.mgr.ed_edits)
        return {"calendars": [self.mgr.calendar_label(c) for c in cals], "entity_ids": cals,
                "follows_default": follows}


class CardLayout(ScreensaverEntity, SensorEntity):
    """Card layout (0.6.8): "3 cards · 2 corners". Attributes: where each item is (clock, weather, calendar,
    message, logo, alarm, controls: Card 2, Bottom right 1, Over photo, Not shown) for the item pages and tiles."""
    _attr_icon = "mdi:view-dashboard-edit-outline"

    @property
    def native_value(self) -> str:
        return layout.summary(self.mgr.positions(self.key), bool(self.mgr.alarm_panel))

    @property
    def extra_state_attributes(self) -> dict:
        pos = self.mgr.positions(self.key)
        out = {i: layout.where(v) for i, v in pos.items()}
        if not self.mgr.alarm_panel:
            out["alarm"] = "No alarm panel"
        return out


class TemplateStatus(ScreensaverEntity, SensorEntity):
    """Template status (Message Templates): Saved, Unsaved changes or Not saved yet. Attributes template, unsaved,
    created (the one just made), new_name / new_name_error (the New template page's name check)."""
    _attr_icon = "mdi:content-save-alert-outline"

    @property
    def native_value(self) -> str:
        return self.mgr.template_status()["state"]

    @property
    def extra_state_attributes(self) -> dict:
        st = self.mgr.template_status()
        st.pop("state")
        return st
