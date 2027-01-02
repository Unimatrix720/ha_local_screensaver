"""The Studio's own fields (0.10.0b6).

Until b5 the Studio changed every setting through the Home Assistant entities of the Screensaver editor and Message
templates devices (the old dashboard's editor). From b6 it has its own copies of those fields: the same classes, so
every setting behaves exactly as before (options, limits, how a change is checked and saved), but made just for the
Studio and never added to Home Assistant. They read and write the manager directly.

This is what lets the next beta take the old dashboard and its entities away without touching the Studio.

Each field object has: .field (the setting's name), .key (EDITOR_KEY or TEMPLATES_KEY), .entity_id (only its first
part, the kind of control, is used: select, number, switch, text, light, datetime), ._attr_name (its label) and the
usual value/option properties and change methods of its kind.
"""
from __future__ import annotations

from .const import EDITOR_KEY, SAMPLE_COUNT, TEMPLATES_KEY


def _build(mgr) -> dict[str, dict[str, object]]:
    from . import layout  # noqa: PLC0415
    from . import datetime as dt_mod  # noqa: PLC0415
    from . import light as light_mod  # noqa: PLC0415
    from . import number as number_mod  # noqa: PLC0415
    from . import select as sel  # noqa: PLC0415
    from . import switch as sw  # noqa: PLC0415
    from . import text as txt  # noqa: PLC0415

    e, t = EDITOR_KEY, TEMPLATES_KEY
    made: list = []
    # ---- the screensaver editor (the same lists as each platform's editor part) ----
    made += [sel.FixedSelect(mgr, e, f, n, o, i) for f, n, o, i in sel.FIXED]
    made += [sel.CardSideSelect(mgr, e, f, n, o, i) for f, n, o, i in sel.CONTROLS]
    made += [sel.SlotSelect(mgr, e, f"slot_{f}", n, val, is_corner) for f, n, val, is_corner in layout.SLOTS]
    made += [sel.ClockPlaceSelect(mgr, e, "clock_position", "Clock position"),
             sel.WeatherSelect(mgr, e, "weather_entity", "Weather source"),
             sel.FolderSelect(mgr, e, "photo_folder", "Photo folder"),
             sel.LogoSelect(mgr, e, "logo_source", "Logo source"),
             sel.ImageSelect(mgr, e, "header_file", "Message image 1 header"),
             sel.ImageSelect(mgr, e, "footer_file", "Message image 2 footer"),
             sel.MessageCalendarSelect(mgr, e, "message_calendar", "Message calendar"),
             sel.TemplateSelect(mgr, e, "message_template", "Message template"),
             sel.CalendarPickSelect(mgr, e, "calendar_add", "Calendar show add", True),
             sel.CalendarPickSelect(mgr, e, "calendar_remove", "Calendar show remove", False),
             sel.EditorPickSelect(mgr, e, "editor_screensaver", "Screensaver"),
             sel.EditorPreviewOnSelect(mgr, e, "editor_preview_on", "Preview on"),
             sel.NewStartSelect(mgr, e, "new_start", "New screensaver start"),
             sel.PairScreensaverSelect(mgr, e, "pair_screensaver", "Pairing screensaver")]
    made += [sel.SampleTemplateSelect(mgr, e, i) for i in range(SAMPLE_COUNT)]
    made += [number_mod.SettingNumber(mgr, e, *n) for n in number_mod.NUMBERS]
    made += [sw.ShowSwitch(mgr, e, f, n, i) for f, n, i in sw.SHOW + sw.FOLLOW]
    made += [txt.ControlsText(mgr, e, "controls_text", "Controls text"),
             txt.PhotoFolderPath(mgr, e, "photo_folder_path", "Photo folder path"),
             txt.NewScreensaverName(mgr, e, "new_screensaver_name", "New screensaver name")]
    made += [txt.MessageText(mgr, e, f, n) for f, n in (("message_text", "Message text 1 title"),
                                                         ("message_content", "Message text 2 content"))]
    made += [txt.DefaultMessage(mgr, e, f, n) for f, n in (("board_default", "Message default 1 title"),
                                                           ("board_default_content", "Message default 2 content"))]
    made += [txt.PairText(mgr, e, f, n) for f, n in (("code", "Pairing code"), ("name", "Pairing device name"))]
    made += [txt.SampleText(mgr, e, i, f, n) for i in range(SAMPLE_COUNT) for f, n in (("text", "title"), ("sub", "content"))]
    made += [light_mod.ColorLight(mgr, e, f, n, i) for f, n, i in light_mod.COLORS]
    made.append(dt_mod.MessageEnds(mgr, e, "message_ends", "Message ends"))
    # ---- the Message templates editor ----
    made += [sel.NewTemplateStartSelect(mgr, t, "new_template_start", "New template start"),
             sel.TemplateForAllSelect(mgr, t, "template_for_all", "Template for all screens"),
             sel.DraftSelect(mgr, t, "template", "Template"),
             sel.PreviewOnSelect(mgr, t, "template_preview_on", "Template preview on"),
             sel.ImageSelect(mgr, t, "header_file", "Message image 1 header"),
             sel.ImageSelect(mgr, t, "footer_file", "Message image 2 footer")]
    made += [sel.FixedSelect(mgr, t, f, n, o, i) for f, n, o, i in sel.FIXED + sel.CONTROLS if f in sel.LOOK_SELECTS]
    made += [number_mod.SettingNumber(mgr, t, *n) for n in number_mod.NUMBERS
             if n[0] in ("header_size", "footer_size", "message_height")]
    made += [sw.ShowSwitch(mgr, t, f, n, i) for f, n, i in sw.FOLLOW]
    made.append(sw.PreviewCardsSwitch(mgr, t, "preview_cards", "Preview cards"))
    made += [txt.TemplateName(mgr, t, "name", "Template name"),
             txt.NewTemplateName(mgr, t, "new_template_name", "New template name")]
    made += [light_mod.ColorLight(mgr, t, f, n, i) for f, n, i in light_mod.COLORS if f not in light_mod.COLOR_BG]

    out: dict[str, dict[str, object]] = {e: {}, t: {}}
    for obj in made:
        obj.hass = mgr.hass
        obj.async_write_ha_state = _quiet          # never in Home Assistant: nothing to write
        obj.studio_field = True
        out[obj.key][obj.field] = obj
    return out


def _quiet() -> None:
    return None


def for_key(mgr, key: str = EDITOR_KEY) -> dict[str, object]:
    """The Studio's fields for the screensaver editor (EDITOR_KEY) or the template editor (TEMPLATES_KEY)."""
    cache = mgr.__dict__.get("_studio_fields")
    if cache is None:
        cache = mgr.__dict__["_studio_fields"] = _build(mgr)
    return cache.get(key, {})
