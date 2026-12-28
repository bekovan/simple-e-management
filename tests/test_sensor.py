"""Tests for the monthly EV energy sensors of Simple Energy Management."""

from collections.abc import Iterator
from typing import Any

from freezegun.api import FrozenDateTimeFactory
import pytest
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_mock_service,
)

from custom_components.simple_e_management.const import (
    CONF_CHARGER_CURRENT_LIMIT_ENTITY,
    CONF_CHARGER_ENERGY_ENTITY,
    CONF_P1_POWER_ENTITY,
    DOMAIN,
)
from homeassistant.components.sensor import SensorStateClass
from homeassistant.const import STATE_UNAVAILABLE, UnitOfEnergy
from homeassistant.core import HomeAssistant
from homeassistant.helpers import restore_state as rs
from homeassistant.util import dt as dt_util

THIS_MONTH_ENTITY = "sensor.simple_energy_management_energy_charged_this_month"
LAST_MONTH_ENTITY = "sensor.simple_energy_management_energy_charged_last_month"
ENERGY_ENTITY = "sensor.charger_energy"

USER_INPUT = {
    CONF_P1_POWER_ENTITY: "sensor.p1_power",
    CONF_CHARGER_ENERGY_ENTITY: ENERGY_ENTITY,
    CONF_CHARGER_CURRENT_LIMIT_ENTITY: "number.charger_current_limit",
}


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations: None) -> None:
    """Enable custom integrations in all tests."""


@pytest.fixture(autouse=True)
def utc_timezone(hass: HomeAssistant) -> Iterator[None]:
    """Use UTC as the local timezone so month rollovers are unambiguous."""
    original_tz = dt_util.DEFAULT_TIME_ZONE
    hass.config.time_zone = "UTC"
    dt_util.set_default_time_zone(dt_util.UTC)
    yield
    dt_util.set_default_time_zone(original_tz)


def _setup_source_states(hass: HomeAssistant, energy: str, unit: str) -> None:
    """Populate valid source states with a specific energy unit."""
    hass.states.async_set(
        USER_INPUT[CONF_P1_POWER_ENTITY], "-500.0", {"device_class": "power"}
    )
    hass.states.async_set(
        ENERGY_ENTITY,
        energy,
        {"device_class": "energy", "unit_of_measurement": unit},
    )
    hass.states.async_set(USER_INPUT[CONF_CHARGER_CURRENT_LIMIT_ENTITY], "6.0")


async def _start_entry(hass: HomeAssistant) -> MockConfigEntry:
    """Create and set up a fresh config entry."""
    async_mock_service(hass, "number", "set_value")
    entry = MockConfigEntry(domain=DOMAIN, data=USER_INPUT)
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def _set_energy_and_refresh(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    value: str,
    unit: str,
) -> None:
    """Update the source energy state and immediately poll the coordinator."""
    if value == STATE_UNAVAILABLE:
        hass.states.async_set(ENERGY_ENTITY, STATE_UNAVAILABLE, {})
    else:
        hass.states.async_set(
            ENERGY_ENTITY,
            value,
            {"device_class": "energy", "unit_of_measurement": unit},
        )
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()


@pytest.mark.parametrize(
    ("unit", "start", "end", "expected_cum_kwh", "expected_month_kwh"),
    [
        (UnitOfEnergy.WATT_HOUR, "10000", "12500", 12.5, 2.5),
        (UnitOfEnergy.KILO_WATT_HOUR, "10", "12.5", 12.5, 2.5),
        (UnitOfEnergy.MEGA_WATT_HOUR, "0.01", "0.0125", 12.5, 2.5),
    ],
)
async def test_monthly_sensors_convert_units_and_accumulate(
    hass: HomeAssistant,
    unit: str,
    start: str,
    end: str,
    expected_cum_kwh: float,
    expected_month_kwh: float,
) -> None:
    """Sensors report kWh from Wh, kWh or MWh sources, fixing session kWh too."""
    _setup_source_states(hass, start, unit)
    entry = await _start_entry(hass)

    this_state = hass.states.get(THIS_MONTH_ENTITY)
    last_state = hass.states.get(LAST_MONTH_ENTITY)
    assert this_state is not None
    assert last_state is not None
    assert float(this_state.state) == 0.0
    assert float(last_state.state) == 0.0
    assert this_state.attributes["unit_of_measurement"] == UnitOfEnergy.KILO_WATT_HOUR
    assert this_state.attributes["state_class"] == SensorStateClass.TOTAL
    assert last_state.attributes["state_class"] == SensorStateClass.TOTAL

    await _set_energy_and_refresh(hass, entry, end, unit)

    assert entry.runtime_data.data.snapshot.cumulative_energy_kwh == pytest.approx(
        expected_cum_kwh
    )
    assert float(hass.states.get(THIS_MONTH_ENTITY).state) == pytest.approx(
        expected_month_kwh
    )


