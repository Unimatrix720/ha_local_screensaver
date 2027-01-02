"""0.9.4 audit fixes: Change the template keeps values equal to the screensaver's own, Reset all ends "modified
from", smaller Studio replies, per-screensaver footer switches start off, export skips the base ID, quiet writes."""
import json

from homeassistant.helpers import entity_registry as er

from tests.test_090_studio import A, api
from tests.test_screensaver import _setup, media  # noqa: F401


async def test_094_template_mode_value_equal_to_own(hass, media):
    entry = await _setup(hass, {"calendars": [], "screensavers": {"lobby": "Lobby"}})
    mgr = entry.runtime_data
    tid = mgr.template_id("Event - Wedding")
    mgr.templates[tid]["message_align"] = "Right"
    mgr.set("lobby", "message_template", tid)
    own = mgr.get("lobby", "message_align")
    assert own != "Right"
    a = await api(hass, A, cmd="open", key="lobby")
    tok = a["token"]
    await api(hass, A, cmd="modify", token=tok, value="template")
    a = await api(hass, A, cmd="set", token=tok, field="message_align", value=own)
    assert a["unsaved"] == 1
    await api(hass, A, cmd="save", token=tok)
    assert mgr.templates[tid]["message_align"] == own
    assert mgr.screens["lobby"].get("message_align") in (None, own)       # the screensaver's own is unchanged


async def test_094_reset_all_ends_modified(hass, media):
    entry = await _setup(hass, {"calendars": [], "screensavers": {"lobby": "Lobby"}})
    mgr = entry.runtime_data
    mgr.set("lobby", "message_template", mgr.template_id("Event - Wedding"))
    a = await api(hass, A, cmd="open", key="lobby")
    tok = a["token"]
    await api(hass, A, cmd="modify", token=tok, value="own")
    await api(hass, A, cmd="save", token=tok)
    assert mgr.screens["lobby"].get("message_template_base")
    await api(hass, A, cmd="reset_all", token=tok)
    await api(hass, A, cmd="save", token=tok)
    a = await api(hass, A, cmd="state", token=tok)
    assert not mgr.screens["lobby"].get("message_template_base") and a["look"]["mode"] != "modified"


async def test_094_smaller_replies_switches_export(hass, media):
    entry = await _setup(hass, {"calendars": [], "screensavers": {"lobby": "Lobby"}})
    mgr = entry.runtime_data
    a = await api(hass, A, cmd="open", key="lobby")
    assert len(json.dumps(a)) < 30000
    reg = er.async_get(hass)
    off = reg.async_get("switch.ha_screensaver_screensaver_lobby_message_image_2_footer_matches_header")
    assert off and off.disabled_by is not None
    assert hass.states.get("switch.ha_screensaver_editor_message_image_2_footer_matches_header")
    assert hass.states.get("switch.ha_screensaver_templates_message_image_2_footer_color_same_as_header")
    mgr.set("lobby", "message_template_base", "abc123")
    data = await mgr.async_export_screensaver("lobby")
    assert "message_template_base" not in json.dumps(data)


async def test_094_quiet_writes_are_restored(hass, media):
    await _setup(hass, {"calendars": [], "screensavers": {"lobby": "Lobby"}})
    a = await api(hass, A, cmd="open", key="lobby")
    await api(hass, A, cmd="set", token=a["token"], field="clock_size", value=15)
    from custom_components.ha_local_screensaver import studio
    st = studio._studio(hass)
    e = st.entities()["clock_size"]
    # 0.10.0b6: the Studio's own field (never in Home Assistant), not the dashboard's entity
    assert getattr(e, "studio_field", False)
    from homeassistant.helpers.entity_platform import async_get_platforms
    ha = [x for p in async_get_platforms(hass, "ha_local_screensaver") for x in p.entities.values() if getattr(x, "field", None) == "clock_size"]
    assert ha and all(x is not e for x in ha)
