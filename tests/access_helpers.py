"""0.10.0 test helpers: a user's own "<name>'s access" group (like 0.9.x's per-user grid)."""
from custom_components.ha_local_screensaver import access
from custom_components.ha_local_screensaver.studio_devices import ALL, _close, _dependents


def legacy(mgr, uid: str) -> list[str]:
    """The permissions a user's own group gives, as 0.9.x "area.level" (in order)."""
    g = next((g for g in mgr.groups.values() if g.get("for") == uid), None)
    if g is None:
        return []
    out = set()
    for k, r in g["rows"].items():
        if r["scope"] != "none" and k != "calendars":
            out |= {f"{access.AREA_OF[k]}.{lv}" for lv in r["can"]}
    for a, lvs in g["install"].items():
        out |= {f"{a}.{lv}" for lv in lvs}
    return sorted(out, key=ALL.index)


def grant(mgr, uid: str, perm: str, on: bool = True) -> None:
    """What 0.9.x's Users grid did: on ticks what it needs, off unticks what needs it."""
    cur = set(legacy(mgr, uid))
    cur = _close(cur | _close([perm])) if on else cur - _dependents(perm)
    mgr.studio_access[uid] = sorted(cur, key=ALL.index)
    access.migrate(mgr)
