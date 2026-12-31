"""0.9.5 Studio Templates tab: template sessions with their own drafts, starters protected, Save / Save as new /
Rename / Delete (screensavers keep the look), the frame's preview, Show on a screen."""
import pytest

from tests.test_090_studio import A, B, api
from tests.test_screensaver import _setup, media  # noqa: F401


def fields(a):
    return {f["field"]: f for sec in a["sections"] for p in sec["parts"] for f in p["fields"] if "field" in f}


async def test_095_template_session_save_rename(hass, media, hass_client_no_auth):
    entry = await _setup(hass, {"calendars": [], "screensavers": {"lobby": "Lobby", "hall": "Hall"}})
    mgr = entry.runtime_data
    tid = mgr.save_template("Cedar Room Dinner", {**mgr.template_look(mgr.template_id("Event - Wedding"))})
    mgr.set("lobby", "message_template", tid)
    t = await api(hass, A, cmd="tstart")
    assert any(x["name"] == "Cedar Room Dinner" and not x["starter"] for x in t["templates"])
    assert any(x["shipped"] and not x["starter"] for x in t["templates"])   # 0.9.8: editable unless turned off
    a = await api(hass, A, cmd="topen", key=tid)
    tok = a["token"]
    assert a["kind"] == "template" and a["used_by"] == ["Lobby"] and not a["starter"] and a["unsaved"] == 0
    assert [s["id"] for s in a["sections"]] == ["background", "header", "title", "content", "footer", "card"]
    # a change is the session's draft only: the dashboard's Message Templates draft and the template are untouched
    a = await api(hass, A, cmd="set", token=tok, field="message_align", value="Left")
    assert a["unsaved"] == 1 and fields(a)["message_align"]["changed"]
    assert mgr.templates[tid]["message_align"] != "Left"
    assert mgr.draft.get("id") != tid or mgr.draft.get("message_align") != "Left"
    # the frame shows the draft with the sample message
    client = await hass_client_no_auth()
    r = await (await client.get(f"/api/ha_local_screensaver/preview?token={tok}")).json()
    assert r["board"]["align"] == "left" and r["messages"][0]["text"] == "Welcome, Lindgren family"
    a = await api(hass, A, cmd="sample", token=tok, value="Hello", sub="There")
    r = await (await client.get(f"/api/ha_local_screensaver/preview?token={tok}")).json()
    assert r["messages"][0] == {"text": "Hello", "sub": "There"}
    # Show on a screen: Lobby's screens show the draft
    a = await api(hass, A, cmd="show", token=tok, on=True)
    assert a["shown_on"] == ["Lobby"]
    r = await (await client.get("/api/ha_local_screensaver/config?screensaver=lobby")).json()
    assert r["settings"]["board"]["align"] == "left"
    await api(hass, A, cmd="show", token=tok, on=False)
    r = await (await client.get("/api/ha_local_screensaver/config?screensaver=lobby")).json()
    assert r["settings"]["board"]["align"] != "left"
    # undo, then save
    a = await api(hass, A, cmd="undo", token=tok, field="message_align")
    assert a["unsaved"] == 0
    await api(hass, A, cmd="set", token=tok, field="message_size", value="Small")
    a = await api(hass, A, cmd="save", token=tok)
    assert a["saved"] == "Cedar Room Dinner" and mgr.templates[tid]["message_size"] == "Small" and a["unsaved"] == 0
    # another person can't change it while it's open
    b = await api(hass, B, cmd="topen", key=tid)
    assert not b["can_edit"] and b["locked_by"] == "Kaleb"
    # rename
    a = await api(hass, A, cmd="rename", token=tok, name="Cedar Room")
    assert a["renamed"] == ["Cedar Room Dinner", "Cedar Room"] and mgr.templates[tid]["name"] == "Cedar Room"


async def test_095_starters_protected_save_as_new_delete(hass, media):
    entry = await _setup(hass, {"calendars": [], "screensavers": {"lobby": "Lobby"}})
    mgr = entry.runtime_data
    hass.config_entries.async_update_entry(entry, options={**entry.options, "edit_starter_templates": False})
    await hass.async_block_till_done()
    wid = mgr.template_id("Event - Wedding")
    a = await api(hass, A, cmd="topen", key=wid)
    tok = a["token"]
    assert a["starter"]
    await api(hass, A, cmd="set", token=tok, field="message_align", value="Right")
    with pytest.raises(ValueError, match="protected"):
        await api(hass, A, cmd="save", token=tok)
    with pytest.raises(ValueError, match="keep their names"):
        await api(hass, A, cmd="rename", token=tok, name="Mine")
    with pytest.raises(ValueError, match="can't be deleted"):
        await api(hass, A, cmd="delete", token=tok)
    a = await api(hass, A, cmd="save", token=tok, name="Johnson Wedding", on=True)
    nid = mgr.template_id("Johnson Wedding")
    assert a["saved"] == "Johnson Wedding" and a["id"] == nid and not a["starter"]
    assert mgr.templates[nid]["message_align"] == "Right" and mgr.templates[wid]["message_align"] != "Right"
    # Delete: Lobby used it and keeps its look
    mgr.set("lobby", "message_template", nid)
    before = mgr.page_board(mgr.look("lobby"))
    a = await api(hass, A, cmd="delete", token=a["token"])
    assert a["deleted"] and a["kept"] == ["Lobby"] and nid not in mgr.templates
    after = mgr.page_board(mgr.look("lobby"))
    assert after["align"] == before["align"] and after["color"] == before["color"] and after["font"] == before["font"]


async def test_095_new_template_from_copy(hass, media):
    entry = await _setup(hass, {"calendars": [], "screensavers": {"lobby": "Lobby"}})
    mgr = entry.runtime_data
    wid = mgr.template_id("Event - Wedding")
    a = await api(hass, A, cmd="topen", key="", value=wid)
    assert a["is_new"] and a["unsaved"] >= 1
    assert fields(a)["board_color"]["value"].lower() == mgr.templates[wid]["board_color"].lower()
    a = await api(hass, A, cmd="save", token=a["token"], name="Pine Hall", on=True)
    assert mgr.template_id("Pine Hall") and not a["is_new"]
    r = await api(hass, A, cmd="choices", token=a["token"], value="header")
    assert r["items"]
