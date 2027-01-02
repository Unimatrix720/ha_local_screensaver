"""0.10.0b6: the Studio has its own fields. With every Home Assistant entity of the integration gone (what 0.10.0b7
does), the Studio still opens, changes every kind of setting, saves, and edits templates."""
from homeassistant.helpers.entity_platform import async_get_platforms

from custom_components.ha_local_screensaver.const import PLATFORMS
from tests.test_090_studio import A, api
from tests.test_screensaver import _setup, media  # noqa: F401


async def test_0100b6_studio_without_entities(hass, media):
    entry = await _setup(hass, {"calendars": [], "screensavers": {"lobby": "Lobby"}})
    mgr = entry.runtime_data
    assert await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    assert not [e for p in async_get_platforms(hass, "ha_local_screensaver") for e in p.entities.values()]
    a = await api(hass, A, cmd="open", key="lobby")
    tok = a["token"]
    kinds = {f["type"] for sec in a["sections"] for p in sec["parts"] for f in p["fields"] if f.get("type")}
    assert {"select", "number", "switch", "text"} <= kinds
    for field, value in (("clock_size", 14), ("card_side", "Left"), ("clock_24h", True),
                         ("message_text", "Welcome, Lindgren family"), ("message_color", "#ff8800")):
        a = await api(hass, A, cmd="set", token=tok, field=field, value=value)
    assert a["unsaved"] == 4                   # (the message text is live: it goes to the screens straight away)
    await api(hass, A, cmd="save", token=tok)
    assert mgr.get("lobby", "clock_size") == 14 and mgr.get("lobby", "card_side") == "Left"
    assert mgr.get("lobby", "clock_24h") is True and mgr.get("lobby", "message_text") == "Welcome, Lindgren family"
    assert mgr.get("lobby", "message_color")
    # templates: open one, change its look, save as a new template
    tid0 = mgr.save_template("Cedar Room Dinner", {**mgr.template_look(mgr.template_id("Event - Wedding"))})
    t = await api(hass, A, cmd="topen", key=tid0)
    a = await api(hass, A, cmd="set", token=t["token"], field="message_align", value="Left")
    assert a["unsaved"] == 1
    await api(hass, A, cmd="save", token=t["token"])
    assert mgr.templates[tid0]["message_align"] == "Left"
