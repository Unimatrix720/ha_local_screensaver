"""Constants for HA Local Screensaver."""

DOMAIN = "ha_local_screensaver"
VERSION = "0.10.0b5"            # keep in step with manifest.json and PAGE_VERSION in www/index.html

PLATFORMS = ["select", "switch", "number", "sensor", "binary_sensor", "button", "text", "time", "datetime", "light",
             "image"]

DEFAULT_KEY = "default"      # settings key for the "Default Screensaver" device
MANAGE_KEY = "@manage"      # 0.6.0: the Screensaver Management device (dashboard Management tab)
DASH_KEY = "@dashboards"     # the Dashboard Management device (0.6.1 name): which Management parts show, sidebar
DASH_URL = "screensaver-dashboard"   # the built-in read-only dashboard's address (/screensaver-dashboard)
DASH_TITLE = "Screensaver"
DASH_FILE = "dashboard/screensaver_dashboard.yaml"   # in the integration's folder; also served for copying
# Dashboard Management switches: (field, name, icon). All on to start with. (Tablet access and pairing is its own
# switch: it's Configure > Access > Allow dashboard pairing, off to start with.)
DASH_SWITCHES = [("sidebar", "Sidebar dashboard", "mdi:view-dashboard"),
                 ("calendars", "Calendars", "mdi:calendar-multiple"),
                 ("alarm", "Alarm", "mdi:shield-home"),
                 ("photos", "Photos", "mdi:image-multiple"),
                 ("screens", "Screensavers", "mdi:monitor-dashboard"),
                 ("remove_screensaver", "Remove screensaver", "mdi:delete"),
                 ("remove_tablet", "Remove device", "mdi:link-off"),
                 ("show_codes", "Show pairing codes", "mdi:numeric"),
                 ("online_calendars", "Online calendars", "mdi:calendar-cloud"),
                 # 0.7.0 Kiosk Mode (NemesisRE/kiosk-mode) for the Screensaver User / Manager logins
                 ("devices", "Devices", "mdi:tablet-cellphone"),                 # 0.8.0
                 ("device_schedules", "Device Schedules", "mdi:brightness-auto"),  # 0.8.0
                 ("kiosk_mode", "Kiosk Mode integration", "mdi:cellphone-lock"),
                 ("kiosk_enabled", "Kiosk Mode enabled", "mdi:lock"),
                 ("manager_sidebar", "Manager sidebar", "mdi:dock-left")]
DASH_OFF = {"kiosk_mode", "manager_sidebar"}   # these start off; the others on
TABLET_PREFIX = "tablet:"    # device key of a paired tablet = "tablet:<id>"
DEFAULT_FOLDER = "Screensaver"
LOGO_FOLDER = "Screensaver Logos"   # in /media; the Logo source list shows the images in it
IMAGES_FOLDER = "Screensaver Images"   # in /media; the Message header / Message footer lists show the images in it

# Options stored on the config entry (set in Configure)
OPT_CALENDARS = "calendars"          # calendars the screensavers may use (each gets a switch)
OPT_SCREENSAVERS = "screensavers"    # {slug: display name}
OPT_TABLETS_OLD = "tablets"          # before 0.4.0: the screensavers were called tablets
OPT_INSTALL_NAME = "install_name"    # "Default Screensaver <install name>"
OPT_PHOTO_LIBRARY = "photo_library"  # folder (under /media) whose subfolders the Photo folder select offers
OPT_ACCESS = "access"        # ACCESS_OPEN or ACCESS_PAIRING
ACCESS_OPEN = "open"         # any device on the home network can open a screensaver's address
ACCESS_PAIRING = "pairing"   # each tablet must be paired once (code on screen, approved in Configure)

