"""
Tests for the vendorized Simple Energy Management logic.

These use plain pytest and need no Home Assistant environment:

    pip install pytest
    pytest tests/test_sem.py -q
"""

from datetime import UTC, datetime
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "custom_components"))

from simple_e_management.vendor.sem import (
    AircoDecision,
    AircoShedder,
    ChargeController,
    ChargeDecision,
    EnergySnapshot,
    MonthlyEnergyMeter,
    SurplusCalculator,
)


def test_surplus_is_negative_grid_power() -> None:
    calculator = SurplusCalculator()
    assert calculator.surplus_w(-1500.0) == 1500.0
    assert calculator.surplus_w(500.0) == 0.0
    assert calculator.surplus_w(None) is None


def test_current_for_surplus_uses_three_phase_power() -> None:
    calculator = SurplusCalculator(voltage_v=230.0, phases=3)
    assert calculator.current_for_surplus(690.0) == 1.0
    assert calculator.current_for_surplus(2070.0) == 3.0
    assert calculator.current_for_surplus(-1.0) == 0.0
    assert calculator.current_for_surplus(None) is None


def test_single_phase_charger_uses_one_phase_power() -> None:
    calculator = SurplusCalculator(phases=1)
    assert calculator.current_for_surplus(230.0) == 1.0
    assert calculator.current_for_surplus(690.0) == 3.0

    args = {
        "mode": "surplus",
        "target_kwh": 0,
        "manual_current_a": 6,
        "min_current_a": 1,
    }
    snapshot = EnergySnapshot(p1_power_w=-690.0)
    three_phase = ChargeController()
    single_phase = ChargeController(phases=1)
    assert three_phase.update(snapshot, **args).desired_current_a == 1.0
    decision = single_phase.update(snapshot, **args)
    assert decision.desired_current_a == 3.0
    assert decision.reason == "surplus"


def test_modes() -> None:
    controller = ChargeController()
    snapshot = EnergySnapshot(p1_power_w=-4140.0, cumulative_energy_kwh=100.0)

    minimal = controller.update(
        snapshot, mode="minimal", target_kwh=0, manual_current_a=10, min_current_a=6
    )
    assert minimal.desired_current_a == 6.0
    assert minimal.reason == "minimal"

    user = controller.update(
        snapshot, mode="user", target_kwh=0, manual_current_a=12, min_current_a=6
    )
    assert user.desired_current_a == 12.0
    assert user.reason == "user_defined"

    off = controller.update(
        snapshot, mode="off", target_kwh=0, manual_current_a=12, min_current_a=6
    )
    assert off.desired_current_a == 0.0

    surplus = controller.update(
        snapshot, mode="surplus", target_kwh=0, manual_current_a=12, min_current_a=6
    )
    assert surplus.desired_current_a == 6.0
    assert surplus.reason == "surplus"


def test_surplus_below_minimum_and_unavailable() -> None:
    controller = ChargeController()
    low = controller.update(
        EnergySnapshot(p1_power_w=-100.0),
        mode="surplus",
        target_kwh=0,
        manual_current_a=6,
        min_current_a=6,
    )
    assert low.desired_current_a == 0.0
    assert low.reason == "below_minimum"

    missing = controller.update(
        EnergySnapshot(),
        mode="surplus",
        target_kwh=0,
        manual_current_a=6,
        min_current_a=6,
    )
    assert missing.reason == "surplus_unavailable"


