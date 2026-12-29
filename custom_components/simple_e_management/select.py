"""Select platform for Simple Energy Management."""

from typing import TYPE_CHECKING, ClassVar

from homeassistant.components.select import SelectEntity
from homeassistant.const import Platform

from .const import AIRCO_ENTITY_SLOTS, CHARGE_MODES
from .entity import SimpleEnergyEntity

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry
    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

    from .coordinator import SimpleEnergyCoordinator

AIRCO_NONE = "none"


async def async_setup_entry(
    _hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the charge mode and air-conditioning slot selects."""
    coordinator: SimpleEnergyCoordinator = entry.runtime_data
    entities: list[SelectEntity] = [SEMChargeModeSelect(coordinator)]
    entities.extend(
        SEMAircoSlotSelect(coordinator, slot, key)
        for slot, key in enumerate(AIRCO_ENTITY_SLOTS)
    )
    async_add_entities(entities)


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


class SEMAircoSlotSelect(SimpleEnergyEntity, SelectEntity):
    """Select the switch assigned to one ordered air-conditioning slot."""

    _attr_icon = "mdi:air-conditioner"

    def __init__(
        self, coordinator: SimpleEnergyCoordinator, slot: int, key: str
    ) -> None:
        """Initialize the slot select."""
        super().__init__(coordinator, key)
        self._slot = slot
        self._attr_translation_key = key

    @property
    def options(self) -> list[str]:
        """Return None and all available switch entities."""
        switches = sorted(self.hass.states.async_entity_ids(Platform.SWITCH))
        current = self.coordinator.airco_slots[self._slot]
        if current and current not in switches:
            switches.append(current)
        return [AIRCO_NONE, *switches]

    @property
    def current_option(self) -> str:
        """Return the configured switch, or None when the slot is empty."""
        return self.coordinator.airco_slots[self._slot] or AIRCO_NONE

    async def async_select_option(self, option: str) -> None:
        """Assign a switch (or None) to this slot."""
        await self.coordinator.async_set_airco_entity(
            self._slot, "" if option == AIRCO_NONE else option
        )