# Select option labels (these are also what automations see)
CARD_SIDE = ["Right", "Left"]
CLOCK_STYLE = ["Shadow", "Darker shadow", "Glow", "Panel"]
# Card positions (0.4.5): every item has one pick list: Not shown, its special place (if any), or 1-7 in the card stack
NOT_SHOWN = "Not shown"
OVER_PHOTO = "Over photo"
ABOVE_PHOTO = "Above photo"          # 0.6.7: the clock gets its own band; the photo shrinks to fit under it
BOTTOM_LEFT = "Bottom left corner"   # 0.6.7: fixed screen corners (Logo, Alarm, Controls side by side)
BOTTOM_RIGHT = "Bottom right corner"
BOTTOM_CORNER = "Bottom corner"      # before 0.6.7 (the photo side's corner): moved to Bottom left/right
BOTTOM_OF_CARDS = "Bottom of cards"  # before 0.6.7 (under the cards): moved to the card side's corner
STACK_NUMBERS = [str(n) for n in range(1, 8)]
# 0.6.8 Card layout: Card 1-5 and Bottom left / right 1-3 pickers set these positions (1 = the very corner)
CARD_SLOTS = 5
CORNER_SLOTS = 3
LEFT = "Bottom left"
RIGHT = "Bottom right"
CORNER_SPOTS = [f"{side} {n}" for side in (LEFT, RIGHT) for n in range(1, CORNER_SLOTS + 1)]
POSITIONS = {   # setting: (entity name, special places, icon)
    "clock_position": ("Clock position", (OVER_PHOTO, ABOVE_PHOTO), "mdi:clock-outline"),
    "logo_position": ("Logo position", (BOTTOM_LEFT, BOTTOM_RIGHT), "mdi:image-outline"),
    "weather_position": ("Weather position", (), "mdi:weather-partly-cloudy"),
    "calendar_position": ("Calendar position", (), "mdi:calendar"),
    "message_position": ("Message position", (), "mdi:message-text-outline"),
    "alarm_position": ("Alarm position", (BOTTOM_LEFT, BOTTOM_RIGHT), "mdi:shield-home-outline"),
    # Bottom left / right corner (0.6.7): the screen's corner, with or without cards; items in the same corner sit
    # side by side, from the corner inward: Controls, Alarm, Logo
    "controls_position": ("Controls position", (BOTTOM_LEFT, BOTTOM_RIGHT), "mdi:gesture-tap-button"),
}
CARD_NUMBERS = [str(n) for n in range(1, CARD_SLOTS + 1)]
TIE_ORDER = ["clock", "logo", "weather", "calendar", "message", "alarm", "controls"]   # same number: this order
LAYOUT = 9                   # 9 = 0.6.8 Card 1-5 and Bottom left / right 1-3 (numbered corners)
                             # stored settings layout: 3 = card positions (0.4.5), 4 = 0.4.10 names and IDs,
                             # 8 = 0.6.7 Bottom left / right corners (from Bottom corner / Bottom of cards)
                             # 5 = 0.5.0 header/footer colors (images already picked keep their own colors),
                             # 6 = 0.5.1 Message image 1 header / 2 footer names and IDs, starter templates,
                             # 7 = 0.5.2 starter templates get Card look and Message height
OLD_LAYOUT_SETTINGS = ("show_clock", "show_calendar", "card_order", "show_alarm", "controls_visible")
CALENDAR_STYLE = ["Agenda", "Now and next"]
LOGO_BACKING = ["None", "Shadow", "Darker shadow", "Glow", "Dark card", "Light card"]   # Logo style
LOGO_EXTENSIONS = (".png", ".svg", ".webp", ".jpg", ".jpeg", ".gif")
NO_CALENDAR = "None"
# Message board (0.4.8): the photo area shows the messages instead (or a plain color)
BACKGROUND = ["Photos", "Message board", "Color"]
MESSAGE_BOARD = "Message board"
SOLID_COLOR = "Color"        # was "Solid color" (0.4.8-0.4.9): it can be a gradient
BOARD_STYLE = ["Solid", "Radial", "Top to bottom", "Diagonal left to right", "Diagonal right to left"]   # Background style
OLD_DIAGONAL = "Diagonal"     # before 0.5.7 (= Diagonal left to right)
SAME_AS_TITLE = "Same as title"         # Message content font: use the title's font
BOARD_EMPTY = ["Photos", "Color", "Default message"]   # Background when no message (Color: with header and footer)
# Message font: shown name -> font file stem in www/fonts ("" = the tablet's own font, as before 0.4.8)
MESSAGE_FONTS = {"Standard": "", "Great Vibes": "great-vibes", "Dancing Script": "dancing-script",
                 "Playfair Display": "playfair-display", "Tinos": "tinos", "Lora": "lora", "Montserrat": "montserrat",
                 "Inter": "inter", "Comic Neue": "comic-neue", "Bebas Neue": "bebas-neue", "Caveat": "caveat"}
