"""0.6.6: Manage catalog (one-use link, delete rules, Trash) and the normal Catalog without delete."""
import os
from datetime import timedelta
from PIL import Image
from homeassistant.util import dt as dt_util
from tests.test_screensaver import _setup, _call, _rescanned, media  # noqa: F401,F811

M = "ha_screensaver_management"
API = "/api/ha_local_screensaver/"


async def _open(hass, client, mgr):
    await _call(hass, "button", "press", f"button.{M}_open_manage_catalog")
    link = hass.states.get(f"sensor.{M}_files").attributes["link"]
    assert link.startswith("/ha_local_screensaver/?manage=")
    tok = link.split("manage=")[1].split("&")[0]
    r = await client.post(API + f"manage_claim?token={tok}")
    assert r.status == 200
    sess = (await r.json())["session"]
    # one use: the same link again is refused, and the sensor no longer offers it
    assert (await client.post(API + f"manage_claim?token={tok}")).status == 404
    assert hass.states.get(f"sensor.{M}_files").attributes["link"] is None
    return sess


async def test_066_manage_catalog(hass, media, hass_client_no_auth):
    root = media
    (root / "Screensaver Logos").mkdir(exist_ok=True)
    Image.new("RGB", (60, 60)).save(root / "Screensaver Logos" / "mine.png")
    Image.new("RGB", (60, 60)).save(root / "Screensaver Logos" / "used.png")
    entry = await _setup(hass, {"calendars": [], "screensavers": {"lobby": "Lobby"}})
    mgr = entry.runtime_data
    client = await hass_client_no_auth()
    # normal Catalog can't delete any more
    assert (await client.post(API + f"photo_remove?editor={mgr.ed_token}&folder=Screensaver&name=big.jpg")).status in (404, 405)
    # a header of our own, a logo in use
    r = await client.post(API + f"upload?kind=header&name=own.png&editor={mgr.ed_token}&pick=0",
                          data=open(root / "Screensaver Logos" / "mine.png", "rb").read())
    assert r.status == 200
    mgr.set("lobby", "logo_file", "used.png")
    # expired / unclaimed session refused
    assert (await client.get(API + "catalog?manage=nope")).status == 404
    sess = await _open(hass, client, mgr)
    d = await (await client.get(API + f"catalog?manage={sess}&folder=Screensaver/General")).json()
    assert d["editor"] == "manage" and d["folder_users"] == ["Default", "Lobby"]
    starter = next(i for i in d["images"] if i["starter"])
    logos = {l["file"]: l["users"] for l in d["logos"]}
    assert logos["used.png"] == ["Lobby"] and logos["mine.png"] == []
    # headers: built-in refused, own moved to Trash
    r = await client.post(API + f"manage_delete?manage={sess}&kind=image", json={"names": [starter["file"], "own.png"]})
    out = await r.json()
    assert out["moved"] == ["own.png"] and "comes with the integration" in out["skipped"][0]
    assert "own.png" not in mgr.image_files and not (root / "Screensaver Images" / "own.png").exists()
    # logos: in use refused
    out = await (await client.post(API + f"manage_delete?manage={sess}&kind=logo", json={"names": ["used.png", "mine.png"]})).json()
    assert out["moved"] == ["mine.png"] and "used by Lobby" in out["skipped"][0]
    # photos: folder in the Default's rotation needs allow_in_use
    r = await client.post(API + f"manage_delete?manage={sess}&kind=photo&folder=Screensaver/General", json={"names": ["welcome.jpg"]})
    assert r.status == 400 and "rotation" in (await r.json())["error"]
    r = await client.post(API + f"manage_delete?manage={sess}&kind=photo&folder=Screensaver/General&allow_in_use=1",
                          json={"names": ["welcome.jpg"]})
    assert (await r.json())["moved"] == ["welcome.jpg"]
    assert (root / "Screensaver" / "General" / ".screensaver_trash").is_dir() and not (root / "Screensaver" / "General" / "welcome.jpg").exists()
    await _rescanned(hass, entry)
    assert "welcome.jpg" not in mgr.index.get("Screensaver", {})                     # the trash folder isn't in the rotation
    assert hass.states.get(f"sensor.{M}_files").state == "3"
    d = await (await client.get(API + f"catalog?manage={sess}")).json()
    trash = {t["name"]: t for t in d["trash"]}
    assert set(trash) == {"own.png", "mine.png", "welcome.jpg"} and trash["welcome.jpg"]["left"] == 30
    r = await client.get(API + f"catalog_file?kind=trash&name={trash['welcome.jpg']['id']}&manage={sess}")
    assert r.status == 200
    assert (await client.get(API + f"catalog_file?kind=trash&name={trash['welcome.jpg']['id']}&editor={mgr.ed_token}")).status == 404
    # restore the photo, purge the header
    out = await (await client.post(API + f"manage_trash?manage={sess}&action=restore", json={"ids": [trash["welcome.jpg"]["id"]]})).json()
    assert out["restored"] == ["welcome.jpg"] and (root / "Screensaver" / "General" / "welcome.jpg").exists()
    out = await (await client.post(API + f"manage_trash?manage={sess}&action=purge", json={"ids": [trash["own.png"]["id"]]})).json()
    assert out["deleted"] == 1 and len(mgr.trash) == 1
    # upload through the Manage catalog adds without picking
    r = await client.post(API + f"upload?kind=logo&name=new.png&manage={sess}",
                          data=open(root / "Screensaver Logos" / "used.png", "rb").read())
    assert r.status == 200 and "new.png" in mgr.logo_files
    # auto clean-out after Trash keep days
    mgr.trash[0]["at"] = (dt_util.utcnow() - timedelta(days=40)).isoformat()
    await _call(hass, "number", "set_value", f"number.{M}_trash_keep_days", value=30)
    assert mgr.trash == [] and hass.states.get(f"sensor.{M}_files").state == "0"
    # Empty trash needs its confirm switch
    await client.post(API + f"manage_delete?manage={sess}&kind=logo", json={"names": ["new.png"]})
    import pytest
    with pytest.raises(Exception, match="Empty trash confirm"):
        await _call(hass, "button", "press", f"button.{M}_empty_trash")
    await _call(hass, "switch", "turn_on", f"switch.{M}_empty_trash_confirm")
    await _call(hass, "button", "press", f"button.{M}_empty_trash")
    assert mgr.trash == []


