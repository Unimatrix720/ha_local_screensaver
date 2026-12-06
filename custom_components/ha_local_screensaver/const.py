"""Constants for HA Local Screensaver."""

DOMAIN = "ha_local_screensaver"
VERSION = "0.3.1"            # keep in step with manifest.json and PAGE_VERSION in www/index.html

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
}

PHOTO_EXTENSIONS = (".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp")
PHOTO_MAX_SIZE = (2400, 1440)   # served photos are shrunk to fit this (tablets are 1200 px tall)
PHOTO_ORIGINAL_MAX_BYTES = 5 * 1024 * 1024   # if a photo can't be resized, send the original only below this size
CACHE_MAX_BYTES = 1024 * 1024 * 1024         # resized-photo cache limit (oldest-used removed first)
CACHE_MAX_AGE_DAYS = 30                       # cached copies not used for this long are removed
PAIR_CODE_MINUTES = 5                         # how long a pairing code on the tablet stays valid
PAIR_MAX_PENDING = 10                         # most pairing requests waiting at once
COOKIE_PREFIX = "hals_"                       # pairing cookie name = hals_<tablet>
COOKIE_MAX_AGE = 10 * 365 * 24 * 3600         # pairing lasts until you unpair the tablet
SHOWING_TIMEOUT = 20            # seconds without a check-in before "Showing" turns off