def test_target_reached_latches_until_goal_changes() -> None:
    controller = ChargeController()
    args = {
        "mode": "surplus",
        "target_kwh": 5.0,
        "manual_current_a": 6,
        "min_current_a": 6,
    }

    start = controller.update(EnergySnapshot(cumulative_energy_kwh=100.0), **args)
    assert start.session_energy_kwh == 0.0
    assert not start.target_reached
    assert start.desired_current_a == 0.0  # no P1 reading yet

    middle = controller.update(
        EnergySnapshot(p1_power_w=-4140.0, cumulative_energy_kwh=103.0), **args
    )
    assert middle.desired_current_a == 6.0

    reached = controller.update(
        EnergySnapshot(p1_power_w=-4140.0, cumulative_energy_kwh=105.2), **args
    )
    assert reached.target_reached is True
    assert reached.desired_current_a == 0.0
    assert reached.reason == "target_reached"

    # The stop must survive later surplus readings and a charging stop.
    still = controller.update(
        EnergySnapshot(p1_power_w=-5000.0, cumulative_energy_kwh=105.2, charging=False),
        **args,
    )
    assert still.desired_current_a == 0.0

    # Changing the target starts a new goal with a fresh baseline.
    new_args = {**args, "target_kwh": 10.0}
    resumed = controller.update(
        EnergySnapshot(p1_power_w=-5000.0, cumulative_energy_kwh=105.2), **new_args
    )
    assert not resumed.target_reached
    assert resumed.desired_current_a == 7.2  # 5000 / 690 = 7.2464 A, rounded to 0.1 A
    assert resumed.session_energy_kwh == 0.0


def test_counter_reset_starts_new_window() -> None:
    controller = ChargeController()
    args = {
        "mode": "user",
        "target_kwh": 10.0,
        "manual_current_a": 8,
        "min_current_a": 6,
    }
    controller.update(EnergySnapshot(cumulative_energy_kwh=500.0), **args)
    controller.update(EnergySnapshot(cumulative_energy_kwh=502.0), **args)
    reset = controller.update(EnergySnapshot(cumulative_energy_kwh=0.5), **args)
    assert reset.session_energy_kwh == 0.0
    assert not reset.target_reached


def test_soc_target_stops_charging_and_releases_on_change() -> None:
    controller = ChargeController()
    args = {
        "mode": "surplus",
        "target_kwh": 0,
        "target_soc_pct": 80.0,
        "manual_current_a": 6,
        "min_current_a": 6,
    }

    charging = controller.update(
        EnergySnapshot(p1_power_w=-4140.0, car_soc_pct=74.0), **args
    )
    assert not charging.target_reached
    assert charging.desired_current_a == 6.0

    reached = controller.update(
        EnergySnapshot(p1_power_w=-4140.0, car_soc_pct=80.0), **args
    )
    assert reached.target_reached is True
    assert reached.desired_current_a == 0.0
    assert reached.reason == "soc_target_reached"

    still = controller.update(
        EnergySnapshot(p1_power_w=-5000.0, car_soc_pct=80.0), **args
    )
    assert still.desired_current_a == 0.0

    new_args = {**args, "target_soc_pct": 90.0}
    resumed = controller.update(
        EnergySnapshot(p1_power_w=-5000.0, car_soc_pct=80.0), **new_args
    )
    assert not resumed.target_reached
    assert resumed.desired_current_a == 7.2


def test_soc_target_does_not_use_energy_or_missing_soc() -> None:
    controller = ChargeController()
    args = {
        "mode": "minimal",
        "target_kwh": 0,
        "target_soc_pct": 85.0,
        "manual_current_a": 6,
        "min_current_a": 6,
    }
    energy_only = controller.update(
        EnergySnapshot(cumulative_energy_kwh=100.0, car_soc_pct=60.0), **args
    )
    assert energy_only.desired_current_a == 6.0
    assert not energy_only.target_reached

    missing_soc = controller.update(EnergySnapshot(cumulative_energy_kwh=120.0), **args)
    assert not missing_soc.target_reached
    assert missing_soc.reason == "minimal"


