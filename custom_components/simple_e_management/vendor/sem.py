"""
Energy management logic for Simple Energy Management.

This module is the vendorized "device library" of the integration. It has no
Home Assistant imports and depends only on the Python standard library, so it
can be lifted into a standalone package unchanged and can be tested directly
by ``tests/test_sem.py`` without a Home Assistant environment.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
import math
import time
from typing import Any

MONTHS_PER_YEAR = 12


@dataclass(frozen=True)
class EnergySnapshot:
    """Latest readings used by the controller. Every value is optional."""

    p1_power_w: float | None = None
    pv_power_w: float | None = None
    charger_power_w: float | None = None
    cumulative_energy_kwh: float | None = None
    charging: bool | None = None
    car_soc_pct: float | None = None
    grid_power_w: float | None = None
    """Power imported from the grid (positive = import, negative = export)."""

    charger_current_limit_a: float | None = None
    """Current limit currently set on the charger."""


@dataclass(frozen=True)
class ChargeDecision:
    """Result of one controller evaluation."""

    desired_current_a: float
    """Charging current limit the charger should be set to."""

    surplus_w: float | None
    """Exported power as a positive value, or None when unavailable."""

    session_energy_kwh: float | None
    """Energy added since the current target was set, or None."""

    target_reached: bool
    """Whether the configured charge target has been reached."""

    reason: str
    """Machine readable reason for the decision (also used as a status sensor)."""


@dataclass(frozen=True)
class AircoDecision:
    """Result of one air-conditioning shedding evaluation."""

    actions: tuple[tuple[str, str], ...] = ()
    """Switch service calls to make: ("turn_off" or "turn_on", entity_id)."""

    reason: str = ""
    """Status while shedding or restoring, empty when inactive."""


class AircoShedder:
    """
    Switch off air-conditioning when stopping the EV charger is not enough.

    Shedding starts only when grid import is above the configured limit and the
    EV charger has been commanded to 0 A and reached 0 A. Configured switches
    are turned off one at a time in the user-defined slot order, stopping as soon
    as import is at or below the limit. Units turned off by this class are
    restored in reverse order after import stays below the limit long enough.
    """

    def __init__(
        self,
        entities: Sequence[str],
        *,
        shed_delay_s: float = 60.0,
        step_delay_s: float = 30.0,
        restore_delay_s: float = 300.0,
    ) -> None:
        """Initialize with the ordered air-conditioning switch entities."""
        self.entities = tuple(entity for entity in entities if entity)
        self.shed_delay_s = max(0.0, shed_delay_s)
        self.step_delay_s = max(0.0, step_delay_s)
        self.restore_delay_s = max(0.0, restore_delay_s)
        self._shed_by_us: list[bool] = [False] * len(self.entities)
        self._over_since: float | None = None
        self._under_since: float | None = None
        self._step_since: float | None = None

    def reset(self) -> None:
        """Forget the shedding state, for example when reconfiguring."""
        self._shed_by_us = [False] * len(self.entities)
        self._over_since = None
        self._under_since = None
        self._step_since = None

    def _shed_decision(
        self,
        *,
        now: float,
        desired_charger_current_a: float,
        charger_current_limit_a: float | None,
        airco_states: Sequence[bool | None],
    ) -> AircoDecision:
        """Return the next switch-off action while grid import is above the limit."""
        charger_stopped = (
            desired_charger_current_a <= 0
            and charger_current_limit_a is not None
            and charger_current_limit_a <= 0
        )
        if not charger_stopped:
            self._over_since = None
            return AircoDecision()
        if self._over_since is None:
            self._over_since = now
        if now - self._over_since < self.shed_delay_s:
            return AircoDecision(reason="airco_shed_delay")
        if self._step_since is not None and now - self._step_since < self.step_delay_s:
            return AircoDecision(reason="airco_shedding")
        for index, state in enumerate(airco_states):
            if state is True:
                self._shed_by_us[index] = True
                self._step_since = now
                return AircoDecision(
                    actions=(("turn_off", self.entities[index]),),
                    reason="airco_shedding",
                )
        reason = "airco_shed_active" if any(self._shed_by_us) else ""
        return AircoDecision(reason=reason)

    def _restore_decision(
        self,
        *,
        now: float,
        airco_states: Sequence[bool | None],
    ) -> AircoDecision:
        """Return the next switch-on action while grid import is below the limit."""
        if not any(self._shed_by_us):
            return AircoDecision()
        if self._under_since is None:
            self._under_since = now
        if now - self._under_since < self.restore_delay_s:
            return AircoDecision(reason="airco_restore_delay")
        if self._step_since is not None and now - self._step_since < self.step_delay_s:
            return AircoDecision(reason="airco_restoring")
        for index in reversed(range(len(self.entities))):
            if not self._shed_by_us[index]:
                continue
            state = airco_states[index]
            if state is None:
                continue
            self._shed_by_us[index] = False
            if state is True:
                # Already switched back on manually; do not toggle it.
                continue
            self._step_since = now
            return AircoDecision(
                actions=(("turn_on", self.entities[index]),),
                reason="airco_restoring",
            )
        return AircoDecision()

    def update(
        self,
        *,
        now: float,
        grid_power_w: float | None,
        grid_limit_w: float,
        desired_charger_current_a: float,
        charger_current_limit_a: float | None,
        airco_states: Sequence[bool | None],
    ) -> AircoDecision:
        """Evaluate grid import and return any switch action and status reason."""
        if grid_limit_w <= 0 or not self.entities:
            self.reset()
            return AircoDecision()
        if grid_power_w is None:
            # Hold the current shedding state without guessing.
            return AircoDecision()

        if grid_power_w > grid_limit_w:
            self._under_since = None
            return self._shed_decision(
                now=now,
                desired_charger_current_a=desired_charger_current_a,
                charger_current_limit_a=charger_current_limit_a,
                airco_states=airco_states,
            )

        self._over_since = None
        return self._restore_decision(now=now, airco_states=airco_states)


@dataclass
class MonthlyEnergyMeter:
    """
    Accumulate cumulative charger energy into local calendar months.

    Positive increases of the source counter add to the current month. Counter
    drops and missing readings never subtract energy. On a month change the
    previous month's total becomes ``last_month_kwh`` and ``this_month_kwh``
    restarts from zero (and ``last_month_kwh`` becomes 0.0 when one or more
    whole months were skipped).
    """

    year: int | None = None
    month: int | None = None
    this_month_kwh: float = 0.0
    last_month_kwh: float = 0.0
    last_source_kwh: float | None = None

    def update(self, source_kwh: float | None, now: datetime) -> None:
        """Update totals from a cumulative kWh reading and local datetime."""
        if self.year is None or self.month is None:
            self.year = now.year
            self.month = now.month
        elif (self.year, self.month) != (now.year, now.month):
            self._roll_month(now.year, now.month)

        if source_kwh is None or not math.isfinite(source_kwh):
            return

        if self.last_source_kwh is not None and source_kwh > self.last_source_kwh:
            self.this_month_kwh += source_kwh - self.last_source_kwh
        self.last_source_kwh = source_kwh

    def _roll_month(self, year: int, month: int) -> None:
        """Carry the finished month into last month on a month change."""
        current_year = self.year if self.year is not None else year
        current_month = self.month if self.month is not None else month
        months_passed = (year - current_year) * MONTHS_PER_YEAR + (
            month - current_month
        )
        self.last_month_kwh = self.this_month_kwh if months_passed == 1 else 0.0
        self.this_month_kwh = 0.0
        self.year = year
        self.month = month
        if months_passed != 1:
            # Energy used across a multi-month outage or clock jump cannot be
            # attributed to one month; restart from a fresh baseline.
            self.last_source_kwh = None

    def as_dict(self) -> dict[str, float | int | None]:
        """Return JSON-serializable state for restore on restart."""
        return {
            "year": self.year,
            "month": self.month,
            "this_month_kwh": round(self.this_month_kwh, 6),
            "last_month_kwh": round(self.last_month_kwh, 6),
            "last_source_kwh": self.last_source_kwh,
        }

    def restore(self, data: Mapping[str, Any]) -> None:
        """Restore a state produced by as_dict, ignoring invalid values."""
        try:
            year = data.get("year")
            month = data.get("month")
            restored_year = int(year) if year is not None else None
            restored_month = int(month) if month is not None else None
            this_kwh = float(data.get("this_month_kwh") or 0.0)
            last_kwh = float(data.get("last_month_kwh") or 0.0)
            source = data.get("last_source_kwh")
            source_kwh = float(source) if source is not None else None
        except (TypeError, ValueError):  # fmt: skip
            return
        if not (math.isfinite(this_kwh) and math.isfinite(last_kwh)):
            return
        self.year = restored_year
        self.month = restored_month
        self.this_month_kwh = max(0.0, this_kwh)
        self.last_month_kwh = max(0.0, last_kwh)
        self.last_source_kwh = (
            source_kwh if source_kwh is not None and math.isfinite(source_kwh) else None
        )


class SurplusCalculator:
    """Convert grid meter readings into an available charging current."""

    def __init__(self, voltage_v: float = 230.0, phases: int = 3) -> None:
        """Initialize with the mains voltage and number of phases."""
        self.voltage_v = voltage_v
        self.phases = phases

    @property
    def watts_per_ampere(self) -> float:
        """Power drawn by charging one additional ampere on all phases."""
        return self.voltage_v * self.phases

    def surplus_w(self, p1_power_w: float | None) -> float | None:
        """Return export as positive power; import is reported as zero surplus."""
        if p1_power_w is None:
            return None
        return max(0.0, -p1_power_w)

    def current_for_surplus(self, surplus_w: float | None) -> float | None:
        """Convert surplus power into a three-phase charging current."""
        if surplus_w is None:
            return None
        return max(0.0, surplus_w / self.watts_per_ampere)


class ChargeController:
    """Decide the charger current limit from mode, surplus and charge target."""

    def __init__(
        self,
        *,
        max_current_a: float = 32.0,
        idle_power_threshold_w: float = 50.0,
        voltage_v: float = 230.0,
        phases: int = 3,
    ) -> None:
        """Initialize the controller with hardware limits."""
        self.max_current_a = max_current_a
        self.surplus = SurplusCalculator(voltage_v=voltage_v, phases=phases)
        self._idle_power_threshold_w = idle_power_threshold_w
        self._baseline_kwh: float | None = None
        self._target_reached = False
        self._soc_target_reached = False
        self._last_mode: str | None = None
        self._last_target_kwh: float | None = None
        self._last_target_soc_pct: float | None = None
        self._was_charging: bool | None = None
        self._surplus_ok_since: float | None = None
        self._surplus_lost_since: float | None = None
        self._last_surplus_current_a: float = 0.0
        self._grid_over_since: float | None = None
        self._grid_under_since: float | None = None
        self._grid_cap_a: float | None = None
        self._last_grid_limit_w: float | None = None
        self._grid_step_a = 0.5

    def _clear_surplus_timers(self) -> None:
        """Forget surplus transition timestamps and any held charging current."""
        self._surplus_ok_since = None
        self._surplus_lost_since = None
        self._last_surplus_current_a = 0.0

    def _clear_grid_timers(self) -> None:
        """Forget grid import limiter state and any active current cap."""
        self._grid_over_since = None
        self._grid_under_since = None
        self._grid_cap_a = None

    def reset(self) -> None:
        """Forget all session state, for example when reconfiguring."""
        self._baseline_kwh = None
        self._target_reached = False
        self._soc_target_reached = False
        self._last_mode = None
        self._last_target_kwh = None
        self._last_target_soc_pct = None
        self._last_grid_limit_w = None
        self._was_charging = None
        self._clear_surplus_timers()
        self._clear_grid_timers()

    def _charging_state(self, snapshot: EnergySnapshot) -> bool | None:
        """Prefer an explicit charging sensor, then fall back to charger power."""
        if snapshot.charging is not None:
            return snapshot.charging
        if snapshot.charger_power_w is not None:
            return snapshot.charger_power_w > self._idle_power_threshold_w
        return None

    def _session_energy(self, snapshot: EnergySnapshot) -> float | None:
        """Return energy added since the baseline was taken."""
        cumulative = snapshot.cumulative_energy_kwh
        if cumulative is None:
            return None
        if self._baseline_kwh is None:
            self._baseline_kwh = cumulative
        delta = cumulative - self._baseline_kwh
        if delta < 0:
            # A cumulative counter reset starts a fresh tracking window.
            self._baseline_kwh = cumulative
            return 0.0
        return delta

    def _apply_grid_limit(
        self,
        *,
        snapshot: EnergySnapshot,
        desired: float,
        reason: str,
        limit_w: float,
        over_delay_s: float,
        recovery_s: float,
        now: float,
    ) -> tuple[float, str]:
        """Cap the charger current when grid import stays above the limit."""
        step_a = self._grid_step_a
        watts_per_a = self.surplus.watts_per_ampere
        imported = snapshot.grid_power_w
        capped_a, result_reason = desired, reason

        if limit_w <= 0 or desired <= 0:
            self._clear_grid_timers()
        elif imported is None:
            if self._grid_cap_a is not None:
                capped_a, result_reason = (
                    min(desired, self._grid_cap_a),
                    "grid_limit_active",
                )
        elif imported > limit_w:
            self._grid_under_since = None
            if self._grid_over_since is None:
                self._grid_over_since = now
            if now - self._grid_over_since < over_delay_s:
                result_reason = "grid_limit_delay"
                if self._grid_cap_a is not None:
                    capped_a = min(desired, self._grid_cap_a)
            else:
                excess_w = imported - limit_w
                reference_a = (
                    self._grid_cap_a
                    if self._grid_cap_a is not None
                    else max(desired, snapshot.charger_current_limit_a or 0.0)
                )
                reduction_a = math.ceil(excess_w / watts_per_a / step_a) * step_a
                cap_a = max(0.0, (reference_a - reduction_a) // step_a * step_a)
                if cap_a >= reference_a:
                    cap_a = max(0.0, reference_a - step_a)
                self._grid_cap_a = cap_a
                capped_a, result_reason = min(desired, cap_a), "grid_limit_active"
        else:
            self._grid_over_since = None
            if self._grid_cap_a is not None:
                if self._grid_under_since is None:
                    self._grid_under_since = now
                if now - self._grid_under_since < recovery_s:
                    capped_a, result_reason = (
                        min(desired, self._grid_cap_a),
                        "grid_limit_active",
                    )
                else:
                    # Relax only while measured import leaves headroom.
                    headroom_a = (limit_w - imported) / watts_per_a
                    increase_a = min(1, int(max(0.0, headroom_a) // step_a)) * step_a
                    if increase_a > 0:
                        self._grid_cap_a += increase_a
                        self._grid_under_since = now
                        if (
                            self._grid_cap_a >= desired
                            or self._grid_cap_a >= self.max_current_a
                        ):
                            self._clear_grid_timers()
                            return desired, reason
                    capped_a, result_reason = (
                        min(desired, self._grid_cap_a),
                        "grid_limit_recovery",
                    )

        return capped_a, result_reason

    def update(
        self,
        snapshot: EnergySnapshot,
        *,
        mode: str,
        target_kwh: float,
        manual_current_a: float,
        target_soc_pct: float = 0.0,
        grid_power_limit_w: float = 0.0,
        grid_over_delay_s: float = 180.0,
        grid_recovery_s: float = 120.0,
        min_current_a: float,
        start_delay_s: float = 0.0,
        stop_delay_s: float = 0.0,
        now: float | None = None,
    ) -> ChargeDecision:
        """Evaluate the inputs and return the desired charger current limit."""
        now = time.monotonic() if now is None else now
        start_delay_s = max(0.0, start_delay_s)
        stop_delay_s = max(0.0, stop_delay_s)

        # Changing the goal starts a new tracking window and releases the latch.
        if (
            mode != self._last_mode
            or target_kwh != self._last_target_kwh
            or target_soc_pct != self._last_target_soc_pct
        ):
            self._baseline_kwh = None
            self._target_reached = False
            self._soc_target_reached = False
            self._last_mode = mode
            self._last_target_kwh = target_kwh
            self._last_target_soc_pct = target_soc_pct
            self._clear_surplus_timers()

        grid_limit = max(0.0, grid_power_limit_w)
        if grid_limit != self._last_grid_limit_w:
            self._last_grid_limit_w = grid_limit
            self._clear_grid_timers()

        charging = self._charging_state(snapshot)
        if charging is True and self._was_charging is False:
            # Give a newly started session its own baseline.
            self._baseline_kwh = None
        self._was_charging = charging

        session_energy = self._session_energy(snapshot)
        target = max(0.0, target_kwh)
        if target > 0 and session_energy is not None and session_energy >= target:
            self._target_reached = True

        soc_target = min(100.0, max(0.0, target_soc_pct))
        if (
            soc_target > 0
            and snapshot.car_soc_pct is not None
            and snapshot.car_soc_pct >= soc_target
        ):
            self._soc_target_reached = True

        surplus = self.surplus.surplus_w(snapshot.p1_power_w)
        minimum = min(max(0.0, min_current_a), self.max_current_a)
        manual = min(max(0.0, manual_current_a), self.max_current_a)

        if self._soc_target_reached:
            self._clear_surplus_timers()
            desired, reason = 0.0, "soc_target_reached"
        elif self._target_reached:
            self._clear_surplus_timers()
            desired, reason = 0.0, "target_reached"
        elif mode == "off":
            self._clear_surplus_timers()
            desired, reason = 0.0, "off"
        elif mode == "minimal":
            self._clear_surplus_timers()
            desired, reason = minimum, "minimal"
        elif mode == "user":
            self._clear_surplus_timers()
            desired, reason = manual, "user_defined"
        elif mode == "surplus":
            current = self.surplus.current_for_surplus(surplus)
            if current is None:
                base_reason = "surplus_unavailable"
            elif current < minimum:
                base_reason = "below_minimum"
            else:
                base_reason = None

            if base_reason is not None:
                if stop_delay_s > 0 and self._last_surplus_current_a > 0:
                    if self._surplus_lost_since is None:
                        self._surplus_lost_since = now
                    if now - self._surplus_lost_since < stop_delay_s:
                        desired = self._last_surplus_current_a
                        reason = "surplus_stop_delay"
                    else:
                        desired, reason = 0.0, base_reason
                        self._clear_surplus_timers()
                else:
                    desired, reason = 0.0, base_reason
                    self._surplus_ok_since = None
                    self._surplus_lost_since = None
            else:
                target_current = round(min(current, self.max_current_a), 1)
                if self._last_surplus_current_a > 0:
                    # Surplus returned before the stop delay ended: keep charging.
                    desired, reason = target_current, "surplus"
                elif start_delay_s > 0:
                    if self._surplus_ok_since is None:
                        self._surplus_ok_since = now
                    if now - self._surplus_ok_since < start_delay_s:
                        desired, reason = 0.0, "surplus_start_delay"
                    else:
                        desired, reason = target_current, "surplus"
                else:
                    desired, reason = target_current, "surplus"
                if reason == "surplus":
                    self._last_surplus_current_a = desired
                    self._surplus_ok_since = None
                    self._surplus_lost_since = None
        else:
            self._clear_surplus_timers()
            desired, reason = 0.0, "unknown_mode"

        desired, reason = self._apply_grid_limit(
            snapshot=snapshot,
            desired=desired,
            reason=reason,
            limit_w=grid_limit,
            over_delay_s=max(0.0, grid_over_delay_s),
            recovery_s=max(0.0, grid_recovery_s),
            now=now,
        )

        return ChargeDecision(
            desired_current_a=round(min(max(0.0, desired), self.max_current_a), 1),
            surplus_w=surplus,
            session_energy_kwh=session_energy,
            target_reached=self._target_reached or self._soc_target_reached,
            reason=reason,
        )
