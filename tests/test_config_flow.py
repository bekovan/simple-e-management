"""Tests for the Simple Energy Management config flow and setup."""

import pytest
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_mock_service,
)

from custom_components.simple_e_management.const import (
    CONF_CAR_SOC_ENTITY,
    CONF_CHARGER_CURRENT_LIMIT_ENTITY,
    CONF_CHARGER_ENERGY_ENTITY,
    CONF_GRID_POWER_ENTITY,
    CONF_P1_POWER_ENTITY,
    CONF_PHASES,
    DOMAIN,
)
from homeassistant.config_entries import SOURCE_USER, ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType

USER_INPUT = {
    CONF_P1_POWER_ENTITY: "sensor.p1_power",
    CONF_CHARGER_ENERGY_ENTITY: "sensor.charger_energy",
    CONF_CHARGER_CURRENT_LIMIT_ENTITY: "number.charger_current_limit",
}

REQUIRED_STATES = (
    (USER_INPUT[CONF_P1_POWER_ENTITY], "-500.0", {"device_class": "power"}),
    (USER_INPUT[CONF_CHARGER_ENERGY_ENTITY], "12.5", {"device_class": "energy"}),
    (USER_INPUT[CONF_CHARGER_CURRENT_LIMIT_ENTITY], "6.0", {}),
)


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations: None) -> None:
    """Enable custom integrations in all tests."""


def _set_required_states(hass: HomeAssistant) -> None:
    """Populate the state machine with valid source entities."""
    for entity_id, state, attributes in REQUIRED_STATES:
        hass.states.async_set(entity_id, state, attributes)


async def test_user_flow_creates_entry(hass: HomeAssistant) -> None:
    """A valid set of sources creates a config entry."""
    _set_required_states(hass)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {}

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], USER_INPUT
    )
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == {**USER_INPUT, CONF_PHASES: "3"}


async def test_user_flow_invalid_source(hass: HomeAssistant) -> None:
    """A missing source entity reports a field error."""
    _set_required_states(hass)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {**USER_INPUT, CONF_P1_POWER_ENTITY: "sensor.does_not_exist"},
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {CONF_P1_POWER_ENTITY: "invalid_source_entity"}


async def test_user_flow_duplicate_source(hass: HomeAssistant) -> None:
    """Reusing one entity for two source roles reports an error."""
    _set_required_states(hass)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {**USER_INPUT, CONF_CHARGER_ENERGY_ENTITY: USER_INPUT[CONF_P1_POWER_ENTITY]},
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"]["base"] == "duplicate_source_entity"


async def test_user_flow_aborts_duplicate_entry(hass: HomeAssistant) -> None:
    """A second flow aborts once an entry exists (single_config_entry)."""
    _set_required_states(hass)
    first = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    first_result = await hass.config_entries.flow.async_configure(
        first["flow_id"], USER_INPUT
    )
    await hass.async_block_till_done()
    assert first_result["type"] is FlowResultType.CREATE_ENTRY
    assert first_result["result"].unique_id == ":".join(
        USER_INPUT[key]
        for key in (
            CONF_P1_POWER_ENTITY,
            CONF_CHARGER_ENERGY_ENTITY,
            CONF_CHARGER_CURRENT_LIMIT_ENTITY,
        )
    )

    second = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert second["type"] is FlowResultType.ABORT
    assert second["reason"] == "single_instance_allowed"


async def test_user_flow_with_car_soc_sensor(hass: HomeAssistant) -> None:
    """A car battery SOC sensor can be selected during setup."""
    _set_required_states(hass)
    hass.states.async_set("sensor.car_soc", "74", {"device_class": "battery"})
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {**USER_INPUT, CONF_CAR_SOC_ENTITY: "sensor.car_soc"}
    )
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_CAR_SOC_ENTITY] == "sensor.car_soc"


async def test_user_flow_with_grid_power_sensor(hass: HomeAssistant) -> None:
    """A grid power sensor can be selected during setup."""
    _set_required_states(hass)
    hass.states.async_set("sensor.grid_power", "2500", {"device_class": "power"})
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {**USER_INPUT, CONF_GRID_POWER_ENTITY: "sensor.grid_power"}
    )
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_GRID_POWER_ENTITY] == "sensor.grid_power"


