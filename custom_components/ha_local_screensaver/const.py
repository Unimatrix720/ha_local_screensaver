"""Constants for HA Local Screensaver."""

DOMAIN = "ha_local_screensaver"
VERSION = "0.4.4"            # keep in step with manifest.json and PAGE_VERSION in www/index.html

PLATFORMS = ["select", "switch", "number", "sensor", "binary_sensor", "button", "text", "time"]

DEFAULT_KEY = "default"      # settings key for the "Default Screensaver" device
TABLET_PREFIX = "tablet:"    # device key of a paired tablet = "tablet:<id>"
DEFAULT_FOLDER = "Screensaver"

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
CLOCK_POSITION = ["Over photo", "Top of cards"]
CLOCK_STYLE = ["Shadow", "Darker shadow", "Glow", "Panel"]
CARD_ORDER = ["Weather on top", "Calendar on top"]
PHOTO_ORDER = ["Random", "Sequential, continue", "Sequential, from start"]
CORNER_OR_CARDS = ["Bottom corner", "Card stack"]       # Alarm position and Controls position
ALARM_POSITION = CORNER_OR_CARDS
PHOTO_LOOK_MAX = 15          # Photo edge fade / corner radius: 0-15 % of the photo's shorter side
RETIRED_SETTINGS = ("photo_edges", "edge_medium", "edge_soft", "photo_corners")   # replaced by the sliders in 0.3.5
CONTROLS_TEXT_MAX = 40
NO_WEATHER = "Not picked"    # Weather entity option when none is picked
WEATHER_CARD = ["Off", "Current", "Forecast", "Current and forecast"]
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
    "show_clock": True,
    "weather_card": "Current and forecast",   # replaces Weather visible + Weather current only (0.4.2)
    "show_calendar": True,
    "clock_position": "Over photo",
    "clock_style": "Glow",
    "card_order": "Weather on top",
    "card_width": 32,
    "photo_interval": 60,
    "photo_order": "Random",   # or A to Z: continue where the tablet left off, or from the start each time
    "agenda_days": 7,
    "weather_entity": "",      # filled in with the only weather entity, if there's exactly one
    "photo_folder": DEFAULT_FOLDER,
    "show_alarm": True,        # only used once an alarm panel is set in Configure -> Alarm
    "alarm_position": "Bottom corner",
    "photo_edge_fade": 2,      # % of the photo's shorter side that fades out (0 = hard edges)
    "photo_corner_radius": 3.5,  # % of the photo's shorter side (about 3.5 matches the cards)
    "calendars_on": [],        # calendars shown (from the ones picked in Configure -> Calendars)
    "controls_visible": False,
    "controls_position": "Bottom corner",
    "controls_text": "",       # empty = "<Screensaver name> Controls" (or "Room Controls" on the Default)
    "clock_weather": False,    # weather icon + current temperature next to the time
}
OLD_WEATHER_SETTINGS = ("show_weather", "weather_current_only")   # replaced by weather_card in 0.4.2
NOT_FOLLOWED = ("controls_text",)   # each screensaver has its own; the Default's only labels the Default

# Setting -> the name of its entity, for the "<name> reset" buttons and the reset action
SETTING_NAMES = {
    "alarm_position": "Alarm position",
    "show_alarm": "Alarm visible",
    "agenda_days": "Calendar days",
    "calendars_on": "Calendar",
    "show_calendar": "Calendar visible",
    "card_order": "Card order",
    "card_side": "Card side",
    "card_width": "Card width",
    "clock_position": "Clock position",
    "clock_style": "Clock style",
    "clock_weather": "Clock weather",
    "show_clock": "Clock visible",
    "controls_position": "Controls position",
    "controls_text": "Controls text",
    "controls_visible": "Controls visible",
    "photo_corner_radius": "Photo corner radius",
    "photo_edge_fade": "Photo edge fade",
    "photo_folder": "Photo folder",
    "photo_interval": "Photo interval",
    "photo_order": "Photo order",
    "weather_card": "Weather card",
    "weather_entity": "Weather entity",
}

# Install-wide settings on the Default device (no following, no reset)
INSTALL_SETTINGS = {"nightly_rescan": True, "nightly_rescan_time": "03:00"}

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
