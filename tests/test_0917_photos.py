"""0.9.17: per-screen photo copies, upload masters (no re-encode when it fits, hidden data removed, originals kept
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


async def test_0917_buckets_and_modes(hass, media):
    entry = await _setup(hass, {"calendars": [], "screensavers": {"lobby": "Lobby"}})
    mgr = entry.runtime_data
    assert mgr.photo_bucket(None) == 1920                                   # unknown screen: the default copy
    mgr.screen_sizes["open:tab"] = {"w": 1920, "h": 1200, "dpr": 1.5}
    assert mgr.photo_bucket("open:tab") == 1920
    mgr.screen_sizes["open:fold"] = {"w": 2184, "h": 1968, "dpr": 2.6}
    assert mgr.photo_bucket("open:fold") == 2560
    mgr.screen_sizes["open:tv"] = {"w": 3840, "h": 2160, "dpr": 1}
    assert mgr.photo_bucket("open:tv") == 3840
    mgr.screen_sizes["open:8k"] = {"w": 7680, "h": 4320, "dpr": 1}
    assert mgr.photo_bucket("open:8k") == 0                                 # bigger than 4K: the photo itself
    assert mgr.buckets_in_use() == {1920, 2560, 3840}
    mgr.tablets["t1"] = {"name": "Lobby Kiosk", "screensaver": "lobby", "cookie": "x", "hash": "x",
                         "screen": [2560, 1600, 2], "photo_size": "original"}
    assert mgr.photo_bucket("tablet:t1") == 0                              # its own choice: Original
    mgr.tablets["t1"].pop("photo_size")
    mgr.install["photo_mode"] = "original"                                  # the default for every device
    assert mgr.photo_bucket("tablet:t1") == 0
    mgr.tablets["t1"]["photo_size"] = "match"
    assert mgr.photo_bucket("tablet:t1") == 2560


async def test_0917_copies_per_size_and_original(hass, media):
    entry = await _setup(hass, {"calendars": [], "screensavers": {"lobby": "Lobby"}})
    mgr = entry.runtime_data
    mgr.set("lobby", "photo_folder", "Wallpapers")
    await hass.async_block_till_done()
    mgr.screen_sizes["open:tv"] = {"w": 3840, "h": 2160, "dpr": 1}
    mgr.start_rescan()
    await _rescanned(hass, entry)
    ent = mgr.index["Wallpapers"]["big.jpg"]                                 # 4000x3000
    assert set(ent["more"]) == {"3840"}
    with Image.open(mgr.photo_path("Wallpapers", "big.jpg", 3840)) as im:
        assert im.size == (3840, 2880)                                      # shape kept
    with Image.open(mgr.photo_path("Wallpapers", "big.jpg", 1920)) as im:
        assert im.size == (1920, 1440)
    with Image.open(mgr.photo_path("Wallpapers", "big.jpg", 2560)) as im:   # no 2560 copy yet: the next bigger
        assert im.size == (3840, 2880)
    assert mgr.photo_path("Wallpapers", "big.jpg", 0) == str(media / "Wallpapers" / "big.jpg")   # Original
    small = mgr.index["Wallpapers"]["sub/small.png"]
    assert small.get("asis") and "more" not in small                        # fits already: one copy, as it is
    # the cache lives in /config/.cache (not in backups)
    assert mgr.cache_dir == hass.config.path(".cache", "ha_local_screensaver")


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
    assert 1920 in P["copies"]["sizes"] and "storage" in P and P["storage"]["cloud_limit"] == 5 * 1024 ** 3
    assert "size" not in P and "sizes" not in P                              # the 1080p/1440p/4K buttons are gone
    r = await api(hass, A, cmd="m_set", key="photos", field="nightly_time", value="02:30")
    assert mgr.install["nightly_rescan_time"] == "02:30"
    await api(hass, A, cmd="m_set", key="photos", field="nightly", value=False)
    assert mgr.install["nightly_rescan"] is False
    r = await api(hass, A, cmd="m_set", key="photos", field="upload_size", value="8K")
    assert mgr.install["upload_size"] == "8K" and "8K" in r["note"]
    await api(hass, A, cmd="m_set", key="photos", field="keep_originals", value=True)
    assert mgr.install["keep_originals"] is True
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


async def test_0917_device_photo_size(hass, media, hass_admin_user):
    entry = await _setup(hass, {"calendars": [], "screensavers": {"lobby": "Lobby"}, "access": "pairing"})
    mgr = entry.runtime_data
    mgr.tablets["t1"] = {"name": "Lobby Kiosk", "screensaver": "lobby", "cookie": "x", "hash": "x", "screen": [2560, 1600, 2]}
    d = await api(hass, hass_admin_user, cmd="d_list")
    dev = d["devices"][0]
    assert dev["photo_size"] == "default" and dev["photo_copy"] == "2560 px" and d["all"]["photo_mode"] == "match"
    await api(hass, hass_admin_user, cmd="d_set", key="t1", field="photo_size", value="original")
    assert mgr.tablets["t1"]["photo_size"] == "original"
    assert (await api(hass, hass_admin_user, cmd="d_list"))["devices"][0]["photo_copy"] == "the photo itself"
    await api(hass, hass_admin_user, cmd="d_set", key="t1", field="photo_size", value="default")
    assert "photo_size" not in mgr.tablets["t1"]
    await api(hass, hass_admin_user, cmd="d_set", key="all", field="photo_mode", value="original")
    assert mgr.install["photo_mode"] == "original" and mgr.photo_bucket("tablet:t1") == 0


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
