"""0.9.12: make / rename / delete / export / import screensavers and templates in the Studio, and the Catalog's
permissions (rename, upload, .zip export / import, Trash) for a Studio session."""
import io
import json
import zipfile

import pytest
from PIL import Image

from custom_components.ha_local_screensaver import studio
from tests.test_090_studio import A
from tests.test_screensaver import _setup, media  # noqa: F401

API = "/api/ha_local_screensaver/"


class U:
    def __init__(self, uid, name):
        self.id, self.name, self.is_admin = uid, name, False


async def api(hass, user, **msg):
    return await studio.api(hass, user, msg)


def _png():
    b = io.BytesIO()
    Image.new("RGB", (40, 20), (200, 30, 30)).save(b, "PNG")
    return b.getvalue()


async def test_0912_screensavers_new_copy_rename_delete(hass, media):
    entry = await _setup(hass, {"calendars": [], "screensavers": {"lobby": "Lobby"}})
    mgr = entry.runtime_data
    mgr.set("lobby", "clock_size", 140)
    st = mgr.studio
    a = await api(hass, A, cmd="open", key="lobby")
    r = await api(hass, A, cmd="ss_new", data={"name": "Lobby Copy", "from": "lobby"})
    await hass.async_block_till_done()
    mgr = entry.runtime_data
    assert r["key"] == "lobby_copy" and mgr.screensavers["lobby_copy"] == "Lobby Copy"
    assert mgr.get("lobby_copy", "clock_size") == 140
    assert mgr.studio is st and st.get(a["token"]) is not None       # the reload kept the Studio's sessions
    await api(hass, A, cmd="state", token=a["token"])
    with pytest.raises(ValueError, match="already a screensaver"):
        await api(hass, A, cmd="ss_new", data={"name": "lobby copy", "from": "default"})
    r = await api(hass, A, cmd="ss_rename", key="lobby_copy", data={"name": "Front Lobby"})
    assert "Renamed Lobby Copy to Front Lobby" in r["note"]
    await hass.async_block_till_done()
    mgr = entry.runtime_data
    mgr.tablets["t1"] = {"name": "T1", "screensaver": "lobby_copy", "cookie": "x", "hash": "x"}
    with pytest.raises(ValueError, match="Default can't"):
        await api(hass, A, cmd="ss_delete", key="default")
    r = await api(hass, A, cmd="ss_delete", key="lobby_copy")
    await hass.async_block_till_done()
    mgr = entry.runtime_data
    assert "lobby_copy" not in mgr.screensavers and "1 device now show" in r["note"]
    assert mgr.tablets["t1"]["screensaver"] == "default"


async def test_0912_screensaver_export_import_and_permissions(hass, media):
    entry = await _setup(hass, {"calendars": [], "screensavers": {"lobby": "Lobby"}})
    mgr = entry.runtime_data
    root = media
    (root / "Screensaver Images").mkdir(exist_ok=True)
    (root / "Screensaver Images" / "Client header.png").write_bytes(_png())
    mgr.image_files = sorted({*mgr.image_files, "Client header.png"})
    tid = mgr.save_template("Gala", {**mgr.template_look(next(iter(mgr.templates))), "header_file": "Client header.png"})
    mgr.set("lobby", "message_template", tid)
    mgr.set("lobby", "clock_size", 120)
    out = await api(hass, A, cmd="ss_export", key="lobby")
    assert out["file"].endswith(".json") and "Client header.png" in out["text"]
    u = U("u1", "Marco")
    mgr.studio_access["u1"] = ["screensavers.view"]
    with pytest.raises(ValueError, match="isn't available"):
        await api(hass, u, cmd="ss_export", key="lobby")
    with pytest.raises(ValueError, match="isn't available"):
        await api(hass, u, cmd="ss_new", data={"name": "X"})
    # Screensavers New without Templates / Catalog New: the template and pictures stay out
    mgr.studio_access["u1"] = ["screensavers.new"]
    del mgr.templates[tid]
    (root / "Screensaver Images" / "Client header.png").unlink()
    mgr.image_files = [f for f in mgr.image_files if f != "Client header.png"]
    r = await api(hass, u, cmd="ss_new", data={"from": "file", "text": out["text"]})
    await hass.async_block_till_done()
    mgr = entry.runtime_data
    assert r["name"] == "Lobby (2)" and any("pictures were left out" in n for n in r["notes"])
    assert "Gala" not in {t["name"] for t in mgr.templates.values()}
    assert not (root / "Screensaver Images" / "Client header.png").exists()
    assert mgr.get(r["key"], "clock_size") == 120
    # with them: the template and its picture come in
    r = await api(hass, A, cmd="ss_new", data={"name": "Gala Night", "from": "file", "text": out["text"]})
    await hass.async_block_till_done()
    mgr = entry.runtime_data
    assert (root / "Screensaver Images" / "Client header.png").exists()
    gala = mgr.template_id("Gala")
    assert gala and mgr.get(r["key"], "message_template") == gala


