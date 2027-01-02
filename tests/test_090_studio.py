"""0.9.0 Screensaver Studio (beta): sessions with their own drafts, soft locks, Save, layout moves, template choice,
screen sizes, the frame page, admins only."""
import pytest
from homeassistant.helpers import entity_registry as er  # noqa: F401

from custom_components.ha_local_screensaver import studio
from custom_components.ha_local_screensaver.studio_ctx import STUDIO
from tests.test_screensaver import _call, _setup, media, st  # noqa: F401

E = "ha_screensaver_editor"


class User:
    def __init__(self, uid, name):
        self.id, self.name, self.is_admin = uid, name, True


A, B = User("a", "Kaleb"), User("b", "Jordan")


async def api(hass, user, **msg):
    return await studio.api(hass, user, msg)


async def test_090_sessions_are_separate_and_saved(hass, media):
    entry = await _setup(hass, {"calendars": [], "screensavers": {"lobby": "Lobby", "hall": "Hall"}})
    mgr = entry.runtime_data
    start = await api(hass, A, cmd="start")
    assert [s["key"] for s in start["screensavers"]][:1] == ["default"]
    a = await api(hass, A, cmd="open", key="lobby")
    b = await api(hass, B, cmd="open", key="hall")
    assert a["can_edit"] and b["can_edit"] and a["token"] != b["token"]
    groups = {p["id"]: {f["field"]: f for f in p["fields"] if "field" in f} for sec in a["sections"] for p in sec["parts"]}
    assert groups["clock"]["clock_size"]["type"] == "number" and groups["look"]["header_file"]["pick"]
    # each draft is its own: Lobby's clock size, Hall's card side
    a = await api(hass, A, cmd="set", token=a["token"], field="clock_size", value=19)
    b = await api(hass, B, cmd="set", token=b["token"], field="card_side", value="Left")
    assert a["unsaved"] == 1 and b["unsaved"] == 1
    assert mgr.get("lobby", "clock_size") != 19 and mgr.get("hall", "card_side") != "Left"      # nothing saved yet
    assert mgr.ed_edits == {} and STUDIO.get() is None                                          # the dashboard editor is untouched
    assert st(hass, f"number.{E}_clock_size").state != "19.0"
    a = await api(hass, A, cmd="save", token=a["token"])
    assert mgr.get("lobby", "clock_size") == 19 and a["unsaved"] == 0 and a["saved"]
    assert mgr.get("hall", "card_side") != "Left"                                              # Jordan's is still a draft
    await api(hass, B, cmd="discard", token=b["token"])
    assert (await api(hass, B, cmd="state", token=b["token"]))["unsaved"] == 0


async def test_090_soft_lock_and_take_over(hass, media):
    await _setup(hass, {"calendars": [], "screensavers": {"lobby": "Lobby"}})
    a = await api(hass, A, cmd="open", key="lobby")
    b = await api(hass, B, cmd="open", key="lobby")
    assert a["can_edit"] and not b["can_edit"] and b["locked_by"] == "Kaleb"
    with pytest.raises(ValueError, match="locked:Kaleb"):
        await api(hass, B, cmd="set", token=b["token"], field="clock_size", value=12)
    start = await api(hass, B, cmd="start")
    assert next(s for s in start["screensavers"] if s["key"] == "lobby")["editing"] == "Kaleb"
    b = await api(hass, B, cmd="take_over", token=b["token"])
    assert b["can_edit"]
    a = await api(hass, A, cmd="state", token=a["token"])
    assert not a["can_edit"] and a["locked_by"] == "Jordan" and "took over" in a["note"]
    # another user can't use someone else's session
    with pytest.raises(LookupError):
        await api(hass, A, cmd="state", token=b["token"])


