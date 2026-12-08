"""Constants for the Lev e-ink frame integration."""

from __future__ import annotations

from typing import Final

DOMAIN: Final = "lev"
MANUFACTURER: Final = "Bookeen"
MODEL: Final = "Saraiva Lev"

# Config entry data.
CONF_DEVICE_ID: Final = "device_id"  # the Lev's Wi-Fi MAC, colon-separated lowercase
CONF_TOKEN: Final = "token"
CONF_PAIR_CODE: Final = "pair_code"
CONF_TOKEN_DELIVERED: Final = "token_delivered"
CONF_SERIAL: Final = "serial"
CONF_MODEL: Final = "model"
CONF_CODE: Final = "code"

# Config entry options.
CONF_SCHEDULE: Final = "work_schedule"
CONF_WEATHER: Final = "weather"
CONF_CALENDARS: Final = "calendars"
CONF_HOME_ENTITIES: Final = "home_entities"
CONF_LIGHTS: Final = "lights"
CONF_PEOPLE: Final = "people"
CONF_ART_FOLDER: Final = "art_folder"
DEFAULT_ART_FOLDER: Final = "lev"

# What the Lev shows.
MODE_AUTOMATIC: Final = "automatic"
MODE_DASHBOARD: Final = "dashboard"
MODE_ART: Final = "art"
MODES: Final = [MODE_AUTOMATIC, MODE_DASHBOARD, MODE_ART]

KIND_DASHBOARD: Final = "dashboard"
KIND_ART: Final = "art"
KINDS: Final = [KIND_DASHBOARD, KIND_ART]

ROTATION_SHUFFLE: Final = "shuffle"
ROTATION_FIXED: Final = "fixed"
ROTATIONS: Final = [ROTATION_SHUFFLE, ROTATION_FIXED]

# One-shot requests carried by the next wake response.
ACTION_NONE: Final = "none"
ACTIONS: Final = [ACTION_NONE, "usb", "adb", "stock", "reboot"]

DEFAULT_REFRESH_MINUTES: Final = 15
DEFAULT_ART_MINUTES: Final = 30
MIN_SLEEP: Final = 60  # seconds
ART_EARLY: Final = 90  # rotate art this many seconds early rather than a whole cycle late
ONLINE_GRACE: Final = 300  # seconds after the expected wake before the Lev counts as late

# Panel geometry, portrait, as the Lev reports it when it does not say otherwise.
SCREEN_WIDTH: Final = 758
SCREEN_HEIGHT: Final = 1024
FORMAT_GRAY4: Final = "gray4"
FORMAT_GRAY8: Final = "gray8"
FORMATS: Final = [FORMAT_GRAY4, FORMAT_GRAY8]
ROTATIONS_DEG: Final = [0, 90, 180, 270]

API_PREFIX: Final = "/api/lev"
PAIR_TTL: Final = 15 * 60  # forget a pairing request after this long without a poll
PAIR_MAX: Final = 8  # pending pairing requests kept at once

IMAGE_EXTENSIONS: Final = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp"}
IMAGE_SCAN_INTERVAL: Final = 120  # seconds
STORAGE_VERSION: Final = 1
