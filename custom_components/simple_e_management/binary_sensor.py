"""Binary sensor platform for Simple Energy Management."""

from dataclasses import dataclass
from typing import TYPE_CHECKING

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)

from .const import CONF_CHARGER_CHARGING_ENTITY
from .entity import SimpleEnergyEntity

if TYPE_CHECKING:
    from collections.abc import Callable

    from homeassistant.config_entries import ConfigEntry
    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

    from .coordinator import SimpleEnergyCoordinator


@dataclass(frozen=True, kw_only=True)
class SEMBinarySensorEntityDescription(BinarySensorEntityDescription):
    """Describe a binary sensor backed by coordinator data."""

    value_fn: Callable[[SimpleEnergyCoordinator], bool | None]


TARGET_REACHED = SEMBinarySensorEntityDescription(
    key="target_reached",
    translation_key="target_reached",
    icon="mdi:battery-charging-100",
    value_fn=lambda coordinator: (
        coordinator.data.decision.target_reached if coordinator.data else None
    ),
)

CHARGING_ACTIVE = SEMBinarySensorEntityDescription(
    key="charging_active",
    translation_key="charging_active",
    device_class=BinarySensorDeviceClass.RUNNING,
    icon="mdi:ev-plug-type2",
    value_fn=lambda coordinator: (
        coordinator.data.snapshot.charging if coordinator.data else None
    ),
)


async def async_setup_entry(
    _hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the binary sensors."""
    coordinator: SimpleEnergyCoordinator = entry.runtime_data
    entities = [SEMBinarySensor(coordinator, TARGET_REACHED)]
    if entry.data.get(CONF_CHARGER_CHARGING_ENTITY):
        entities.append(SEMBinarySensor(coordinator, CHARGING_ACTIVE))
    async_add_entities(entities)


class SEMBinarySensor(SimpleEnergyEntity, BinarySensorEntity):
    """Binary sensor exposed by Simple Energy Management."""

    entity_description: SEMBinarySensorEntityDescription

    def __init__(
        self,
        coordinator: SimpleEnergyCoordinator,
        description: SEMBinarySensorEntityDescription,
    ) -> None:
        """Initialize the binary sensor."""
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def is_on(self) -> bool | None:
        """Return the current value."""
        return self.entity_description.value_fn(self.coordinator)
