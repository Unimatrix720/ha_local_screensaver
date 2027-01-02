"""0.9.17 / 0.9.19: one photo copy size (long side), upload masters (no re-encode when it fits, hidden data removed, originals kept
on request), photo upkeep in Management › Photos, a screensaver's own folder, Refresh / Next photo from ⋯, the
missing-folder warning, device photo size, the cache out of backups and the old-dashboard notice."""
import io
import os

from PIL import Image

from tests.test_090_studio import A, api
from tests.test_screensaver import _rescanned, _setup, media  # noqa: F401


def _jpeg(size, exif_gps=True) -> bytes:
    im = Image.new("RGB", size, (120, 40, 200))
    ex = Image.Exif()
    ex[0x010F] = "Canon"                                   # Make
    if exif_gps:
        ex[0x8825] = {2: (40.0, 18.0, 0.0)}               # GPS
    out = io.BytesIO()
    im.save(out, "JPEG", quality=90, exif=ex.tobytes())
    return out.getvalue()


async def test_0919_one_copy_long_side(hass, media):
    """0.9.19: one copy per photo, its long side at most the Photo size, portrait or landscape, shape kept."""
    entry = await _setup(hass, {"calendars": [], "screensavers": {"lobby": "Lobby"}})
    mgr = entry.runtime_data
    Image.new("RGB", (4000, 6000), (9, 9, 9)).save(media / "Wallpapers" / "tall.jpg")
    mgr.set("lobby", "photo_folder", "Wallpapers")
    await hass.async_block_till_done()
    mgr.screen_sizes["open:fire"] = {"w": 1280, "h": 800, "dpr": 1}             # screen sizes don't matter any more
    mgr.start_rescan()
    await _rescanned(hass, entry)
    idx = mgr.index["Wallpapers"]
    assert set(idx) == {"big.jpg", "sub/small.png", "tall.jpg"} and not any("more" in e for e in idx.values())
    with Image.open(mgr.photo_path("Wallpapers", "tall.jpg")) as im:
        assert im.size == (2560, 3840)                                         # portrait: 3840 tall
    with Image.open(mgr.photo_path("Wallpapers", "big.jpg")) as im:
        assert im.size == (3840, 2880)
    assert open(mgr.photo_path("Wallpapers", "sub/small.png"), "rb").read() == (media / "Wallpapers/sub/small.png").read_bytes()
    assert mgr.cache_dir == hass.config.path(".cache", "ha_local_screensaver")   # not in backups
    # 0.9.17 leftovers ("more" sizes) go on the next rescan
    ent = idx["big.jpg"]
    extra = os.path.join(mgr.cache_dir, "old_2560.jpg")
    open(extra, "wb").write(b"x")
    mgr.index["Wallpapers"]["big.jpg"] = {**ent, "key": "stale", "more": {"2560": {"key": "k", "file": "old_2560.jpg"}}}
    mgr.start_rescan()
    await _rescanned(hass, entry)
    assert not os.path.exists(extra) and "more" not in mgr.index["Wallpapers"]["big.jpg"]


async def test_0917_upload_master(hass, media):
    entry = await _setup(hass, {"calendars": [], "screensavers": {"lobby": "Lobby"}})
    mgr = entry.runtime_data
    from pathlib import Path
    folder = mgr.catalog_folder("Wallpapers")
    base = Path(mgr._folder_path(folder))
    # fits 4K, upright: kept byte for byte apart from the hidden data
    blob = _jpeg((3000, 2000))
    name = await mgr.async_add_photo("Rose.jpg", blob, folder)
    path = base / name
    data = path.read_bytes()
    assert name == "Rose.jpg" and len(data) < len(blob)
    with Image.open(path) as im:
        assert im.size == (3000, 2000) and not im.getexif()                 # no camera / GPS data
        assert im.tobytes() == Image.open(io.BytesIO(blob)).tobytes()       # same picture, not re-encoded
    # bigger than 4K: shrunk once, shape kept (a tall 4000x6000 photo)
    png = io.BytesIO()
    Image.new("RGB", (4000, 6000), (1, 2, 3)).save(png, "PNG")
    name = await mgr.async_add_photo("Tall.png", png.getvalue(), folder)
    with Image.open(base / name) as im:
        assert name == "Tall.jpg" and im.size == (2560, 3840) and im.format == "JPEG"
    # 8K upload size and Keep the originals
    mgr.install.update(upload_size="8K", keep_originals=True)
    name = await mgr.async_add_photo("Wide.jpg", _jpeg((9000, 3000)), folder)
    with Image.open(base / name) as im:
        assert im.size == (7680, 2560)
    assert (base / ".originals" / "Wide.jpg").is_file()
    await _rescanned(hass, entry)
    assert not any(r.startswith(".originals") for r in mgr.index.get(folder, {}))   # never on screens


