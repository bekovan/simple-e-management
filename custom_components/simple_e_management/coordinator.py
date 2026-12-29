"""DataUpdateCoordinator for Simple Energy Management."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import timedelta
import math
import time
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    ATTR_UNIT_OF_MEASUREMENT,
    STATE_ON,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
    Platform,
    UnitOfEnergy,
)
from homeassistant.core import HomeAssistant, split_entity_id
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util

from .const import (
    AIRCO_ENTITY_SLOTS,
    CONF_CAR_SOC_ENTITY,
    CONF_CHARGER_CHARGING_ENTITY,
    CONF_CHARGER_CURRENT_LIMIT_ENTITY,
    CONF_CHARGER_ENERGY_ENTITY,
    CONF_CHARGER_POWER_ENTITY,
    CONF_GRID_POWER_ENTITY,
    CONF_INVERTER_POWER_ENTITY,
    CONF_P1_POWER_ENTITY,
    CONF_PHASES,
    DEFAULT_AIRCO_RESTORE_DELAY_S,
    DEFAULT_AIRCO_SHED_DELAY_S,
    DEFAULT_AIRCO_STEP_DELAY_S,
    DEFAULT_GRID_POWER_LIMIT_W,
    DEFAULT_MANUAL_CURRENT,
    DEFAULT_MIN_CURRENT,
    DEFAULT_MODE,
    DEFAULT_PHASES,
    DEFAULT_SCAN_INTERVAL,
    DEFAULT_START_DELAY_S,
    DEFAULT_STOP_DELAY_S,
    DEFAULT_TARGET_SOC,
    DOMAIN,
    GRID_OVER_DELAY_S,
    GRID_RECOVERY_S,
    LOGGER,
    MAX_AIRCO_DELAY_S,
    MAX_GRID_POWER_LIMIT_W,
    MIN_CURRENT_CHANGE_A,
    OPTION_AIRCO_RESTORE_DELAY_S,
    OPTION_AIRCO_SHED_DELAY_S,
    OPTION_AIRCO_STEP_DELAY_S,
    OPTION_GRID_POWER_LIMIT_W,
    OPTION_MANUAL_CURRENT,
    OPTION_MIN_CURRENT,
    OPTION_MODE,
    OPTION_START_DELAY_S,
    OPTION_STOP_DELAY_S,
    OPTION_TARGET,
    OPTION_TARGET_SOC,
    SUPPORTED_PHASES,
)
from .vendor.sem import (
    AircoDecision,
    AircoShedder,
    ChargeController,
    ChargeDecision,
    EnergySnapshot,
    MonthlyEnergyMeter,
)


@dataclass
class SEMData:
    """Data published to the entities of this integration."""

    snapshot: EnergySnapshot
    decision: ChargeDecision
    current_limit_a: float | None
    airco_reason: str = ""


type SimpleEnergyConfigEntry = ConfigEntry[SimpleEnergyCoordinator]


class SimpleEnergyCoordinator(DataUpdateCoordinator[SEMData]):
    """Poll the source entities, decide the charge limit and apply it."""

    config_entry: SimpleEnergyConfigEntry

    def __init__(self, hass: HomeAssistant, entry: SimpleEnergyConfigEntry) -> None:
        """Initialize the coordinator from a config entry."""
        super().__init__(
            hass,
            LOGGER,
            name=DOMAIN,
            update_interval=timedelta(seconds=DEFAULT_SCAN_INTERVAL),
        )
        self.config_entry = entry
        raw_phases = entry.data.get(CONF_PHASES, DEFAULT_PHASES)
        phases = int(raw_phases) if str(raw_phases) in ("1", "3") else DEFAULT_PHASES
        if phases not in SUPPORTED_PHASES:
            phases = DEFAULT_PHASES
        self.controller = ChargeController(phases=phases)
        options = entry.options
        self.car_soc_entity: str | None = (
            options[CONF_CAR_SOC_ENTITY]
            if CONF_CAR_SOC_ENTITY in options
            else entry.data.get(CONF_CAR_SOC_ENTITY)
        ) or None
        self.grid_power_entity: str | None = (
            options[CONF_GRID_POWER_ENTITY]
            if CONF_GRID_POWER_ENTITY in options
            else entry.data.get(CONF_GRID_POWER_ENTITY)
        ) or None
        self.mode: str = options.get(OPTION_MODE, DEFAULT_MODE)
        self.target_kwh: float = float(options.get(OPTION_TARGET, 0.0))
        self.target_soc: float = float(
            options.get(OPTION_TARGET_SOC, DEFAULT_TARGET_SOC)
        )
        self.grid_power_limit_w: float = float(
            options.get(OPTION_GRID_POWER_LIMIT_W, DEFAULT_GRID_POWER_LIMIT_W)
        )
        self.manual_current_a: float = float(
            options.get(OPTION_MANUAL_CURRENT, DEFAULT_MANUAL_CURRENT)
        )
        self.min_current_a: float = float(
            options.get(OPTION_MIN_CURRENT, DEFAULT_MIN_CURRENT)
        )
        self.start_delay_s: float = max(
            0.0, float(options.get(OPTION_START_DELAY_S, DEFAULT_START_DELAY_S))
        )
        self.stop_delay_s: float = max(
            0.0, float(options.get(OPTION_STOP_DELAY_S, DEFAULT_STOP_DELAY_S))
        )
        self.airco_slots: tuple[str, ...] = tuple(
            (options.get(key) or entry.data.get(key) or "")
            for key in AIRCO_ENTITY_SLOTS
        )
        self.airco_entities: tuple[str, ...] = tuple(
            entity for entity in self.airco_slots if entity
        )
        self.airco = AircoShedder(
            self.airco_entities,
            shed_delay_s=float(
                options.get(OPTION_AIRCO_SHED_DELAY_S, DEFAULT_AIRCO_SHED_DELAY_S)
            ),
            step_delay_s=float(
                options.get(OPTION_AIRCO_STEP_DELAY_S, DEFAULT_AIRCO_STEP_DELAY_S)
            ),
            restore_delay_s=float(
                options.get(OPTION_AIRCO_RESTORE_DELAY_S, DEFAULT_AIRCO_RESTORE_DELAY_S)
            ),
        )
        self._airco_initialized = False
        self._last_written_current: float | None = None
        self.monthly_energy = MonthlyEnergyMeter()
        self._monthly_energy_restored = False

    def _state_value(self, entity_id: str | None) -> str | None:
        """Return a raw state string, or None when the source is unusable."""
        if not entity_id:
            return None
        state = self.hass.states.get(entity_id)
        if state is None or state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
            return None
        return state.state

    def _read_float(self, entity_id: str | None) -> float | None:
        """Read a numeric state, returning None for invalid values."""
        raw = self._state_value(entity_id)
        if raw is None:
            return None
        try:
            return float(raw)
        except ValueError:
            return None

    def _read_bool(self, entity_id: str | None) -> bool | None:
        """Read an on/off state, returning None when unavailable."""
        raw = self._state_value(entity_id)
        if raw is None:
            return None
        return raw == STATE_ON

    def _read_energy_kwh(self, entity_id: str) -> float | None:
        """Read a cumulative energy state and convert it to kWh."""
        raw = self._state_value(entity_id)
        if raw is None:
            return None
        try:
            value = float(raw)
        except ValueError:
            return None
        if not math.isfinite(value):
            return None
        state = self.hass.states.get(entity_id)
        unit = state.attributes.get(ATTR_UNIT_OF_MEASUREMENT) if state else None
        factor = 1.0
        if unit == UnitOfEnergy.WATT_HOUR:
            factor = 0.001
        elif unit == UnitOfEnergy.MEGA_WATT_HOUR:
            factor = 1000.0
        return value * factor

    def restore_monthly_energy(self, data: Mapping[str, Any]) -> bool:
        """Restore persisted monthly energy once; return True when applied."""
        if self._monthly_energy_restored:
            return False
        self.monthly_energy.restore(data)
        self._monthly_energy_restored = True
        return True

    def _can_write(self, data: SEMData) -> bool:
        """Guard outputs: never act on missing source data."""
        if data.current_limit_a is None:
            return False
        if data.decision.desired_current_a == 0.0:
            return True
        if data.decision.target_reached:
            return True
        if self.mode == "surplus" and data.snapshot.p1_power_w is None:
            return False
        return not (
            (self.target_kwh > 0 and data.snapshot.cumulative_energy_kwh is None)
            or (
                self.car_soc_entity
                and self.target_soc > 0
                and data.snapshot.car_soc_pct is None
            )
            or (self.grid_power_limit_w > 0 and data.snapshot.grid_power_w is None)
        )

    async def _async_update_data(self) -> SEMData:
        """Read all sources, compute the decision and write the charger limit."""
        source = self.config_entry.data
        use_soc = bool(self.car_soc_entity)
        current_limit_a = self._read_float(source[CONF_CHARGER_CURRENT_LIMIT_ENTITY])
        cumulative_energy_kwh = self._read_energy_kwh(
            source[CONF_CHARGER_ENERGY_ENTITY]
        )
        snapshot = EnergySnapshot(
            p1_power_w=self._read_float(source[CONF_P1_POWER_ENTITY]),
            pv_power_w=self._read_float(source.get(CONF_INVERTER_POWER_ENTITY)),
            charger_power_w=self._read_float(source.get(CONF_CHARGER_POWER_ENTITY)),
            cumulative_energy_kwh=cumulative_energy_kwh,
            charging=self._read_bool(source.get(CONF_CHARGER_CHARGING_ENTITY)),
            car_soc_pct=self._read_float(self.car_soc_entity) if use_soc else None,
            grid_power_w=self._read_float(
                self.grid_power_entity or source[CONF_P1_POWER_ENTITY]
            ),
            charger_current_limit_a=current_limit_a,
        )
        self.monthly_energy.update(cumulative_energy_kwh, dt_util.now())
        decision = self.controller.update(
            snapshot,
            mode=self.mode,
            target_kwh=0.0 if use_soc else self.target_kwh,
            target_soc_pct=self.target_soc if use_soc else 0.0,
            grid_power_limit_w=self.grid_power_limit_w,
            grid_over_delay_s=GRID_OVER_DELAY_S,
            grid_recovery_s=GRID_RECOVERY_S,
            manual_current_a=self.manual_current_a,
            min_current_a=self.min_current_a,
            start_delay_s=self.start_delay_s,
            stop_delay_s=self.stop_delay_s,
        )
        data = SEMData(snapshot, decision, current_limit_a)

        if self._last_written_current is None:
            # Adopt the current setting on the first poll: no surprise writes.
            self._last_written_current = current_limit_a
        elif (
            current_limit_a is not None
            and self._can_write(data)
            and abs(decision.desired_current_a - current_limit_a)
            >= MIN_CURRENT_CHANGE_A
        ):
            await self.hass.services.async_call(
                "number",
                "set_value",
                {
                    "entity_id": source[CONF_CHARGER_CURRENT_LIMIT_ENTITY],
                    "value": decision.desired_current_a,
                },
                blocking=True,
            )
            self._last_written_current = decision.desired_current_a

        airco_decision = AircoDecision()
        if self._airco_initialized:
            airco_decision = self.airco.update(
                now=time.monotonic(),
                grid_power_w=snapshot.grid_power_w,
                grid_limit_w=self.grid_power_limit_w,
                desired_charger_current_a=decision.desired_current_a,
                charger_current_limit_a=current_limit_a,
                airco_states=[
                    self._read_bool(entity_id) for entity_id in self.airco_entities
                ],
            )
            for service, entity_id in airco_decision.actions:
                await self.hass.services.async_call(
                    "switch", service, {"entity_id": entity_id}, blocking=True
                )
        else:
            # Adopt the current state on the first poll: no surprise writes.
            self._airco_initialized = True

        data.airco_reason = airco_decision.reason
        return data

    def _save_options(self) -> None:
        """Persist user controls in the config entry options."""
        self.hass.config_entries.async_update_entry(
            self.config_entry,
            options={
                **self.config_entry.options,
                OPTION_MODE: self.mode,
                OPTION_TARGET: self.target_kwh,
                OPTION_TARGET_SOC: self.target_soc,
                OPTION_GRID_POWER_LIMIT_W: self.grid_power_limit_w,
                CONF_CAR_SOC_ENTITY: self.car_soc_entity or "",
                CONF_GRID_POWER_ENTITY: self.grid_power_entity or "",
                OPTION_MANUAL_CURRENT: self.manual_current_a,
                OPTION_MIN_CURRENT: self.min_current_a,
                OPTION_START_DELAY_S: self.start_delay_s,
                OPTION_STOP_DELAY_S: self.stop_delay_s,
                **{
                    key: (
                        self.airco_slots[index]
                        if index < len(self.airco_slots)
                        else ""
                    )
                    for index, key in enumerate(AIRCO_ENTITY_SLOTS)
                },
                OPTION_AIRCO_SHED_DELAY_S: self.airco.shed_delay_s,
                OPTION_AIRCO_STEP_DELAY_S: self.airco.step_delay_s,
                OPTION_AIRCO_RESTORE_DELAY_S: self.airco.restore_delay_s,
            },
        )

    async def async_set_mode(self, mode: str) -> None:
        """Change the charge mode."""
        self.mode = mode
        self._save_options()
        await self.async_request_refresh()

    async def async_set_target(self, value: float) -> None:
        """Change the charge target in kWh."""
        self.target_kwh = value
        self._save_options()
        await self.async_request_refresh()

    async def async_set_target_soc(self, value: float) -> None:
        """Change the EV battery SOC charge limit in percent."""
        self.target_soc = min(100.0, max(0.0, value))
        self._save_options()
        await self.async_request_refresh()

    async def async_set_grid_power_limit_w(self, value: float) -> None:
        """Change the maximum allowed grid import in watts."""
        self.grid_power_limit_w = min(MAX_GRID_POWER_LIMIT_W, max(0.0, value))
        self._save_options()
        await self.async_request_refresh()

    async def async_set_manual_current(self, value: float) -> None:
        """Change the current used in user-defined mode."""
        self.manual_current_a = value
        self._save_options()
        await self.async_request_refresh()

    async def async_set_min_current(self, value: float) -> None:
        """Change the minimum current used in surplus mode."""
        self.min_current_a = value
        self._save_options()
        await self.async_request_refresh()

    async def async_set_start_delay(self, value: float) -> None:
        """Change how long surplus must persist before charging starts."""
        self.start_delay_s = max(0.0, value)
        self._save_options()
        await self.async_request_refresh()

    async def async_set_stop_delay(self, value: float) -> None:
        """Change how long charging continues after surplus disappears."""
        self.stop_delay_s = max(0.0, value)
        self._save_options()
        await self.async_request_refresh()

    async def async_set_airco_entity(self, slot: int, entity_id: str) -> None:
        """Change one ordered air-conditioning switch slot."""
        if not 0 <= slot < len(self.airco_slots):
            raise ValueError("Unknown air-conditioning slot")
        entity_id = entity_id.strip()
        if entity_id:
            state = self.hass.states.get(entity_id)
            if state is None or split_entity_id(entity_id)[0] != Platform.SWITCH:
                raise ValueError("Select an existing switch entity")
            if entity_id in (
                other for index, other in enumerate(self.airco_slots) if index != slot
            ):
                raise ValueError(
                    "Each air-conditioning slot must use a different switch"
                )
        slots = list(self.airco_slots)
        slots[slot] = entity_id
        self.airco_slots = tuple(slots)
        self.airco_entities = tuple(entity for entity in self.airco_slots if entity)
        self.airco = AircoShedder(
            self.airco_entities,
            shed_delay_s=self.airco.shed_delay_s,
            step_delay_s=self.airco.step_delay_s,
            restore_delay_s=self.airco.restore_delay_s,
        )
        self._save_options()
        await self.async_request_refresh()

    async def async_set_airco_shed_delay(self, value: float) -> None:
        """Change how long import must stay high before shedding starts."""
        self.airco.shed_delay_s = min(MAX_AIRCO_DELAY_S, max(0.0, value))
        self._save_options()
        await self.async_request_refresh()

    async def async_set_airco_step_delay(self, value: float) -> None:
        """Change the wait between successive switch actions."""
        self.airco.step_delay_s = min(MAX_AIRCO_DELAY_S, max(0.0, value))
        self._save_options()
        await self.async_request_refresh()

    async def async_set_airco_restore_delay(self, value: float) -> None:
        """Change how long import must stay low before restoring switches."""
        self.airco.restore_delay_s = min(MAX_AIRCO_DELAY_S, max(0.0, value))
        self._save_options()
        await self.async_request_refresh()
