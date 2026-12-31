"""0.9.8: the shipped templates can be changed (Configure option, on), Reset to original, newer shipped looks for
unchanged ones; the Studio's Message view settings (msections) and the page's message view."""
import pytest

from tests.test_090_studio import A, api
from tests.test_screensaver import _setup, media  # noqa: F401


async def test_098_edit_starters_and_reset(hass, media):
    entry = await _setup(hass, {"calendars": [], "screensavers": {"lobby": "Lobby"}})
    mgr = entry.runtime_data
    wid = mgr.template_id("Event - Wedding")
    assert mgr.edit_starters and mgr.starter_info(wid) == {"starter": True, "edited": False, "newer": False}
    a = await api(hass, A, cmd="topen", key=wid)
    tok = a["token"]
    assert not a["starter"] and a["shipped"]["starter"] and not a["can_reset"]
    a = await api(hass, A, cmd="set", token=tok, field="message_align", value="Right")
    assert a["can_reset"]
    a = await api(hass, A, cmd="save", token=tok)
    assert mgr.templates[wid]["message_align"] == "Right" and a["shipped"]["edited"] and not a["shipped"]["newer"]
    with pytest.raises(ValueError, match="keep their names"):
        await api(hass, A, cmd="rename", token=tok, name="Mine")
    # Reset to original: the draft takes the shipped look; Save keeps it
    a = await api(hass, A, cmd="reset_original", token=tok)
    assert a["unsaved"] >= 1 and mgr.templates[wid]["message_align"] == "Right"
    a = await api(hass, A, cmd="save", token=tok)
    assert mgr.templates[wid]["message_align"] == mgr.starter_looks["Event - Wedding"]["message_align"]
    assert not a["shipped"]["edited"]
    # turned off in Configure: protected again
    hass.config_entries.async_update_entry(entry, options={**entry.options, "edit_starter_templates": False})
    await hass.async_block_till_done()
    with pytest.raises(ValueError, match="reset"):
        await api(hass, A, cmd="reset_original", token=tok)


async def test_098_newer_shipped_look(hass, media):
    entry = await _setup(hass, {"calendars": [], "screensavers": {"lobby": "Lobby"}})
    mgr = entry.runtime_data
    wid, hid = mgr.template_id("Event - Wedding"), mgr.template_id("Holiday - Halloween")
    mgr.templates[hid]["board_color"] = "#123456"            # you changed this one
    # a newer version ships with new looks for both
    for name in ("Event - Wedding", "Holiday - Halloween"):
        mgr.starter_looks[name] = {**mgr.starter_looks[name], "message_size": "Small"}
    real = mgr.starter_looks
    import custom_components.ha_local_screensaver.manager as m  # noqa: PLC0415

    async def again():
        saved = dict(real)
        orig = m.json.load
        m.json.load = lambda f: [{"name": n, **lk} for n, lk in saved.items()]
        try:
            await mgr._add_starter_templates()
        finally:
            m.json.load = orig
    await again()
    assert mgr.templates[wid]["message_size"] == "Small"                         # unchanged: takes the new look
    assert mgr.templates[hid]["board_color"] == "#123456" and mgr.templates[hid]["message_size"] != "Small"
    assert mgr.starter_info(hid) == {"starter": True, "edited": True, "newer": True}


async def test_098_message_view_sections(hass, media, hass_client_no_auth):
    entry = await _setup(hass, {"calendars": [], "screensavers": {"lobby": "Lobby"}})
    mgr = entry.runtime_data
    mgr.set("lobby", "message_template", mgr.template_id("Event - Wedding"))
    a = await api(hass, A, cmd="open", key="lobby")
    assert [s["id"] for s in a["msections"]] == ["m_background", "m_header", "m_title", "m_content", "m_footer", "m_card"]
    tok = a["token"]
    # a look change while a template is on asks first (template_choice); Change the template then goes to it
    with pytest.raises(ValueError, match="template_choice"):
        await api(hass, A, cmd="set", token=tok, field="message_align", value="Left")
    await api(hass, A, cmd="modify", token=tok, value="template")
    a = await api(hass, A, cmd="set", token=tok, field="message_align", value="Left")
    assert a["look"]["mode"] == "template" and a["unsaved"] == 1
    client = await hass_client_no_auth()
    page = await (await client.get(f"/ha_local_screensaver/?editor={tok}&studio=1&msgview=1")).text()
    assert "MSGVIEW" in page
