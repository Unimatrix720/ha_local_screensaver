"""Screensaver Studio 0.10.0: permission groups.

Permissions are given to groups; people are members of groups and get everything their groups give, combined.
Admins always have everything and are never members.

A group has, per kind of thing (Screensavers, Tablets, Templates, Schedules, Calendars, Photo folders, Permission
groups), a scope — none, only the ones picked, or all (including ones added later) — and what its members can do
with them (View / Save / New / Delete / Setup, the ones that apply). Install-wide rows (Users, General, Calendars
settings, Photos settings, Alarm, Access & Pairing, Backup, Activity, …) have just the permissions.

The rest of the integration still asks for "area.level" permissions (e.g. "screensavers.save"): a group's rows
become those, and scope() / covers() say which items they apply to.

No climbing: you can only give a group what you can do yourself, you can't change a group that gives more than
you have, and you can't change your own membership or an admin's.
"""
from __future__ import annotations

import copy
import re

from homeassistant.util import slugify

from .const import DEFAULT_KEY

# kind: (label, the "area" its permissions use, the levels it offers)
KINDS: dict[str, tuple[str, str, tuple[str, ...]]] = {
    "screensavers": ("Screensavers", "screensavers", ("view", "save", "new", "delete")),   # 0.10.0b2: tab order
    "templates": ("Templates", "templates", ("view", "save", "new", "delete")),
    "tablets": ("Devices", "devices", ("view", "save", "new", "delete", "setup")),
    "schedules": ("Schedules", "schedules", ("view", "save", "new", "delete")),
    "calendars": ("Calendars", "calendar_use", ("view",)),
    "folders": ("Photo folders", "catalog", ("view", "save", "new", "delete")),
    "groups": ("Permission groups", "groups", ("view", "save", "new", "delete")),
}
# install-wide rows: area → (label, levels). Users follows the Permission groups row (who you can see).
INSTALL: dict[str, tuple[str, tuple[str, ...]]] = {
    "users": ("Users", ("view", "save", "new", "delete")),
    "general": ("General", ("view", "save")),
    "calendars": ("Calendars settings", ("view", "save", "new", "delete")),
    "photos": ("Photos settings", ("view", "save", "new")),
    "alarm": ("Alarm", ("view", "save")),
    "access": ("Access & Pairing", ("view", "save")),
    "weather": ("Weather", ("view", "save")),
    "logins": ("Logins & Kiosk Mode", ("view", "save", "new", "delete")),
    "dashboard": ("Dashboard", ("view", "save")),
    "backup": ("Backup", ("view", "save", "new")),
    "activity": ("Activity", ("view",)),
    "about": ("About", ("view",)),
}
SCOPES = ("none", "some", "all")
NEEDS = {"view": (), "save": ("view",), "new": ("view", "save"), "delete": ("view", "save"), "setup": ("view", "save")}
AREA_OF = {k: v[1] for k, v in KINDS.items()}
KIND_OF_AREA = {v[1]: k for k, v in KINDS.items()}


# ---------------- levels ----------------
def close_levels(levels, offered) -> list[str]:
    """With what each one needs (Delete → Save → View), only ones the row offers, in order."""
    out = set()
    for lv in levels or []:
        if lv in offered:
            out |= {lv, *(n for n in NEEDS[lv] if n in offered)}
    return [lv for lv in offered if lv in out]


def open_levels(levels, drop: str, offered) -> list[str]:
    """Without `drop` and whatever needs it."""
    gone = {drop} | {o for o in offered if drop in NEEDS[o]}
    return [lv for lv in levels if lv not in gone]


# ---------------- the store ----------------
def blank_group(name: str) -> dict:
    return {"name": name, "members": [], "studio_only": False,
            "dashboards": {"scope": "none", "items": []},     # 0.10.0b5: what Studio only members still see
            "rows": {k: {"scope": "none", "items": [], "can": []} for k in KINDS},
            "install": {}}


