"""Constants for the Simple Energy Management integration."""

from logging import Logger, getLogger
from typing import Final

from homeassistant.const import Platform

LOGGER: Logger = getLogger(__package__)

DOMAIN: Final = "simple_e_management"

# Config entry data keys (source entities selected in the config flow).
CONF_P1_POWER_ENTITY: Final = "p1_power_entity"
CONF_CHARGER_ENERGY_ENTITY: Final = "charger_energy_entity"
CONF_CHARGER_CURRENT_LIMIT_ENTITY: Final = "charger_current_limit_entity"
CONF_INVERTER_POWER_ENTITY: Final = "inverter_power_entity"
CONF_CHARGER_POWER_ENTITY: Final = "charger_power_entity"
CONF_CHARGER_CHARGING_ENTITY: Final = "charger_charging_entity"
CONF_CAR_SOC_ENTITY: Final = "car_soc_entity"
CONF_GRID_POWER_ENTITY: Final = "grid_power_entity"
CONF_AIRCO_ENTITY_1: Final = "airco_entity_1"
CONF_AIRCO_ENTITY_2: Final = "airco_entity_2"
CONF_AIRCO_ENTITY_3: Final = "airco_entity_3"
AIRCO_ENTITY_SLOTS: Final = (
    CONF_AIRCO_ENTITY_1,
    CONF_AIRCO_ENTITY_2,
    CONF_AIRCO_ENTITY_3,
)
CONF_PHASES: Final = "phases"

# Supported charger phase configurations and the default.
# Existing entries without this setting keep the three-phase behaviour.
DEFAULT_PHASES: Final = 3
SUPPORTED_PHASES: Final = (1, 3)

# Config entry options (user controls, persisted across restarts).
OPTION_MODE: Final = "mode"
OPTION_TARGET: Final = "target_kwh"
OPTION_TARGET_SOC: Final = "target_soc_pct"
OPTION_GRID_POWER_LIMIT_W: Final = "grid_power_limit_w"
OPTION_MANUAL_CURRENT: Final = "manual_current_a"
OPTION_MIN_CURRENT: Final = "min_current_a"
OPTION_START_DELAY_S: Final = "start_delay_s"
OPTION_STOP_DELAY_S: Final = "stop_delay_s"
OPTION_AIRCO_SHED_DELAY_S: Final = "airco_shed_delay_s"
OPTION_AIRCO_STEP_DELAY_S: Final = "airco_step_delay_s"
OPTION_AIRCO_RESTORE_DELAY_S: Final = "airco_restore_delay_s"

MODE_OFF: Final = "off"
MODE_SURPLUS: Final = "surplus"
MODE_MINIMAL: Final = "minimal"
MODE_USER: Final = "user"
CHARGE_MODES: Final = (MODE_OFF, MODE_SURPLUS, MODE_MINIMAL, MODE_USER)

DEFAULT_MODE: Final = MODE_OFF
DEFAULT_TARGET: Final = 0.0
DEFAULT_TARGET_SOC: Final = 0.0
DEFAULT_GRID_POWER_LIMIT_W: Final = 0.0
DEFAULT_MANUAL_CURRENT: Final = 6.0
DEFAULT_MIN_CURRENT: Final = 6.0
DEFAULT_START_DELAY_S: Final = 0.0
DEFAULT_STOP_DELAY_S: Final = 0.0
DEFAULT_AIRCO_SHED_DELAY_S: Final = 60.0
DEFAULT_AIRCO_STEP_DELAY_S: Final = 30.0
DEFAULT_AIRCO_RESTORE_DELAY_S: Final = 300.0
DEFAULT_SCAN_INTERVAL: Final = 10

MAX_DELAY_S: Final = 1800.0
DELAY_STEP_S: Final = 5.0
MAX_AIRCO_DELAY_S: Final = 3600.0
AIRCO_DELAY_STEP_S: Final = 10.0

MAX_CURRENT_A: Final = 32.0
MAX_TARGET_KWH: Final = 200.0
MAX_TARGET_SOC: Final = 100.0
TARGET_SOC_STEP: Final = 1.0
MAX_GRID_POWER_LIMIT_W: Final = 20000.0
GRID_POWER_LIMIT_STEP_W: Final = 100.0
GRID_OVER_DELAY_S: Final = 180.0
GRID_RECOVERY_S: Final = 120.0
GRID_CURRENT_STEP_A: Final = 0.5
MIN_CURRENT_CHANGE_A: Final = 0.5

PLATFORMS: Final = (
    Platform.SENSOR,
    Platform.NUMBER,
    Platform.SELECT,
    Platform.BINARY_SENSOR,
)
