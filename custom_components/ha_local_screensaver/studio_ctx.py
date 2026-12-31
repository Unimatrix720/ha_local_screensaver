"""0.9.0 Screensaver Studio: which Studio session the code running now works for.

A Studio session is one person's draft of one screensaver, kept apart from the dashboard's Screensaver Editor and from
everyone else's. Code that runs for a session (a websocket command, or a page request carrying the session's token)
sets STUDIO; the manager's ed_key / ed_edits / ed_note then read and write that session instead of the shared editor,
so the editor's own entities, conversions and checks are reused as they are."""
from __future__ import annotations

from contextvars import ContextVar

STUDIO: ContextVar = ContextVar("ha_local_screensaver_studio", default=None)