def clean_group(g: dict) -> dict:
    """A stored group, tidied (unknown keys and levels dropped)."""
    out = blank_group(str(g.get("name") or "Group")[:60])
    out["members"] = [str(x) for x in dict.fromkeys(g.get("members") or [])]
    out["studio_only"] = bool(g.get("studio_only"))         # (0.10.0b5: the old Kiosk Mode switch is gone)
    d = g.get("dashboards") or {}
    out["dashboards"] = {"scope": d.get("scope") if d.get("scope") in SCOPES else "none",
                         "items": [str(x) for x in dict.fromkeys(d.get("items") or [])]}
    if g.get("for"):
        out["for"] = str(g["for"])                   # made from that user's 0.9.x grid
    for k, (_l, _a, offered) in KINDS.items():
        r = (g.get("rows") or {}).get(k) or {}
        scope = r.get("scope") if r.get("scope") in SCOPES else "none"
        out["rows"][k] = {"scope": scope, "items": [str(x) for x in dict.fromkeys(r.get("items") or [])],
                          "can": close_levels(r.get("can"), offered) if scope != "none" else []}
    for a, (_l, offered) in INSTALL.items():
        lv = close_levels((g.get("install") or {}).get(a), offered)
        if lv:
            out["install"][a] = lv
    return out


def load(mgr, data: dict) -> None:
    mgr.groups = {str(k): clean_group(v) for k, v in (data.get("groups") or {}).items() if isinstance(v, dict)}


def save_data(mgr) -> dict:
    return {"groups": mgr.groups}


def _new_id(mgr, name: str) -> str:
    base = slugify(name) or "group"
    gid, n = base, 2
    while gid in mgr.groups:
        gid, n = f"{base}_{n}", n + 1
    return gid


def from_perms(name: str, perms, uid: str | None) -> dict:
    """A 0.9.x per-user grid ("area.level" list) as a group covering All of everything it gave."""
    g = blank_group(name)
    if uid:
        g["members"] = [uid]
    p = set(perms or [])
    for k, (_l, area, offered) in KINDS.items():
        lv = close_levels([x.split(".", 1)[1] for x in p if x.startswith(area + ".")], offered)
        if k == "calendars":                          # 0.9.x had no calendar scope: everyone could pick any
            lv = ["view"] if any(x.startswith("screensavers.") for x in p) else []
        if lv:
            g["rows"][k] = {"scope": "all", "items": [], "can": lv}
    for a, (_l, offered) in INSTALL.items():
        lv = close_levels([x.split(".", 1)[1] for x in p if x.startswith(a + ".")], offered)
        if lv:
            g["install"][a] = lv
    return g


def migrate(mgr, names: dict | None = None) -> bool:
    """0.9.x → 0.10.0: each user's grid becomes "<name>'s access" (covering All), with them as its member.
    Also runs for grids set later (older backups, tests). True if anything moved."""
    if not mgr.studio_access:
        return False
    for uid, perms in list(mgr.studio_access.items()):
        old = next((k for k, g in mgr.groups.items() if g.get("for") == uid), None)
        if old and not perms:
            mgr.groups.pop(old)
            continue
        if perms:
            name = mgr.groups[old]["name"] if old else f"{(names or {}).get(uid) or 'User ' + uid[:6]}'s access"
            g = from_perms(name, perms, uid)
            g["for"] = uid
            mgr.groups[old or _new_id(mgr, name)] = g
    mgr.studio_access = {}
    return True


# ---------------- what a login can do ----------------
def groups_of(mgr, uid: str | None) -> list[str]:
    return [gid for gid, g in mgr.groups.items() if uid and uid in g["members"]]


def _pending(mgr) -> None:
    if mgr.studio_access:
        migrate(mgr)
        mgr._save()


def perms(mgr, user) -> set[str]:
    """The "area.level" permissions a login has (admins: all)."""
    from .studio_devices import ALL  # noqa: PLC0415
    if user is None:
        return set()
    if user.is_admin:
        return set(ALL)
    _pending(mgr)
    out: set[str] = set()
    for gid in groups_of(mgr, user.id):
        g = mgr.groups[gid]
        for k, r in g["rows"].items():
            if r["scope"] != "none":
                out |= {f"{AREA_OF[k]}.{lv}" for lv in r["can"]}
        for a, lvs in g["install"].items():
            out |= {f"{a}.{lv}" for lv in lvs}
    return out


def scope(mgr, user, kind: str, level: str = "view"):
    """Which items of a kind this login can do `level` with: None = all (including new ones), else a set."""
    if user is None:
        return set()
    if user.is_admin:
        return None
    _pending(mgr)
    out: set[str] = set()
    for gid in groups_of(mgr, user.id):
        r = mgr.groups[gid]["rows"][kind]
        if r["scope"] == "none" or level not in r["can"]:
            continue
        if r["scope"] == "all":
            return None
        out |= set(r["items"])
    return out


