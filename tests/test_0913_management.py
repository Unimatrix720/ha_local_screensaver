"""0.9.13: the Studio's Management tab (General, Calendars, Photos, Alarm, Access & Pairing, Weather)."""
import pytest

from custom_components.ha_local_screensaver import studio
from tests.test_090_studio import A
from tests.test_screensaver import _setup, media  # noqa: F401


class U:
    def __init__(self, uid, name):
        self.id, self.name, self.is_admin = uid, name, False


async def api(hass, user, **msg):
    return await studio.api(hass, user, msg)


async def test_0913_management_sections(hass, media):
    hass.states.async_set("calendar.family", "off", {"friendly_name": "Family"})
    hass.states.async_set("calendar.venue", "off", {"friendly_name": "Venue"})
    hass.states.async_set("weather.home", "sunny", {"friendly_name": "Home"})
    hass.states.async_set("alarm_control_panel.house", "disarmed", {"friendly_name": "House", "supported_features": 3})
    entry = await _setup(hass, {"calendars": [], "screensavers": {"lobby": "Lobby"}})
    mgr = entry.runtime_data
    r = await api(hass, A, cmd="m_list")
    assert r["sections"] == ["users", "general", "calendars", "photos", "alarm", "access", "weather", "logins", "dashboard",
                             "backup", "activity", "about"]
    assert {c["id"] for c in r["calendars"]["all"]} == {"calendar.family", "calendar.venue"}
    # calendars pool
    r = await api(hass, A, cmd="m_set", key="calendars", field="use", data={"id": "calendar.family", "on": True})
    await hass.async_block_till_done()
    mgr = entry.runtime_data
    assert mgr.calendars == ["calendar.family"]
    # general
    await api(hass, A, cmd="m_set", key="general", field="trash_days", value=45)
    await api(hass, A, cmd="m_set", key="general", field="edit_starters", value=False)
    await hass.async_block_till_done()
    mgr = entry.runtime_data
    assert mgr.install["trash_keep_days"] == 45 and mgr.edit_starters is False
    # weather for every screensaver
    await api(hass, A, cmd="m_set", key="weather", field="default", value="weather.home")
    assert mgr.get("default", "weather_entity") == "weather.home"
    with pytest.raises(ValueError, match="gone"):
        await api(hass, A, cmd="m_set", key="weather", field="default", value="weather.nope")
    # alarm: panel, then an icon
    r = await api(hass, A, cmd="m_set", key="alarm", field="panel", value="alarm_control_panel.house")
    assert r["reload"]
    await hass.async_block_till_done()
    mgr = entry.runtime_data
    r = await api(hass, A, cmd="m_list")
    assert [m["id"] for m in r["alarm"]["modes"]] == ["armed_home", "armed_away", "disarmed"]
    await api(hass, A, cmd="m_set", key="alarm", field="icon", data={"mode": "armed_home", "icon": "shield_home"})
    await hass.async_block_till_done()
    mgr = entry.runtime_data
    assert mgr.entry.options["alarm_icons"] == {"alarm_control_panel.house": {"armed_home": "shield_home"}}
    # photos: upload size (0.9.17: the old Photo size buttons are gone), a new folder, the library
    await api(hass, A, cmd="m_set", key="photos", field="upload_size", value="8K")
    await hass.async_block_till_done()
    mgr = entry.runtime_data
    assert mgr.install["upload_size"] == "8K"
    r = await api(hass, A, cmd="m_act", key="photos", value="folder", data={"name": "Lobby photos", "in": "Screensaver"})
    assert (media / "Screensaver" / "Lobby photos").is_dir()
    r = await api(hass, A, cmd="m_list", value="Screensaver")
    assert "Lobby photos" in r["photos"]["subfolders"]
    with pytest.raises(ValueError, match="folder name"):
        await api(hass, A, cmd="m_act", key="photos", value="folder", data={"name": "../x"})
    # access: pairing (reload), show codes
    r = await api(hass, A, cmd="m_set", key="access", field="mode", value="pairing")
    assert r["reload"]
    await hass.async_block_till_done()
    mgr = entry.runtime_data
    assert mgr.access == "pairing"
    await api(hass, A, cmd="m_set", key="access", field="show_codes", value=False)
    assert mgr.dash["show_codes"] is False
    # rooms from calendars make screensavers (Calendars › New and Screensavers › New)
    r = await api(hass, A, cmd="m_act", key="calendars", value="rooms", data={"ids": ["calendar.venue"]})
    await hass.async_block_till_done()
    mgr = entry.runtime_data
    assert "Added Venue" in r["note"] and "venue" in mgr.screensavers and "calendar.venue" in mgr.calendars


async def test_0913_management_permissions(hass, media):
    entry = await _setup(hass, {"calendars": [], "screensavers": {}})
    mgr = entry.runtime_data
    u = U("m1", "Dana")
    mgr.studio_access["m1"] = ["weather.view", "photos.save"]
    me = await api(hass, u, cmd="me")
    assert "management" in me["boxes"]
    r = await api(hass, u, cmd="m_list")
    assert r["sections"] == ["photos", "weather"] and "general" not in r and r["can"]["weather"] == {"view": True}
    with pytest.raises(ValueError, match="isn't available"):
        await api(hass, u, cmd="m_set", key="weather", field="default", value="")
    with pytest.raises(ValueError, match="isn't available"):
        await api(hass, u, cmd="m_act", key="photos", value="folder", data={"name": "X"})
    with pytest.raises(ValueError, match="isn't available"):
        await api(hass, u, cmd="m_set", key="general", field="trash_days", value=10)
    rows = (await api(hass, A, cmd="u_list"))["areas"]
    assert [a["id"] for a in rows if a["group"] == "Management"] == ["users", "general", "calendars", "photos", "alarm",
                                                                       "access", "weather", "logins", "dashboard",
                                                                       "backup", "activity", "about"]