async def test_066_link_expires_and_session_survives_restore_of_names(hass, media, hass_client_no_auth):
    import time
    entry = await _setup(hass, {"calendars": [], "screensavers": {}})
    mgr = entry.runtime_data
    client = await hass_client_no_auth()
    await _call(hass, "button", "press", f"button.{M}_open_manage_catalog")
    tok = mgr.manage_link["token"]
    mgr.manage_link["until"] = time.monotonic() - 1                              # 5 minutes passed
    assert (await client.post(API + f"manage_claim?token={tok}")).status == 404
    # a taken name on restore gets (2)
    sess = await _open(hass, client, mgr)
    (media / "Screensaver Logos").mkdir(exist_ok=True)
    Image.new("RGB", (20, 20)).save(media / "Screensaver Logos" / "a.png")
    mgr.logo_files = ["a.png"]
    await client.post(API + f"manage_delete?manage={sess}&kind=logo", json={"names": ["a.png"]})
    Image.new("RGB", (20, 20)).save(media / "Screensaver Logos" / "a.png")
    mgr.logo_files = ["a.png"]
    await client.post(API + f"manage_trash?manage={sess}&action=restore", json={"ids": [mgr.trash[0]["id"]]})
    assert (media / "Screensaver Logos" / "a (2).png").exists() and "a (2).png" in mgr.logo_files
    # an idle session ends
    mgr.manage_sessions[sess] = time.monotonic() - 3600
    assert (await client.get(API + f"catalog?manage={sess}")).status == 404
    assert os.path.isdir(media)
