"""End-to-end Home Assistant tests for coordinator, entities, services, and diagnostics."""

from __future__ import annotations

from datetime import timedelta

from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_mock_service

from custom_components.spidslast_vagt.const import (
    CONF_FLEXIBLE_LOADS,
    CONF_HYSTERESIS_W,
    CONF_PAUSE_ON_PEAK,
    CONF_PEAK_END,
    CONF_PEAK_START,
    CONF_POWER_LIMIT_W,
    CONF_POWER_SENSOR,
    CONF_PRICE_LIMIT,
    CONF_PRICE_SENSOR,
    CONF_RESTORE_DELAY_S,
    CONF_SHED_DELAY_S,
    DOMAIN,
    SERVICE_CANCEL_JOB,
    SERVICE_RESTORE_ALL,
    SERVICE_SCHEDULE_CHEAPEST,
)
from custom_components.spidslast_vagt.diagnostics import async_get_config_entry_diagnostics


def _build_price_slots(now_dt):
    base = now_dt.replace(minute=0, second=0, microsecond=0)
    # 12 hours of prices; hours +3 and +4 are cheapest (0.4, 0.5)
    vals = [2.2, 2.0, 1.5, 0.4, 0.5, 1.1, 1.8, 2.6, 2.9, 1.9, 1.7, 1.6]
    return [
        {
            "start": (base + timedelta(hours=i)).isoformat(),
            "end": (base + timedelta(hours=i + 1)).isoformat(),
            "price": p,
        }
        for i, p in enumerate(vals)
    ]


