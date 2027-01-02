"""Screensaver Studio 0.9.12: make, rename, delete, export and import screensavers and templates.

Permissions: New makes a screensaver (from the Default, a copy, or a file) and imports templates; Save renames and
exports; Delete removes a screensaver (not the Default; its tablets go to the Default). A file's pictures come in
only with Catalog › New, and a template it brings only with Templates › New (otherwise the screensaver keeps the
look as its own / the pictures are left out, and the notes say so).
Adding or removing a screensaver reloads the integration (it makes or removes its device); the Studio's sessions
carry over the reload, and the page waits for it.
"""
from __future__ import annotations

from homeassistant.util import slugify

from . import transfer
from .const import DEFAULT_KEY, NOT_FOLLOWED, OPT_SCREENSAVERS, SETTING_NAMES


def _need(can: set, p: str) -> None:
    if p not in can:
        raise ValueError("That isn't available for your login.")


def _key(mgr, key) -> str:
    if key not in mgr.screen_keys():
        raise ValueError("That screensaver is gone.")
    return key


def _free_name(mgr, name: str) -> str:
    taken = {n.lower() for n in mgr.screensavers.values()} | {"default"}
    base, n, out = name, 2, name
    while out.lower() in taken or slugify(out) in mgr.screensavers:
        out = f"{base} ({n})"
        n += 1
    return out


def _add(mgr, name: str, own: dict) -> str:
    """Make the screensaver (its settings first, then the option that makes its device: a reload)."""
    name, slug = mgr.check_new_name(name)
    mgr.screens[slug] = own
    mgr._save()
    opts = dict(mgr.entry.options)
    opts[OPT_SCREENSAVERS] = {**mgr.screensavers, slug: name}
    mgr.hass.config_entries.async_update_entry(mgr.entry, options=opts)
    return slug


def _parse_ss(text: str) -> dict:
    try:
        return transfer.parse_screensaver(text or "")
    except transfer.TransferError as err:
        raise ValueError(str(err)) from None


def _parse_tpl(text: str) -> dict:
    try:
        return transfer.parse(text or "")
    except transfer.TransferError as err:
        raise ValueError(str(err)) from None


