"""0.9.2 Studio: Modify the look (just for this screensaver / the template), Back to the template, Choose… lists,
pictures in their own colors, Footer color same as header / Footer matches header, the Catalog for a Studio session."""
import pytest

from custom_components.ha_local_screensaver import studio
from tests.test_090_studio import A, api
from tests.test_screensaver import _setup, media  # noqa: F401

E = "ha_screensaver_editor"


def fields(a):
    return {f["field"]: f for sec in a["sections"] for p in sec["parts"] for f in p["fields"] if "field" in f}


async def test_092_footer_follows_header(hass, media):
    entry = await _setup(hass, {"calendars": [], "screensavers": {"lobby": "Lobby"}})
    mgr = entry.runtime_data
    assert mgr.footer_partner("Venue - Welcome header (color).svg") == "Venue - Welcome footer (color).svg"
    assert mgr.footer_partner("Venue - Welcome header.svg") == "Venue - Welcome footer.svg"
    assert mgr.footer_partner("Border - Laurel.svg") is None and mgr.footer_partner("@logo") is None
    mgr.set("lobby", "header_file", "Venue - Welcome header.svg")
    mgr.set("lobby", "header_color", "#123456")
    mgr.set("lobby", "footer_file", "Border - Laurel.svg")
    b = mgr.page_board(mgr.look("lobby"))
    assert b["footer_color"] != "#123456"
    mgr.set("lobby", "footer_color_follow", True)
    mgr.set("lobby", "footer_file_follow", True)
    look = mgr.look("lobby")
    assert look["footer_file"] == "Venue - Welcome footer.svg" and look["footer_color"] == "#123456"
    assert "Venue - Welcome footer.svg" in mgr.images_in_use() or mgr.get("lobby", "background") != "Message board"
    # a header without a partner: the footer stays as picked
    mgr.set("lobby", "header_file", "Border - Laurel.svg")
    assert mgr.look("lobby")["footer_file"] == "Border - Laurel.svg"
    # the switches are there for the editor and Message Templates
    assert hass.states.get(f"switch.{E}_message_image_2_footer_matches_header")
    assert hass.states.get("switch.ha_screensaver_templates_message_image_2_footer_color_same_as_header")


async def test_092_modify_and_back_to_template(hass, media):
    entry = await _setup(hass, {"calendars": [], "screensavers": {"lobby": "Lobby", "hall": "Hall"}})
    mgr = entry.runtime_data
    tid = mgr.template_id("Event - Wedding")
    mgr.set("lobby", "message_template", tid)
    mgr.set("hall", "message_template", tid)
    a = await api(hass, A, cmd="open", key="lobby")
    tok = a["token"]
    assert a["look"]["mode"] == "locked" and a["template"]["name"] == "Event - Wedding"
    # the Studio shows the template's look in the fields
    assert fields(a)["board_color"]["value"].lower() == mgr.templates[tid]["board_color"].lower()
    # Modify › Change the template: changes go to the template without asking
    a = await api(hass, A, cmd="modify", token=tok, value="template")
    assert a["look"]["mode"] == "template"
    a = await api(hass, A, cmd="set", token=tok, field="message_align", value="Right")
    assert a["unsaved"] == 1 and mgr.templates[tid].get("message_align") != "Right"
    await api(hass, A, cmd="save", token=tok)
    assert mgr.templates[tid]["message_align"] == "Right"
    a = await api(hass, A, cmd="state", token=tok)
    assert a["look"]["mode"] == "template"                  # still changing the template after Save
    a = await api(hass, A, cmd="discard", token=tok)
    assert a["look"]["mode"] == "locked"                    # Discard (or another screensaver): Modify again
    # Modify › Just for Lobby: its own copy, remembering the template
    a = await api(hass, A, cmd="modify", token=tok, value="own")
    assert a["look"]["mode"] == "modified" and a["look"]["base"]["name"] == "Event - Wedding" and a["look"]["changed"]
    a = await api(hass, A, cmd="set", token=tok, field="message_size", value="Small")
    await api(hass, A, cmd="save", token=tok)
    assert mgr.get("lobby", "message_template") not in mgr.templates and mgr.get("lobby", "message_template_base") == tid
    assert mgr.look("lobby")["message_size"] == "Small" and mgr.look("lobby")["message_align"] == "Right"
    assert mgr.get("hall", "message_template") == tid
    # Back to the template: its own look changes go
    a = await api(hass, A, cmd="state", token=tok)
    assert a["look"]["mode"] == "modified"
    a = await api(hass, A, cmd="back_to_template", token=tok)
    assert a["look"]["mode"] == "locked"
    await api(hass, A, cmd="save", token=tok)
    assert mgr.get("lobby", "message_template") == tid and not mgr.get("lobby", "message_template_base")
    assert "message_size" not in mgr.screens["lobby"]
    # undo on the template row takes back the whole Modify
    a = await api(hass, A, cmd="modify", token=tok, value="own")
    a = await api(hass, A, cmd="set", token=tok, field="message_size", value="Large")
    a = await api(hass, A, cmd="undo", token=tok, field="message_template")
    assert a["look"]["mode"] == "locked" and a["unsaved"] == 0
    # picking another template ends "modified from"
    await api(hass, A, cmd="modify", token=tok, value="own")
    a = await api(hass, A, cmd="set", token=tok, field="message_template", value="Event - Birthday")
    assert a["look"]["mode"] == "locked" and a["template"]["name"] == "Event - Birthday"


