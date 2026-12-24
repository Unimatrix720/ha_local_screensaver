"""Download diagnostics: settings, screensavers, tablets, addresses, photo cache and repairs. No secrets: pairing
hashes, cookie names and pending pairing codes are never included."""
from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir

from .const import DOMAIN, VERSION


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry: ConfigEntry) -> dict:
    mgr = entry.runtime_data
    tablets = {
        tid: {"name": rec.get("name"), "screensaver": rec.get("screensaver"), "paired_at": rec.get("paired_at"),
              "paired_from": rec.get("ip"), "address": rec.get("address"), "address_changed": rec.get("address_changed"),
              "fully_device": mgr.fully.get(tid, {}).get("name"), "offline_after": mgr.offline_minutes("tablet:" + tid)}
        for tid, rec in mgr.tablets.items()}
    status = {k: {"showing": v.get("showing"), "last_seen": v.get("last_seen").isoformat() if v.get("last_seen") else None,
                  "addresses": sorted(v.get("addresses", {}))} for k, v in mgr.status.items()}
    return {
        "version": VERSION,
        "options": dict(entry.options),
        "access": mgr.access,
        "photo_library": mgr.photo_library,
        "photo_size": mgr.photo_size,
        "default": mgr.default,
        "screensavers": {k: {"name": n, "changed": mgr.overrides(k)} for k, n in mgr.screensavers.items()},
        "tablets": tablets,
        "status": status,
        "pairing_waiting": [{"address": r["ip"]} for r in mgr.pending_list()],
        "install": mgr.install,
        "photo_cache": {"folders": {f: len(v) for f, v in mgr.index.items()}, "files": mgr.cache_files,
                        "bytes": mgr.cache_bytes, "unreadable": sorted(mgr.unreadable),
                        "rescan": {**mgr.rescan, "last": mgr.rescan["last"].isoformat() if mgr.rescan["last"] else None}},
        "network_storage": [{"folder": m[0], "type": m[2]} for m in mgr.mounts],
        "logos": {p: {"cached": bool(v.get("file"))} for p, v in mgr.logos.items()},
        "templates": {tid: dict(t) for tid, t in mgr.templates.items()},
        "starter_images_copied": len(mgr.starter_copied),
        "repairs": sorted(i.issue_id for i in ir.async_get(hass).issues.values() if i.domain == DOMAIN),
    }