def own_folder(mgr, key: str) -> str | None:
    """A screensaver's own photo folder path (<library>/Screensavers/<name>), made or not."""
    from .const import OWN_FOLDERS  # noqa: PLC0415
    lib = mgr.photo_library
    if not lib or key == DEFAULT_KEY:
        return None
    name = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', " ", mgr.screen_label(key)).strip(" .")[:60] or key
    return f"{lib}/{OWN_FOLDERS}/{name}"


def covers(mgr, user, kind: str, item: str | None, level: str = "view") -> bool:
    s = scope(mgr, user, kind, level)
    if s is None:
        return True
    if item is None:
        return False
    if kind == "screensavers":
        return item in s and item != DEFAULT_KEY        # the Default: only with All
    if kind == "folders":
        if any(item == c or item.startswith(c + "/") for c in s):
            return True
        ss = scope(mgr, user, "screensavers", "view" if level == "view" else "save")
        keys = mgr.screen_keys() if ss is None else [k for k in ss if k in mgr.screen_keys()]
        return any((f := own_folder(mgr, k)) and (item == f or item.startswith(f + "/")) for k in keys)
    return item in s


def need(mgr, user, kind: str, item: str | None, level: str = "view") -> None:
    if not covers(mgr, user, kind, item, level):
        what = KINDS[kind][0].lower().rstrip("s")
        raise ValueError(f"That {what} isn't available for your login.")


def only(mgr, user, kind: str, items, level: str = "view") -> list:
    """The items (in order) this login can do `level` with."""
    return [x for x in items if covers(mgr, user, kind, x, level)]


def all_items(mgr, kind: str) -> list[tuple[str, str]]:
    """Every item of a kind: [(id, name)], for pickers."""
    if kind == "screensavers":
        return [(k, mgr.screen_label(k)) for k in mgr.screen_keys() if k != DEFAULT_KEY]
    if kind == "tablets":
        return [(t, r.get("name", t)) for t, r in mgr.tablets.items()]
    if kind == "templates":
        return sorted(((k, t["name"]) for k, t in mgr.templates.items()), key=lambda x: x[1].lower())
    if kind == "schedules":
        return [(k, s["name"]) for k, s in mgr.schedules.items()]
    if kind == "calendars":
        from .studio_manage import _name  # noqa: PLC0415
        cals = list(dict.fromkeys([*mgr.calendars, *mgr.hass.states.async_entity_ids("calendar")]))
        return sorted(((c, _name(mgr.hass, c)) for c in cals), key=lambda x: x[1].lower())
    if kind == "folders":
        return [(f, f) for f in mgr.folders]
    if kind == "groups":
        return sorted(((k, g["name"]) for k, g in mgr.groups.items()), key=lambda x: x[1].lower())
    return []


# ---------------- no climbing ----------------
def within(mgr, actor, g: dict) -> bool:
    """The group gives nothing the actor can't do themselves."""
    if actor.is_admin:
        return True
    if studio_only(mgr, actor.id):                   # 0.10.0b5: only the dashboards they have themselves
        have, d = dashboards_of(mgr, actor.id), g.get("dashboards") or {}
        if have is not None and d.get("scope") != "none" and (d.get("scope") == "all" or not set(d.get("items") or []) <= have):
            return False
    mine = perms(mgr, actor)
    for k, r in g["rows"].items():
        if r["scope"] == "none":
            continue
        for lv in r["can"]:
            s = scope(mgr, actor, k, lv)
            if s is None:
                continue
            if r["scope"] == "all" or not set(r["items"]) <= s:
                return False
    return all(f"{a}.{lv}" in mine for a, lvs in g["install"].items() for lv in lvs)


def _manage(mgr, actor, gid: str, level: str = "save") -> dict:
    g = mgr.groups.get(gid)
    if g is None:
        raise ValueError("That group is gone.")
    if not covers(mgr, actor, "groups", gid, level):
        raise ValueError("That group isn't available for your login.")
    if not within(mgr, actor, g):
        raise ValueError("That group gives more than you have, so you can't change it. Ask an admin.")
    return g


