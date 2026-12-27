"""0.6.8 Card layout: where each item sits, as Card 1-5 and Bottom left / right 1-3 slots.

Storage is still one position per item (clock_position, logo_position...). A slot picker shows the item whose
position is that slot, and picking an item for a slot moves it there (an item is in one place only, so whatever was
in the slot comes off the screen). Empty slots close up on the screen."""
from __future__ import annotations

from .const import (ABOVE_PHOTO, BOTTOM_CORNER, BOTTOM_LEFT, BOTTOM_OF_CARDS, BOTTOM_RIGHT, CARD_SLOTS, CORNER_SLOTS,
                    LEFT, NOT_SHOWN, OVER_PHOTO, RIGHT, TIE_ORDER)

EMPTY = "None"
LABELS = {"clock": "Clock", "weather": "Weather", "calendar": "Calendar", "message": "Message", "logo": "Logo",
          "alarm": "Alarm", "controls": "Room Controls"}
CARD_ITEMS = ("clock", "weather", "calendar", "message", "logo", "alarm", "controls")   # pick list order
CORNER_ITEMS = ("logo", "alarm", "controls")
OLD_CORNER_ORDER = ("controls", "alarm", "logo")   # 0.6.7: from the corner inward
# (field, entity name, the position it stands for, corner slot?)
SLOTS = [(f"card_{n}", f"Card {n}", str(n), False) for n in range(1, CARD_SLOTS + 1)] + \
        [(f"{side.split()[1]}_{n}", f"{side} {n}", f"{side} {n}", True)
         for side in (LEFT, RIGHT) for n in range(1, CORNER_SLOTS + 1)]
CLOCK_PLACES = [OVER_PHOTO, ABOVE_PHOTO, NOT_SHOWN]
IN_STACK = "In the stack (Card {})"


def corner(pos: str | None) -> tuple[str, int]:
    """("left" / "right", number from the corner) or ("", 0) when not in a corner. 0.6.7's unnumbered corners
    count as 0 (sorted by the old order when upgrading)."""
    pos = pos or ""
    for side, name, old in (("left", LEFT, BOTTOM_LEFT), ("right", RIGHT, BOTTOM_RIGHT)):
        if pos == old:
            return side, 0
        if pos.startswith(name + " "):
            num = pos[len(name) + 1:]
            if num.isdigit():
                return side, int(num)
    return "", 0


def card_number(pos: str | None) -> int:
    return int(pos) if pos and str(pos).isdigit() else 0


def where(pos: str | None) -> str:
    """How a position reads on the dashboard: Card 2, Bottom right 1, Over photo, Not shown."""
    if card_number(pos):
        return f"Card {pos}"
    return pos or NOT_SHOWN


def tidy(pos: dict, side: str = "Right") -> dict:
    """Positions (item -> value) put into 0.6.8 form, so the screen looks the same: card numbers 1-5 in their old
    order (ties by TIE_ORDER; past 5 come off), corners numbered from the corner (0.6.7 order: Room Controls,
    Alarm, Logo), and anything in a place it can't be comes off. side: Card side, for pre-0.6.7 corner names."""
    out = dict(pos)
    photo, cards = (BOTTOM_LEFT, BOTTOM_RIGHT) if side != "Left" else (BOTTOM_RIGHT, BOTTOM_LEFT)
    for item, val in pos.items():
        out[item] = {BOTTOM_CORNER: photo, BOTTOM_OF_CARDS: cards}.get(val, val)
    stack = sorted((i for i in TIE_ORDER if card_number(out.get(i))),
                   key=lambda i: (card_number(out[i]), TIE_ORDER.index(i)))
    for n, item in enumerate(stack, 1):
        out[item] = str(n) if n <= CARD_SLOTS else NOT_SHOWN
    for side_key, name in (("left", LEFT), ("right", RIGHT)):
        here = [i for i in TIE_ORDER if corner(out.get(i))[0] == side_key]
        here.sort(key=lambda i: (corner(out[i])[1], OLD_CORNER_ORDER.index(i) if i in OLD_CORNER_ORDER else 9))
        for n, item in enumerate(here, 1):
            out[item] = f"{name} {n}" if item in CORNER_ITEMS and n <= CORNER_SLOTS else NOT_SHOWN
    if out.get("clock") not in (OVER_PHOTO, ABOVE_PHOTO, NOT_SHOWN) and not card_number(out.get("clock")):
        out["clock"] = NOT_SHOWN
    for item in ("weather", "calendar", "message"):
        if out.get(item) is not None and out[item] != NOT_SHOWN and not card_number(out[item]):
            out[item] = NOT_SHOWN
    return out


def in_slot(pos: dict, slot_value: str, alarm: bool = True) -> str | None:
    """The item in a slot (None = empty). The alarm only counts while an alarm panel is set."""
    for item in TIE_ORDER:
        if pos.get(item) == slot_value and (alarm or item != "alarm"):
            return item
    return None


def corner_order(pos: dict, alarm: bool = True) -> dict:
    """{"left": [items from the corner inward], "right": [...]} for the page."""
    out = {"left": [], "right": []}
    for item in CORNER_ITEMS:
        if item == "alarm" and not alarm:
            continue
        side, n = corner(pos.get(item))
        if side:
            out[side].append((n, item))
    return {k: [i for _n, i in sorted(v)] for k, v in out.items()}


def summary(pos: dict, alarm: bool = True) -> str:
    """Card layout tile: "3 cards · 2 corners"."""
    items = [i for i in TIE_ORDER if alarm or i != "alarm"]
    cards = len([i for i in items if card_number(pos.get(i))])
    corners = len([i for i in items if corner(pos.get(i))[0]])
    return f"{cards} card{'s' if cards != 1 else ''} · {corners} corner{'s' if corners != 1 else ''}"
