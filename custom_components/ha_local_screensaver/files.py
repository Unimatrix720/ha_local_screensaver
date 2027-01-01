"""Manage Catalog and Trash (0.6.6).

The normal Catalog (from the preview pages) uploads and uses pictures; it can't delete. The Manage Catalog is opened
from the Management tab with a one-use link (made when Open manage catalog is pressed, valid 5 minutes, used up when
opened): there pictures and photos can be deleted, and a delete moves them to Trash first.

Rules: the headers and footers that come with the integration can't be deleted; headers, footers and logos a
screensaver or template uses can't be deleted; photos in a folder a screensaver shows only with "Allow deleting photos
from folders a screensaver uses" ticked. Trash: headers/footers and logos go to /media/.screensaver_trash, photos to a
hidden .screensaver_trash folder inside their own photo folder (on a NAS it stays on the share, so it's a quick move).
Anything in Trash longer than Trash keep days (30) is deleted for good.
"""
from __future__ import annotations

import os
import secrets
import shutil
import time
import uuid

from homeassistant.helpers.event import async_call_later
from homeassistant.util import dt as dt_util

from .const import IMAGES_FOLDER, LOGO_FOLDER

TRASH_DIR = ".screensaver_trash"
LINK_SECONDS = 300            # the Manage catalog link must be opened within 5 minutes
SESSION_IDLE = 600            # an open Manage catalog page keeps working while it's in use (pings every minute)
PAGE = "/ha_local_screensaver/"


# ---------------- the one-use link ----------------
def new_link(mgr) -> str:
    mgr.manage_link = {"token": secrets.token_urlsafe(24), "until": time.monotonic() + LINK_SECONDS,
                       "until_utc": (dt_util.utcnow().timestamp() + LINK_SECONDS)}
    async_call_later(mgr.hass, LINK_SECONDS + 1, lambda _now: mgr._notify_manage())   # the dashboard drops it
    return link(mgr) or ""


def link(mgr) -> str | None:
    """The Manage catalog link while it can still be opened, else None."""
    lk = mgr.manage_link
    if not lk.get("token") or time.monotonic() > lk.get("until", 0):
        return None
    return f"{PAGE}?manage={lk['token']}&catalog=headers"


def claim(mgr, token: str) -> str | None:
    """Open the link: it's used up, and the page gets its own session (not in the address, so a bookmark or a
    forwarded link doesn't work)."""
    lk = mgr.manage_link
    if not token or not lk.get("token") or time.monotonic() > lk.get("until", 0) \
            or not secrets.compare_digest(token, lk["token"]):
        return None
    mgr.manage_link = {}
    sess = secrets.token_urlsafe(24)
    mgr.manage_sessions[sess] = time.monotonic()
    mgr._notify_manage()
    return sess


def session_ok(mgr, sess: str | None) -> bool:
    now = time.monotonic()
    for s, seen in list(mgr.manage_sessions.items()):
        if now - seen > SESSION_IDLE:
            mgr.manage_sessions.pop(s, None)
    if not sess:
        return False
    for s in mgr.manage_sessions:
        if secrets.compare_digest(s, sess):
            mgr.manage_sessions[s] = now
            return True
    return False


# ---------------- what's in use ----------------
def _looks(mgr) -> list[tuple[str, dict]]:
    out = [(mgr.screen_label(k), mgr.default if k == "default" else mgr.screens.get(k, {})) for k in mgr.screen_keys()]
    out += [(f"template {t.get('name', '')}", t) for t in mgr.templates.values()]
    return out


def image_users(mgr) -> dict[str, list[str]]:
    users: dict[str, list[str]] = {}
    for label, look in _looks(mgr):
        for f in {look.get("header_file"), look.get("footer_file")} - {None, ""}:
            users.setdefault(f, []).append(label)
    return users


def logo_users(mgr) -> dict[str, list[str]]:
    users: dict[str, list[str]] = {}
    for label, look in _looks(mgr):
        if look.get("logo_file"):
            users.setdefault(look["logo_file"], []).append(label)
    return users


def folder_users(mgr, folder: str) -> list[str]:
    """Screensavers whose photo rotation includes this folder (its own folder, or a folder above it)."""
    return [mgr.screen_label(k) for k in mgr.screen_keys()
            if (f := mgr.get(k, "photo_folder")) and (folder == f or folder.startswith(f + "/"))]


# ---------------- Trash ----------------
def _trash_root(mgr) -> str | None:
    root = mgr._media_root()
    return os.path.join(root, TRASH_DIR) if root else None


def _free_name(dir_: str, name: str) -> str:
    stem, ext = os.path.splitext(name)
    final, n = name, 2
    while os.path.exists(os.path.join(dir_, final)):
        final, n = f"{stem} ({n}){ext}", n + 1
    return final