# ---------------- new things land in groups ----------------
def eligible(mgr, actor, kind: str) -> list[str]:
    """Groups a new item of this kind can be added to by this login: theirs (admins: any) covering Only these with
    New (admins: any Only these)."""
    out = []
    for gid, g in mgr.groups.items():
        r = g["rows"][kind]
        if r["scope"] != "some":
            continue
        if actor.is_admin or (actor.id in g["members"] and "new" in r["can"]):
            out.append(gid)
    return sorted(out, key=lambda x: mgr.groups[x]["name"].lower())


def check_new(mgr, actor, kind: str, gids) -> None:
    """Before making something: a login whose New comes from Only these must pick at least one of its groups
    (None = all eligible; only one eligible = that one)."""
    if actor is None or actor.is_admin or scope(mgr, actor, kind, "view") is None:
        return
    elig = eligible(mgr, actor, kind)
    picked = elig if gids is None else [g for g in gids if g in elig]
    if not picked and len(elig) != 1:
        raise ValueError("Pick at least one group for it, so you keep access.")


def automatic(mgr, kind: str) -> list[str]:
    """Groups that get every new item of this kind by themselves (All)."""
    return [g["name"] for g in mgr.groups.values() if g["rows"][kind]["scope"] == "all"]


def add_new(mgr, actor, kind: str, item: str, gids=None) -> list[str]:
    """After a login makes something: put it in the groups picked (default: every eligible one). A login whose
    New comes from Only these must keep access, so at least one group."""
    elig = eligible(mgr, actor, kind)
    picked = [g for g in (elig if gids is None else gids) if g in elig]
    if not actor.is_admin and scope(mgr, actor, kind, "view") is not None and not picked:
        if len(elig) == 1:
            picked = elig
        else:
            raise ValueError("Pick at least one group for it, so you keep access.")
    for gid in picked:
        items = mgr.groups[gid]["rows"][kind]["items"]
        if item not in items:
            items.append(item)
    if picked:
        mgr._save()
    return picked


def forget(mgr, kind: str, item: str) -> None:
    """Something was deleted: take it out of every group."""
    changed = False
    for g in mgr.groups.values():
        items = g["rows"][kind]["items"]
        if item in items:
            items.remove(item)
            changed = True
    if changed:
        mgr._save()


def renamed(mgr, kind: str, old: str, new: str) -> None:
    for g in mgr.groups.values():
        g["rows"][kind]["items"] = [new if x == old else x for x in g["rows"][kind]["items"]]
    mgr._save()


# ---------------- Management › Permission groups ----------------
def _row_out(mgr, kind: str, r: dict, names: dict) -> dict:
    items = [{"id": x, "name": names.get(x, x)} for x in r["items"]]
    return {"kind": kind, "label": KINDS[kind][0], "levels": list(KINDS[kind][2]), "scope": r["scope"],
            "can": r["can"], "items": items, "total": len(names)}


def group_out(mgr, actor, gid: str, people: dict) -> dict:
    g = mgr.groups[gid]
    names = {k: dict(all_items(mgr, k)) for k in KINDS}
    dash = dict(dashboards(mgr.hass))
    d = g.get("dashboards") or {"scope": "none", "items": []}
    return {"id": gid, "name": g["name"], "studio_only": g["studio_only"],
            "dashboards": {"scope": d["scope"], "total": len(dash),                       # 0.10.0b5
                           "items": [{"id": x, "name": dash.get(x, x)} for x in d["items"]]},
            "members": [{"id": u, "name": people.get(u, "(gone)")} for u in g["members"]],
            "rows": [_row_out(mgr, k, g["rows"][k], names[k]) for k in KINDS],
            "install": [{"area": a, "label": lab, "levels": list(lv), "can": g["install"].get(a, [])}
                        for a, (lab, lv) in INSTALL.items()],
            "editable": covers(mgr, actor, "groups", gid, "save") and within(mgr, actor, g),
            "deletable": covers(mgr, actor, "groups", gid, "delete") and within(mgr, actor, g)}


async def _people(mgr) -> dict:
    return {u.id: u.name or "(no name)" for u in await mgr.hass.auth.async_get_users()
            if not u.system_generated and u.is_active}


