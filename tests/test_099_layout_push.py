"""0.9.9 Card layout: columns without gaps; a drop pushes the cards there down one (corners too); within a column a
reorder; a full column pushes its last card off; taking one off moves the rest up."""
from tests.test_090_studio import A, api
from tests.test_screensaver import _setup, media  # noqa: F401


def col(a, which):
    return [s["item"] for s in (a["layout"]["cards"] if which == "cards" else a["layout"]["corners"][which])]


async def test_099_push_down_no_gaps(hass, media):
    await _setup(hass, {"calendars": [], "screensavers": {"lobby": "Lobby"}})
    a = await api(hass, A, cmd="open", key="lobby")
    tok = a["token"]
    for item in ("Logo", "Room Controls"):
        a = await api(hass, A, cmd="move", token=tok, item=item, slot="remove")
    cards = [c for c in col(a, "cards") if c != "None"]
    # onto an empty spot far down: it goes right after the last card (no gap)
    a = await api(hass, A, cmd="move", token=tok, item="Room Controls", slot="slot_card_5")
    assert col(a, "cards")[:len(cards) + 1] == cards + ["Room Controls"]
    # reorder in the stack: the last onto Card 1 goes first, the others move down
    a = await api(hass, A, cmd="move", token=tok, item="Room Controls", slot="slot_card_1")
    assert col(a, "cards")[:len(cards) + 1] == ["Room Controls"] + cards
    # taking one off: the rest move up
    a = await api(hass, A, cmd="move", token=tok, item="Room Controls", slot="remove")
    assert col(a, "cards")[:len(cards)] == cards and "None" not in col(a, "cards")[:len(cards)]
    # corners: the right corner gets Logo, then Room Controls dropped on right 1 pushes Logo to right 2
    a = await api(hass, A, cmd="move", token=tok, item="Logo", slot="slot_right_3")
    assert col(a, "right")[0] == "Logo"                                 # no gap: right 1
    a = await api(hass, A, cmd="move", token=tok, item="Room Controls", slot="slot_right_1")
    assert col(a, "right")[:2] == ["Room Controls", "Logo"]
    # from the right corner to the left one: the right closes up
    a = await api(hass, A, cmd="move", token=tok, item="Room Controls", slot="slot_left_1")
    assert col(a, "left")[0] == "Room Controls" and col(a, "right")[0] == "Logo"