def test_grid_limit_waits_three_minutes_then_reduces_and_recovers() -> None:
    controller = ChargeController()
    args = {
        "mode": "user",
        "target_kwh": 0,
        "manual_current_a": 16,
        "min_current_a": 6,
        "grid_power_limit_w": 2500.0,
        "grid_over_delay_s": 180.0,
        "grid_recovery_s": 120.0,
    }

    def step(now: float, grid_w: float) -> ChargeDecision:
        return controller.update(
            EnergySnapshot(grid_power_w=grid_w, charger_current_limit_a=16.0),
            **args,
            now=now,
        )

    early = step(0.0, 3500.0)
    assert early.desired_current_a == 16.0
    assert early.reason == "user_defined"

    waiting = step(179.0, 3500.0)
    assert waiting.desired_current_a == 16.0
    assert waiting.reason == "grid_limit_delay"

    # Excess 1000 W / 690 W/A = 1.45 A -> rounded up to 1.5 A.
    reduced = step(180.0, 3500.0)
    assert reduced.desired_current_a == 14.5
    assert reduced.reason == "grid_limit_active"

    further = step(190.0, 3000.0)
    assert further.desired_current_a == 13.5

    held = step(200.0, 2400.0)
    assert held.desired_current_a == 13.5
    assert held.reason == "grid_limit_active"

    # Below-limit for 2 minutes, but 100 W headroom is less than 0.5 A (345 W).
    no_headroom = step(320.0, 2400.0)
    assert no_headroom.desired_current_a == 13.5
    assert no_headroom.reason == "grid_limit_recovery"

    relaxed = step(330.0, 2000.0)
    assert relaxed.desired_current_a == 14.0
    assert relaxed.reason == "grid_limit_recovery"

    for index, now in enumerate((340.0, 350.0, 360.0, 370.0), start=1):
        resumed = step(now, 1000.0)
        if index < 4:
            assert resumed.reason == "grid_limit_recovery"
        else:
            assert resumed.desired_current_a == 16.0
            assert resumed.reason == "user_defined"


def test_grid_limit_delay_resets_when_import_drops_early() -> None:
    controller = ChargeController()
    args = {
        "mode": "minimal",
        "target_kwh": 0,
        "manual_current_a": 6,
        "min_current_a": 6,
        "grid_power_limit_w": 2500.0,
        "grid_over_delay_s": 180.0,
    }
    controller.update(EnergySnapshot(grid_power_w=3500.0), **args, now=0.0)
    controller.update(EnergySnapshot(grid_power_w=2000.0), **args, now=120.0)
    still_waiting = controller.update(
        EnergySnapshot(grid_power_w=3500.0), **args, now=299.0
    )
    assert still_waiting.desired_current_a == 6.0
    assert still_waiting.reason == "grid_limit_delay"

    reduced = controller.update(EnergySnapshot(grid_power_w=3500.0), **args, now=300.0)
    assert reduced.desired_current_a == 4.5
    assert reduced.reason == "grid_limit_active"


def test_grid_limit_can_stop_charging_and_holds_on_missing_sensor() -> None:
    controller = ChargeController()
    args = {
        "mode": "user",
        "target_kwh": 0,
        "manual_current_a": 6,
        "min_current_a": 6,
        "grid_power_limit_w": 2500.0,
        "grid_over_delay_s": 180.0,
    }
    controller.update(
        EnergySnapshot(grid_power_w=6000.0, charger_current_limit_a=6.0),
        **args,
        now=0.0,
    )
    first = controller.update(
        EnergySnapshot(grid_power_w=6000.0, charger_current_limit_a=6.0),
        **args,
        now=180.0,
    )
    assert first.desired_current_a == 0.5

    stopped = controller.update(
        EnergySnapshot(grid_power_w=6000.0, charger_current_limit_a=0.5),
        **args,
        now=190.0,
    )
    assert stopped.desired_current_a == 0.0
    assert stopped.reason == "grid_limit_active"

    missing = controller.update(EnergySnapshot(), **args, now=200.0)
    assert missing.desired_current_a == 0.0
    assert missing.reason == "grid_limit_active"


def test_grid_limit_disabled_when_zero_or_grid_reading_missing() -> None:
    controller = ChargeController()
    args = {
        "mode": "user",
        "target_kwh": 0,
        "manual_current_a": 16,
        "min_current_a": 6,
        "grid_over_delay_s": 180.0,
    }
    disabled = controller.update(
        EnergySnapshot(grid_power_w=9000.0),
        **args,
        grid_power_limit_w=0.0,
        now=200.0,
    )
    assert disabled.desired_current_a == 16.0
    assert disabled.reason == "user_defined"

    missing = controller.update(
        EnergySnapshot(), **args, grid_power_limit_w=2500.0, now=200.0
    )
    assert missing.desired_current_a == 16.0
    assert missing.reason == "user_defined"


