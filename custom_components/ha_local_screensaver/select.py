"""Select settings: positions of every item, card side and look, clock style, weather card, calendar style, photo
order, logo backing, background and the Message board's font, size, alignment, header and footer, message calendar,
weather, photo folder, and each tablet's screensaver."""
from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import (CALENDAR_ADD_PICK, CALENDAR_REMOVE_PICK, EDITOR_KEY, SAMPLE_COUNT, FOOTER_POSITION, MESSAGE_CARD, LOGO_HEADER, SCREENSAVER_LOGO, NEW_TEMPLATE, NO_TEMPLATE, PREVIEW_OFF, TEMPLATES_KEY, BACKGROUND, BOARD_EMPTY, BOARD_STYLE, CALENDAR_STYLE, CARD_LOOK, CARD_SIDE, CLOCK_STYLE, DEFAULT_KEY,
                    IMAGES_FOLDER, LOGO_BACKING, MESSAGE_ALIGN, MESSAGE_FONTS, MESSAGE_SIZE, NO_CALENDAR, NO_WEATHER,
                    PHOTO_ORDER, SAME_AS_TITLE, TABLET_PREFIX, WEATHER_CARD)
import collections
import functools
import os

from .manager import IMG_PREFIX
from . import layout, manage
from .entity import ScreensaverEntity, screen_keys, tablet_keys

FIXED = [
    ("clock_style", "Clock style", CLOCK_STYLE, "mdi:format-color-highlight"),
    ("weather_card", "Weather style", WEATHER_CARD, "mdi:card-text-outline"),
    ("calendar_style", "Calendar style", CALENDAR_STYLE, "mdi:calendar-clock"),
    ("photo_order", "Photo order", PHOTO_ORDER, "mdi:sort-alphabetical-ascending"),
    ("logo_backing", "Logo style", LOGO_BACKING, "mdi:image-filter-black-white"),
    ("board_style", "Background style", BOARD_STYLE, "mdi:gradient-horizontal"),
    ("color_bg_style", "Color background style", BOARD_STYLE, "mdi:gradient-vertical"),   # 0.9.1
    ("message_font", "Message font 1 title", list(MESSAGE_FONTS), "mdi:format-font"),
    ("message_content_font", "Message font 2 content", [SAME_AS_TITLE] + list(MESSAGE_FONTS), "mdi:format-font"),
    ("message_size", "Message size", MESSAGE_SIZE, "mdi:format-size"),
    ("message_align", "Message align", MESSAGE_ALIGN, "mdi:format-align-center"),
    ("footer_position", "Message image 2 footer position", FOOTER_POSITION, "mdi:format-vertical-align-bottom"),
    ("message_card", "Message card style", MESSAGE_CARD, "mdi:card-text-outline"),
]
CONTROLS = [   # under Controls (no category): what staff change most
    ("card_side", "Card side", CARD_SIDE, "mdi:view-split-vertical"),
    ("card_look", "Card look", CARD_LOOK, "mdi:invert-colors"),
    ("background", "Background", BACKGROUND, "mdi:image-text"),
    ("board_empty", "Background when no message", BOARD_EMPTY, "mdi:message-off-outline"),
]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, add: AddEntitiesCallback) -> None:
    mgr = entry.runtime_data
    ents: list[SelectEntity] = []
    for key in screen_keys(mgr) + [EDITOR_KEY]:
        ents += [FixedSelect(mgr, key, f, n, o, i) for f, n, o, i in FIXED]
        ents += [CardSideSelect(mgr, key, f, n, o, i) for f, n, o, i in CONTROLS]
        # 0.6.8 Card layout: Card 1-5, Bottom left / right 1-3 and the clock's place (the old per-item position
        # lists are gone; each item page shows where it is)
        ents += [SlotSelect(mgr, key, f"slot_{f}", n, val, is_corner) for f, n, val, is_corner in layout.SLOTS]
        ents.append(ClockPlaceSelect(mgr, key, "clock_position", "Clock position"))
        ents += [WeatherSelect(mgr, key, "weather_entity", "Weather source"),
                 FolderSelect(mgr, key, "photo_folder", "Photo folder"),
                 LogoSelect(mgr, key, "logo_source", "Logo source"),
                 ImageSelect(mgr, key, "header_file", "Message image 1 header"),
                 ImageSelect(mgr, key, "footer_file", "Message image 2 footer"),
                 MessageCalendarSelect(mgr, key, "message_calendar", "Message calendar")]
        ents.append(TemplateSelect(mgr, key, "message_template", "Message template"))
        ents += [CalendarPickSelect(mgr, key, "calendar_add", "Calendar show add", True),
                 CalendarPickSelect(mgr, key, "calendar_remove", "Calendar show remove", False)]
    ents += [EditorPickSelect(mgr, EDITOR_KEY, "editor_screensaver", "Screensaver"),
             EditorPreviewOnSelect(mgr, EDITOR_KEY, "editor_preview_on", "Preview on")]
    ents += [SampleTemplateSelect(mgr, EDITOR_KEY, i) for i in range(SAMPLE_COUNT)]
    ents.append(NewStartSelect(mgr, EDITOR_KEY, "new_start", "New screensaver start"))
    ents.append(NewTemplateStartSelect(mgr, TEMPLATES_KEY, "new_template_start", "New template start"))
    ents.append(TemplateForAllSelect(mgr, TEMPLATES_KEY, "template_for_all", "Template for all screens"))
    # editor pairing: always made (0.6.2), unavailable while dashboard pairing is off
    ents.append(PairScreensaverSelect(mgr, EDITOR_KEY, "pair_screensaver", "Pairing screensaver"))
    ents += [TabletScreensaverSelect(mgr, key, "screensaver", "Assigned screensaver") for key in tablet_keys(mgr)]
    # The Message templates device (dashboard editor for managers): the template being edited, its look, preview
    t = TEMPLATES_KEY
    ents += [DraftSelect(mgr, t, "template", "Template"), PreviewOnSelect(mgr, t, "template_preview_on",
                                                                            "Template preview on")]
    ents += [FixedSelect(mgr, t, f, n, o, i) for f, n, o, i in FIXED + CONTROLS if f in LOOK_SELECTS]
    ents += [ImageSelect(mgr, t, "header_file", "Message image 1 header"),
             ImageSelect(mgr, t, "footer_file", "Message image 2 footer")]
    ents += manage.entities(mgr, "select")
    add(ents)