async def api(mgr, can: set, cmd: str, msg: dict, user=None) -> dict:
    from . import access  # noqa: PLC0415
    data = msg.get("data") or {}

    def mine(key, level="view"):                      # 0.10.0: only what the login's groups cover
        key = _key(mgr, key)
        if user is not None:
            access.need(mgr, user, "screensavers", key, level)
        return key
    if cmd == "ss_new":                              # {name, from: "default" | <key> | "file", text}
        _need(can, "screensavers.new")
        src = data.get("from") or "default"
        if src == "file":
            parsed = _parse_ss(data.get("text"))
            notes = []
            if "catalog.new" not in can and (parsed.get("images") or parsed.get("logo")):
                parsed["images"], parsed["logo"] = {}, None
                notes.append("Its pictures were left out (adding pictures to the Catalog isn't available for your "
                             "login).")
            if "templates.new" not in can and parsed.get("template"):
                parsed["template"] = None
            access.check_new(mgr, user, "screensavers", data.get("groups"))
            name = _free_name(mgr, (data.get("name") or "").strip() or parsed.get("name") or "Imported")
            name, slug = mgr.check_new_name(name)
            mgr.screens[slug] = {}
            notes += await mgr.async_import_screensaver(parsed, slug, into_editor=False)
            if user is not None:                           # before the options change (it reloads right away)
                access.add_new(mgr, user, "screensavers", slug, data.get("groups"))
            opts = dict(mgr.entry.options)
            opts[OPT_SCREENSAVERS] = {**mgr.screensavers, slug: name}
            mgr.hass.config_entries.async_update_entry(mgr.entry, options=opts)
            return {"key": slug, "name": name, "notes": notes}
        own: dict = {}
        if src != DEFAULT_KEY:
            src = mine(src)
            s, base = mgr.effective(src), mgr.effective(DEFAULT_KEY)
            own = {f: s[f] for f in SETTING_NAMES if f not in NOT_FOLLOWED and s.get(f) != base.get(f)}
        access.check_new(mgr, user, "screensavers", data.get("groups"))   # before making it (nothing left behind)
        _n, slug = mgr.check_new_name(data.get("name") or "")
        if user is not None:                               # before the options change (it reloads right away)
            access.add_new(mgr, user, "screensavers", slug, data.get("groups"))
        try:
            slug = _add(mgr, data.get("name") or "", own)
        except Exception:
            access.forget(mgr, "screensavers", slug)
            raise
        return {"key": slug, "name": mgr.screensavers.get(slug, data.get("name")), "notes": []}
    if cmd == "ss_rename":
        _need(can, "screensavers.save")
        old, new = mgr.rename_screensaver(mine(msg.get("key"), "save"), data.get("name") or "")
        return {"key": msg.get("key"), "note": f"Renamed {old} to {new}. Its devices keep it."}
    if cmd == "ss_delete":
        _need(can, "screensavers.delete")
        key = mine(msg.get("key"), "delete")
        if key == DEFAULT_KEY:
            raise ValueError("The Default can't be deleted.")
        access.forget(mgr, "screensavers", key)
        name = mgr.screen_label(key)
        moved = [r.get("name", t) for t, r in mgr.tablets.items() if r.get("screensaver") == key]
        opts = dict(mgr.entry.options)
        opts[OPT_SCREENSAVERS] = {k: v for k, v in mgr.screensavers.items() if k != key}
        mgr.remove_screensaver_data(key)
        mgr.hass.config_entries.async_update_entry(mgr.entry, options=opts)
        return {"key": DEFAULT_KEY, "note": f"Deleted {name}." + (
            f" {len(moved)} device{'s' if len(moved) != 1 else ''} now show the Default." if moved else "")}
    if cmd == "ss_bump":                             # 0.9.17: ⋯ › Refresh its screens / Next photo
        _need(can, "screensavers.save")
        key, what = mine(msg.get("key"), "save"), data.get("what")
        if what not in ("reload", "next"):
            raise ValueError("Unknown action.")
        mgr.bump(key, what)
        name = mgr.screen_label(key)
        return {"key": key, "note": f"Refreshing the screens showing {name}." if what == "reload" else
                f"Next photo on the screens showing {name}."}
    if cmd == "ss_own_folder":                       # 0.9.17: <library>/Screensavers/<name>
        _need(can, "screensavers.save")
        key = mine(msg.get("key"), "save")
        folder = await mgr.async_own_folder(key)
        return {"key": key, "folder": folder, "folders": list(mgr.folders)[:200],
                "note": f"Made the folder {folder}. Upload photos to it with the buttons below."}
    if cmd == "ss_export":
        _need(can, "screensavers.save")
        out = await mgr.async_export_screensaver(mine(msg.get("key")))
        return {"file": transfer.screensaver_file_name(out.get("name", "")), "text": transfer.to_file(out)}
    if cmd == "t_export":                            # key = template id, or "all"
        _need(can, "templates.save")
        tid = msg.get("key")
        if tid != "all" and tid not in mgr.templates:
            raise ValueError("That template is gone.")
        ids = list(mgr.templates) if tid == "all" else [tid]
        if user is not None:
            ids = access.only(mgr, user, "templates", ids)
            if not ids:
                raise ValueError("That template isn't available for your login.")
        out = await mgr.async_export(mgr.export_items(None if tid == "all" and user is None else ids))
        return {"file": transfer.file_name([t["name"] for t in out["templates"]]), "text": transfer.to_file(out)}
    if cmd == "t_import":                            # data.text; data.pick = [indexes] (asked when several)
        _need(can, "templates.new")
        parsed = _parse_tpl(data.get("text"))
        names = [t["name"] for t in parsed["templates"]]
        pick = data.get("pick")
        if len(names) > 1 and pick is None:
            return {"choose": names}
        notes = []
        if "catalog.new" not in can and parsed.get("images"):
            parsed["images"] = {}
            notes.append("Its pictures were left out (adding pictures to the Catalog isn't available for your login).")
        added = await mgr.async_import(parsed, [int(i) for i in pick] if pick is not None else None)
        ids = [next((k for k, t in mgr.templates.items() if t["name"] == n), None) for n in added]
        if user is not None:
            for i in ids:
                if i:
                    access.add_new(mgr, user, "templates", i, data.get("groups"))
        return {"added": added, "ids": [i for i in ids if i], "notes": notes}
    raise ValueError(f"Unknown command {cmd}")
