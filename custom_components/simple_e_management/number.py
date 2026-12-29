"""Number platform for Simple Energy Management."""

from dataclasses import dataclass
from typing import TYPE_CHECKING

from homeassistant.components.number import (
    NumberEntity,
    NumberEntityDescription,
    NumberMode,
)
from homeassistant.const import (
    PERCENTAGE,
    UnitOfElectricCurrent,
    UnitOfEnergy,
    UnitOfPower,
    UnitOfTime,
)

from .const import (
    AIRCO_DELAY_STEP_S,
    DELAY_STEP_S,
    GRID_POWER_LIMIT_STEP_W,
    MAX_AIRCO_DELAY_S,
    MAX_CURRENT_A,
    MAX_DELAY_S,
    MAX_GRID_POWER_LIMIT_W,
    MAX_TARGET_KWH,
    MAX_TARGET_SOC,
    TARGET_SOC_STEP,
)
from .entity import SimpleEnergyEntity

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from homeassistant.config_entries import ConfigEntry
    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

    from .coordinator import SimpleEnergyCoordinator


async def _set_target(coordinator: SimpleEnergyCoordinator, value: float) -> None:
    """Store a new charge target."""
    await coordinator.async_set_target(value)


async def _set_target_soc(coordinator: SimpleEnergyCoordinator, value: float) -> None:
    """Store a new EV battery SOC charge limit."""
    await coordinator.async_set_target_soc(value)


async def _set_grid_power_limit(
    coordinator: SimpleEnergyCoordinator, value: float
) -> None:
    """Store a new maximum grid import power."""
    await coordinator.async_set_grid_power_limit_w(value)


async def _set_manual(coordinator: SimpleEnergyCoordinator, value: float) -> None:
    """Store a new manual current."""
    await coordinator.async_set_manual_current(value)


async def _set_minimum(coordinator: SimpleEnergyCoordinator, value: float) -> None:
    """Store a new minimum current."""
    await coordinator.async_set_min_current(value)


async def _set_start_delay(coordinator: SimpleEnergyCoordinator, value: float) -> None:
    """Store a new surplus start delay."""
    await coordinator.async_set_start_delay(value)


async def _set_stop_delay(coordinator: SimpleEnergyCoordinator, value: float) -> None:
    """Store a new surplus stop delay."""
    await coordinator.async_set_stop_delay(value)


async def _set_airco_shed_delay(
    coordinator: SimpleEnergyCoordinator, value: float
) -> None:
    """Store a new air-conditioning shed delay."""
    await coordinator.async_set_airco_shed_delay(value)


async def _set_airco_step_delay(
    coordinator: SimpleEnergyCoordinator, value: float
) -> None:
    """Store a new delay between air-conditioning switch actions."""
    await coordinator.async_set_airco_step_delay(value)


async def _set_airco_restore_delay(
    coordinator: SimpleEnergyCoordinator, value: float
) -> None:
    """Store a new air-conditioning restore delay."""
    await coordinator.async_set_airco_restore_delay(value)


@dataclass(frozen=True, kw_only=True)
class SEMNumberEntityDescription(NumberEntityDescription):
    """Describe a user setting backed by the coordinator."""

    value_fn: Callable[[SimpleEnergyCoordinator], float]
    set_fn: Callable[[SimpleEnergyCoordinator, float], Awaitable[None]]