LOOK_SELECTS = ("board_style", "message_font", "message_content_font", "message_size", "message_align", "card_look",
                "footer_position")


class FixedSelect(ScreensaverEntity, SelectEntity):
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, mgr, key, field, name, options, icon) -> None:
        super().__init__(mgr, key, field, name)
        self._attr_options = list(options)
        self._attr_icon = icon

    @property
    def current_option(self) -> str | None:
        return self.mgr.get(self.key, self.field)

    async def async_select_option(self, option: str) -> None:
        self.mgr.set(self.key, self.field, option)


class SlotSelect(ScreensaverEntity, SelectEntity):
    """Card layout (0.6.8): which item is in Card N / Bottom left N / Bottom right N. Picking an item moves it here
    (it leaves its old place, and what was here comes off the screen); None empties the slot."""
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, mgr, key, field, name, slot: str, is_corner: bool) -> None:
        super().__init__(mgr, key, field, name)
        self._slot = slot
        self._items = layout.CORNER_ITEMS if is_corner else layout.CARD_ITEMS
        self._attr_icon = "mdi:arrow-bottom-left-bold-box-outline" if slot.startswith("Bottom left") else \
            "mdi:arrow-bottom-right-bold-box-outline" if is_corner else "mdi:numeric-" + slot + "-box-outline"

    def _shown(self) -> list[str]:
        return [i for i in self._items if self.mgr.alarm_panel or i != "alarm"]

    @property
    def options(self) -> list[str]:
        return [layout.EMPTY] + [layout.LABELS[i] for i in self._shown()]

    @property
    def current_option(self) -> str | None:
        item = layout.in_slot(self.mgr.positions(self.key), self._slot, bool(self.mgr.alarm_panel))
        return layout.LABELS[item] if item in self._shown() else layout.EMPTY

    async def async_select_option(self, option: str) -> None:
        item = next((i for i in self._shown() if layout.LABELS[i] == option), None)
        self.mgr.set_slot(self.key, self._slot, item)


