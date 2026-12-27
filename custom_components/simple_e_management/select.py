"""Select platform for Simple Energy Management."""

from typing import TYPE_CHECKING, ClassVar

from homeassistant.components.select import SelectEntity

from .const import CHARGE_MODES
from .entity import SimpleEnergyEntity

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry
    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

    from .coordinator import SimpleEnergyCoordinator


async def async_setup_entry(
    _hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the charge mode select."""
    coordinator: SimpleEnergyCoordinator = entry.runtime_data
    async_add_entities([SEMChargeModeSelect(coordinator)])


class SEMChargeModeSelect(SimpleEnergyEntity, SelectEntity):
    """Select the strategy used to control the charger."""

    _attr_icon = "mdi:ev-station"
    _attr_options: ClassVar[list[str]] = list(CHARGE_MODES)
    _attr_translation_key = "charge_mode"

    def __init__(self, coordinator: SimpleEnergyCoordinator) -> None:
        """Initialize the select."""
        super().__init__(coordinator, "charge_mode")

    @property
    def current_option(self) -> str:
        """Return the active mode."""
        return self.coordinator.mode

    async def async_select_option(self, option: str) -> None:
        """Change the active mode."""
        await self.coordinator.async_set_mode(option)
