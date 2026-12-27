"""The Simple Energy Management integration."""

from homeassistant.config_entries import ConfigEntryNotReady
from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import HomeAssistant

from .const import (
    CONF_CHARGER_CURRENT_LIMIT_ENTITY,
    CONF_CHARGER_ENERGY_ENTITY,
    CONF_P1_POWER_ENTITY,
    LOGGER,
    PLATFORMS,
)
from .coordinator import SimpleEnergyConfigEntry, SimpleEnergyCoordinator

REQUIRED_SOURCE_ENTITIES = (
    CONF_P1_POWER_ENTITY,
    CONF_CHARGER_ENERGY_ENTITY,
    CONF_CHARGER_CURRENT_LIMIT_ENTITY,
)


async def async_setup_entry(
    hass: HomeAssistant, entry: SimpleEnergyConfigEntry
) -> bool:
    """Set up Simple Energy Management from a config entry."""
    for key in REQUIRED_SOURCE_ENTITIES:
        entity_id: str | None = entry.data.get(key)
        state = hass.states.get(entity_id) if entity_id else None
        if state is None or state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
            LOGGER.debug("Required source entity %s is not available", entity_id)
            raise ConfigEntryNotReady

    coordinator = SimpleEnergyCoordinator(hass, entry)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(
    hass: HomeAssistant, entry: SimpleEnergyConfigEntry
) -> bool:
    """Unload a config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