def test_current_is_clamped_to_maximum() -> None:
    controller = ChargeController()
    decision = controller.update(
        EnergySnapshot(p1_power_w=-40000.0),
        mode="surplus",
        target_kwh=0,
        manual_current_a=40,
        min_current_a=40,
    )
    assert decision.desired_current_a == 32.0


def test_monthly_meter_starts_at_zero_and_accumulates_positive_deltas() -> None:
    meter = MonthlyEnergyMeter()
    now = datetime(2026, 12, 28, 10, 0, tzinfo=UTC)

    meter.update(100.0, now)
    assert meter.year == 2026
    assert meter.month == 12
    assert meter.this_month_kwh == 0.0
    assert meter.last_month_kwh == 0.0

    meter.update(102.5, now)
    meter.update(105.0, now)
    assert meter.this_month_kwh == 5.0


def test_monthly_meter_ignores_missing_and_invalid_readings() -> None:
    meter = MonthlyEnergyMeter()
    now = datetime(2026, 12, 28, 10, 0, tzinfo=UTC)

    meter.update(10.0, now)
    meter.update(None, now)
    meter.update(float("nan"), now)
    meter.update(float("inf"), now)
    assert meter.this_month_kwh == 0.0

    # Energy delivered while the source was unreadable is still counted later.
    meter.update(13.5, now)
    assert meter.this_month_kwh == 3.5


def test_monthly_meter_ignores_counter_resets_and_rebaselines() -> None:
    meter = MonthlyEnergyMeter()
    now = datetime(2026, 12, 28, 10, 0, tzinfo=UTC)

    meter.update(50.0, now)
    meter.update(54.0, now)
    meter.update(1.0, now)
    assert meter.this_month_kwh == 4.0

    meter.update(2.5, now)
    assert meter.this_month_kwh == 5.5


def test_monthly_meter_rolls_over_at_month_and_year_change() -> None:
    meter = MonthlyEnergyMeter()
    meter.update(100.0, datetime(2026, 12, 31, 23, 59, 50, tzinfo=UTC))
    meter.update(110.0, datetime(2026, 12, 31, 23, 59, 59, tzinfo=UTC))

    meter.update(111.0, datetime(2027, 1, 1, 0, 0, 5, tzinfo=UTC))
    assert (meter.year, meter.month) == (2027, 1)
    assert meter.last_month_kwh == 10.0
    assert meter.this_month_kwh == 1.0


def test_monthly_meter_skipped_months_reset_both_totals() -> None:
    meter = MonthlyEnergyMeter()
    meter.update(100.0, datetime(2026, 10, 1, 12, 0, tzinfo=UTC))
    meter.update(150.0, datetime(2026, 10, 15, 12, 0, tzinfo=UTC))

    meter.update(200.0, datetime(2027, 1, 5, 12, 0, tzinfo=UTC))
    assert meter.last_month_kwh == 0.0
    assert meter.this_month_kwh == 0.0

    meter.update(203.0, datetime(2027, 1, 5, 12, 0, 10, tzinfo=UTC))
    assert meter.this_month_kwh == 3.0


def test_monthly_meter_restore_roundtrip_recovers_missed_delta() -> None:
    meter = MonthlyEnergyMeter()
    now = datetime(2026, 12, 28, 10, 0, tzinfo=UTC)
    meter.update(100.0, now)
    meter.update(110.0, now)

    saved = meter.as_dict()
    restored = MonthlyEnergyMeter()
    restored.restore(saved)
    assert restored.as_dict() == saved

    restored.update(113.5, now)
    assert restored.this_month_kwh == 13.5

    fresh = MonthlyEnergyMeter()
    fresh.restore({"year": "bad", "this_month_kwh": "oops"})
    assert fresh.as_dict() == meter.__class__().as_dict()


