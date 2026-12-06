"""Constants for the displayd integration."""

from __future__ import annotations

import logging
from typing import Final

LOGGER: Final = logging.getLogger(__package__)
DOMAIN: Final = "displayd"

CONF_URL: Final = "url"
CONF_TOKEN: Final = "token"
CONF_SCAN_INTERVAL: Final = "scan_interval"
CONF_PROBE: Final = "probe"
CONF_SPECIAL_MINUTES: Final = "special_minutes"

DEFAULT_SCAN_INTERVAL: Final = 60
DEFAULT_PROBE: Final = True
DEFAULT_SPECIAL_MINUTES: Final = 30
MAX_SPECIAL_MINUTES: Final = 1440
MIN_SCAN_INTERVAL: Final = 15
MAX_SCAN_INTERVAL: Final = 3600

PLATFORMS: Final = [
    "binary_sensor",
    "button",
    "notify",
    "number",
    "select",
    "sensor",
]

# Service names.
SERVICE_SEND_TEXT: Final = "send_text"
SERVICE_CLEAR: Final = "clear"
SERVICE_SET_BRIGHTNESS: Final = "set_brightness"
SERVICE_PLAY_GIF: Final = "play_gif"
SERVICE_SEND_FRAMES: Final = "send_frames"
SERVICE_TRIGGER_SPECIAL: Final = "trigger_special"
SERVICE_CANCEL_SPECIAL: Final = "cancel_special"
SERVICE_START_BUS: Final = "start_bus"
SERVICE_STOP_BUS: Final = "stop_bus"

# Service fields.
ATTR_PANEL: Final = "panel"
ATTR_CONFIG_ENTRY: Final = "config_entry_id"
ATTR_TEXT: Final = "text"
ATTR_COLOR: Final = "color"
ATTR_FONT: Final = "font"
ATTR_SPEED: Final = "speed"
ATTR_ALIGN: Final = "align"
ATTR_SCROLL: Final = "scroll"
ATTR_DURATION_SECONDS: Final = "duration_seconds"
ATTR_REPEAT: Final = "repeat"
ATTR_STACK: Final = "stack"
ATTR_WAKEUP: Final = "wakeup"
ATTR_ICON: Final = "icon"
ATTR_PERCENT: Final = "percent"
ATTR_URL: Final = "url"
ATTR_FRAMES: Final = "frames"
ATTR_FRAME_DELAY_MS: Final = "frame_delay_ms"
ATTR_CONDITION: Final = "condition"
ATTR_DURATION_MINUTES: Final = "duration_minutes"
ATTR_BOARD: Final = "board"

ALIGNMENTS: Final = ["left", "center", "right"]

# Entity keys, used for unique ids and translations.
KEY_CONNECTIVITY: Final = "connectivity"
KEY_IDLE: Final = "idle"
KEY_BRIGHTNESS: Final = "brightness"
KEY_CLEAR: Final = "clear"
KEY_SPECIAL: Final = "special"
KEY_NOTIFY: Final = "notify"

SPECIAL_OFF: Final = "off"
