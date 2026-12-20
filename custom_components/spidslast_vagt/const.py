"""Constants for Smart Spidslast- & Tarifvagt."""

from __future__ import annotations

from homeassistant.const import Platform

DOMAIN = "spidslast_vagt"
NAME = "Smart Spidslast- & Tarifvagt"

PLATFORMS: list[Platform] = [
    Platform.BINARY_SENSOR,
    Platform.SENSOR,
    Platform.SWITCH,
    Platform.NUMBER,
]

# Configuration keys
CONF_POWER_SENSOR = "power_sensor"
CONF_PRICE_SENSOR = "price_sensor"
CONF_POWER_LIMIT_W = "power_limit_w"
CONF_HYSTERESIS_W = "hysteresis_w"
CONF_SHED_DELAY_S = "shed_delay_s"
CONF_RESTORE_DELAY_S = "restore_delay_s"
CONF_PEAK_START = "peak_start"
CONF_PEAK_END = "peak_end"
CONF_PRICE_LIMIT = "price_limit"
CONF_PAUSE_ON_PEAK = "pause_on_peak"
CONF_FLEXIBLE_LOADS = "flexible_loads"

# Defaults
DEFAULT_POWER_LIMIT_W = 10000.0
DEFAULT_HYSTERESIS_W = 1000.0
DEFAULT_SHED_DELAY_S = 30
DEFAULT_RESTORE_DELAY_S = 120
DEFAULT_PEAK_START = "17:00"
DEFAULT_PEAK_END = "21:00"
DEFAULT_PRICE_LIMIT = 3.0
DEFAULT_PAUSE_ON_PEAK = True
DEFAULT_FLEXIBLE_LOADS: list[str] = []

# Evaluation interval (seconds)
EVAL_INTERVAL_S = 15

# Status enum values
STATUS_OK = "ok"
STATUS_PEAK_TARIFF = "peak_tariff"
STATUS_OVERLOAD_SHEDDING = "overload_shedding"
STATUS_MANUAL_OVERRIDE = "manual_override"

STATUS_OPTIONS = [
    STATUS_OK,
    STATUS_PEAK_TARIFF,
    STATUS_OVERLOAD_SHEDDING,
    STATUS_MANUAL_OVERRIDE,
]

# Pause reasons
REASON_OVERLOAD = "overload"
REASON_PEAK_TARIFF = "peak_tariff"

# Job statuses
JOB_STATUS_SCHEDULED = "scheduled"
JOB_STATUS_RUNNING = "running"
JOB_STATUS_COMPLETED = "completed"
JOB_STATUS_CANCELLED = "cancelled"

# Services
SERVICE_SCHEDULE_CHEAPEST = "schedule_cheapest"
SERVICE_CANCEL_JOB = "cancel_job"
SERVICE_RESTORE_ALL = "restore_all"

# Cheapest window horizons (hours)
DEFAULT_WINDOW_HORIZONS = (1, 2, 3, 4)
DEFAULT_LOOKAHEAD_HOURS = 24