def test_airco_sheds_in_slot_order_and_restores_in_reverse() -> None:
    shedder = AircoShedder(
        ["switch.ac1", "switch.ac2", "switch.ac3"],
        shed_delay_s=60,
        step_delay_s=30,
        restore_delay_s=300,
    )
    states = [True, True, True]

    def update(
        now: float, grid_power_w: float, *, charger_stopped: bool = True
    ) -> AircoDecision:
        return shedder.update(
            now=now,
            grid_power_w=grid_power_w,
            grid_limit_w=2600,
            desired_charger_current_a=0.0 if charger_stopped else 6.0,
            charger_current_limit_a=0.0 if charger_stopped else 6.0,
            airco_states=states,
        )

    # Charger still reducing: no shedding yet.
    assert update(0, 3200, charger_stopped=False).actions == ()

    # Charger stopped, import still over the limit: wait for the shed delay.
    assert update(0, 3200).reason == "airco_shed_delay"
    assert update(59, 3200).actions == ()
    decision = update(60, 3200)
    assert decision.actions == (("turn_off", "switch.ac1"),)
    states[0] = False

    assert update(70, 3200).actions == ()
    decision = update(90, 3200)
    assert decision.actions == (("turn_off", "switch.ac2"),)
    states[1] = False

    decision = update(120, 3200)
    assert decision.actions == (("turn_off", "switch.ac3"),)
    states[2] = False
    assert update(150, 3200).reason == "airco_shed_active"

    # Import drops below the limit: wait before restoring.
    assert update(150, 2500).reason == "airco_restore_delay"
    assert update(449, 2500).actions == ()
    decision = update(450, 2500)
    assert decision.actions == (("turn_on", "switch.ac3"),)
    states[2] = True

    assert update(470, 2500).actions == ()
    decision = update(480, 2500)
    assert decision.actions == (("turn_on", "switch.ac2"),)
    states[1] = True

    decision = update(510, 2500)
    assert decision.actions == (("turn_on", "switch.ac1"),)
    states[0] = True
    assert update(520, 2500).actions == ()


def test_airco_stops_shedding_when_import_recovers_after_one_unit() -> None:
    shedder = AircoShedder(["switch.ac1", "switch.ac2"], step_delay_s=30)
    states = [True, True]
    args = {
        "grid_power_w": 3200,
        "grid_limit_w": 2600,
        "desired_charger_current_a": 0.0,
        "charger_current_limit_a": 0.0,
        "airco_states": states,
    }

    assert shedder.update(now=0, **args).actions == ()
    decision = shedder.update(now=60, **args)
    assert decision.actions == (("turn_off", "switch.ac1"),)
    states[0] = False

    # Import recovers before the step delay: second unit must never be switched off.
    args["grid_power_w"] = 2500
    assert shedder.update(now=70, **args).reason == "airco_restore_delay"
    decision = shedder.update(now=370, **args)
    assert decision.actions == (("turn_on", "switch.ac1"),)
    states[0] = True
    assert shedder.update(now=400, **args).actions == ()
    assert states == [True, True]


def test_airco_respects_disabled_limit_and_missing_readings() -> None:
    shedder = AircoShedder(["switch.ac1"])
    states = [True]
    assert (
        shedder.update(
            now=100,
            grid_power_w=3200,
            grid_limit_w=0,
            desired_charger_current_a=0.0,
            charger_current_limit_a=0.0,
            airco_states=states,
        ).actions
        == ()
    )

    assert (
        shedder.update(
            now=200,
            grid_power_w=None,
            grid_limit_w=2600,
            desired_charger_current_a=0.0,
            charger_current_limit_a=0.0,
            airco_states=states,
        ).actions
        == ()
    )


def test_airco_skips_manually_off_and_unavailable_units() -> None:
    shedder = AircoShedder(
        ["switch.ac1", "switch.ac2", "switch.ac3"],
        shed_delay_s=0,
        restore_delay_s=0,
    )
    states = [False, None, True]
    args = {
        "now": 100,
        "grid_power_w": 3200,
        "grid_limit_w": 2600,
        "desired_charger_current_a": 0.0,
        "charger_current_limit_a": 0.0,
        "airco_states": states,
    }
    decision = shedder.update(**args)
    assert decision.actions == (("turn_off", "switch.ac3"),)
    states[2] = False

    args["now"] = 200
    args["grid_power_w"] = 2500
    # Only the unit switched off by the integration is restored; slot 2 is
    # unavailable and slot 1 was already off.
    assert shedder.update(**args).actions == (("turn_on", "switch.ac3"),)
    states[2] = True
    assert shedder.update(**{**args, "now": 300}).actions == ()
