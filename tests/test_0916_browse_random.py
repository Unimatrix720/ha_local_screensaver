"""0.9.16: Screensavers › Browse (drawn tiles from one small request) and Random photo sync rounds that never
start with the photo that ended the round before."""
import pytest

from tests.test_090_studio import A, api
from tests.test_screensaver import _rescanned, _setup, media  # noqa: F401


async def test_0916_browse_tiles(hass, media, hass_client_no_auth):
    entry = await _setup(hass, {"calendars": [], "screensavers": {"lobby": "Front Lobby", "hall": "Banquet Hall"}})
    mgr = entry.runtime_data
    mgr.set("lobby", "photo_folder", "Wallpapers")
    await hass.async_block_till_done()
    await _rescanned(hass, entry)
    mgr.set("lobby", "message_text", "Welcome, Lindgren family")
    mgr.set("hall", "background", "Message board")
    mgr.set("hall", "message_template", mgr.template_id("Event - Wedding"))
    mgr.tablets["t1"] = {"name": "Lobby Kiosk", "screensaver": "lobby", "cookie": "x", "hash": "x"}
    a = await api(hass, A, cmd="open", key="lobby")
    r = await api(hass, A, cmd="browse")
    tiles = {t["key"]: t for t in r["tiles"]}
    assert list(tiles) == ["default", "lobby", "hall"] and tiles["default"]["default"]
    lobby = tiles["lobby"]
    assert lobby["background"] == "photos" and lobby["tablets"] == 1 and lobby["text"] == "Welcome, Lindgren family"
    assert lobby["photo"] == "big.jpg" and lobby["folder"] == "Wallpapers"
    assert {"card_side", "card_width", "order", "show_clock", "card_look"} <= set(lobby)
    hall = tiles["hall"]
    assert hall["background"] == "board" and hall["template"] == "Event - Wedding" and hall["photo"] is None
    assert hall["board"]["color"]
    # the tile's photo thumbnail loads with the Studio session's token
    client = await hass_client_no_auth()
    resp = await client.get(f"/api/ha_local_screensaver/catalog_file?editor={a['token']}&kind=photo&name=big.jpg&folder=Wallpapers")
    assert resp.status == 200 and resp.headers["Content-Type"] == "image/jpeg"


async def test_0916_browse_needs_view(hass, media):
    await _setup(hass, {"calendars": [], "screensavers": {}})

    class _U:
        id, name, is_admin = "nobody", "Nobody", False
    with pytest.raises(Exception):
        await api(hass, _U(), cmd="browse")


async def test_0916_sync_rounds_no_repeat_at_the_seam(hass, media):
    entry = await _setup(hass, {"calendars": [], "screensavers": {"lobby": "Lobby"}})
    mgr = entry.runtime_data
    mgr.set("lobby", "photo_order", "Random")
    photos = [f"p{i}.jpg" for i in range(5)]
    prev_last = None
    for cycle in range(60):
        order = [mgr._sync_photo("lobby", photos, cycle * 5 + i) for i in range(5)]
        assert sorted(order) == photos                       # every photo once per round
        if prev_last is not None:
            assert order[0] != prev_last                     # a round never starts with the one that just showed
        prev_last = order[-1]
