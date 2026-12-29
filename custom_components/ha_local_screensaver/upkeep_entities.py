"""Device Upkeep entities (0.8.2): see upkeep.py."""
from __future__ import annotations

from datetime import datetime
import logging

from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.components.button import ButtonEntity
from homeassistant.components.image import ImageEntity
from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.components.switch import SwitchEntity
from homeassistant.const import PERCENTAGE
from homeassistant.exceptions import HomeAssistantError

from .const import MANAGE_KEY as M
from .entity import ScreensaverEntity
from .upkeep import (HOURS_MAX, HOURS_MIN, _hours, picked_fd, refresh_now, setting, tablet_key, uses_fully)
from . import schedules

_LOGGER = logging.getLogger(__name__)


# ---------------- entities ----------------

class _Picked(ScreensaverEntity):
    """Acts on the device picked on the Devices page."""

    def _tid(self) -> str:
        from .manage import _picked_tablet  # noqa: PLC0415
        return _picked_tablet(self.mgr)

    def _vk(self) -> str | None:
        tid = self._tid()
        return tablet_key(tid) if tid else None


class UpkeepSwitch(_Picked, SwitchEntity):
    """Refresh after HA restart / Include non-Fully devices / New device page refresh / Device page refresh /
    Device uses Fully Kiosk."""

    ICONS = {"upkeep_restart": "mdi:restart", "upkeep_non_fully": "mdi:television",
             "new_page_refresh": "mdi:web-refresh", "device_page_refresh": "mdi:web-refresh",
             "device_uses_fully": "mdi:cellphone-cog"}

    def __init__(self, mgr, key, field, name) -> None:
        super().__init__(mgr, key, field, name)
        self._attr_icon = self.ICONS[field]

    @property
    def is_on(self) -> bool | None:
        f, up = self.field, self.mgr.upkeep
        if f == "upkeep_restart":
            return up["restart"]
        if f == "upkeep_non_fully":
            return up["non_fully"]
        if f == "new_page_refresh":
            return up["new_on"]
        tid = self._tid()
        if not tid:
            return None
        if f == "device_uses_fully":
            return uses_fully(self.mgr, tid)
        return setting(self.mgr, self._vk())["on"]

    async def _set(self, on: bool) -> None:
        from .manage import _done, _fail  # noqa: PLC0415
        f, mgr = self.field, self.mgr
        if f in ("upkeep_restart", "upkeep_non_fully", "new_page_refresh"):
            mgr.upkeep[{"upkeep_restart": "restart", "upkeep_non_fully": "non_fully",
                        "new_page_refresh": "new_on"}[f]] = on
        else:
            tid = self._tid()
            if not tid:
                _fail(mgr, "devices", "There are no paired devices.")
            name = mgr.tablets[tid].get("name", tid)
            if f == "device_uses_fully":
                if on:
                    mgr.tablets[tid].pop("no_fully", None)
                else:
                    mgr.tablets[tid]["no_fully"] = True
                mgr._save_pairing()
                schedules.check(mgr)
                _done(mgr, "devices", f"{name} " + ("uses Fully Kiosk." if on else
                                                     "doesn't use Fully Kiosk: no Fully checks, schedule or controls."))
            else:
                mgr.refresh[self._vk()] = dict(setting(mgr, self._vk()), on=on)
                _done(mgr, "devices", f"{name}: page refresh {'on' if on else 'off'}.")
        mgr._save()
        mgr._notify(M)

    async def async_turn_on(self, **kwargs) -> None:
        await self._set(True)

    async def async_turn_off(self, **kwargs) -> None:
        await self._set(False)


class RefreshHours(_Picked, NumberEntity):
    """Device refresh every / New device refresh every (hours of screensaver time)."""
    _attr_icon = "mdi:timer-refresh-outline"
    _attr_native_min_value, _attr_native_max_value, _attr_native_step = HOURS_MIN, HOURS_MAX, 1
    _attr_native_unit_of_measurement = "h"
    _attr_mode = NumberMode.BOX

    @property
    def native_value(self) -> float | None:
        if self.field == "new_refresh_every":
            return self.mgr.upkeep["new_hours"]
        return setting(self.mgr, self._vk())["hours"] if self._tid() else None

    async def async_set_native_value(self, value: float) -> None:
        h = _hours(value)
        if self.field == "new_refresh_every":
            self.mgr.upkeep["new_hours"] = h
        else:
            if not self._tid():
                raise HomeAssistantError("There are no paired devices.")
            self.mgr.refresh[self._vk()] = dict(setting(self.mgr, self._vk()), hours=h)
        self.mgr._save()
        self.mgr._notify(M)