MESSAGE_SIZE = ["Small", "Medium", "Large", "Extra large"]
MESSAGE_ALIGN = ["Center", "Left", "Right"]
CARD_LOOK = ["Dark", "Light", "Match background"]   # Match background: light cards on a light board
COLOR_MAX = 30
# Color names the color boxes take besides #hex codes
COLOR_NAMES = {"white": "#ffffff", "black": "#000000", "navy": "#1f3350", "midnight": "#0e1a2e", "charcoal": "#2b2b2b",
               "gray": "#808080", "grey": "#808080", "silver": "#c0c0c0", "cream": "#f4efe6", "ivory": "#fffff0",
               "beige": "#f5f5dc", "gold": "#c9a25a", "yellow": "#ffe3b3", "orange": "#f2a541", "red": "#8c1c2c",
               "maroon": "#5c1020", "burgundy": "#6d1a2a", "pink": "#f6c6d0", "purple": "#4b2a6b",
               "lavender": "#d9cdef", "blue": "#1e4f8c", "sky": "#bfe0f5", "teal": "#1d5c5a", "green": "#1f5130",
               "sage": "#c8d5b9", "forest": "#173d26", "brown": "#5a3d1e", "tan": "#d2b48c"}
MESSAGE_MAX = 255
PHOTO_ORDER = ["Random", "Sequential, continue", "Sequential, from start"]
CORNER_OR_CARDS = ["Bottom corner", "Card stack"]       # Alarm position and Controls position
ALARM_POSITION = CORNER_OR_CARDS
PHOTO_LOOK_MAX = 15          # Photo edge fade / corner radius: 0-15 % of the photo's shorter side
RETIRED_SETTINGS = ("photo_edges", "edge_medium", "edge_soft", "photo_corners")   # replaced by the sliders in 0.3.5
CONTROLS_TEXT_MAX = 40
NO_WEATHER = "Not picked"    # Weather entity option when none is picked
WEATHER_CARD = ["Current", "Forecast", "Current and forecast"]   # hidden = Weather position: Not shown
PHOTO_FOLDER_MAX = 255
OPT_ALARM_PANEL = "alarm_panel"   # the alarm panel for the whole install ("" or missing = none)
OPT_ALARM_ICONS = "alarm_icons"   # {alarm entity: {mode: icon}}; modes not listed use the automatic icon
# Alarm modes in the order shown, with the supported_features bit HA uses for each (None = always there)
ALARM_MODES = [("armed_home", 1), ("armed_away", 2), ("armed_night", 4), ("armed_vacation", 32),
               ("armed_custom_bypass", 16), ("disarmed", None)]
ALARM_ICON_AUTO = "automatic"
ALARM_ICONS = ["shield_home", "shield_lock", "shield_moon", "shield_star", "shield_check", "shield", "shield_off"]

