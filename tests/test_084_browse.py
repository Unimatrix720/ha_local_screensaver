"""0.8.4: Find boxes, previews, Rename on the editing pages, Management › Message Templates, new starter images."""
import os
from datetime import timedelta
from types import SimpleNamespace

import pytest
from PIL import Image
from homeassistant.components.image import async_get_image
from homeassistant.core import Context
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import async_fire_time_changed

from custom_components.ha_local_screensaver import browse
from tests.test_screensaver import _call, _rescanned, _setup, media, st  # noqa: F401

E, T, M = "ha_screensaver_editor", "ha_screensaver_templates", "ha_screensaver_management"


async def test_084_starter_images(hass, media):
    await _setup(hass)
    names = set(p.name for p in (media / "Screensaver Images").iterdir())
    assert len(names) >= 580
    for n in ("Wildlife - Elk header.svg", "Winter - Snowflakes footer (color).svg", "Ocean - Shark silhouette.svg"):
        assert n in names


async def test_084_find_boxes(hass, media):
    entry = await _setup(hass)
    mgr = entry.runtime_data
    hdr, ftr = f"select.{E}_message_image_1_header", f"select.{E}_message_image_2_footer"
    every, fevery = len(st(hass, hdr).attributes["options"]), len(st(hass, ftr).attributes["options"])
    await _call(hass, "text", "set_value", f"text.{E}_find_header_image", value="  WINTER ")
    opts = st(hass, hdr).attributes["options"]
    assert "Winter - Snowflakes header" in opts and "Holiday - Winter snowflakes" in opts and "None" in opts
    assert all("winter" in o.lower() for o in opts if o != "None")
    assert len(st(hass, ftr).attributes["options"]) == fevery                 # the footer list isn't narrowed
    assert st(hass, f"text.{E}_find_header_image").attributes["matches"] == len(opts) - 1
    await _call(hass, "select", "select_option", hdr, option="Winter - Snowflakes header")
    await _call(hass, "text", "set_value", f"text.{E}_find_footer_image", value="elk")
    await _call(hass, "select", "select_option", ftr, option="Wildlife - Elk footer (color)")
    await _call(hass, "text", "set_value", f"text.{E}_find_footer_image", value="moose")
    opts = st(hass, ftr).attributes["options"]
    assert "Wildlife - Elk footer (color)" in opts                            # the current pick always stays
    assert st(hass, ftr).state == "Wildlife - Elk footer (color)"
    # Message Templates has its own boxes
    await _call(hass, "text", "set_value", f"text.{T}_find_header_image", value="elk")
    assert all("elk" in o.lower() for o in st(hass, f"select.{T}_message_image_1_header").attributes["options"]
               if o not in ("None", st(hass, f"select.{T}_message_image_1_header").state))
    assert "Winter - Snowflakes header" in st(hass, hdr).attributes["options"]
    # each box clears itself after 10 minutes
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=browse.FIND_SECONDS + 1))
    await hass.async_block_till_done()
    assert st(hass, f"text.{E}_find_header_image").state == ""
    assert len(st(hass, hdr).attributes["options"]) == every
    assert not mgr.find
    # Find logo: only with more than 10 logos
    assert st(hass, f"text.{E}_find_logo").state == "unavailable"
    logos = media / "Screensaver Logos"
    logos.mkdir(exist_ok=True)
    for i in range(12):
        Image.new("RGBA", (40, 20), (200, 0, 0, 255)).save(logos / f"Sponsor {i}.png")
    await _call(hass, "button", "press", "button.ha_screensaver_default_photo_rescan")
    await _rescanned(hass, entry)
    assert st(hass, f"text.{E}_find_logo").state == ""
    await _call(hass, "text", "set_value", f"text.{E}_find_logo", value="sponsor 1")
    assert st(hass, f"select.{E}_logo_source").attributes["options"] == ["None", "Sponsor 1.png", "Sponsor 10.png",
                                                                         "Sponsor 11.png"]