class RefreshNow(_Picked, ButtonEntity):
    _attr_icon = "mdi:refresh"

    async def async_press(self) -> None:
        from .manage import _done, _fail  # noqa: PLC0415
        tid = self._tid()
        if not tid:
            _fail(self.mgr, "devices", "There are no paired devices.")
        what = await refresh_now(self.mgr, tid)
        _done(self.mgr, "devices", f"{self.mgr.tablets[tid].get('name', tid)} refreshed: {what}.")


# ---- the picked device's Fully Kiosk Browser controls ----

class _Fully(_Picked):
    KEY = ""

    def _fd(self):
        return picked_fd(self.mgr)

    def _ent(self) -> str | None:
        fd = self._fd()
        return fd.ents.get(self.KEY) if fd else None

    def _state(self):
        ent = self._ent()
        return self.mgr.hass.states.get(ent) if ent else None

    @property
    def available(self) -> bool:
        st = self._state()
        return bool(st and st.state not in ("unavailable",))

    def _need(self) -> str:
        ent = self._ent()
        if not ent:
            raise HomeAssistantError("The picked device has no Fully Kiosk Browser device (or it's set not to use "
                                     "Fully Kiosk).")
        return ent


class FullySwitch(_Fully, SwitchEntity):
    """Device screensaver / Device motion detection: Fully's own switch for the picked device."""

    def __init__(self, mgr, key, field, name, fkey, icon) -> None:
        super().__init__(mgr, key, field, name)
        self.KEY, self._attr_icon = fkey, icon

    @property
    def is_on(self) -> bool | None:
        st = self._state()
        return None if not st or st.state not in ("on", "off") else st.state == "on"

    async def async_turn_on(self, **kwargs) -> None:
        await self.mgr.hass.services.async_call("switch", "turn_on", {"entity_id": self._need()}, blocking=True)

    async def async_turn_off(self, **kwargs) -> None:
        await self.mgr.hass.services.async_call("switch", "turn_off", {"entity_id": self._need()}, blocking=True)


class FullyPress(_Fully, ButtonEntity):
    """Device load start URL / Device restart app."""

    def __init__(self, mgr, key, field, name, fkey, icon) -> None:
        super().__init__(mgr, key, field, name)
        self.KEY, self._attr_icon = fkey, icon

    async def async_press(self) -> None:
        await self.mgr.hass.services.async_call("button", "press", {"entity_id": self._need()}, blocking=True)


class FullyTimer(_Fully, NumberEntity):
    """Device screensaver timer: Fully's seconds of no touch before the screensaver starts."""
    KEY = "timeToScreensaverV2"
    _attr_icon = "mdi:timer-outline"
    _attr_native_min_value, _attr_native_max_value, _attr_native_step = 10, 3600, 5
    _attr_native_unit_of_measurement = "s"
    _attr_mode = NumberMode.BOX

    @property
    def native_value(self) -> float | None:
        st = self._state()
        try:
            return float(st.state) if st else None
        except ValueError:
            return None

    async def async_set_native_value(self, value: float) -> None:
        await self.mgr.hass.services.async_call("number", "set_value", {"entity_id": self._need(),
                                                                        "value": int(value)}, blocking=True)


class FullyBattery(_Fully, SensorEntity):
    """Device battery: level, and whether it's charging (plugged in)."""
    KEY = "batteryLevel"
    _attr_icon = "mdi:battery"
    _attr_device_class = SensorDeviceClass.BATTERY
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = PERCENTAGE

    @property
    def native_value(self):
        st = self._state()
        try:
            return int(float(st.state)) if st else None
        except ValueError:
            return None

    @property
    def extra_state_attributes(self) -> dict:
        fd = self._fd()
        st = self.mgr.hass.states.get(fd.ents.get("plugged", "")) if fd and fd.ents.get("plugged") else None
        return {"charging": None if not st or st.state not in ("on", "off") else st.state == "on"}


