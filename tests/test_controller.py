"""Unit tests for the peak-load and tariff guard controller."""

from __future__ import annotations

from datetime import UTC, datetime, time

from custom_components.spidslast_vagt.const import (
    REASON_OVERLOAD,
    REASON_PEAK_TARIFF,
    STATUS_MANUAL_OVERRIDE,
    STATUS_OK,
    STATUS_OVERLOAD_SHEDDING,
    STATUS_PEAK_TARIFF,
)
from custom_components.spidslast_vagt.controller import (
    ControllerConfig,
    PeakLoadController,
    is_in_time_window,
    normalize_power_to_watts,
)


def _dt(hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 3, 1, hour, minute, tzinfo=UTC)


def test_helpers_power_and_time_window():
    assert normalize_power_to_watts(4.5, "kW") == 4500.0
    assert normalize_power_to_watts(4500.0, "W") == 4500.0
    assert normalize_power_to_watts(None, "kW") is None

    assert is_in_time_window(time(18, 0), time(17, 0), time(21, 0)) is True
    assert is_in_time_window(time(21, 0), time(17, 0), time(21, 0)) is False
    # Overnight window 22:00 - 02:00
    assert is_in_time_window(time(23, 30), time(22, 0), time(2, 0)) is True
    assert is_in_time_window(time(1, 0), time(22, 0), time(2, 0)) is True
    assert is_in_time_window(time(12, 0), time(22, 0), time(2, 0)) is False


def test_short_spike_ignored_then_priority_shed_and_lifo_restore():
    cfg = ControllerConfig(
        power_limit_w=10000.0,
        hysteresis_w=1000.0,
        shed_delay_s=30,
        restore_delay_s=120,
        peak_start="17:00",
        peak_end="21:00",
        price_limit=3.0,
        pause_on_peak=True,
        flexible_loads=("switch.ev_charger", "switch.pool_pump", "climate.heat_pump"),
    )
    ctrl = PeakLoadController(cfg)
    t0 = _dt(12, 0).timestamp()
    loads = {
        "switch.ev_charger": "on",
        "switch.pool_pump": "off",  # already off: must NEVER be paused or restored
        "climate.heat_pump": "heat",
    }

    # Short spike (only 15s) -> ignored
    res = ctrl.evaluate(t0, _dt(12, 0), 11500.0, 1.2, loads)
    assert res.actions == ()
    assert res.overload_active is False

    res = ctrl.evaluate(t0 + 15, _dt(12, 0), 11500.0, 1.2, loads)
    assert res.actions == ()

    # Sustained overload at t0 + 30 -> first active load (ev_charger) paused
    res = ctrl.evaluate(t0 + 30, _dt(12, 0), 11500.0, 1.2, loads)
    assert res.status == STATUS_OVERLOAD_SHEDDING
    assert res.overload_active is True
    assert len(res.actions) == 1
    assert res.actions[0].entity_id == "switch.ev_charger"
    assert res.actions[0].action == "pause"
    assert res.actions[0].reason == REASON_OVERLOAD
    loads["switch.ev_charger"] = "off"

    # Still overloaded after another 30s -> skips pool_pump (already off) and pauses climate.heat_pump
    res = ctrl.evaluate(t0 + 60, _dt(12, 1), 10800.0, 1.2, loads)
    assert len(res.actions) == 1
    assert res.actions[0].entity_id == "climate.heat_pump"
    assert res.actions[0].action == "pause"
    loads["climate.heat_pump"] = "off"

    # Power drops to 9500 W (inside hysteresis band 9000..10000) -> no restore yet
    res = ctrl.evaluate(t0 + 200, _dt(12, 3), 9500.0, 1.2, loads)
    assert res.actions == ()

    # Power drops to 8500 W (below 9000 W safe limit), wait 120s -> LIFO restore climate.heat_pump first
    res = ctrl.evaluate(t0 + 300, _dt(12, 5), 8500.0, 1.2, loads)
    assert res.actions == ()
    res = ctrl.evaluate(t0 + 420, _dt(12, 7), 8500.0, 1.2, loads)
    assert len(res.actions) == 1
    assert res.actions[0].entity_id == "climate.heat_pump"
    assert res.actions[0].action == "restore"
    assert res.actions[0].restore_state == "heat"
    loads["climate.heat_pump"] = "heat"

    # Another 120s safe -> restores ev_charger; pool_pump is never touched
    res = ctrl.evaluate(t0 + 540, _dt(12, 9), 8000.0, 1.2, loads)
    assert len(res.actions) == 1
    assert res.actions[0].entity_id == "switch.ev_charger"
    assert res.actions[0].action == "restore"
    assert res.status == STATUS_OK
    assert res.paused_entities == ()


def test_peak_tariff_high_price_and_manual_override():
    cfg = ControllerConfig(
        power_limit_w=10000.0,
        hysteresis_w=1000.0,
        peak_start="17:00",
        peak_end="21:00",
        price_limit=3.0,
        pause_on_peak=True,
        flexible_loads=("switch.ev_charger", "switch.pool_pump"),
    )
    ctrl = PeakLoadController(cfg)
    loads = {"switch.ev_charger": "on", "switch.pool_pump": "on"}

    # At 18:00 (peak window) -> both paused with REASON_PEAK_TARIFF
    t1 = _dt(18, 0).timestamp()
    res = ctrl.evaluate(t1, _dt(18, 0), 3000.0, 1.5, loads)
    assert res.status == STATUS_PEAK_TARIFF
    assert res.peak_tariff_active is True
    assert res.peak_time_active is True
    assert len(res.actions) == 2
    assert all(a.reason == REASON_PEAK_TARIFF for a in res.actions)
    loads["switch.ev_charger"] = "off"
    loads["switch.pool_pump"] = "off"

    # Enable manual override -> immediately restores both
    ctrl.manual_override = True
    res = ctrl.evaluate(t1 + 60, _dt(18, 1), 3000.0, 1.5, loads)
    assert res.status == STATUS_MANUAL_OVERRIDE
    assert {a.entity_id for a in res.actions} == {"switch.ev_charger", "switch.pool_pump"}
    assert all(a.action == "restore" for a in res.actions)
    loads["switch.ev_charger"] = "on"
    loads["switch.pool_pump"] = "on"

    # Disable manual override at 14:00 but high price (3.4 kr/kWh >= 3.0) -> triggers peak tariff
    ctrl.manual_override = False
    t2 = _dt(14, 0).timestamp()
    res = ctrl.evaluate(t2, _dt(14, 0), 2500.0, 3.4, loads)
    assert res.status == STATUS_PEAK_TARIFF
    assert res.high_price_active is True
    assert len(res.actions) == 2

    # Price drops to 1.8 at 14:15 -> restores automatically
    loads["switch.ev_charger"] = "off"
    loads["switch.pool_pump"] = "off"
    res = ctrl.evaluate(t2 + 900, _dt(14, 15), 2500.0, 1.8, loads)
    assert res.status == STATUS_OK
    assert len(res.actions) == 2
    assert all(a.action == "restore" for a in res.actions)


def test_auto_control_off_emits_no_actions():
    cfg = ControllerConfig(
        power_limit_w=5000.0,
        shed_delay_s=0,
        flexible_loads=("switch.ev_charger",),
    )
    ctrl = PeakLoadController(cfg)
    ctrl.auto_control = False
    res = ctrl.evaluate(_dt(18, 0).timestamp(), _dt(18, 0), 7000.0, 4.0, {"switch.ev_charger": "on"})
    assert res.overload_active is True
    assert res.peak_tariff_active is True
    assert res.actions == ()