async def test_092_choices_and_own_colors(hass, media):
    await _setup(hass, {"calendars": [], "screensavers": {"lobby": "Lobby"}})
    a = await api(hass, A, cmd="open", key="lobby")
    tok = a["token"]
    assert fields(a)["header_file"]["pick"] and fields(a)["message_template"]["pick"]
    r = await api(hass, A, cmd="choices", token=tok, value="header")
    assert r["logo"] and any(i["file"] == "Venue - Welcome header.svg" for i in r["items"])
    r = await api(hass, A, cmd="choices", token=tok, value="template")
    assert any(i["name"] == "Event - Wedding" and i["board"]["color"] for i in r["items"])
    with pytest.raises(ValueError):
        await api(hass, A, cmd="choices", token=tok, value="nope")
    # a picture in its own colors turns the color off; a one-color one turns it back on
    a = await api(hass, A, cmd="set", token=tok, field="header_file", value="Venue - Welcome header (color).svg")
    f = fields(a)
    assert f["header_file"]["file"] == "Venue - Welcome header (color).svg" and not f["header_color"]["on"]
    a = await api(hass, A, cmd="set", token=tok, field="header_file", value="Venue - Welcome header.svg")
    assert fields(a)["header_color"]["on"]
    # Footer matches header
    a = await api(hass, A, cmd="set", token=tok, field="footer_file_follow", value=True)
    assert a["follow"]["footer_file"] and a["follow"]["partner"] == "Venue - Welcome footer.svg"


async def test_092_catalog_for_a_studio_session(hass, media, hass_client_no_auth):
    await _setup(hass, {"calendars": [], "screensavers": {"lobby": "Lobby"}})
    client = await hass_client_no_auth()
    a = await api(hass, A, cmd="open", key="lobby")
    r = await client.get(f"/api/ha_local_screensaver/catalog?editor={a['token']}")
    assert r.status == 200 and (await r.json())["editor"] == "screensaver"
    r = await client.get(f"/api/ha_local_screensaver/catalog_file?editor={a['token']}&kind=image&name="
                         "Venue%20-%20Welcome%20header.svg")
    assert r.status == 200
    r = await client.get("/api/ha_local_screensaver/catalog?editor=wrong")
    assert r.status == 404
    assert studio.PANEL_URL