def _record(kind: str, name: str, folder: str, src: str, trash: str) -> dict:
    return {"id": uuid.uuid4().hex[:12], "kind": kind, "name": name, "folder": folder, "src": src, "trash": trash,
            "at": dt_util.utcnow().isoformat()}


async def async_delete(mgr, kind: str, names: list[str], folder: str = "", allow_in_use: bool = False) -> dict:
    """Move pictures (kind image|logo) or photos (kind photo, in folder) to Trash. Returns {moved, skipped}."""
    names = [n for n in dict.fromkeys(names or []) if isinstance(n, str) and n]
    moved: list[str] = []
    skipped: list[str] = []
    jobs: list[tuple[str, str, dict]] = []                       # (from, to, record)
    root = mgr._media_root()
    troot = _trash_root(mgr)
    if not root or not troot:
        raise ValueError("The media folder can't be reached.")
    if kind in ("image", "logo"):
        files = mgr.image_files if kind == "image" else mgr.logo_files
        users = image_users(mgr) if kind == "image" else logo_users(mgr)
        sub = IMAGES_FOLDER if kind == "image" else LOGO_FOLDER
        for n in names:
            if n not in files or "/" in n or "\\" in n:
                skipped.append(f"{n} (not found)")
            elif kind == "image" and n in mgr.starter_image_names:
                skipped.append(f"{n} (comes with the integration)")
            elif n in users:
                skipped.append(f"{n} (used by {', '.join(users[n])})")
            else:
                src = os.path.join(root, sub, n)
                rec = _record(kind, n, "", src, "")
                rec["trash"] = os.path.join(troot, "images" if kind == "image" else "logos", f"{rec['id']}__{n}")
                jobs.append((src, rec["trash"], rec))
    elif kind == "photo":
        folder = mgr.catalog_folder(folder)
        base = mgr._folder_path(folder)
        if not base:
            raise ValueError("That photo folder can't be reached.")
        in_use = folder_users(mgr, folder)
        if in_use and not allow_in_use:
            raise ValueError(f"{folder} is in {', '.join(in_use)}'s photo rotation. Tick “Allow deleting photos "
                             "from folders a screensaver uses” to delete from it.")
        real = os.path.realpath(base)
        for rel in names:
            path = os.path.realpath(os.path.join(base, rel))
            if rel not in mgr.index.get(folder, {}) or os.path.commonpath([path, real]) != real:
                skipped.append(f"{rel} (not found)")
                continue
            rec = _record("photo", rel, folder, path, "")
            rec["trash"] = os.path.join(base, TRASH_DIR, f"{rec['id']}__{os.path.basename(rel)}")
            jobs.append((path, rec["trash"], rec))
    else:
        raise ValueError("Pick headers and footers, logos or photos.")

    def run() -> list[dict]:
        done = []
        for src, dst, rec in jobs:
            try:
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                shutil.move(src, dst)
                done.append(rec)
            except OSError as err:
                skipped.append(f"{rec['name']} ({err.strerror or 'couldn’t move it'})")
        return done
    done = await mgr.hass.async_add_executor_job(run)
    for rec in done:
        mgr.trash.append(rec)
        moved.append(rec["name"])
        if kind == "image":
            mgr.image_files = [f for f in mgr.image_files if f != rec["name"]]
        elif kind == "logo":
            mgr.logo_files = [f for f in mgr.logo_files if f != rec["name"]]
        else:
            mgr.index.get(folder, {}).pop(rec["name"], None)
    if done:
        mgr._save()
        if kind == "photo":
            mgr.start_rescan([folder])
        mgr._notify_all()
    return {"moved": moved, "skipped": skipped}


async def async_restore(mgr, ids: list[str]) -> dict:
    """Put Trash items back where they were (a taken name gets " (2)")."""
    want = set(ids or [])
    recs = [r for r in mgr.trash if r["id"] in want]

    def run() -> list[tuple[dict, str]]:
        out = []
        for r in recs:
            dir_ = os.path.dirname(r["src"])
            try:
                os.makedirs(dir_, exist_ok=True)
                final = _free_name(dir_, os.path.basename(r["src"]))
                shutil.move(r["trash"], os.path.join(dir_, final))
                out.append((r, final))
            except OSError:
                continue
        return out
    done = await mgr.hass.async_add_executor_job(run)
    folders = set()
    for r, final in done:
        mgr.trash.remove(r)
        if r["kind"] == "image":
            mgr.image_files = sorted({*mgr.image_files, final}, key=str.lower)
        elif r["kind"] == "logo":
            mgr.logo_files = sorted({*mgr.logo_files, final}, key=str.lower)
        else:
            folders.add(r["folder"])
    if done:
        mgr._save()
        if folders:
            mgr.start_rescan(sorted(folders))
        mgr._notify_all()
    return {"restored": [r["name"] for r, _f in done], "failed": len(recs) - len(done)}