class FullyScreen(_Fully, BinarySensorEntity):
    """Device screen: on or off (Fully's Screen switch, as a status)."""
    KEY = "screenOn"
    _attr_icon = "mdi:monitor"

    @property
    def is_on(self) -> bool | None:
        st = self._state()
        return None if not st or st.state not in ("on", "off") else st.state == "on"


class FullyKiosk(_Fully, SwitchEntity):
    """Device kiosk mode (admins only): Fully's Kiosk Mode setting (needs Fully Plus and a Kiosk PIN). The
    integration never turns it on by itself."""
    KEY = "kioskMode"
    _attr_icon = "mdi:lock-outline"

    @property
    def is_on(self) -> bool | None:
        st = self._state()
        return None if not st or st.state not in ("on", "off") else st.state == "on"

    async def _set(self, on: bool) -> None:
        from . import accounts  # noqa: PLC0415
        from .manage import _done, _fail  # noqa: PLC0415
        if not accounts.is_admin(self.mgr, self._context):
            _fail(self.mgr, "devices", "Only an admin can change Kiosk Mode.")
        self._need()
        fd = self._fd()
        coord = schedules.coordinator(self.mgr.hass, fd)
        if not coord:
            _fail(self.mgr, "devices", "Fully Kiosk Browser isn't loaded for that device.")
        await coord.fully.setConfigurationBool("kioskMode", on)
        await coord.async_request_refresh()
        _done(self.mgr, "devices", f"Kiosk Mode {'on' if on else 'off'} on {fd.name}.")

    async def async_turn_on(self, **kwargs) -> None:
        await self._set(True)

    async def async_turn_off(self, **kwargs) -> None:
        await self._set(False)


class FullyShot(_Fully, ImageEntity):
    """Device screenshot: what the picked device's screen shows (asked from Fully when the picture is viewed)."""
    KEY = "screenshot"
    _attr_content_type = "image/png"

    def __init__(self, mgr, key, field, name) -> None:
        _Fully.__init__(self, mgr, key, field, name)
        ImageEntity.__init__(self, mgr.hass)

    @property
    def available(self) -> bool:
        fd = self._fd()
        return bool(fd and fd.reachable and fd.ents.get("screenshot"))

    @property
    def image_last_updated(self) -> datetime | None:
        return self.mgr.upkeep_shot

    async def async_image(self) -> bytes | None:
        fd = self._fd()
        coord = schedules.coordinator(self.mgr.hass, fd) if fd else None
        if not coord:
            return None
        try:
            return await coord.fully.getScreenshot()
        except Exception as err:  # noqa: BLE001
            _LOGGER.debug("Screenshot from %s failed: %s", fd.name, err)
            return None


def entities(mgr, platform: str) -> list:
    if platform == "switch":
        return [UpkeepSwitch(mgr, M, f, n) for f, n in (
                    ("upkeep_restart", "Refresh after HA restart"), ("upkeep_non_fully", "Include non-Fully devices"),
                    ("new_page_refresh", "New device page refresh"), ("device_page_refresh", "Device page refresh"),
                    ("device_uses_fully", "Device uses Fully Kiosk"))] + [
                FullySwitch(mgr, M, "fk_screensaver", "Device screensaver", "screensaver", "mdi:sleep"),
                FullySwitch(mgr, M, "fk_motion", "Device motion detection", "motion-detection", "mdi:motion-sensor"),
                FullyKiosk(mgr, M, "fk_kiosk", "Device kiosk mode")]
    if platform == "number":
        return [RefreshHours(mgr, M, "device_refresh_every", "Device refresh every"),
                RefreshHours(mgr, M, "new_refresh_every", "New device refresh every"),
                FullyTimer(mgr, M, "fk_saver_timer", "Device screensaver timer")]
    if platform == "button":
        return [RefreshNow(mgr, M, "device_refresh", "Refresh now"),
                FullyPress(mgr, M, "fk_start_url", "Device load start URL", "loadStartUrl", "mdi:home-import-outline"),
                FullyPress(mgr, M, "fk_restart", "Device restart app", "restartApp", "mdi:restart")]
    if platform == "sensor":
        return [FullyBattery(mgr, M, "fk_battery", "Device battery")]
    if platform == "binary_sensor":
        return [FullyScreen(mgr, M, "fk_screen", "Device screen")]
    if platform == "image":
        return [FullyShot(mgr, M, "fk_screenshot", "Device screenshot")]
    return []
