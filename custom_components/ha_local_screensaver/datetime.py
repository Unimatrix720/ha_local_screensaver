"""Message ends: when the quick message clears itself (Default and every screensaver)."""
from __future__ import annotations

from datetime import datetime

from homeassistant.components.datetime import DateTimeEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util import dt as dt_util

from .const import EDITOR_KEY
from .entity import ScreensaverEntity, screen_keys


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, add: AddEntitiesCallback) -> None:
    mgr = entry.runtime_data
    add([MessageEnds(mgr, key, "message_ends", "Message ends") for key in screen_keys(mgr) + [EDITOR_KEY]])


class MessageEnds(ScreensaverEntity, DateTimeEntity):
    """Optional. At this time the quick message clears itself. Empty (unknown) = it stays until cleared. Clearing
    Message text clears this too."""
    _attr_icon = "mdi:message-badge-outline"

    @property
    def native_value(self) -> datetime | None:
        return dt_util.parse_datetime(self.mgr._own(self.key).get("message_ends") or "")

    async def async_set_value(self, value: datetime) -> None:
        self.mgr.set(self.key, "message_ends", dt_util.as_utc(value).isoformat())