class ClockPlaceSelect(ScreensaverEntity, SelectEntity):
    """Clock position (0.6.8): Over photo, Above photo or Not shown. In the stack: pick Clock for a Card slot on
    Card layout (shown here as In the stack (Card N)); picking a place here takes it out of the stack."""
    _attr_entity_category = EntityCategory.CONFIG
    _attr_icon = "mdi:clock-outline"

    def _stack(self) -> str | None:
        pos = self.mgr.get(self.key, "clock_position")
        return layout.IN_STACK.format(pos) if layout.card_number(pos) else None

    @property
    def options(self) -> list[str]:
        return layout.CLOCK_PLACES + ([self._stack()] if self._stack() else [])

    @property
    def current_option(self) -> str | None:
        return self._stack() or self.mgr.get(self.key, "clock_position")

    async def async_select_option(self, option: str) -> None:
        if option in layout.CLOCK_PLACES:
            self.mgr.set(self.key, "clock_position", option)


class CardSideSelect(FixedSelect):
    """Card side, Card look and Background sit under Controls (with Card width)."""
    _attr_entity_category = None


class LogoSelect(ScreensaverEntity, SelectEntity):
    """The logo: None or an image in /media/Screensaver Logos (add files over the Samba share; a new file shows after
    the next photo rescan). Follows the Default until a screensaver picks its own."""
    _attr_entity_category = EntityCategory.CONFIG
    _attr_icon = "mdi:image-outline"

    @property
    def options(self) -> list[str]:
        opts = [NO_CALENDAR] + list(self.mgr.logo_files)
        cur = self.mgr.get(self.key, "logo_file")
        if cur and cur not in opts:
            opts.append(cur)                      # removed from the folder: still shown, logo hidden
        from .browse import narrow  # noqa: PLC0415
        return narrow(self.mgr, self.key, "logo_file", opts, [NO_CALENDAR, cur or NO_CALENDAR])  # 0.8.4 Find logo

    @property
    def current_option(self) -> str | None:
        return self.mgr.get(self.key, "logo_file") or NO_CALENDAR

    @property
    def extra_state_attributes(self) -> dict:
        cur = self.mgr.get(self.key, "logo_file")
        found = bool(cur and cur in self.mgr.logo_files)
        err = self.mgr.logo_errors.get(cur) if cur else None
        if cur and not found:
            err = err or "file not found in Screensaver Logos"
        return {"found": found and not err, "error": err}

    async def async_select_option(self, option: str) -> None:
        self.mgr.set(self.key, "logo_file", "" if option == NO_CALENDAR else option)


def image_labels(files: list[str]) -> dict[str, str]:
    """Pick list label -> file: "Holiday - Christmas trees" (the file type only shown when two files share a name).
    0.8.5: worked out once per list of files (it was rebuilt, slowly, for every pick list on every update)."""
    return dict(_image_labels(tuple(files)))


@functools.lru_cache(maxsize=8)
def _image_labels(files: tuple[str, ...]) -> tuple[tuple[str, str], ...]:
    stems = [os.path.splitext(f)[0] for f in files]
    counts = collections.Counter(stems)
    return tuple(((stem if counts[stem] == 1 else f), f) for stem, f in zip(stems, files))


class ImageSelect(ScreensaverEntity, SelectEntity):
    @property
    def entity_registry_enabled_default(self) -> bool:
        """0.8.5: only the Screensaver Editor's and Message Templates' pickers are on to start with. Each
        screensaver's own (and the Default's) carry the whole 580-picture list to every dashboard for nothing:
        the dashboard sets them through the editor. Turn one back on in Settings › Entities if needed."""
        return self.key in (EDITOR_KEY, TEMPLATES_KEY)

    """Message header / footer: None or an image in /media/Screensaver Images (shown on the Message board above /
    below the message; a new file shows after the next photo rescan). The starter images are named
    "Category - Name", so the list groups itself."""
    _attr_entity_category = EntityCategory.CONFIG
    _attr_icon = "mdi:image-area"

    def _labels(self) -> dict[str, str]:
        files = list(self.mgr.image_files)
        cur = self.mgr.get(self.key, self.field)
        if cur and cur not in files and cur != LOGO_HEADER:
            files.append(cur)                     # removed from the folder: still shown, image hidden
        logo = {SCREENSAVER_LOGO: LOGO_HEADER} if self.field == "header_file" else {}
        return {**logo, **image_labels(files)}    # header: Screensaver logo = the screensaver's own Logo source

    @property
    def options(self) -> list[str]:
        from .browse import narrow  # noqa: PLC0415
        opts = [NO_CALENDAR] + list(self._labels())
        return narrow(self.mgr, self.key, self.field, opts, [NO_CALENDAR, self.current_option])   # 0.8.4 Find

    @property
    def current_option(self) -> str | None:
        cur = self.mgr.get(self.key, self.field)
        return next((lbl for lbl, f in self._labels().items() if f == cur), NO_CALENDAR) if cur else NO_CALENDAR

    @property
    def extra_state_attributes(self) -> dict:
        cur = self.mgr.get(self.key, self.field)
        found = bool(cur and cur in self.mgr.image_files)
        err = self.mgr.logo_errors.get(IMG_PREFIX + cur) if cur else None
        if cur and not found:
            err = err or f"file not found in {IMAGES_FOLDER}"
        return {"found": found and not err, "error": err}

    async def async_select_option(self, option: str) -> None:
        self.mgr.set(self.key, self.field, "" if option == NO_CALENDAR else self._labels().get(option, option))