async def listing(mgr, actor, gid: str | None = None) -> dict:
    people = await _people(mgr)
    vis = [k for k in sorted(mgr.groups, key=lambda x: mgr.groups[x]["name"].lower())
           if covers(mgr, actor, "groups", k, "view")]
    cur = gid if gid in vis else (vis[0] if vis else None)
    mine = perms(mgr, actor)
    return {"groups": [{"id": k, "name": mgr.groups[k]["name"], "members": len(mgr.groups[k]["members"])} for k in vis],
            "group": group_out(mgr, actor, cur, people) if cur else None,
            "can_new": "groups.new" in mine, "admin": actor.is_admin,
            "pick": {k: [{"id": i, "name": n} for i, n in all_items(mgr, k)
                         if actor.is_admin or any(covers(mgr, actor, k, i, lv) for lv in KINDS[k][2])]
                     for k in KINDS},
            "pick_dashboards": [{"id": p, "name": n} for p, n in dashboards(mgr.hass)
                                if actor.is_admin or not studio_only(mgr, actor.id)
                                or (h := dashboards_of(mgr, actor.id)) is None or p in h],
            "people": [{"id": u, "name": n} for u, n in sorted(people.items(), key=lambda x: x[1].lower())
                       if u != actor.id and not _is_admin_id(mgr, u)],
            "mine": sorted(mine)}


_ADMINS: set[str] = set()


def _is_admin_id(mgr, uid: str) -> bool:
    return uid in _ADMINS


async def _refresh_admins(mgr) -> None:
    _ADMINS.clear()
    _ADMINS.update(u.id for u in await mgr.hass.auth.async_get_users() if u.is_admin)


