"""0.9.3 Studio: dropping into a full card slot moves the cards down, Modify leaves the cards' own look alone,
How it looks order, the fonts for the font picker."""
from tests.test_090_studio import A, api
from tests.test_092_choose import fields
from tests.test_screensaver import _setup, media  # noqa: F401


async def test_093_drop_into_the_stack_moves_cards_down(hass, media):
    await _setup(hass, {"calendars": [], "screensavers": {"lobby": "Lobby"}})
    a = await api(hass, A, cmd="open", key="lobby")
    tok = a["token"]
    cards = lambda st: [s["item"] for s in st["layout"]["cards"]]  # noqa: E731
    before = cards(a)
    assert before[0] not in ("None", None)
    a = await api(hass, A, cmd="move", token=tok, item="Logo", slot="slot_card_1")
    after = cards(a)
    assert after[0] == "Logo" and after[1] == before[0]                 # bumped down, not replaced
    assert [c for c in before if c != "None"] == [c for c in after[1:] if c != "None"][:len([c for c in before if c != "None"])]
    # fill the stack, then one more: the last card goes off the screen and the reply says which
    for item in ("Message", "Room Controls", "Weather", "Calendar"):
        a = await api(hass, A, cmd="move", token=tok, item=item, slot="slot_card_1")
    full = cards(a)
    print("STACK", full)
    assert "None" not in full
    a = await api(hass, A, cmd="move", token=tok, item="Clock", slot="slot_card_1")
    assert a.get("bumped_off") == full[-1] and cards(a)[0] == "Clock" and cards(a)[1:] == full[:-1]
    # card onto card still swaps
    c = cards(a)
    a = await api(hass, A, cmd="move", token=tok, item=c[0], slot="slot_card_2")
    assert cards(a)[0] == c[1] and cards(a)[1] == c[0]


async def test_093_modify_keeps_card_look_and_order_and_fonts(hass, media):
    entry = await _setup(hass, {"calendars": [], "screensavers": {"lobby": "Lobby"}})
    mgr = entry.runtime_data
    tid = mgr.template_id("Event - Wedding")
    mgr.set("lobby", "message_template", tid)
    mgr.set("lobby", "card_look", "Dark")
    a = await api(hass, A, cmd="open", key="lobby")
    tok = a["token"]
    look = next(p for sec in a["sections"] for p in sec["parts"] if p["id"] == "look")
    order = [f.get("field") or "#" + f["heading"] for f in look["fields"]]
    assert order.index("card_look") < order.index("board_color") < order.index("message_font") < \
        order.index("header_file") < order.index("footer_file")
    cards_look = next(f for sec in a["sections"] if sec["id"] == "cards" for p in sec["parts"] for f in p["fields"]
                      if f.get("field") == "card_look")
    assert cards_look["value"] == "Dark"                                 # the cards' own look, not the template's
    await api(hass, A, cmd="modify", token=tok, value="own")
    await api(hass, A, cmd="save", token=tok)
    assert mgr.get("lobby", "card_look") == "Dark"                       # Modify didn't change the cards over photos
    assert any(f["name"] == "Great Vibes" and f["file"] == "great-vibes" for f in a["fonts"])
    assert fields(a)["message_font"]["options"][0] == "Standard"
