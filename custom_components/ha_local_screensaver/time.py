"""Nightly rescan time (Default device, whole install)."""
from __future__ import annotations

from datetime import time

from homeassistant.components.time import TimeEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DEFAULT_KEY, MANAGE_KEY
from .entity import ScreensaverEntity


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, add: AddEntitiesCallback) -> None:
    mgr = entry.runtime_data
    from . import sched_entities  # noqa: PLC0415
    add([NightlyRescanTime(mgr, k, "nightly_rescan_time", "Nightly rescan time") for k in (DEFAULT_KEY, MANAGE_KEY)]
        + sched_entities.entities(mgr, "time"))


class NightlyRescanTime(ScreensaverEntity, TimeEntity):
    _attr_icon = "mdi:clock-outline"

    @property
    def native_value(self) -> time | None:
        try:
            hour, minute = (int(x) for x in str(self.mgr.install.get("nightly_rescan_time", "03:00")).split(":")[:2])
            return time(hour, minute)
        except ValueError:
            return time(3, 0)

    async def async_set_value(self, value: time) -> None:
        self.mgr.set_install("nightly_rescan_time", f"{value.hour:02d}:{value.minute:02d}")