class TemplateSelect(ScreensaverEntity, SelectEntity):
    """Message template: None (this screensaver's own Message board look) or a template made in Configure or on the
    Message Templates device. Follows the Default like the other settings. Shown under Controls."""
    _attr_icon = "mdi:palette-swatch-variant"

    @property
    def options(self) -> list[str]:
        return [NO_TEMPLATE] + self.mgr.template_names()

    @property
    def current_option(self) -> str | None:
        t = self.mgr.templates.get(self.mgr.get(self.key, self.field))
        return t["name"] if t else NO_TEMPLATE

    async def async_select_option(self, option: str) -> None:
        self.mgr.set(self.key, self.field, self.mgr.template_id(option) or "")


class DraftSelect(ScreensaverEntity, SelectEntity):
    """Template (Message Templates device): the template to edit, or New. Its look loads into the entities below;
    nothing shows on any screen until Template save."""
    _attr_icon = "mdi:palette-swatch-variant"

    @property
    def options(self) -> list[str]:
        return [NEW_TEMPLATE] + self.mgr.template_names()

    @property
    def current_option(self) -> str | None:
        t = self.mgr.templates.get(self.mgr.draft.get("id") or "")
        return t["name"] if t else NEW_TEMPLATE

    async def async_select_option(self, option: str) -> None:
        self.mgr.pick_draft(option)


class PreviewOnSelect(ScreensaverEntity, SelectEntity):
    """Template preview on: a screensaver whose tablets show the template being edited for 2 minutes (then this goes
    back to Off by itself). Changes to the template show on them within 5 seconds."""
    _attr_icon = "mdi:eye-outline"

    def _labels(self) -> dict[str, str]:
        return {self.mgr.screen_label(k): k for k in self.mgr.screen_keys()}

    @property
    def options(self) -> list[str]:
        return [PREVIEW_OFF] + list(self._labels())

    @property
    def current_option(self) -> str | None:
        p = self.mgr.preview_on
        return self.mgr.screen_label(p["key"]) if p and self.mgr.previewing(p["key"]) else PREVIEW_OFF

    @property
    def extra_state_attributes(self) -> dict:
        p = self.mgr.preview_on
        return {"until": p["until"].isoformat() if p else None}

    async def async_select_option(self, option: str) -> None:
        self.mgr.set_preview_on(self._labels().get(option))


class WeatherSelect(ScreensaverEntity, SelectEntity):
    """Filled in automatically when HA has exactly one weather entity; otherwise pick one here."""
    _attr_entity_category = EntityCategory.CONFIG
    _attr_icon = "mdi:weather-partly-cloudy"

    @property
    def options(self) -> list[str]:
        opts = [NO_WEATHER] + self.mgr.weather_choices()
        cur = self.mgr.get(self.key, self.field)
        if cur and cur not in opts:
            opts.append(cur)                      # removed from HA: still shown, and the repair says so
        return opts

    @property
    def current_option(self) -> str | None:
        return self.mgr.get(self.key, self.field) or NO_WEATHER

    async def async_select_option(self, option: str) -> None:
        self.mgr.set(self.key, self.field, "" if option == NO_WEATHER else option)


class MessageCalendarSelect(ScreensaverEntity, SelectEntity):
    """A calendar (Google, Outlook, Local Calendar...) whose current events show as messages: title = the message,
    description = a smaller second line. Each screensaver its own; the Default's show on every screen too."""
    _attr_icon = "mdi:calendar-text"

    def _own(self) -> str:
        return self.mgr._own(self.key).get(self.field) or ""

    @property
    def options(self) -> list[str]:
        opts = [NO_CALENDAR] + sorted(self.hass.states.async_entity_ids("calendar"))
        cur = self._own()
        if cur and cur not in opts:
            opts.append(cur)
        return opts

    @property
    def current_option(self) -> str | None:
        return self._own() or NO_CALENDAR

    async def async_select_option(self, option: str) -> None:
        self.mgr.set(self.key, self.field, "" if option == NO_CALENDAR else option)


