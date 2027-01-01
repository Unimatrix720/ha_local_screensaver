"""0.9.15: the Studio's Message view — message 1 is always the screensaver's own, the sample messages come after it
when Samples is on (labelled, with their templates), Sample messages… in the Studio, and Show on a screen following
the Samples switch."""
from custom_components.ha_local_screensaver.const import EDITOR_KEY
from custom_components.ha_local_screensaver.studio_ctx import STUDIO
from tests.test_090_studio import A, api
from tests.test_screensaver import _setup, media  # noqa: F401


async def test_0915_message_view_samples(hass, media, hass_client_no_auth):
    entry = await _setup(hass, {"calendars": [], "screensavers": {"lobby": "Lobby"}})
    mgr = entry.runtime_data
    wid = mgr.template_id("Event - Wedding")
    a = await api(hass, A, cmd="open", key="lobby")
    tok = a["token"]
    client = await hass_client_no_auth()

    async def view(samples):
        url = f"/api/ha_local_screensaver/config?editor={tok}&msgview=1&samples={1 if samples else 0}"
        return (await (await client.get(url)).json())["messages"]

    # nothing typed: message 1 is a placeholder in this screensaver's own look
    assert await view(False) == [{"text": "", "sub": "", "kind": "placeholder"}]
    # Sample messages… in the Studio: the words and a template (an unknown template is dropped)
    r = await api(hass, A, cmd="samples", token=tok)
    assert len(r["samples"]) == 3 and any(t["id"] == wid for t in r["templates"])
    await api(hass, A, cmd="samples_set", token=tok, samples=[
        {"text": "Dinner at 6", "sub": "Cedar Room", "template": wid}, {"text": "Welcome", "sub": "", "template": "nope"}])
    assert mgr.samples[0] == {"text": "Dinner at 6", "sub": "Cedar Room", "template": wid}
    assert mgr.samples[1]["template"] == "" and mgr.samples[2]["text"] == ""
    # Samples off: just message 1; on: message 1, then the samples, labelled
    assert len(await view(False)) == 1
    m = await view(True)
    assert [x["kind"] for x in m] == ["placeholder", "sample", "sample"]
    assert m[1]["n"] == 1 and m[1]["template"] == "Event - Wedding" and m[1]["tid"] == wid and m[1]["look"]
    assert m[2]["n"] == 2 and "look" not in m[2] and "tid" not in m[2]
    # a typed message is message 1
    await api(hass, A, cmd="set", token=tok, field="message_text", value="Hello")
    m = await view(True)
    assert m[0]["kind"] == "own" and m[0]["text"] == "Hello"
    # Show on a screen follows the session's Samples switch
    s = mgr.studio.get(tok)
    assert s.samples is False
    STUDIO.set(s)
    try:
        assert [x.get("kind") for x in await mgr.async_messages(EDITOR_KEY)] == ["own"]
        await api(hass, A, cmd="show", token=tok, on=True, samples=True)
        assert s.samples and [x.get("kind") for x in await mgr.async_messages(EDITOR_KEY)] == ["own", "sample", "sample"]
        await api(hass, A, cmd="samples_on", token=tok, on=False)
        assert not s.samples
    finally:
        STUDIO.set(None)
    # a screen (not the editor) gets just the words and the look
    mgr.set("lobby", "message_text", "Lobby hello")
    assert await mgr.async_messages("lobby") in ([{"text": "Lobby hello", "sub": ""}], [])
    # Clear samples; both are in Activity
    await api(hass, A, cmd="samples_clear", token=tok)
    assert all(not x["text"] and not x["template"] for x in mgr.samples)
    whats = [x.get("what") for x in mgr.activity_log]
    assert "Changed the sample messages" in whats and "Cleared the sample messages" in whats