async def test_090_layout_reset_and_template_choice(hass, media):
    entry = await _setup(hass, {"calendars": [], "screensavers": {"lobby": "Lobby", "hall": "Hall"}})
    mgr = entry.runtime_data
    a = await api(hass, A, cmd="open", key="lobby")
    tok = a["token"]
    cards = {s["slot"]: s["item"] for s in a["layout"]["cards"]}
    first = cards["slot_card_1"]
    # drag the card in Card 1 to Card 2: they swap
    second = cards["slot_card_2"]
    a = await api(hass, A, cmd="move", token=tok, item=first, slot="slot_card_2")
    cards = {s["slot"]: s["item"] for s in a["layout"]["cards"]}
    assert cards["slot_card_2"] == first and cards["slot_card_1"] == second
    a = await api(hass, A, cmd="move", token=tok, item=first, slot="remove")
    assert first not in {s["item"] for s in a["layout"]["cards"]}
    await api(hass, A, cmd="discard", token=tok)
    # reset to Default (on Save)
    mgr.set("lobby", "clock_size", 18)
    a = await api(hass, A, cmd="reset", token=tok, field="clock_size")
    f = next(f for sec in a["sections"] for p in sec["parts"] for f in p["fields"] if f.get("field") == "clock_size")
    assert f["reset"] and a["unsaved"] == 1
    await api(hass, A, cmd="save", token=tok)
    assert "clock_size" not in mgr.screens.get("lobby", {})
    # a look setting of a screensaver with a template asks first
    tid = mgr.template_id("Event - Wedding")
    mgr.set("lobby", "message_template", tid)
    mgr.set("hall", "message_template", tid)
    with pytest.raises(ValueError, match="template_choice"):
        await api(hass, A, cmd="set", token=tok, field="message_size", value="Small")
    old = mgr.templates[tid].get("message_size")
    a = await api(hass, A, cmd="set", token=tok, field="message_size", value="Small", target="template")
    assert mgr.templates[tid].get("message_size") == old and a["unsaved"] == 1      # the template changes on Save
    assert sorted(a["template"]["used_by"]) == ["Hall", "Lobby"]
    await api(hass, A, cmd="save", token=tok)
    assert mgr.templates[tid]["message_size"] == "Small"
    # make it this screensaver's own look instead
    a = await api(hass, A, cmd="set", token=tok, field="message_align", value="Left", target="own")
    await api(hass, A, cmd="save", token=tok)
    assert not mgr.get("lobby", "message_template") or mgr.get("lobby", "message_template") not in mgr.templates
    assert mgr.get("lobby", "message_size") == "Small" and mgr.get("hall", "message_template") == tid
    # save the look as a new template
    a = await api(hass, A, cmd="save_template", token=tok, name="Lobby look")
    assert a["saved_template"] == "Lobby look" and mgr.template_id("Lobby look")


async def test_090_frame_page_and_screen_sizes(hass, media, hass_client_no_auth):
    entry = await _setup(hass, {"calendars": [], "screensavers": {"lobby": "Lobby"}})
    mgr = entry.runtime_data
    client = await hass_client_no_auth()
    a = await api(hass, A, cmd="open", key="lobby")
    await api(hass, A, cmd="set", token=a["token"], field="clock_size", value=150)
    r = await (await client.get(f"/api/ha_local_screensaver/config?editor={a['token']}")).json()
    assert r["settings"]["clock_size"] == 1.5
    assert "editor" not in r                                           # no editor bar in the Studio's frame
    r = await (await client.get("/api/ha_local_screensaver/config?screensaver=lobby")).json()
    assert r["settings"]["clock_size"] != 1.5                          # the real screen: unchanged
    # the screen reports its size
    await client.get("/api/ha_local_screensaver/config?screensaver=lobby&sw=1280&sh=800&dpr=1.5")
    a = await api(hass, A, cmd="state", token=a["token"])
    assert a["sizes"] == [{"viewer": "lobby", "name": mgr.device_name("lobby"), "width": 1920, "height": 1200,
                           "dpr": 1.5, "override": False}]
    # Show on a screen: its screens show the draft
    await api(hass, A, cmd="show", token=a["token"], on=True)
    r = await (await client.get("/api/ha_local_screensaver/config?screensaver=lobby")).json()
    assert r["settings"]["clock_size"] == 1.5
    await api(hass, A, cmd="show", token=a["token"], on=False)
    r = await (await client.get("/api/ha_local_screensaver/config?screensaver=lobby")).json()
    assert r["settings"]["clock_size"] != 1.5
    assert mgr.ed_edits == {}


async def test_090_admin_only_command(hass, media, hass_ws_client, hass_admin_user, hass_read_only_user):
    await _setup(hass, {"calendars": [], "screensavers": {}})
    ws = await hass_ws_client(hass)
    await ws.send_json({"id": 1, "type": "ha_local_screensaver/studio", "cmd": "start"})
    r = await ws.receive_json()
    assert r["success"] and r["result"]["screensavers"][0]["key"] == "default"
    await ws.send_json({"id": 2, "type": "ha_local_screensaver/studio", "cmd": "state", "token": "nope"})
    r = await ws.receive_json()
    assert not r["success"] and r["error"]["code"] == "expired"
    hass_admin_user.groups = []                       # not an admin any more: 0.9.10 only the boxes given
    await ws.send_json({"id": 3, "type": "ha_local_screensaver/studio", "cmd": "start"})
    r = await ws.receive_json()
    assert not r["success"] and "isn't available" in r["error"]["message"]