class FolderSelect(ScreensaverEntity, SelectEntity):
    """The photo library and its subfolders (Configure -> Photo library). Shown under Controls."""
    _attr_icon = "mdi:folder-image"

    @property
    def options(self) -> list[str]:
        opts = list(self.mgr.folders)
        cur = self.mgr.get(self.key, self.field)
        if cur and cur not in opts:
            opts.append(cur)
        return opts

    @property
    def current_option(self) -> str | None:
        return self.mgr.get(self.key, self.field)

    async def async_select_option(self, option: str) -> None:
        self.mgr.set(self.key, self.field, option)


class TabletScreensaverSelect(ScreensaverEntity, SelectEntity):
    """Which screensaver this tablet shows. Change it to move the tablet to another room."""
    _attr_entity_category = EntityCategory.CONFIG
    _attr_icon = "mdi:monitor-shimmer"

    @property
    def _tid(self) -> str:
        return self.key[len(TABLET_PREFIX):]

    def _labels(self) -> dict[str, str]:
        return {self.mgr.screen_label(k): k for k in self.mgr.screen_keys()}

    @property
    def options(self) -> list[str]:
        return list(self._labels())

    @property
    def current_option(self) -> str | None:
        return self.mgr.screen_label(self.mgr.screen_for_tablet(self._tid))

    async def async_select_option(self, option: str) -> None:
        self.mgr.set_tablet_screensaver(self._tid, self._labels().get(option, DEFAULT_KEY))


class EditorPickSelect(ScreensaverEntity, SelectEntity):
    """Screensaver (Screensaver Editor): the screensaver to edit, or Default. Its settings load into the editor's
    entities; nothing changes on the tablets until Editor save (the message text excepted)."""
    _attr_icon = "mdi:tablet-dashboard"

    def _labels(self) -> dict[str, str]:
        return {self.mgr.screen_label(k): k for k in self.mgr.screen_keys()}

    @property
    def options(self) -> list[str]:
        return list(self._labels())

    @property
    def current_option(self) -> str | None:
        return self.mgr.screen_label(self.mgr.ed_key)

    async def async_select_option(self, option: str) -> None:
        self.mgr.pick_editor(self._labels().get(option, DEFAULT_KEY))


class EditorPreviewOnSelect(EditorPickSelect):
    """Preview on (Screensaver Editor): a screensaver whose tablets show the editor's draft for 2 minutes (then this
    goes back to Off by itself)."""
    _attr_icon = "mdi:eye-outline"

    @property
    def options(self) -> list[str]:
        return [PREVIEW_OFF] + list(self._labels())

    @property
    def current_option(self) -> str | None:
        p = self.mgr.ed_show
        return self.mgr.screen_label(p["key"]) if p and self.mgr.editor_showing(p["key"]) else PREVIEW_OFF

    @property
    def extra_state_attributes(self) -> dict:
        p = self.mgr.ed_show
        return {"until": p["until"].isoformat() if p else None}

    async def async_select_option(self, option: str) -> None:
        self.mgr.set_editor_show(self._labels().get(option))


class SampleTemplateSelect(ScreensaverEntity, SelectEntity):
    """Sample 1-3 template (Screensaver Editor): the template that sample message shows with (None = the
    screensaver's own look), like a calendar event's template line."""
    _attr_icon = "mdi:palette-swatch-variant"

    def __init__(self, mgr, key, index: int) -> None:
        super().__init__(mgr, key, f"sample_{index + 1}_template", f"Sample {index + 1} template")
        self.index = index

    @property
    def options(self) -> list[str]:
        return [NO_TEMPLATE] + self.mgr.template_names()

    @property
    def current_option(self) -> str | None:
        t = self.mgr.templates.get(self.mgr.samples[self.index]["template"])
        return t["name"] if t else NO_TEMPLATE

    async def async_select_option(self, option: str) -> None:
        self.mgr.set_sample(self.index, "template", self.mgr.template_id(option) or "")