async def api(mgr, actor, cmd: str, msg: dict) -> dict:
    """g_list, g_new, g_rename, g_copy, g_delete, g_save (the whole group), g_row (scope / a level / items), g_install,
    g_switch, g_member."""
    await _refresh_admins(mgr)
    data, gid = msg.get("data") or {}, msg.get("key") or ""
    mine = perms(mgr, actor)
    if "groups.view" not in mine:
        raise ValueError("Permission groups aren't available for your login.")
    note = None
    if cmd == "g_list":
        return await listing(mgr, actor, gid)
    if cmd == "g_new":
        if "groups.new" not in mine:
            raise ValueError("Making groups isn't available for your login.")
        name = re.sub(r"\s+", " ", str(data.get("name") or "")).strip()[:60]
        if not name:
            raise ValueError("Type a name for the group.")
        if any(g["name"].lower() == name.lower() for g in mgr.groups.values()):
            raise ValueError(f"There's already a group called {name}.")
        src = mgr.groups.get(data.get("copy_of") or "")
        g = blank_group(name) if src is None else {**copy.deepcopy(src), "name": name, "members": []}
        if src is not None:
            _manage(mgr, actor, data["copy_of"], "view")
        g = clean_group(g)
        if not within(mgr, actor, g):
            raise ValueError("You can only copy a group that gives no more than you have.")
        gid = _new_id(mgr, name)
        mgr.groups[gid] = g
        add_new(mgr, actor, "groups", gid, data.get("groups"))
        note = f"Made {name}."
    elif cmd == "g_rename":
        g = _manage(mgr, actor, gid)
        name = re.sub(r"\s+", " ", str(msg.get("value") or "")).strip()[:60]
        if not name:
            raise ValueError("Type a name for the group.")
        if any(k != gid and o["name"].lower() == name.lower() for k, o in mgr.groups.items()):
            raise ValueError(f"There's already a group called {name}.")
        g["name"] = name
    elif cmd == "g_delete":
        g = _manage(mgr, actor, gid, "delete")
        mgr.groups.pop(gid)
        forget(mgr, "groups", gid)
        note = f"Deleted {g['name']}. Its members lost what it gave them."
        gid = ""
    elif cmd in ("g_row", "g_install", "g_switch"):
        g = _manage(mgr, actor, gid)
        new = copy.deepcopy(g)
        if cmd == "g_row":
            kind = msg.get("field")
            if kind not in KINDS:
                raise ValueError("Unknown row.")
            r, offered = new["rows"][kind], KINDS[kind][2]
            if "scope" in data:
                if data["scope"] not in SCOPES:
                    raise ValueError("Pick None, Only these or All.")
                r["scope"] = data["scope"]
                if r["scope"] == "none":
                    r["can"] = []
                elif not r["can"]:
                    r["can"] = ["view"]
            if "level" in data:
                lv = data["level"]
                if lv not in offered or r["scope"] == "none":
                    raise ValueError("Unknown permission.")
                r["can"] = close_levels([*r["can"], lv], offered) if data.get("on") else open_levels(r["can"], lv, offered)
            if "items" in data:
                valid = dict(all_items(mgr, kind))
                r["items"] = [str(x) for x in dict.fromkeys(data["items"]) if str(x) in valid]
            if kind == "groups" and gid in r["items"]:
                raise ValueError("A group can't manage itself.")
        elif cmd == "g_install":
            a, lv = msg.get("field"), data.get("level")
            if a not in INSTALL or lv not in INSTALL[a][1]:
                raise ValueError("Unknown permission.")
            cur = new["install"].get(a, [])
            cur = close_levels([*cur, lv], INSTALL[a][1]) if data.get("on") else open_levels(cur, lv, INSTALL[a][1])
            new["install"].pop(a, None)
            if cur:
                new["install"][a] = cur
        else:
            f = msg.get("field")
            if f != "studio_only":
                raise ValueError("Unknown setting.")
            new[f] = bool(data.get("on"))
        new = clean_group(new)
        if not within(mgr, actor, new):
            raise ValueError("You can only give what you can do yourself.")
        mgr.groups[gid] = new
    elif cmd == "g_save":                             # 0.10.0b2: the whole group at once (Save on the page)
        g = _manage(mgr, actor, gid)
        name = re.sub(r"\s+", " ", str(data.get("name") or "")).strip()[:60]
        if not name:
            raise ValueError("Type a name for the group.")
        if any(k != gid and o["name"].lower() == name.lower() for k, o in mgr.groups.items()):
            raise ValueError(f"There's already a group called {name}.")
        new = copy.deepcopy(g)
        new["name"] = name
        for kind, r in (data.get("rows") or {}).items():
            if kind not in KINDS:
                raise ValueError("Unknown row.")
            sc = r.get("scope")
            if sc not in SCOPES:
                raise ValueError("Pick None, Only these or All.")
            offered = KINDS[kind][2]
            can = [] if sc == "none" else close_levels([x for x in r.get("can") or [] if x in offered], offered) or ["view"]
            valid = dict(all_items(mgr, kind))
            items = [str(x) for x in dict.fromkeys(r.get("items") or []) if str(x) in valid]
            if kind == "groups" and gid in items:
                raise ValueError("A group can't manage itself.")
            new["rows"][kind] = {"scope": sc, "items": items, "can": can}
        if "install" in data:
            new["install"] = {}
            for a, lvs in (data.get("install") or {}).items():
                if a not in INSTALL:
                    raise ValueError("Unknown permission.")
                cur = close_levels([x for x in lvs or [] if x in INSTALL[a][1]], INSTALL[a][1])
                if cur:
                    new["install"][a] = cur
        if "studio_only" in data:
            new["studio_only"] = bool(data["studio_only"])
        if "dashboards" in data:                       # 0.10.0b5: None / Only these / All of the non-admin dashboards
            d = data.get("dashboards") or {}
            if d.get("scope") not in SCOPES:
                raise ValueError("Pick None, Only these or All.")
            valid = dict(dashboards(mgr.hass))
            keep = set(new.get("dashboards", {}).get("items") or [])         # (ones gone for now stay listed)
            new["dashboards"] = {"scope": d["scope"],
                                 "items": [str(x) for x in dict.fromkeys(d.get("items") or []) if str(x) in valid or str(x) in keep]}
        if "members" in data:
            want = [str(u) for u in dict.fromkeys(data.get("members") or [])]
            for uid in set(want) ^ set(g["members"]):
                if uid == actor.id:
                    raise ValueError("You can't change your own groups.")
                if uid in want:
                    t = await mgr.hass.auth.async_get_user(uid)
                    if t is None or t.system_generated:
                        raise ValueError("That person is gone.")
                    if t.is_admin:
                        raise ValueError("Admins always have everything; they aren't put in groups.")
            new["members"] = want
        new = clean_group(new)
        if not within(mgr, actor, new):
            raise ValueError("You can only give what you can do yourself.")
        mgr.groups[gid] = new
        note = f"Saved {name}."
    elif cmd == "g_member":
        g = _manage(mgr, actor, gid)
        uid, on = str(data.get("user") or ""), bool(data.get("on"))
        if uid == actor.id:
            raise ValueError("You can't change your own groups.")
        target = await mgr.hass.auth.async_get_user(uid)
        if target is None or target.system_generated:
            raise ValueError("That person is gone.")
        if target.is_admin:
            raise ValueError("Admins always have everything; they aren't put in groups.")
        if on and uid not in g["members"]:
            g["members"].append(uid)
        elif not on and uid in g["members"]:
            g["members"].remove(uid)
    else:
        raise ValueError(f"Unknown command {cmd}")
    mgr._save()
    return {**await listing(mgr, actor, gid), **({"note": note} if note else {})}