def _part(st, sid, pid):
    sec = next(x for x in st["sections"] if x["id"] == sid)
    return next(p for p in sec["parts"] if p["id"] == pid)


async def test_091_sections_undo_reset_all(hass, media):
    entry = await _setup(hass, {"calendars": [], "screensavers": {"lobby": "Lobby"}})
    mgr = entry.runtime_data
    a = await api(hass, A, cmd="open", key="lobby")
    tok = a["token"]
    assert [x["id"] for x in a["sections"]][:2] == ["screen", "message"]
    assert _part(a, "screen", "photos")["shown"] and not _part(a, "screen", "color")["shown"]
    a = await api(hass, A, cmd="set", token=tok, field="background", value="Message board")
    # 0.9.20: no message = photos (the default), so Photos stays editable, titled for when it shows
    assert _part(a, "screen", "board")["shown"] and _part(a, "screen", "photos")["shown"]
    assert _part(a, "screen", "photos")["title"] == "Photos · when there's no message"
    a = await api(hass, A, cmd="set", token=tok, field="board_empty", value="Color")
    assert not _part(a, "screen", "photos")["shown"]
    assert not _part(a, "message", "card")["shown"] and _part(a, "message", "look")["shown"]
    board = [f.get("field") for f in _part(a, "screen", "board")["fields"]]
    assert "board_default" not in board                                   # only with "Default message"
    a = await api(hass, A, cmd="set", token=tok, field="board_empty", value="Default message")
    assert "board_default" in [f.get("field") for f in _part(a, "screen", "board")["fields"]]
    # tap "changed": undo
    a = await api(hass, A, cmd="undo", token=tok, field="board_empty")
    a = await api(hass, A, cmd="undo", token=tok, field="background")
    assert a["unsaved"] == 0 and _part(a, "screen", "photos")["shown"]
    # Reset all to Default (on Save)
    mgr.set("lobby", "clock_size", 140)
    mgr.set("lobby", "card_width", 40)
    a = await api(hass, A, cmd="reset_all", token=tok)
    assert a["unsaved"] == 2
    await api(hass, A, cmd="save", token=tok)
    assert "clock_size" not in mgr.screens["lobby"] and "card_width" not in mgr.screens["lobby"]
    # the cards' own look isn't a template setting
    tid = mgr.template_id("Event - Wedding")
    mgr.set("lobby", "message_template", tid)
    mgr.templates[tid]["card_look"] = "Dark"
    a = await api(hass, A, cmd="set", token=tok, field="card_look", value="Light", target="plain")
    await api(hass, A, cmd="save", token=tok)
    assert mgr.screens["lobby"]["card_look"] == "Light"
    assert mgr.templates[tid]["card_look"] == "Dark"


async def test_091_color_background_own_colors(hass, media, hass_client_no_auth, hass_storage):
    hass_storage["ha_local_screensaver.settings"] = {"version": 1, "minor_version": 1, "key": "ha_local_screensaver.settings",
        "data": {"schema": 2, "layout": 6, "default": {"board_color": "#112233"}, "known_calendars": [], "ids": 0,
                 "screens": {"lobby": {"background": "Color", "board_color": "#445566", "board_style": "Solid"},
                             "hall": {"background": "Message board", "board_color": "#778899"}}}}
    entry = await _setup(hass, {"calendars": [], "screensavers": {"lobby": "Lobby", "hall": "Hall"}})
    mgr = entry.runtime_data
    assert mgr.get("lobby", "color_bg") == "#445566" and mgr.get("lobby", "color_bg_style") == "Solid"
    assert "color_bg" not in mgr.screens["hall"]                       # not a Color background: nothing copied
    client = await hass_client_no_auth()
    r = await (await client.get("/api/ha_local_screensaver/config?screensaver=lobby")).json()
    assert r["settings"]["board"]["color"] == "#445566" and r["settings"]["board"]["style"] == "solid"
    # a template doesn't change the Color background
    tid = mgr.template_id("Event - Wedding")
    mgr.set("lobby", "message_template", tid)
    r = await (await client.get("/api/ha_local_screensaver/config?screensaver=lobby")).json()
    assert r["settings"]["board"]["color"] == "#445566"
    assert st(hass, "light.ha_screensaver_editor_color_background_1") is not None
    assert st(hass, "light.ha_screensaver_templates_color_background_1") is None
    assert st(hass, "select.ha_screensaver_screensaver_lobby_color_background_style").state == "Solid"
