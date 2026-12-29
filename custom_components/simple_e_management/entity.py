"""Common entity base for Simple Energy Management."""

from typing import override

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import slugify

from .const import DOMAIN
from .coordinator import SimpleEnergyCoordinator


class SimpleEnergyEntity(CoordinatorEntity[SimpleEnergyCoordinator]):
    """Base class for all entities of this integration."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: SimpleEnergyCoordinator, key: str) -> None:
        """Bind the entity to the coordinator and the logical device."""
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.config_entry.entry_id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, coordinator.config_entry.entry_id)},
            name="Simple Energy Management",
            manufacturer="Simple Energy Management",
            model="Energy management controller",
        )

    @property
    @override
    def suggested_object_id(self) -> str | None:
        """Return a stable object ID independent of the device area."""
        name = super().suggested_object_id or self.translation_key
        return None if name is None else f"simple_energy_management_{slugify(name)}"
