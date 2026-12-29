"""Who is editing (0.8.1): every pick, press or change on this integration's entities made by a person is noted
(entity, who, when). The dashboard's in-use warning reads it: when someone else changed something on the same page
in the last 5 minutes, that page says so. It's a warning, not a lock. Automations and scripts aren't counted."""
from __future__ import annotations

import time

from homeassistant.util import dt as dt_util

from .const import MANAGE_KEY

WINDOW = 300          # seconds a change counts as "someone is editing here"
RECENT = 5            # seconds: the status line names the person whose press this is


def touched(mgr, entity_id: str | None, what: str, context) -> None:
    uid = getattr(context, "user_id", None)
    if not uid or not entity_id:
        return
    who = mgr.user_names.get(uid) or "Someone"
    mgr.last_by = (who, time.monotonic())
    now = dt_util.utcnow()
    _prune(mgr, now.timestamp())
    shared = uid in {rec.get("id") for rec in mgr.accounts.values() if isinstance(rec, dict)}
    mgr.activity[entity_id] = {"by": who, "at": now.isoformat(), "t": now.timestamp(), "what": what,
                               "shared": shared}
    mgr._notify(MANAGE_KEY)


def recent_user(mgr) -> str:
    who, when = getattr(mgr, "last_by", ("", 0.0))
    return who if time.monotonic() - when < RECENT else ""


def _prune(mgr, now: float) -> None:
    for k in [k for k, v in mgr.activity.items() if v["t"] < now - WINDOW]:
        mgr.activity.pop(k, None)


def attribute(mgr) -> dict:
    """For the Management status sensor: {entity id: {by, at, what, shared}} changed in the last 5 minutes."""
    _prune(mgr, dt_util.utcnow().timestamp())
    return {k: {x: v[x] for x in ("by", "at", "what", "shared")} for k, v in mgr.activity.items()}