class PairScreensaverSelect(EditorPickSelect):
    """Pairing screensaver (Screensaver Editor): the screensaver the tablet being paired shows."""

    @property
    def available(self) -> bool:          # 0.6.2: always made; unavailable while dashboard pairing is off
        return self.mgr.dashboard_pairing
    _attr_icon = "mdi:monitor-shimmer"

    @property
    def current_option(self) -> str | None:
        return self.mgr.screen_label(self.mgr.pair_form["screensaver"])

    async def async_select_option(self, option: str) -> None:
        self.mgr.pair_form["screensaver"] = self._labels().get(option, DEFAULT_KEY)
        self.mgr._notify(self.key)


class CalendarPickSelect(ScreensaverEntity, SelectEntity):
    """Calendar add / Calendar remove (0.5.8): pick a calendar to add to this screen (from the ones picked in Configure
    > Calendars) or to take off it. The list goes back to "Pick to add" / "Pick to remove" right after. Calendars shown
    (sensor) lists what it shows. Scales to any number of calendars."""

    def __init__(self, mgr, key, field, name, add: bool) -> None:
        super().__init__(mgr, key, field, name)
        self.add = add
        self._attr_icon = "mdi:calendar-plus" if add else "mdi:calendar-remove"
        self._attr_entity_category = None if key == EDITOR_KEY else EntityCategory.CONFIG

    def _labels(self) -> dict[str, str]:
        shown = self.mgr.calendars_for(self.key)
        cals = [c for c in self.mgr.calendars if c not in shown] if self.add else shown
        return self.mgr.calendar_labels(cals)

    @property
    def options(self) -> list[str]:
        return [CALENDAR_ADD_PICK if self.add else CALENDAR_REMOVE_PICK] + list(self._labels())

    @property
    def current_option(self) -> str | None:
        return CALENDAR_ADD_PICK if self.add else CALENDAR_REMOVE_PICK

    async def async_select_option(self, option: str) -> None:
        cal = self._labels().get(option)
        if cal:
            self.mgr.set_calendar(self.key, cal, self.add)
        self.async_write_ha_state()


class NewStartSelect(ScreensaverEntity, SelectEntity):
    """New screensaver start (Screensaver Editor): Start fresh (follows the Default) or Copy of <the screensaver being
    edited> (unsaved changes included). Used by Create screensaver."""
    _attr_icon = "mdi:content-copy"

    def _copy(self) -> str:
        return f"Copy of {self.mgr.screen_label(self.mgr.ed_key)}"

    @property
    def options(self) -> list[str]:
        return ["Start fresh", self._copy()]

    @property
    def current_option(self) -> str | None:
        return self._copy() if self.mgr.ed_new_copy else "Start fresh"

    async def async_select_option(self, option: str) -> None:
        self.mgr.ed_new_copy = option.startswith("Copy")
        self.mgr._notify(self.key)


class NewTemplateStartSelect(ScreensaverEntity, SelectEntity):
    """New template start (Message Templates): Start fresh (the Default's look) or Copy of <the template being
    edited> (unsaved changes included). Used by Create template."""
    _attr_icon = "mdi:content-copy"

    def _copy(self) -> str:
        return f"Copy of {self.mgr.draft.get('name') or 'New template'}"

    @property
    def options(self) -> list[str]:
        return ["Start fresh", self._copy()]

    @property
    def current_option(self) -> str | None:
        return self._copy() if self.mgr.t_new_copy else "Start fresh"

    async def async_select_option(self, option: str) -> None:
        self.mgr.t_new_copy = option.startswith("Copy")
        self.mgr._notify(self.key)


class TemplateForAllSelect(ScreensaverEntity, SelectEntity):
    """Template for all screens (Message Templates): the Default's Message template, changed right away (screens
    with their own keep theirs). The same setting as the Default device's, with an ID that's the same on every
    install, for dashboards."""
    _attr_icon = "mdi:television-play"

    @property
    def options(self) -> list[str]:
        return [NO_TEMPLATE] + self.mgr.template_names()

    @property
    def current_option(self) -> str | None:
        t = self.mgr.templates.get(self.mgr.get(DEFAULT_KEY, "message_template"))
        return t["name"] if t else NO_TEMPLATE

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(self.mgr.async_add_listener(DEFAULT_KEY, self.async_write_ha_state))

    async def async_select_option(self, option: str) -> None:
        self.mgr.set(DEFAULT_KEY, "message_template", self.mgr.template_id(option) or "")