DEFAULT_SETTINGS = {
    "card_side": "Right",
    "clock_position": OVER_PHOTO,
    "logo_position": NOT_SHOWN,
    "weather_position": "1",
    "calendar_position": "2",
    "message_position": "3",
    "alarm_position": "Bottom left 1",     # only used once an alarm panel is set in Configure -> Alarm
    "controls_position": NOT_SHOWN,
    "weather_card": "Current and forecast",
    "clock_style": "Glow",
    "clock_24h": False,
    "clock_date": True,        # 0.6.7: show the date under the time
    "clock_size": 100,         # 0.6.7: % of the usual size (time, date and clock weather together)
    "message_card_always": False,   # 0.6.7: keep the message card (template look) when there's no message
    "calendar_style": "Agenda",
    "card_width": 32,
    "photo_interval": 60,
    "photo_order": "Random",   # or A to Z: continue where the tablet left off, or from the start each time
    "agenda_days": 7,
    "weather_entity": "",      # filled in with the only weather entity, if there's exactly one
    "photo_folder": DEFAULT_FOLDER,
    "photo_edge_fade": 2,      # % of the photo's shorter side that fades out (0 = hard edges)
    "photo_corner_radius": 3.5,  # % of the photo's shorter side (about 3.5 matches the cards)
    "calendars_on": [],        # calendars shown (from the ones picked in Configure -> Calendars)
    "controls_text": "",       # empty = "<Screensaver name> Controls" (or "Room Controls" on the Default)
    "clock_weather": False,    # weather icon + current temperature next to the time
    "photo_sync": False,       # every tablet on the screensaver shows the same photo at the same moment
    "logo_file": "",           # file name in /media/Screensaver Logos (PNG/SVG); cached like photos
    "logo_size": 7,            # % of screen height
    "logo_backing": "Dark card",
    "message_text": "",        # the quick message's title (each screensaver its own; the Default's shows everywhere)
    "message_content": "",     # the quick message's smaller second line
    "message_ends": "",        # ISO time the quick message clears itself ("" = stays until cleared)
    "message_calendar": "",    # calendar whose current events are shown as messages
    "background": "Photos",    # Photos, Message board (messages big in the photo area) or Solid color
    "board_style": "Radial",   # Solid, Radial, Top to bottom, Diagonal
    "board_color": "#1f3350",  # Background color 1 (#hex)
    "board_color2": "",        # Background color 2 (#hex; "" = off: one color)
    # 0.9.1: the Color background's own colors (templates never change these; the board's are part of its look)
    "color_bg": "#1f3350", "color_bg2": "", "color_bg_style": "Radial",
    "board_empty": "Photos",   # Background when no message: Photos, Color (with header and footer), Default message
    "board_default": "",       # Message default title: shown when none
    "board_default_content": "",   # Message default content
    "message_font": "Standard",    # Message title font
    "message_content_font": SAME_AS_TITLE,
    "message_size": "Large",
    "message_align": "Center",
    "message_color": "#ffffff",    # Message color 1 title
    "message_color2": "",          # Message color 2 content ("" = off: same as the title)
    "message_rotate": 10,      # seconds each message shows when several are active
    "header_file": "",         # image in /media/Screensaver Images above the message
    "header_size": 12,         # % of screen height
    "footer_file": "",         # image below the message
    "footer_size": 6,
    "card_look": "Dark",       # Dark (as before), Light glass cards, or Match background (by the board's colors)
    "message_height": 47,      # where the title sits: 0 = as low as fits, 100 = as high as fits (47: just above middle)
    "message_fade": 0.8,       # seconds to fade between messages (background, header, footer, message); 0 = instant
    "footer_position": "Under the message",   # Message image 2 footer: under the message, or at the bottom
    "message_card": "List",    # Message card style: List (all messages) or Rotate (one at a time, template look)
    "header_color": "#d9b76a", # Message header color: one-color images drawn in it ("" = off: the image's own colors)
    "footer_color": "#d9b76a",
    "message_template": "",    # id of the Message template the board uses ("" = None: this screensaver's own look)
    "footer_color_follow": False,   # 0.9.2: the footer uses the header's color (or, header off, the image's own)
    "footer_file_follow": False,    # 0.9.2: the footer is the header's partner ("… header" -> "… footer"), when there is one
    "message_template_base": "",    # 0.9.2: the template this screensaver's own look was modified from (Back to the template)
}
OLD_WEATHER_SETTINGS = ("show_weather", "weather_current_only")   # replaced by weather_card in 0.4.2
# Each screensaver has its own (the Default's Controls text only labels the Default; the Default's messages show on
# every screen in addition to a screensaver's own)
NOT_FOLLOWED = ("controls_text", "message_text", "message_content", "message_ends", "message_calendar")
NO_RESET_BUTTON = ("message_text", "message_content", "message_ends", "message_calendar")   # cleared, not reset; kept by Reset all

