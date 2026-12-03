"""Constants for HA Local Screensaver."""

DOMAIN = "ha_local_screensaver"
VERSION = "1.0.1"            # keep in step with manifest.json and PAGE_VERSION in www/index.html

PLATFORMS = ["select", "switch", "number", "sensor", "binary_sensor", "button"]

DEFAULT_KEY = "default"      # settings key for the "Screensaver Default" device
DEFAULT_FOLDER = "Screensaver"

# Options stored on the config entry (set in Configure)
OPT_CALENDARS = "calendars"
OPT_TABLETS = "tablets"      # {slug: display name}

# Select option labels (these are also what automations see)
CARD_SIDE = ["Right", "Left"]
CLOCK_POSITION = ["Over photo", "Top of cards"]
CLOCK_STYLE = ["Shadow", "Darker shadow", "Glow", "Panel"]
CARD_ORDER = ["Weather on top", "Calendar on top"]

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
}

PHOTO_EXTENSIONS = (".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp")
PHOTO_MAX_SIZE = (2400, 1440)   # served photos are shrunk to fit this (tablets are 1200 px tall)
SHOWING_TIMEOUT = 20            # seconds without a check-in before "Showing" turns off