async def test_0912_templates_export_import(hass, media):
    entry = await _setup(hass, {"calendars": [], "screensavers": {}})
    mgr = entry.runtime_data
    n = len(mgr.templates)
    out = await api(hass, A, cmd="t_export", key="all")
    data = json.loads(out["text"])
    assert len(data["templates"]) == n
    r = await api(hass, A, cmd="t_import", data={"text": out["text"]})
    assert len(r["choose"]) == n
    r = await api(hass, A, cmd="t_import", data={"text": out["text"], "pick": [0]})
    assert len(r["added"]) == 1 and r["added"][0].endswith("(2)") and len(mgr.templates) == n + 1
    u = U("u2", "Dana")
    mgr.studio_access["u2"] = ["templates.save"]
    await api(hass, u, cmd="t_export", key=r["ids"][0])
    with pytest.raises(ValueError, match="isn't available"):
        await api(hass, u, cmd="t_import", data={"text": out["text"]})


async def test_0912_catalog_permissions(hass, media, hass_client_no_auth):
    entry = await _setup(hass, {"calendars": [], "screensavers": {"lobby": "Lobby"}})
    mgr = entry.runtime_data
    client = await hass_client_no_auth()
    u = U("u3", "Priya")
    mgr.studio_access["u3"] = ["catalog.view"]
    a = await api(hass, u, cmd="open", key="lobby")
    tok = a["token"]
    d = await (await client.get(API + f"catalog?editor={tok}")).json()
    assert d["can"] == {"view": True, "use": False} and "trash" not in d
    r = await client.post(API + f"upload?kind=header&name=own.png&editor={tok}&pick=0", data=_png())
    assert r.status == 403
    # New: upload (and a .zip); Save: rename, export; Delete: Trash
    mgr.studio_access["u3"] = ["catalog.view", "catalog.save", "catalog.new", "catalog.delete"]
    await api(hass, u, cmd="state", token=tok)
    r = await client.post(API + f"upload?kind=header&name=own.png&editor={tok}&pick=0", data=_png())
    assert r.status == 200 and "own.png" in mgr.image_files
    d = await (await client.get(API + f"catalog?editor={tok}")).json()
    assert d["can"]["delete"] and "trash" in d and any(i["file"] == "own.png" and i["users"] == [] for i in d["images"])
    mgr.set("lobby", "header_file", "own.png")
    r = await client.post(API + f"catalog_rename?editor={tok}&kind=image&name=own.png&to=Client%20banner")
    assert (await r.json())["renamed"] == "Client banner.png"
    assert mgr.get("lobby", "header_file") == "Client banner.png" and "own.png" not in mgr.image_files
    r = await client.get(API + f"catalog_zip?editor={tok}&kind=image&names=" + json.dumps(["Client banner.png"]))
    blob = await r.read()
    assert r.status == 200 and zipfile.ZipFile(io.BytesIO(blob)).namelist() == ["Client banner.png"]
    r = await client.post(API + f"upload?kind=header&name=pics.zip&editor={tok}&pick=0", data=blob)
    out = await r.json()
    assert out["zip"] and out["added"] == ["Client banner (2).png"]
    r = await client.post(API + f"manage_delete?editor={tok}&kind=image", json={"names": ["Client banner (2).png"]})
    assert (await r.json())["moved"] == ["Client banner (2).png"]
    # a login without Delete can't use Trash
    mgr.studio_access["u3"] = ["catalog.view", "catalog.save"]
    await api(hass, u, cmd="state", token=tok)
    r = await client.post(API + f"manage_delete?editor={tok}&kind=image", json={"names": ["Client banner.png"]})
    assert r.status == 404
    r = await client.post(API + f"catalog_rename?editor={tok}&kind=image&name=Venue%20-%20Welcome%20header.svg&to=x")
    assert r.status == 400