async def test_monthly_sensors_ignore_unavailable_and_resets(
    hass: HomeAssistant,
) -> None:
    """Unavailable source and counter resets never subtract energy."""
    _setup_source_states(hass, "10000", UnitOfEnergy.WATT_HOUR)
    entry = await _start_entry(hass)

    await _set_energy_and_refresh(hass, entry, "12000", UnitOfEnergy.WATT_HOUR)
    assert float(hass.states.get(THIS_MONTH_ENTITY).state) == pytest.approx(2.0)

    await _set_energy_and_refresh(
        hass, entry, STATE_UNAVAILABLE, UnitOfEnergy.WATT_HOUR
    )
    assert float(hass.states.get(THIS_MONTH_ENTITY).state) == pytest.approx(2.0)

    # Energy delivered during the outage is recovered once the source returns.
    await _set_energy_and_refresh(hass, entry, "13500", UnitOfEnergy.WATT_HOUR)
    assert float(hass.states.get(THIS_MONTH_ENTITY).state) == pytest.approx(3.5)

    # Counter reset (drop backwards) is ignored; tracking continues from new base.
    await _set_energy_and_refresh(hass, entry, "500", UnitOfEnergy.WATT_HOUR)
    assert float(hass.states.get(THIS_MONTH_ENTITY).state) == pytest.approx(3.5)

    await _set_energy_and_refresh(hass, entry, "1500", UnitOfEnergy.WATT_HOUR)
    assert float(hass.states.get(THIS_MONTH_ENTITY).state) == pytest.approx(4.5)


async def test_monthly_sensors_roll_over_at_local_month_start(
    hass: HomeAssistant, freezer: FrozenDateTimeFactory
) -> None:
    """On month change, this month moves to last month and resets to zero."""
    freezer.move_to("2026-12-15T10:00:00+00:00")
    _setup_source_states(hass, "100.0", UnitOfEnergy.KILO_WATT_HOUR)
    entry = await _start_entry(hass)

    await _set_energy_and_refresh(hass, entry, "110.5", UnitOfEnergy.KILO_WATT_HOUR)
    assert float(hass.states.get(THIS_MONTH_ENTITY).state) == pytest.approx(10.5)
    assert float(hass.states.get(LAST_MONTH_ENTITY).state) == pytest.approx(0.0)

    freezer.move_to("2027-01-01T00:00:05+00:00")
    await _set_energy_and_refresh(hass, entry, "111.0", UnitOfEnergy.KILO_WATT_HOUR)
    assert float(hass.states.get(LAST_MONTH_ENTITY).state) == pytest.approx(10.5)
    assert float(hass.states.get(THIS_MONTH_ENTITY).state) == pytest.approx(0.5)


async def test_monthly_sensors_survive_unload_and_reload(
    hass: HomeAssistant,
) -> None:
    """Unloading and setting up the entry restores totals from RestoreEntity."""
    _setup_source_states(hass, "100.0", UnitOfEnergy.KILO_WATT_HOUR)
    entry = await _start_entry(hass)
    await _set_energy_and_refresh(hass, entry, "110.5", UnitOfEnergy.KILO_WATT_HOUR)
    assert float(hass.states.get(THIS_MONTH_ENTITY).state) == pytest.approx(10.5)

    await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    _setup_source_states(hass, "112.0", UnitOfEnergy.KILO_WATT_HOUR)

    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    assert float(hass.states.get(THIS_MONTH_ENTITY).state) == pytest.approx(12.0)
    assert float(hass.states.get(LAST_MONTH_ENTITY).state) == pytest.approx(0.0)


async def test_monthly_sensors_restore_across_new_year(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    hass_storage: dict[str, Any],
) -> None:
    """A restart after month rollover restores saved totals and rolls them over."""
    freezer.move_to("2026-12-15T10:00:00+00:00")
    _setup_source_states(hass, "100.0", UnitOfEnergy.KILO_WATT_HOUR)
    entry = await _start_entry(hass)
    await _set_energy_and_refresh(hass, entry, "142.5", UnitOfEnergy.KILO_WATT_HOUR)
    assert float(hass.states.get(THIS_MONTH_ENTITY).state) == pytest.approx(42.5)

    # Serialize restore state to (mocked) disk, unload, then load from disk again
    # so restore uses JSON round-tripped extra data indexed by registry entry.
    await rs.async_get(hass).async_dump_states()
    await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()

    key = next(iter(hass_storage))
    stored_items = hass_storage[key]["data"]
    stored_extra = [item.get("extra_data") for item in stored_items]
    assert any(item and item.get("this_month_kwh") == 42.5 for item in stored_extra)

    await rs.async_get(hass).async_load()

    freezer.move_to("2027-01-01T00:00:30+00:00")
    _setup_source_states(hass, "147.5", UnitOfEnergy.KILO_WATT_HOUR)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    assert float(hass.states.get(LAST_MONTH_ENTITY).state) == pytest.approx(42.5)
    assert float(hass.states.get(THIS_MONTH_ENTITY).state) == pytest.approx(5.0)
