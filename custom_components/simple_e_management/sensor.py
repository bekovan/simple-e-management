"""Sensor platform for Simple Energy Management."""

from dataclasses import dataclass
from typing import TYPE_CHECKING

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
)
from homeassistant.const import (
    PERCENTAGE,
    UnitOfElectricCurrent,
    UnitOfEnergy,
    UnitOfPower,
)

from .const import CONF_CHARGER_POWER_ENTITY, CONF_INVERTER_POWER_ENTITY
from .entity import SimpleEnergyEntity

if TYPE_CHECKING:
    from collections.abc import Callable

    from homeassistant.config_entries import ConfigEntry
    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
    from homeassistant.helpers.typing import StateType

    from .coordinator import SimpleEnergyCoordinator


def _progress(coordinator: SimpleEnergyCoordinator) -> float:
    """Return charge progress as a percentage."""
    if not coordinator.data or coordinator.target_kwh <= 0:
        return 0.0
    added = coordinator.data.decision.session_energy_kwh
    if added is None:
        return 0.0
    return min(100.0, max(0.0, added / coordinator.target_kwh * 100))


STATUS_OPTIONS = (
    "off",
    "surplus",
    "surplus_start_delay",
    "surplus_stop_delay",
    "below_minimum",
    "surplus_unavailable",
    "minimal",
    "user_defined",
    "target_reached",
    "soc_target_reached",
    "grid_limit_delay",
    "grid_limit_active",
    "grid_limit_recovery",
    "unknown_mode",
)


@dataclass(frozen=True, kw_only=True)
class SEMSensorEntityDescription(SensorEntityDescription):
    """Describe an overview sensor backed by coordinator data."""

    value_fn: Callable[[SimpleEnergyCoordinator], StateType]


SENSORS: tuple[SEMSensorEntityDescription, ...] = (
    SEMSensorEntityDescription(
        key="surplus_power",
        translation_key="surplus_power",
        device_class=SensorDeviceClass.POWER,
        native_unit_of_measurement=UnitOfPower.WATT,
        icon="mdi:transmission-tower-export",
        value_fn=lambda coordinator: (
            coordinator.data.decision.surplus_w if coordinator.data else None
        ),
    ),
    SEMSensorEntityDescription(
        key="session_energy",
        translation_key="session_energy",
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        suggested_display_precision=2,
        icon="mdi:ev-station",
        value_fn=lambda coordinator: (
            coordinator.data.decision.session_energy_kwh if coordinator.data else None
        ),
    ),
    SEMSensorEntityDescription(
        key="charge_target",
        translation_key="charge_target",
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        suggested_display_precision=2,
        icon="mdi:target",
        value_fn=lambda coordinator: coordinator.target_kwh,
    ),
    SEMSensorEntityDescription(
        key="charge_progress",
        translation_key="charge_progress",
        native_unit_of_measurement=PERCENTAGE,
        suggested_display_precision=0,
        icon="mdi:progress-check",
        value_fn=_progress,
    ),
    SEMSensorEntityDescription(
        key="recommended_current",
        translation_key="recommended_current",
        device_class=SensorDeviceClass.CURRENT,
        native_unit_of_measurement=UnitOfElectricCurrent.AMPERE,
        suggested_display_precision=1,
        icon="mdi:current-ac",
        value_fn=lambda coordinator: (
            coordinator.data.decision.desired_current_a if coordinator.data else None
        ),
    ),
    SEMSensorEntityDescription(
        key="status",
        translation_key="status",
        device_class=SensorDeviceClass.ENUM,
        options=list(STATUS_OPTIONS),
        icon="mdi:information-outline",
        value_fn=lambda coordinator: (
            coordinator.data.decision.reason if coordinator.data else None
        ),
    ),
)

OPTIONAL_SENSORS: tuple[SEMSensorEntityDescription, ...] = (
    SEMSensorEntityDescription(
        key="pv_power",
        translation_key="pv_power",
        device_class=SensorDeviceClass.POWER,
        native_unit_of_measurement=UnitOfPower.WATT,
        icon="mdi:solar-power",
        value_fn=lambda coordinator: (
            coordinator.data.snapshot.pv_power_w if coordinator.data else None
        ),
    ),
    SEMSensorEntityDescription(
        key="charger_power",
        translation_key="charger_power",
        device_class=SensorDeviceClass.POWER,
        native_unit_of_measurement=UnitOfPower.WATT,
        icon="mdi:ev-plug-type2",
        value_fn=lambda coordinator: (
            coordinator.data.snapshot.charger_power_w if coordinator.data else None
        ),
    ),
    SEMSensorEntityDescription(
        key="car_soc",
        translation_key="car_soc",
        device_class=SensorDeviceClass.BATTERY,
        native_unit_of_measurement=PERCENTAGE,
        suggested_display_precision=0,
        icon="mdi:battery",
        value_fn=lambda coordinator: (
            coordinator.data.snapshot.car_soc_pct if coordinator.data else None
        ),
    ),
)


async def async_setup_entry(
    _hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the overview sensors."""
    coordinator: SimpleEnergyCoordinator = entry.runtime_data

    entities = [SEMSensor(coordinator, description) for description in SENSORS]
    if entry.data.get(CONF_INVERTER_POWER_ENTITY):
        entities.append(SEMSensor(coordinator, OPTIONAL_SENSORS[0]))
    if entry.data.get(CONF_CHARGER_POWER_ENTITY):
        entities.append(SEMSensor(coordinator, OPTIONAL_SENSORS[1]))
    if coordinator.car_soc_entity:
        entities.append(SEMSensor(coordinator, OPTIONAL_SENSORS[2]))
    async_add_entities(entities)


class SEMSensor(SimpleEnergyEntity, SensorEntity):
    """Overview sensor exposed by Simple Energy Management."""

    entity_description: SEMSensorEntityDescription

    def __init__(
        self,
        coordinator: SimpleEnergyCoordinator,
        description: SEMSensorEntityDescription,
    ) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> StateType:
        """Return the current value from the coordinator."""
        return self.entity_description.value_fn(self.coordinator)