async def test_0917_manage_photo_upkeep(hass, media):
    entry = await _setup(hass, {"calendars": [], "screensavers": {"lobby": "Lobby"}})
    mgr = entry.runtime_data
    mgr.set("lobby", "photo_folder", "Wallpapers")
    await hass.async_block_till_done()
    await _rescanned(hass, entry)
    r = await api(hass, A, cmd="m_list")
    P = r["photos"]
    assert P["nightly"] is True and P["nightly_time"] == "03:00" and P["upload_size"] == "4K"
    assert P["upload_sizes"] == ["4K", "8K", "Full size"] and P["keep_originals"] is False
    assert P["size"] == "4K" and P["sizes"] == ["1080p", "1440p", "4K"] and P["storage"]["cloud_limit"] == 5 * 1024 ** 3
    r = await api(hass, A, cmd="m_set", key="photos", field="nightly_time", value="02:30")
    assert mgr.install["nightly_rescan_time"] == "02:30"
    await api(hass, A, cmd="m_set", key="photos", field="nightly", value=False)
    assert mgr.install["nightly_rescan"] is False
    r = await api(hass, A, cmd="m_set", key="photos", field="upload_size", value="8K")
    assert mgr.install["upload_size"] == "8K" and "8K" in r["note"]
    await api(hass, A, cmd="m_set", key="photos", field="keep_originals", value=True)
    assert mgr.install["keep_originals"] is True
    r = await api(hass, A, cmd="m_set", key="photos", field="size", value="1440p")
    await hass.async_block_till_done()
    assert mgr.photo_size == "1440p" and "1440p" in r["note"]
    r = await api(hass, A, cmd="m_act", key="photos", value="rescan")
    assert "Rescanning" in r["note"]
    await _rescanned(hass, entry)
    r = await api(hass, A, cmd="m_act", key="photos", value="rebuild")
    await _rescanned(hass, entry)
    assert any(c["folder"] == "Wallpapers" and c["photos"] == 2 for c in (await api(hass, A, cmd="m_list"))["photos"]["counts"])


async def test_0917_own_folder_bump_and_missing(hass, media):
    entry = await _setup(hass, {"calendars": [], "screensavers": {"lobby": "Front Lobby"}})
    mgr = entry.runtime_data
    lib = mgr.photo_library
    r = await api(hass, A, cmd="ss_own_folder", key="lobby")
    assert r["folder"] == f"{lib}/Screensavers/Front Lobby" and r["folder"] in mgr.folders
    assert os.path.isdir(os.path.join(mgr._media_root(), r["folder"]))
    assert f"{lib}/Screensavers" not in mgr.folders                          # the parent isn't a choice
    # own folders stay out of the library's own rotation
    Image.new("RGB", (100, 80)).save(os.path.join(mgr._media_root(), r["folder"], "a.jpg"))
    assert not any("Screensavers/" in p for p in mgr._list_photos(lib) or [])
    assert mgr._list_photos(r["folder"]) == ["a.jpg"]
    # ⋯ › Refresh its screens / Next photo
    before = dict(mgr.counters.get("lobby", {"reload": 0, "next": 0}))
    await api(hass, A, cmd="ss_bump", key="lobby", data={"what": "reload"})
    await api(hass, A, cmd="ss_bump", key="lobby", data={"what": "next"})
    assert mgr.counters["lobby"]["reload"] == before["reload"] + 1 and mgr.counters["lobby"]["next"] == before["next"] + 1
    # Screen › Photos: the folder is gone
    o = await api(hass, A, cmd="open", key="lobby")
    await api(hass, A, cmd="set", token=o["token"], field="photo_folder", value="Gone Folder")
    st = await api(hass, A, cmd="state", token=o["token"])
    assert st["folder_missing"] == "Gone Folder" and st["own_folder"] is False
    await api(hass, A, cmd="set", token=o["token"], field="photo_folder", value=r["folder"])
    st = await api(hass, A, cmd="state", token=o["token"])
    assert st["folder_missing"] is None and st["own_folder"] is True