# ---------------- Users (the person page) ----------------
def people_scope(mgr, actor) -> set[str] | None:
    """Who a login can see in Users: everyone with the Permission groups row at All (or admin), else the members
    of the groups they can see (and themselves)."""
    s = scope(mgr, actor, "groups", "view")
    if s is None:
        return None
    return {actor.id, *(u for gid in s if gid in mgr.groups for u in mgr.groups[gid]["members"])}


def what_they_can(mgr, uid: str) -> list[dict]:
    """The person page's read-only table: one row per group."""
    out = []
    for gid in groups_of(mgr, uid):
        g = mgr.groups[gid]
        covers_txt, can = [], {}
        for k, r in g["rows"].items():
            if r["scope"] == "none":
                continue
            n = len(r["items"])
            covers_txt.append(f"all {KINDS[k][0].lower()}" if r["scope"] == "all" else
                              f"{n} {KINDS[k][0].lower() if n != 1 else KINDS[k][0].lower().rstrip('s')}")
            can[k] = [lv.capitalize() for lv in r["can"]]
        out.append({"id": gid, "name": g["name"], "covers": " · ".join(covers_txt) or "nothing",
                    "can": can, "install": {a: [lv.capitalize() for lv in lvs] for a, lvs in g["install"].items()},
                    "studio_only": g["studio_only"]})
    return out


def studio_only(mgr, uid: str) -> bool:
    """Least restrictive wins: only if every group they're in is Studio only (and they're in one)."""
    gs = groups_of(mgr, uid)
    return bool(gs) and all(mgr.groups[g]["studio_only"] for g in gs)


def dashboards_of(mgr, uid: str) -> set[str] | None:
    """0.10.0b5: the dashboards a Studio only person keeps (all their groups together); None = all of them."""
    out: set[str] = set()
    for gid in groups_of(mgr, uid):
        d = mgr.groups[gid].get("dashboards") or {}
        if d.get("scope") == "all":
            return None
        if d.get("scope") == "some":
            out |= set(d.get("items") or [])
    return out


def locked(mgr, uid: str) -> bool:
    """0.10.0b5: Studio only with no dashboards: the Studio full screen, no sidebar or menu."""
    return studio_only(mgr, uid) and dashboards_of(mgr, uid) == set()


# 0.10.0b5: built-in dashboards' sidebar titles are translation keys; their names as Home Assistant shows them
BUILTIN_NAMES = {"lovelace": "Overview", "home": "Home", "map": "Map", "energy": "Energy", "logbook": "Logbook",
                 "history": "History", "todo": "To-do lists", "media-browser": "Media", "calendar": "Calendar",
                 "areas": "Areas", "light": "Lights", "climate": "Climate", "security": "Security"}


def dashboards(hass, exclude=("screensaver-studio",)) -> list[tuple[str, str]]:
    """Dashboards a regular (non-admin) login can have in the sidebar: (url path, name). Admin-only ones are left
    out (Home Assistant already blocks them for every non-admin)."""
    from homeassistant.components import frontend  # noqa: PLC0415
    out = []
    for path, p in hass.data.get(frontend.DATA_PANELS, {}).items():
        title = getattr(p, "sidebar_title", None)
        if not title or getattr(p, "require_admin", False) or path in exclude:
            continue
        name = BUILTIN_NAMES.get(path) or (title if " " in title or title[:1].isupper() else path.replace("-", " ").capitalize())
        out.append((path, name))
    return sorted(out, key=lambda x: x[1].lower())