async def test_options_flow_sets_grid_power_and_preserves_options(
    hass: HomeAssistant,
) -> None:
    """The options flow stores the grid sensor without losing other options."""
    async_mock_service(hass, "number", "set_value")
    _set_required_states(hass)
    hass.states.async_set("sensor.grid_power", "2500", {"device_class": "power"})
    entry = MockConfigEntry(domain=DOMAIN, data=USER_INPUT)
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    await hass.services.async_call(
        "number",
        "set_value",
        {"entity_id": "number.simple_energy_management_charge_to_add", "value": 12.5},
        blocking=True,
    )
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_GRID_POWER_ENTITY: "sensor.grid_power"}
    )
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options[CONF_GRID_POWER_ENTITY] == "sensor.grid_power"
    assert entry.options[CONF_CAR_SOC_ENTITY] == ""
    assert entry.runtime_data.grid_power_entity == "sensor.grid_power"
    assert entry.runtime_data.target_kwh == 12.5

    await hass.services.async_call(
        "number",
        "set_value",
        {
            "entity_id": "number.simple_energy_management_grid_power_limit",
            "value": 2500,
        },
        blocking=True,
    )
    assert entry.runtime_data.grid_power_limit_w == 2500.0
    assert entry.options["grid_power_limit_w"] == 2500.0


async def test_options_flow_rejects_invalid_grid_power(hass: HomeAssistant) -> None:
    """A missing grid power sensor reports a field error."""
    async_mock_service(hass, "number", "set_value")
    _set_required_states(hass)
    entry = MockConfigEntry(domain=DOMAIN, data=USER_INPUT)
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_GRID_POWER_ENTITY: "sensor.does_not_exist"}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {CONF_GRID_POWER_ENTITY: "invalid_source_entity"}


async def test_options_flow_sets_and_clears_car_soc(hass: HomeAssistant) -> None:
    """The options flow can assign and later clear the car SOC sensor."""
    async_mock_service(hass, "number", "set_value")
    _set_required_states(hass)
    hass.states.async_set("sensor.car_soc", "74", {"device_class": "battery"})
    entry = MockConfigEntry(domain=DOMAIN, data=USER_INPUT)
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    first = await hass.config_entries.options.async_init(entry.entry_id)
    assert first["type"] is FlowResultType.FORM
    first_result = await hass.config_entries.options.async_configure(
        first["flow_id"], {CONF_CAR_SOC_ENTITY: "sensor.car_soc"}
    )
    await hass.async_block_till_done()
    assert first_result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options[CONF_CAR_SOC_ENTITY] == "sensor.car_soc"

    second = await hass.config_entries.options.async_init(entry.entry_id)
    second_result = await hass.config_entries.options.async_configure(
        second["flow_id"], {}
    )
    await hass.async_block_till_done()
    assert second_result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options[CONF_CAR_SOC_ENTITY] == ""


async def test_options_flow_rejects_invalid_car_soc(hass: HomeAssistant) -> None:
    """A missing car SOC sensor reports a field error."""
    async_mock_service(hass, "number", "set_value")
    _set_required_states(hass)
    entry = MockConfigEntry(domain=DOMAIN, data=USER_INPUT)
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_CAR_SOC_ENTITY: "sensor.does_not_exist"}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {CONF_CAR_SOC_ENTITY: "invalid_source_entity"}


async def test_setup_raises_not_ready_when_source_missing(hass: HomeAssistant) -> None:
    """Setup retries when a required source entity is unavailable."""
    async_mock_service(hass, "number", "set_value")
    hass.states.async_set(USER_INPUT[CONF_P1_POWER_ENTITY], "-500.0")
    entry = MockConfigEntry(domain=DOMAIN, data=USER_INPUT)
    entry.add_to_hass(hass)

    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.SETUP_RETRY


async def test_setup_and_unload(hass: HomeAssistant) -> None:
    """A valid entry loads its coordinator and unloads cleanly."""
    async_mock_service(hass, "number", "set_value")
    _set_required_states(hass)
    entry = MockConfigEntry(domain=DOMAIN, data=USER_INPUT)
    entry.add_to_hass(hass)

    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    assert entry.runtime_data is not None

    await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.NOT_LOADED