async def test_0917_dashboard_retiring_notice(hass, media):
    from homeassistant.helpers import issue_registry as ir
    from custom_components.ha_local_screensaver import dashboard
    entry = await _setup(hass, {"calendars": [], "screensavers": {}})
    mgr = entry.runtime_data
    mgr.dash["sidebar"] = True
    dashboard.async_apply(hass, mgr)
    assert ir.async_get(hass).async_get_issue("ha_local_screensaver", "dashboard_retiring")
    mgr.dash["sidebar"] = False
    dashboard.async_apply(hass, mgr)
    assert not ir.async_get(hass).async_get_issue("ha_local_screensaver", "dashboard_retiring")


async def test_0920_starter_folders(hass, media):
    """0.9.20: the default library gets General, Seasonal/<season> and Screensavers once; loose photos move into
    General; the Default moves from the top folder to General; a deleted folder isn't made again."""
    import shutil
    lib = media / "Screensaver"
    lib.mkdir()
    Image.new("RGB", (400, 300)).save(lib / "beach.jpg")                      # an existing install's loose photo
    (lib / "Holiday").mkdir()
    Image.new("RGB", (400, 300)).save(lib / "Holiday" / "tree.jpg")
    entry = await _setup(hass, {"calendars": [], "screensavers": {"lobby": "Lobby"}})
    mgr = entry.runtime_data
    for sub in ("General", "Seasonal/Winter", "Seasonal/Spring", "Seasonal/Summer", "Seasonal/Fall", "Screensavers"):
        assert (lib / sub).is_dir()
    assert (lib / "General" / "beach.jpg").is_file() and not (lib / "beach.jpg").exists()
    assert (lib / "Holiday" / "tree.jpg").is_file()                            # subfolders stay put
    assert mgr.get("default", "photo_folder") == "Screensaver/General" and mgr.install["starter_folders"]
    # a folder deleted later isn't made again
    shutil.rmtree(lib / "Seasonal" / "Fall")
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert not (lib / "Seasonal" / "Fall").exists()


async def test_0920_folders_and_users(hass, media):
    """0.9.20: Management › Photos lists each folder with the screensavers showing it (board photo fallback too)."""
    entry = await _setup(hass, {"calendars": [], "screensavers": {"lobby": "Lobby", "hall": "Hall", "cedar": "Cedar"}})
    mgr = entry.runtime_data
    mgr.set("lobby", "photo_folder", "Wallpapers")
    mgr.set("hall", "photo_folder", "Wallpapers")
    mgr.set("hall", "background", "Message board")                             # no message = photos
    mgr.set("cedar", "background", "Message board")
    mgr.set("cedar", "board_empty", "Color")                                   # never shows photos
    await hass.async_block_till_done()
    await _rescanned(hass, entry)
    rows = {c["folder"]: c for c in (await api(hass, A, cmd="m_list"))["photos"]["counts"]}
    assert rows["Wallpapers"]["used_by"] == ["Lobby", "Hall"] and rows["Wallpapers"]["photos"] == 2
    assert rows["Screensaver/General"]["used_by"] == ["Default"]
    assert rows["Screensaver/Seasonal/Winter"]["used_by"] == []