NUMBERS: tuple[SEMNumberEntityDescription, ...] = (
    SEMNumberEntityDescription(
        key="charge_target_input",
        translation_key="charge_target_input",
        native_min_value=0.0,
        native_max_value=MAX_TARGET_KWH,
        native_step=0.5,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        mode=NumberMode.BOX,
        icon="mdi:target",
        value_fn=lambda coordinator: coordinator.target_kwh,
        set_fn=_set_target,
    ),
    SEMNumberEntityDescription(
        key="target_soc_input",
        translation_key="target_soc_input",
        native_min_value=0.0,
        native_max_value=MAX_TARGET_SOC,
        native_step=TARGET_SOC_STEP,
        native_unit_of_measurement=PERCENTAGE,
        mode=NumberMode.BOX,
        icon="mdi:battery-charging",
        value_fn=lambda coordinator: coordinator.target_soc,
        set_fn=_set_target_soc,
    ),
    SEMNumberEntityDescription(
        key="grid_power_limit",
        translation_key="grid_power_limit",
        native_min_value=0.0,
        native_max_value=MAX_GRID_POWER_LIMIT_W,
        native_step=GRID_POWER_LIMIT_STEP_W,
        native_unit_of_measurement=UnitOfPower.WATT,
        mode=NumberMode.BOX,
        icon="mdi:transmission-tower",
        value_fn=lambda coordinator: coordinator.grid_power_limit_w,
        set_fn=_set_grid_power_limit,
    ),
    SEMNumberEntityDescription(
        key="manual_current",
        translation_key="manual_current",
        native_min_value=0.0,
        native_max_value=MAX_CURRENT_A,
        native_step=1.0,
        native_unit_of_measurement=UnitOfElectricCurrent.AMPERE,
        mode=NumberMode.BOX,
        icon="mdi:current-ac",
        value_fn=lambda coordinator: coordinator.manual_current_a,
        set_fn=_set_manual,
    ),
    SEMNumberEntityDescription(
        key="minimum_current",
        translation_key="minimum_current",
        native_min_value=0.0,
        native_max_value=MAX_CURRENT_A,
        native_step=1.0,
        native_unit_of_measurement=UnitOfElectricCurrent.AMPERE,
        mode=NumberMode.BOX,
        icon="mdi:current-ac",
        value_fn=lambda coordinator: coordinator.min_current_a,
        set_fn=_set_minimum,
    ),
    SEMNumberEntityDescription(
        key="surplus_start_delay",
        translation_key="surplus_start_delay",
        native_min_value=0.0,
        native_max_value=MAX_DELAY_S,
        native_step=DELAY_STEP_S,
        native_unit_of_measurement=UnitOfTime.SECONDS,
        mode=NumberMode.BOX,
        icon="mdi:timer-play-outline",
        value_fn=lambda coordinator: coordinator.start_delay_s,
        set_fn=_set_start_delay,
    ),
    SEMNumberEntityDescription(
        key="surplus_stop_delay",
        translation_key="surplus_stop_delay",
        native_min_value=0.0,
        native_max_value=MAX_DELAY_S,
        native_step=DELAY_STEP_S,
        native_unit_of_measurement=UnitOfTime.SECONDS,
        mode=NumberMode.BOX,
        icon="mdi:timer-stop-outline",
        value_fn=lambda coordinator: coordinator.stop_delay_s,
        set_fn=_set_stop_delay,
    ),
    SEMNumberEntityDescription(
        key="airco_shed_delay_s",
        translation_key="airco_shed_delay_s",
        native_min_value=0.0,
        native_max_value=MAX_AIRCO_DELAY_S,
        native_step=AIRCO_DELAY_STEP_S,
        native_unit_of_measurement=UnitOfTime.SECONDS,
        mode=NumberMode.BOX,
        icon="mdi:timer-play-outline",
        value_fn=lambda coordinator: coordinator.airco.shed_delay_s,
        set_fn=_set_airco_shed_delay,
    ),
    SEMNumberEntityDescription(
        key="airco_step_delay_s",
        translation_key="airco_step_delay_s",
        native_min_value=0.0,
        native_max_value=MAX_AIRCO_DELAY_S,
        native_step=AIRCO_DELAY_STEP_S,
        native_unit_of_measurement=UnitOfTime.SECONDS,
        mode=NumberMode.BOX,
        icon="mdi:timer-outline",
        value_fn=lambda coordinator: coordinator.airco.step_delay_s,
        set_fn=_set_airco_step_delay,
    ),
    SEMNumberEntityDescription(
        key="airco_restore_delay_s",
        translation_key="airco_restore_delay_s",
        native_min_value=0.0,
        native_max_value=MAX_AIRCO_DELAY_S,
        native_step=AIRCO_DELAY_STEP_S,
        native_unit_of_measurement=UnitOfTime.SECONDS,
        mode=NumberMode.BOX,
        icon="mdi:timer-stop-outline",
        value_fn=lambda coordinator: coordinator.airco.restore_delay_s,
        set_fn=_set_airco_restore_delay,
    ),
)


async def async_setup_entry(
    _hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the user settings."""
    coordinator: SimpleEnergyCoordinator = entry.runtime_data
    async_add_entities(SEMNumber(coordinator, description) for description in NUMBERS)


class SEMNumber(SimpleEnergyEntity, NumberEntity):
    """A user setting persisted in the config entry options."""

    entity_description: SEMNumberEntityDescription

    def __init__(
        self,
        coordinator: SimpleEnergyCoordinator,
        description: SEMNumberEntityDescription,
    ) -> None:
        """Initialize the number."""
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> float:
        """Return the stored value."""
        return self.entity_description.value_fn(self.coordinator)

    async def async_set_native_value(self, value: float) -> None:
        """Store a new value and refresh the controller."""
        await self.entity_description.set_fn(self.coordinator, value)