# Setting -> the name of its entity, for the "<name> reset" buttons and the reset action
SETTING_NAMES = {
    "alarm_position": "Alarm position",
    "background": "Background",
    "board_color": "Background color 1",
    "board_color2": "Background color 2",
    "board_style": "Background style",
    "color_bg": "Color background 1", "color_bg2": "Color background 2", "color_bg_style": "Color background style",
    "board_default": "Message default 1 title",
    "board_default_content": "Message default 2 content",
    "board_empty": "Background when no message",
    "header_color": "Message image 1 header color",
    "footer_color": "Message image 2 footer color",
    "footer_color_follow": "Message image 2 footer color same as header",
    "footer_file_follow": "Message image 2 footer matches header",
    "message_template": "Message template",
    "card_look": "Card look",
    "footer_file": "Message image 2 footer",
    "footer_size": "Message image 2 footer size",
    "header_file": "Message image 1 header",
    "header_size": "Message image 1 header size",
    "message_align": "Message align",
    "message_color": "Message color 1 title",
    "message_color2": "Message color 2 content",
    "message_content_font": "Message font 2 content",
    "message_font": "Message font 1 title",
    "message_rotate": "Message rotate",
    "message_height": "Message height",
    "message_fade": "Message fade",
    "footer_position": "Message image 2 footer position",
    "message_card": "Message card style",
    "message_size": "Message size",
    "agenda_days": "Calendar range",
    "calendars_on": "Calendars",
    "calendar_position": "Calendar position",
    "calendar_style": "Calendar style",
    "card_side": "Card side",
    "card_width": "Card width",
    "clock_24h": "Clock time 24-hour",
    "clock_date": "Clock date",
    "clock_size": "Clock size",
    "message_card_always": "Message card always",
    "clock_position": "Clock position",
    "clock_style": "Clock style",
    "clock_weather": "Clock weather",
    "controls_position": "Controls position",
    "controls_text": "Controls text",
    "logo_backing": "Logo style",
    "logo_file": "Logo source",
    "logo_position": "Logo position",
    "logo_size": "Logo size",
    "message_position": "Message position",
    "photo_sync": "Photo sync",
    "photo_corner_radius": "Photo corner radius",
    "photo_edge_fade": "Photo edge fade",
    "photo_folder": "Photo folder",
    "photo_interval": "Photo interval",
    "photo_order": "Photo order",
    "weather_card": "Weather style",
    "weather_entity": "Weather source",
    "weather_position": "Weather position",
}
OFFLINE_DEFAULT = 30          # minutes without a check-in before the offline repair (0 = never)

# Install-wide settings on the Default device (no following, no reset)
INSTALL_SETTINGS = {"nightly_rescan": True, "nightly_rescan_time": "03:00", "trash_keep_days": 30,
                    # 0.9.17: uploads kept as 4K masters
                    "upload_size": "4K", "keep_originals": False,
                    "starter_folders": False}    # 0.9.20: the default library's starter folders were made
# 0.9.17: each screen gets a copy in one of these sizes (long side), made ahead; bigger screens get the photo itself
UPLOAD_SIZES = {"4K": 3840, "8K": 7680, "Full size": 0}
STARTER_GENERAL = "General"          # 0.9.20: the default library's starter folders
STARTER_FOLDERS = (STARTER_GENERAL, "Seasonal/Winter", "Seasonal/Spring", "Seasonal/Summer", "Seasonal/Fall", "Screensavers")
OWN_FOLDERS = "Screensavers"        # screensavers' own photo folders: <library>/Screensavers/<name>
ORIGINALS_FOLDER = ".originals"      # Keep the originals: next to the masters, hidden (never a photo in the rotation)
CLOUD_BACKUP_LIMIT = 5 * 1024 ** 3   # Home Assistant Cloud backups: warn as the photos near this

PHOTO_EXTENSIONS = (".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp")
PHOTO_ORIGINAL_MAX_BYTES = 5 * 1024 * 1024   # if a photo can't be resized, copy the original only below this size
# Photo size for the whole install (Configure -> Photos). Photos shrink to fit inside the box, keeping their shape.
OPT_PHOTO_SIZE = "photo_size"
PHOTO_SIZES = {"1080p": (1920, 1080), "1440p": (2560, 1440), "4K": (3840, 2160)}
DEFAULT_PHOTO_SIZE = "4K"
CACHE_FOLDER = ".screensaver_cache"           # in the media folder; hidden, never offered as a photo folder
CACHE_INDEX = "index.json"                    # which copy belongs to which photo
STARTUP_RETRIES = (30, 60, 120, 300)          # seconds to wait between tries if the photo folder isn't ready at startup
PAIR_CODE_GRACE = 120                         # a pairing code expires this long after the tablet stops asking about it
PAIR_MAX_PENDING = 10                         # most pairing requests waiting at once (oldest dropped when full)
COOKIE_PREFIX = "hals_"                       # pairing cookie: hals_t_<tablet> (before 0.4.0: hals_<screensaver>)
COOKIE_MAX_AGE = 10 * 365 * 24 * 3600         # pairing lasts until you unpair the tablet
SHOWING_TIMEOUT = 20            # seconds without a check-in before "Page showing" turns off
SCHEMA = 2                      # stored settings layout (2 = 0.4.0: screensavers, tablets, per-setting following)

