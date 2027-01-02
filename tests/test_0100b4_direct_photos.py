"""0.10.0b4: photos on the HA box that already fit the Photo size are served from their folder (no copy); bigger,
turned and network-share photos still get copies; old copies switch over without being remade."""
import os

from PIL import Image

from tests.test_screensaver import _rescanned, _setup, media  # noqa: F401


async def test_0100b4_direct_photos(hass, media, monkeypatch):
    entry = await _setup(hass, {"calendars": [], "screensavers": {"lobby": "Lobby"}})
    mgr = entry.runtime_data
    turned = Image.new("RGB", (1200, 800), (9, 9, 9))
    ex = Image.Exif()
    ex[0x0112] = 6                                           # EXIF: turn 90 degrees
    turned.save(media / "Wallpapers" / "turned.jpg", exif=ex.tobytes())
    mgr.set("lobby", "photo_folder", "Wallpapers")
    await hass.async_block_till_done()
    mgr.start_rescan()
    await _rescanned(hass, entry)
    idx = mgr.index["Wallpapers"]
    assert idx["sub/small.png"] == {"key": idx["sub/small.png"]["key"], "file": "", "direct": True}
    assert mgr.photo_path("Wallpapers", "sub/small.png") == os.path.realpath(media / "Wallpapers" / "sub" / "small.png")
    assert idx["big.jpg"]["file"] and idx["big.jpg"].get("nd")           # 4000 wide: shrunk copy
    assert idx["turned.jpg"]["file"] and not idx["turned.jpg"].get("direct")   # turned: a copy, stood up
    assert mgr.direct_files == 2 and mgr.cache_files == 2                # (+ the Default's welcome photo in General)
    # a Catalog thumbnail of a direct photo is named by its key (no clash with same-named photos elsewhere)
    thumb = mgr.catalog_file("photo", "sub/small.png", "Wallpapers") if hasattr(mgr, "catalog_file") else None
    if thumb:
        assert os.path.basename(thumb) == f"thumb_{idx['sub/small.png']['key']}.jpg"
    # a photo outside the folder is never served, even if the index were tampered with
    mgr.index["Wallpapers"]["../../etc/passwd"] = {"key": "x", "file": "", "direct": True}
    assert mgr.photo_path("Wallpapers", "../../etc/passwd") is None
    mgr.index["Wallpapers"].pop("../../etc/passwd")


async def test_0100b4_old_copies_switch_and_nas(hass, media, monkeypatch):
    entry = await _setup(hass, {"calendars": [], "screensavers": {"lobby": "Lobby"}})
    mgr = entry.runtime_data
    mgr.set("lobby", "photo_folder", "Wallpapers")
    await hass.async_block_till_done()
    # as 0.10.0b3 left it: a copy for every photo
    monkeypatch.setattr(type(mgr), "_direct_ok", staticmethod(lambda src, box: False))
    mgr.start_rescan()
    await _rescanned(hass, entry)
    old = mgr.index["Wallpapers"]["sub/small.png"]
    for e in mgr.index["Wallpapers"].values():
        e.pop("nd", None)                                   # (b3 didn't mark anything)
    assert old["file"]
    monkeypatch.undo()
    made = []
    real = type(mgr)._make_copy
    monkeypatch.setattr(type(mgr), "_make_copy", lambda self, *a: made.append(a) or real(self, *a))
    mgr.start_rescan()
    await _rescanned(hass, entry)
    assert mgr.index["Wallpapers"]["sub/small.png"].get("direct") and not made           # switched, nothing remade
    assert not os.path.exists(os.path.join(mgr.cache_dir, old["file"]))
    assert mgr.index["Wallpapers"]["big.jpg"].get("nd")                                 # checked once, keeps its copy
    # the folder on a NAS share: copies again
    monkeypatch.setattr(type(mgr), "_remote_roots", staticmethod(lambda: [str(media)]))
    (media / "Wallpapers" / "sub" / "small.png").touch()                                # changed: looked at again
    os.utime(media / "Wallpapers" / "sub" / "small.png", (1, 1))
    mgr.start_rescan()
    await _rescanned(hass, entry)
    ent = mgr.index["Wallpapers"]["sub/small.png"]
    assert ent["file"] and not ent.get("direct")