async def test_084_previews(hass, media):
    entry = await _setup(hass)
    mgr = entry.runtime_data
    img = await async_get_image(hass, f"image.{E}_header_preview")
    assert img.content_type == "image/svg+xml" and b"Nothing picked" in img.content
    before = st(hass, f"image.{E}_header_preview").state
    await _call(hass, "select", "select_option", f"select.{E}_message_image_1_header", option="Wildlife - Elk header")
    assert st(hass, f"image.{E}_header_preview").state != before                # the picture redraws
    assert st(hass, f"image.{E}_header_preview").attributes["picture"] == "Wildlife - Elk header.svg"
    img = await async_get_image(hass, f"image.{E}_header_preview")
    assert b"data:image/svg+xml;base64," in img.content and b'flood-color="#d9b76a"' in img.content
    # footer color off: the header's color; header color off too: its own colors
    await _call(hass, "select", "select_option", f"select.{E}_message_image_2_footer", option="Wildlife - Elk footer")
    await _call(hass, "light", "turn_off", f"light.{E}_message_image_2_footer_color")
    img = await async_get_image(hass, f"image.{E}_footer_preview")
    assert b'flood-color="#d9b76a"' in img.content
    await _call(hass, "light", "turn_off", f"light.{E}_message_image_1_header_color")
    img = await async_get_image(hass, f"image.{E}_footer_preview")
    assert b"flood-color" not in img.content
    # the template's own preview follows its draft
    await _call(hass, "select", "select_option", f"select.{T}_message_image_2_footer", option="Ocean - Shark footer")
    assert st(hass, f"image.{T}_footer_preview").attributes["picture"] == "Ocean - Shark footer.svg"
    # logo preview: a bitmap with its Logo style; header = Screensaver logo shows it too
    logos = media / "Screensaver Logos"
    logos.mkdir(exist_ok=True)
    Image.new("RGBA", (300, 100), (255, 255, 255, 255)).save(logos / "Acme.png")
    await _call(hass, "button", "press", "button.ha_screensaver_default_photo_rescan")
    await _rescanned(hass, entry)
    await _call(hass, "select", "select_option", f"select.{E}_logo_source", option="Acme.png")
    await _call(hass, "select", "select_option", f"select.{E}_logo_style", option="Light card")
    img = await async_get_image(hass, f"image.{E}_logo_preview")
    assert b"data:image/png;base64," in img.content and b'fill="#f4f1ea"' in img.content
    await _call(hass, "select", "select_option", f"select.{E}_message_image_1_header", option="Screensaver logo")
    img = await async_get_image(hass, f"image.{E}_header_preview")
    assert b"data:image/png;base64," in img.content
    # a missing file says so
    (logos / "Acme.png").unlink()
    img = await async_get_image(hass, f"image.{E}_logo_preview")
    assert b"File not found: Acme.png" in img.content
    assert mgr.find == {}