# 0.4.10: renamed so title and content sit side by side; their entity IDs are renamed once on upgrade
RENAMED_0410 = {"message_text": "Message text 1 title", "message_content": "Message text 2 content",
                "board_default": "Message default 1 title", "board_default_content": "Message default 2 content",
                "message_font": "Message font 1 title", "message_content_font": "Message font 2 content",
                "message_color": "Message color 1 title", "board_empty": "Background when no message"}

# 0.5.0 Message templates: named looks for the whole install, picked per screensaver or per calendar event
TEMPLATES_KEY = "templates"    # device key of the Message templates device (the dashboard editor)
LOOK_FIELDS = ("board_color", "board_color2", "board_style", "message_font", "message_content_font", "message_color",
               "message_color2", "message_size", "message_align", "header_file", "header_size", "header_color",
               "footer_file", "footer_size", "footer_color", "card_look", "message_height", "footer_position",
               "footer_color_follow", "footer_file_follow")
TINT_GOLD = "#d9b76a"          # Message header / footer color when turned on
NO_TEMPLATE = "None"           # Message template: this screensaver's own look
NEW_TEMPLATE = "New"           # Template (editor): start a new one
PREVIEW_OFF = "Off"            # Template preview on: no tablet shows the draft
PREVIEW_SECONDS = 120          # how long tablets show the draft
TEMPLATE_NAME_MAX = 40
WIZARD_PREVIEW_SECONDS = 3600  # a Configure test link works this long
STARTER_IMAGES = "images"      # folder in the integration with the starter headers/footers ("Category - Name.svg")

# 0.5.1
LOGO_HEADER = "@logo"          # Message image 1 header: the screensaver's own logo (its Logo source), in its own colors
SCREENSAVER_LOGO = "Screensaver logo"
STARTER_TEMPLATES = "starter_templates.json"   # templates added once at setup ("Category - Name")
# Header before footer on the device page (A-Z): names and entity IDs change once on upgrade
RENAMED_051 = {"header_file": "Message image 1 header", "header_size": "Message image 1 header size",
               "header_color": "Message image 1 header color", "footer_file": "Message image 2 footer",
               "footer_size": "Message image 2 footer size", "footer_color": "Message image 2 footer color"}

# 0.5.4
FOOTER_POSITION = ["Under the message", "At the bottom"]
MESSAGE_CARD = ["List", "Rotate"]   # Rotate: a small Message board in the card, one message at a time

# 0.5.6 Screensaver Editor: one device for the dashboard that edits any screensaver (or the Default), then Save
EDITOR_KEY = "@editor"         # device key of the Screensaver Editor (can't clash with a screensaver's slug)
LIVE_FIELDS = ("message_text", "message_content", "message_ends")   # the quick message: changes right away, no Save
# Settings a screensaver file leaves out: they only mean something on one install (or are the message itself)
EXPORT_SKIP = ("photo_folder", "message_calendar", "calendars_on", "message_text", "message_content", "message_ends",
               "message_template_base")   # 0.9.4: an ID that only means something on this install

# 0.5.7
SAMPLE_COUNT = 3               # sample messages the Screensaver Editor's previews rotate through
NEW_NAME_MAX = 40
UPLOAD_KINDS = ("logo", "header", "footer", "photo")
OPT_EDIT_STARTERS = "edit_starter_templates"   # 0.9.8 Configure > Message templates: the shipped templates can be changed (on)
OPT_DASHBOARD_PAIRING = "dashboard_pairing"   # Configure > Access: tablets can be paired on the Screensaver Editor
PAIR_FAIL_MAX = 5              # wrong codes on the dashboard before pairing there pauses
PAIR_FAIL_PAUSE = 300          # seconds it pauses

# 0.5.8 calendars: a list on each screen (Calendar add / remove), not a switch per calendar
CALENDAR_ADD_PICK = "Pick to add"
CALENDAR_REMOVE_PICK = "Pick to remove"
NEW_START = ["Start fresh", "Copy"]   # New screensaver start: follows the Default, or a copy of the one being edited
PHOTO_UPLOAD_MAX = 80 * 1024 * 1024    # one photo from Add photos (before it's shrunk)
PHOTO_UPLOAD_TYPES = (".jpg", ".jpeg", ".png", ".webp", ".heic", ".heif")   # HEIC: when pillow-heif is available
