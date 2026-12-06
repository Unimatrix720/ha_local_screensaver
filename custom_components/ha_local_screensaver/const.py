"""Constants for HA Local Screensaver."""

DOMAIN = "ha_local_screensaver"
VERSION = "0.3.3"            # keep in step with manifest.json and PAGE_VERSION in www/index.html

PLATFORMS = ["select", "switch", "number", "sensor", "binary_sensor", "button"]

DEFAULT_KEY = "default"      # settings key for the "Screensaver Default" device
DEFAULT_FOLDER = "Screensaver"

# Options stored on the config entry (set in Configure)
OPT_CALENDARS = "calendars"
OPT_TABLETS = "tablets"      # {slug: display name}
OPT_ACCESS = "access"        # ACCESS_OPEN or ACCESS_PAIRING
ACCESS_OPEN = "open"         # any device on the home network can open a tablet's screensaver
ACCESS_PAIRING = "pairing"   # each tablet must be paired once (code on screen, approved in Configure)

# Select option labels (these are also what automations see)
CARD_SIDE = ["Right", "Left"]
CLOCK_POSITION = ["Over photo", "Top of cards"]
CLOCK_STYLE = ["Shadow", "Darker shadow", "Glow", "Panel"]
CARD_ORDER = ["Weather on top", "Calendar on top"]
ALARM_POSITION = ["Bottom corner", "Card stack"]
PHOTO_EDGES = ["Hard", "Medium", "Soft"]            # Medium/Soft fade the photo's own edges inward
PHOTO_CORNERS = ["No radius", "Medium", "Strong"]
CORNER_RADIUS = {"No radius": 0.0, "Medium": 0.03, "Strong": 0.08}   # share of the photo's shorter side
OPT_ALARM_PANEL = "alarm_panel"   # the alarm panel for the whole install ("" or missing = none)
OPT_ALARM_ICONS = "alarm_icons"   # {alarm entity: {mode: icon}}; modes not listed use the automatic icon
# Alarm modes in the order shown, with the supported_features bit HA uses for each (None = always there)
ALARM_MODES = [("armed_home", 1), ("armed_away", 2), ("armed_night", 4), ("armed_vacation", 32),
               ("armed_custom_bypass", 16), ("disarmed", None)]
ALARM_ICON_AUTO = "automatic"
ALARM_ICONS = ["shield_home", "shield_lock", "shield_moon", "shield_star", "shield_check", "shield", "shield_off"]   # corner = bottom of the photo, on the side away from the cards

DEFAULT_SETTINGS = {
    "card_side": "Right",
    "show_clock": True,
    "show_weather": True,
    "show_calendar": True,
    "clock_position": "Over photo",
    "clock_style": "Glow",
    "card_order": "Weather on top",
    "card_width": 32,
    "photo_interval": 60,
    "agenda_days": 7,
    "weather_entity": "",      # empty = first weather entity in HA
    "photo_folder": DEFAULT_FOLDER,
    "show_alarm": True,        # only used once an alarm panel is set in Configure -> Alarm
    "alarm_position": "Bottom corner",
    "photo_edges": "Hard",
    "edge_medium": 3,          # % of the photo's shorter side faded when Photo edges is Medium
    "edge_soft": 10,           # ... and when it's Soft
    "photo_corners": "No radius",
}

PHOTO_EXTENSIONS = (".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp")
PHOTO_ORIGINAL_MAX_BYTES = 5 * 1024 * 1024   # if a photo can't be resized, copy the original only below this size
# Photo size for the whole install (Configure -> Photos). Photos shrink to fit inside the box, keeping their shape.
OPT_PHOTO_SIZE = "photo_size"
PHOTO_SIZES = {"1080p": (1920, 1080), "1440p": (2560, 1440), "4K": (3840, 2160)}
DEFAULT_PHOTO_SIZE = "1440p"
CACHE_FOLDER = ".screensaver_cache"           # in the media folder; hidden, never offered as a photo folder
CACHE_INDEX = "index.json"                    # which copy belongs to which photo
STARTUP_RETRIES = (30, 60, 120, 300)          # seconds to wait between tries if the photo folder isn't ready at startup
PAIR_CODE_GRACE = 120                         # a pairing code expires this long after the tablet stops asking about it
PAIR_MAX_PENDING = 10                         # most pairing requests waiting at once (oldest dropped when full)
COOKIE_PREFIX = "hals_"                       # pairing cookie name = hals_<tablet>
COOKIE_MAX_AGE = 10 * 365 * 24 * 3600         # pairing lasts until you unpair the tablet
SHOWING_TIMEOUT = 20            # seconds without a check-in before "Showing" turns off