async def test_084_rename_on_editing_pages(hass, media):
    entry = await _setup(hass)
    mgr = entry.runtime_data
    assert st(hass, f"button.{E}_rename_screensaver").state == "unavailable"     # the Default keeps its name
    await _call(hass, "select", "select_option", f"select.{E}_screensaver", option="Kitchen")
    mgr.screens["kitchen"] = {"board_color": "#112233"}
    await _call(hass, "text", "set_value", f"text.{E}_new_screensaver_name", value="Galley")
    await _call(hass, "select", "select_option", f"select.{E}_background_style", option="Solid")
    with pytest.raises(Exception, match="unsaved"):
        await _call(hass, "button", "press", f"button.{E}_rename_screensaver")
    await _call(hass, "button", "press", f"button.{E}_discard_changes")
    old = mgr
    await _call(hass, "button", "press", f"button.{E}_rename_screensaver")
    await hass.async_block_till_done()
    entry = hass.config_entries.async_get_entry(entry.entry_id)
    mgr = entry.runtime_data
    assert mgr is old                                                         # applied without a reload
    assert entry.options["screensavers"] == {"kitchen": "Galley"}
    assert mgr.screens["kitchen"]["board_color"] == "#112233"                 # same screensaver, new name
    assert mgr.ed_key == "kitchen" and "Renamed Kitchen to Galley" in st(hass, f"sensor.{E}_status").attributes["note"]
    # templates: Rename right away (not with Save); screensavers keep it; the note warns about calendar lines
    tid = mgr.template_id("Event - Wedding")
    mgr.set("kitchen", "message_template", tid)
    await _call(hass, "select", "select_option", f"select.{T}_template", option="Event - Wedding")
    await _call(hass, "text", "set_value", f"text.{T}_new_template_name", value="Johnson Dinner")
    await _call(hass, "button", "press", f"button.{T}_rename_template")
    assert mgr.templates[tid]["name"] == "Johnson Dinner" and mgr.get("kitchen", "message_template") == tid
    status = st(hass, f"sensor.{T}_template_status")
    assert status.state == "Saved" and "template: Event - Wedding" in status.attributes["note"]
    assert status.attributes["used_by"] == ["Galley"]
    with pytest.raises(Exception, match="already a template"):
        await _call(hass, "text", "set_value", f"text.{T}_new_template_name", value="Event - Birthday")
        await _call(hass, "button", "press", f"button.{T}_rename_template")


async def test_084_management_templates(hass, media):
    entry = await _setup(hass)
    mgr = entry.runtime_data
    tid = mgr.template_id("Holiday - Halloween")
    mgr.set("kitchen", "message_template", tid)
    await _call(hass, "select", "select_option", f"select.{M}_template", option="Holiday - Halloween")
    attrs = st(hass, f"sensor.{M}_message_templates").attributes
    assert attrs["picked"] == "Holiday - Halloween" and attrs["picked_used_by"] == ["Kitchen"]
    await _call(hass, "text", "set_value", f"text.{M}_template_rename_to", value="Spooky")
    await _call(hass, "button", "press", f"button.{M}_rename_template")
    assert mgr.templates[tid]["name"] == "Spooky" and "template: Holiday - Halloween" in st(
        hass, f"sensor.{M}_status").state
    with pytest.raises(HomeAssistantError, match="confirm"):
        await _call(hass, "button", "press", f"button.{M}_remove_template")
    await _call(hass, "switch", "turn_on", f"switch.{M}_template_remove_confirm")
    await _call(hass, "button", "press", f"button.{M}_remove_template")
    assert tid not in mgr.templates and not mgr.get("kitchen", "message_template")
    assert "Kitchen went back to its own look" in st(hass, f"sensor.{M}_status").state
    assert st(hass, f"switch.{M}_template_remove_confirm").state == "off"
    # a removed starter isn't added back
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert not hass.config_entries.async_get_entry(entry.entry_id).runtime_data.template_id("Holiday - Halloween")
    # the Screensaver User can't remove
    mgr = hass.config_entries.async_get_entry(entry.entry_id).runtime_data
    mgr.accounts["user"] = {"id": "u1"}
    assert browse.is_screensaver_user(mgr, Context(user_id="u1"))
    assert not browse.is_screensaver_user(mgr, Context(user_id="admin")) and not browse.is_screensaver_user(
        mgr, SimpleNamespace())


async def test_084_dashboard_entities_exist(hass, media):
    """Every fixed entity the shipped dashboard (v7.7) uses exists (Pairing mode, one screensaver)."""
    import re
    await _setup(hass, {"calendars": [], "screensavers": {"kitchen": "Kitchen"}, "access": "pairing"})
    y = open(os.path.join(os.path.dirname(browse.__file__), "dashboard", "screensaver_dashboard.yaml")).read()
    assert "Dashboard v7.7" in y.splitlines()[0]
    ids = set(re.findall(r"\b(?:select|text|button|switch|sensor|image|number|light|time|datetime|binary_sensor)"
                         r"\.ha_screensaver_[a-z0-9_]+", y))
    assert sorted(i for i in ids if hass.states.get(i) is None) == []