async def test_entities_shedding_restore_and_services(hass: HomeAssistant) -> None:
    now = dt_util.now()
    hass.states.async_set(
        "sensor.house_power",
        "4.5",
        {"unit_of_measurement": "kW"},
    )
    hass.states.async_set(
        "sensor.el_price",
        "1.20",
        {"prices": _build_price_slots(now)},
    )
    hass.states.async_set("switch.ev_charger", "on")
    hass.states.async_set("climate.heat_pump", "heat")
    hass.states.async_set("switch.dishwasher", "off")

    ha_turn_off = async_mock_service(hass, "homeassistant", "turn_off")
    ha_turn_on = async_mock_service(hass, "homeassistant", "turn_on")
    climate_set = async_mock_service(hass, "climate", "set_hvac_mode")

    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=DOMAIN,
        data={
            CONF_POWER_SENSOR: "sensor.house_power",
            CONF_PRICE_SENSOR: "sensor.el_price",
            CONF_POWER_LIMIT_W: 10000.0,
            CONF_HYSTERESIS_W: 1000.0,
            CONF_SHED_DELAY_S: 0,
            CONF_RESTORE_DELAY_S: 0,
            CONF_PEAK_START: "03:00",
            CONF_PEAK_END: "03:00",  # disabled time window for deterministic overload test
            CONF_PRICE_LIMIT: 3.0,
            CONF_PAUSE_ON_PEAK: True,
            CONF_FLEXIBLE_LOADS: ["switch.ev_charger", "climate.heat_pump"],
        },
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    # Verify all 11 entities exist
    expected_entities = [
        "binary_sensor.spidslast_vagt_spidslast_aktiv",
        "binary_sensor.spidslast_vagt_kogespids_aktiv",
        "binary_sensor.spidslast_vagt_belastning_pauset",
        "sensor.spidslast_vagt_status",
        "sensor.spidslast_vagt_effekt_udnyttelse",
        "sensor.spidslast_vagt_billigste_vindue_2t",
        "sensor.spidslast_vagt_planlagte_jobs",
        "switch.spidslast_vagt_auto_styring",
        "switch.spidslast_vagt_midlertidig_tilsidesaettelse",
        "number.spidslast_vagt_effektgraense",
        "number.spidslast_vagt_prisgraense",
    ]
    for eid in expected_entities:
        assert hass.states.get(eid) is not None, f"Missing entity {eid}"

    assert hass.states.get("sensor.spidslast_vagt_status").state == "ok"
    assert hass.states.get("sensor.spidslast_vagt_effekt_udnyttelse").state == "45.0"
    assert hass.states.get("sensor.spidslast_vagt_billigste_vindue_2t").state is not None
    assert "1t" in hass.states.get("sensor.spidslast_vagt_billigste_vindue_2t").attributes["windows"]

    # Adjust power limit via number entity -> 4000 W triggers immediate overload shedding (4500 W > 4000 W)
    await hass.services.async_call(
        "number",
        "set_value",
        {"entity_id": "number.spidslast_vagt_effektgraense", "value": 4000},
        blocking=True,
    )
    await hass.async_block_till_done()

    assert hass.states.get("binary_sensor.spidslast_vagt_spidslast_aktiv").state == "on"
    assert hass.states.get("binary_sensor.spidslast_vagt_belastning_pauset").state == "on"
    assert hass.states.get("sensor.spidslast_vagt_status").state == "overload_shedding"
    assert any(call.data["entity_id"] == "switch.ev_charger" for call in ha_turn_off)
    hass.states.async_set("switch.ev_charger", "off")

    # Second overload tick sheds climate.heat_pump
    coord = hass.data[DOMAIN][entry.entry_id]
    await coord.async_evaluate()
    assert any(
        call.data == {"entity_id": "climate.heat_pump", "hvac_mode": "off"}
        for call in climate_set
    )
    hass.states.async_set("climate.heat_pump", "off")

    # Lower power to 2000 W and call restore_all service -> restores both (climate back to 'heat')
    hass.states.async_set("sensor.house_power", "2.0", {"unit_of_measurement": "kW"})
    await hass.async_block_till_done()
    resp = await hass.services.async_call(
        DOMAIN,
        SERVICE_RESTORE_ALL,
        {},
        blocking=True,
        return_response=True,
    )
    assert isinstance(resp, dict)
    assert any(call.data["entity_id"] == "switch.ev_charger" for call in ha_turn_on)
    assert any(
        call.data == {"entity_id": "climate.heat_pump", "hvac_mode": "heat"}
        for call in climate_set
    )

    # Schedule cheapest window job via service
    sched_resp = await hass.services.async_call(
        DOMAIN,
        SERVICE_SCHEDULE_CHEAPEST,
        {
            "entity_id": "switch.dishwasher",
            "duration_hours": 2,
            "deadline_hours": 10,
        },
        blocking=True,
        return_response=True,
    )
    assert sched_resp["job"]["entity_id"] == "switch.dishwasher"
    assert sched_resp["job"]["avg_price_kr_kwh"] == 0.45
    assert hass.states.get("sensor.spidslast_vagt_planlagte_jobs").state == "1"

    # Cancel job via service
    cancel_resp = await hass.services.async_call(
        DOMAIN,
        SERVICE_CANCEL_JOB,
        {"entity_id": "switch.dishwasher"},
        blocking=True,
        return_response=True,
    )
    assert len(cancel_resp["cancelled_jobs"]) == 1
    assert hass.states.get("sensor.spidslast_vagt_planlagte_jobs").state == "0"

    # Toggle switches
    await hass.services.async_call(
        "switch",
        "turn_on",
        {"entity_id": "switch.spidslast_vagt_midlertidig_tilsidesaettelse"},
        blocking=True,
    )
    assert hass.states.get("sensor.spidslast_vagt_status").state == "manual_override"

    await hass.services.async_call(
        "switch",
        "turn_off",
        {"entity_id": "switch.spidslast_vagt_auto_styring"},
        blocking=True,
    )
    assert hass.states.get("switch.spidslast_vagt_auto_styring").state == "off"

    # Diagnostics
    diag = await async_get_config_entry_diagnostics(hass, entry)
    assert diag["configured"] is True
    assert diag["config"]["flexible_loads_count"] == 2

    # Unload cleanly removes services
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert not hass.services.has_service(DOMAIN, SERVICE_SCHEDULE_CHEAPEST)
    assert not hass.services.has_service(DOMAIN, SERVICE_CANCEL_JOB)
    assert not hass.services.has_service(DOMAIN, SERVICE_RESTORE_ALL)