async def async_purge(mgr, ids: list[str] | None = None, older_than_days: int | None = None) -> int:
    """Delete Trash items for good: the ones given, all of them (ids None), or the ones older than N days."""
    now = dt_util.utcnow()
    if older_than_days is not None:
        recs = [r for r in mgr.trash if (now - dt_util.parse_datetime(r["at"])).days >= older_than_days]
    elif ids is None:
        recs = list(mgr.trash)
    else:
        want = set(ids)
        recs = [r for r in mgr.trash if r["id"] in want]

    def run() -> None:
        for r in recs:
            try:
                os.remove(r["trash"])
            except FileNotFoundError:
                pass
            except OSError:
                continue
            thumb = os.path.join(mgr.cache_dir, f"thumb_trash_{r['id']}.jpg")
            if os.path.isfile(thumb):
                os.remove(thumb)
    if recs:
        await mgr.hass.async_add_executor_job(run)
        ids_gone = {r["id"] for r in recs}
        mgr.trash = [r for r in mgr.trash if r["id"] not in ids_gone]
        mgr._save()
        mgr._notify_all()
    return len(recs)


def trash_list(mgr) -> list[dict]:
    keep = int(mgr.install.get("trash_keep_days", 30))
    now = dt_util.utcnow()
    out = []
    for r in sorted(mgr.trash, key=lambda x: x["at"], reverse=True):
        age = (now - dt_util.parse_datetime(r["at"])).days
        where = {"image": "Headers & footers", "logo": "Logos"}.get(r["kind"], f"Photos · {r['folder']}")
        out.append({"id": r["id"], "kind": r["kind"], "name": os.path.basename(r["name"]), "from": where,
                    "days": age, "left": max(0, keep - age)})
    return out


def trash_file(mgr, tid: str) -> str | None:
    """A Trash item's picture for the Manage catalog (photos as a small thumbnail)."""
    rec = next((r for r in mgr.trash if r["id"] == tid), None)
    if not rec or not os.path.isfile(rec["trash"]):
        return None
    if rec["kind"] != "photo":
        return rec["trash"]
    thumb = os.path.join(mgr.cache_dir, f"thumb_trash_{tid}.jpg")
    if not os.path.isfile(thumb):
        from PIL import Image                                 # noqa: PLC0415
        try:
            os.makedirs(mgr.cache_dir, exist_ok=True)
            with Image.open(rec["trash"]) as im:
                im.thumbnail((480, 480))
                im.convert("RGB").save(thumb + ".tmp", "JPEG", quality=80)
            os.replace(thumb + ".tmp", thumb)
        except Exception:  # noqa: BLE001
            return rec["trash"]
    return thumb


# ---------------- 0.9.12 Studio Catalog: .zip export / import ----------------
MAX_ZIP_FILES = 200
PICTURE_EXT = (".png", ".svg", ".jpg", ".jpeg", ".webp", ".gif")


async def async_zip(mgr, kind: str, names: list[str]) -> bytes:
    """Headers / footers (kind image) or logos, as one .zip."""
    import io  # noqa: PLC0415
    import zipfile  # noqa: PLC0415
    if kind not in ("image", "logo"):
        raise ValueError("Pick headers and footers, or logos.")
    paths = [(n, p) for n in dict.fromkeys(names) if (p := mgr.catalog_file(kind, n))]
    if not paths:
        raise ValueError("Pick pictures first.")

    def build() -> bytes:
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            for name, path in paths:
                z.write(path, name)
        return buf.getvalue()
    return await mgr.hass.async_add_executor_job(build)


async def async_unzip(mgr, kind: str, blob: bytes) -> dict:
    """Pictures from a .zip into the Catalog (kind header: headers and footers; logo: logos). Each is checked like an
    upload; a name that's taken gets " (2)". Folders inside the .zip are ignored (just the file names)."""
    import io  # noqa: PLC0415
    import zipfile  # noqa: PLC0415
    from .transfer import MAX_IMAGE  # noqa: PLC0415

    def read() -> list[tuple[str, bytes]]:
        try:
            z = zipfile.ZipFile(io.BytesIO(blob))
        except zipfile.BadZipFile:
            raise ValueError("That isn't a .zip file that can be read.") from None
        out = []
        for info in z.infolist()[: MAX_ZIP_FILES * 2]:
            name = os.path.basename(info.filename)
            if info.is_dir() or not name or name.startswith(".") or not name.lower().endswith(PICTURE_EXT):
                continue
            if info.file_size > MAX_IMAGE:
                continue
            out.append((name, z.read(info)))
            if len(out) >= MAX_ZIP_FILES:
                break
        return out
    items = await mgr.hass.async_add_executor_job(read)
    if not items:
        raise ValueError("No pictures in that .zip (PNG, SVG, JPG, WebP or GIF).")
    added, failed = [], []
    for name, data in items:
        try:
            added.append(await mgr.async_upload(kind, name, data))
        except ValueError as err:
            failed.append(f"{name}: {err}")
    return {"added": added, "failed": failed}
