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
    CONF_CHARGER_POWER_ENTITY,
    CONF_GRID_POWER_ENTITY,
    CONF_P1_POWER_ENTITY,
    CONF_PHASES,
    DOMAIN,
    OPTION_TARGET,
)
from homeassistant.config_entries import (
    SOURCE_RECONFIGURE,
    SOURCE_USER,
    ConfigEntryState,
)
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


async def test_reconfigure_prefills_and_updates_sources_and_phases(
    hass: HomeAssistant,
) -> None:
    """Reconfigure prefills current sources, updates them and reloads the entry."""
    async_mock_service(hass, "number", "set_value")
    _set_required_states(hass)
    hass.states.async_set("sensor.p1_power_alt", "-1200.0", {"device_class": "power"})
    hass.states.async_set("sensor.charger_power", "2300.0", {"device_class": "power"})
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={**USER_INPUT, CONF_PHASES: "3"},
        unique_id="sensor.p1_power:sensor.charger_energy:number.charger_current_limit",
    )
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    assert entry.supports_reconfigure is True

    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": SOURCE_RECONFIGURE, "entry_id": entry.entry_id},
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "reconfigure"
    suggested = {
        key.schema: (key.description or {}).get("suggested_value")
        for key in result["data_schema"].schema
    }
    assert suggested[CONF_P1_POWER_ENTITY] == USER_INPUT[CONF_P1_POWER_ENTITY]
    assert suggested[CONF_PHASES] == "3"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            **USER_INPUT,
            CONF_P1_POWER_ENTITY: "sensor.p1_power_alt",
            CONF_PHASES: "1",
            CONF_CHARGER_POWER_ENTITY: "sensor.charger_power",
        },
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    await hass.async_block_till_done()
    await hass.async_block_till_done()

    assert entry.state is ConfigEntryState.LOADED
    assert entry.data[CONF_P1_POWER_ENTITY] == "sensor.p1_power_alt"
    assert entry.data[CONF_PHASES] == "1"
    assert entry.data[CONF_CHARGER_POWER_ENTITY] == "sensor.charger_power"
    assert (
        entry.unique_id
        == "sensor.p1_power_alt:sensor.charger_energy:number.charger_current_limit"
    )
    assert entry.runtime_data.controller.surplus.phases == 1
    assert entry.runtime_data.data.snapshot.charger_power_w == 2300.0


async def test_reconfigure_rejects_invalid_and_duplicate_sources(
    hass: HomeAssistant,
) -> None:
    """Reconfigure validates sources like setup and leaves entry data untouched."""
    async_mock_service(hass, "number", "set_value")
    _set_required_states(hass)
    entry = MockConfigEntry(
        domain=DOMAIN,
        data=dict(USER_INPUT),
        unique_id="sensor.p1_power:sensor.charger_energy:number.charger_current_limit",
    )
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    original_data = dict(entry.data)

    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": SOURCE_RECONFIGURE, "entry_id": entry.entry_id},
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {**USER_INPUT, CONF_P1_POWER_ENTITY: "sensor.does_not_exist"},
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {CONF_P1_POWER_ENTITY: "invalid_source_entity"}
    assert dict(entry.data) == original_data

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {**USER_INPUT, CONF_CHARGER_ENERGY_ENTITY: USER_INPUT[CONF_P1_POWER_ENTITY]},
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"]["base"] == "duplicate_source_entity"
    assert dict(entry.data) == original_data


async def test_reconfigure_clears_optional_and_syncs_options(
    hass: HomeAssistant,
) -> None:
    """Reconfigure clears optional sources, syncs options and keeps other options."""
    async_mock_service(hass, "number", "set_value")
    _set_required_states(hass)
    hass.states.async_set("sensor.old_grid", "500.0", {"device_class": "power"})
    hass.states.async_set("sensor.new_grid", "800.0", {"device_class": "power"})
    hass.states.async_set("sensor.car_soc", "80", {"device_class": "battery"})
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={
            **USER_INPUT,
            CONF_CAR_SOC_ENTITY: "sensor.car_soc",
            CONF_GRID_POWER_ENTITY: "sensor.old_grid",
        },
        options={
            OPTION_TARGET: 7.5,
            CONF_GRID_POWER_ENTITY: "sensor.old_grid",
        },
    )
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.runtime_data.grid_power_entity == "sensor.old_grid"
    assert entry.runtime_data.car_soc_entity == "sensor.car_soc"

    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": SOURCE_RECONFIGURE, "entry_id": entry.entry_id},
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {**USER_INPUT, CONF_GRID_POWER_ENTITY: "sensor.new_grid"},
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    await hass.async_block_till_done()
    await hass.async_block_till_done()

    assert entry.state is ConfigEntryState.LOADED
    assert CONF_CAR_SOC_ENTITY not in entry.data
    assert entry.data[CONF_GRID_POWER_ENTITY] == "sensor.new_grid"
    assert entry.options[CONF_CAR_SOC_ENTITY] == ""
    assert entry.options[CONF_GRID_POWER_ENTITY] == "sensor.new_grid"
    assert entry.options[OPTION_TARGET] == 7.5
    assert entry.runtime_data.grid_power_entity == "sensor.new_grid"
    assert entry.runtime_data.car_soc_entity is None
    assert entry.runtime_data.target_kwh == 7.5


async def test_reconfigure_prefills_options_override_and_checks_unique_id(
    hass: HomeAssistant,
) -> None:
    """Reconfigure prefills options overrides and rejects a taken unique ID."""
    async_mock_service(hass, "number", "set_value")
    _set_required_states(hass)
    hass.states.async_set("sensor.soc_old", "50", {"device_class": "battery"})
    hass.states.async_set("sensor.soc_opt", "60", {"device_class": "battery"})
    other_entry = MockConfigEntry(
        domain=DOMAIN,
        data={**USER_INPUT, CONF_P1_POWER_ENTITY: "sensor.p1_other"},
        unique_id="sensor.p1_other:sensor.charger_energy:number.charger_current_limit",
    )
    other_entry.add_to_hass(hass)
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={**USER_INPUT, CONF_CAR_SOC_ENTITY: "sensor.soc_old"},
        options={CONF_CAR_SOC_ENTITY: "sensor.soc_opt"},
        unique_id="sensor.p1_power:sensor.charger_energy:number.charger_current_limit",
    )
    entry.add_to_hass(hass)

    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": SOURCE_RECONFIGURE, "entry_id": entry.entry_id},
    )
    suggested = {
        key.schema: (key.description or {}).get("suggested_value")
        for key in result["data_schema"].schema
    }
    assert suggested[CONF_CAR_SOC_ENTITY] == "sensor.soc_opt"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {**USER_INPUT, CONF_P1_POWER_ENTITY: "sensor.p1_other"},
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    assert (
        entry.unique_id
        == "sensor.p1_power:sensor.charger_energy:number.charger_current_limit"
    )
