"""Tests for Smart Spidslast- & Tarifvagt Config Flow and Options Flow."""

from __future__ import annotations

from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry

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
)


async def test_config_flow_validation_and_creation(hass: HomeAssistant) -> None:
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"

    # Invalid hysteresis (>= power_limit) and invalid time format
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_POWER_SENSOR: "sensor.house_power",
            CONF_PRICE_SENSOR: "sensor.el_price",
            CONF_POWER_LIMIT_W: 5000,
            CONF_HYSTERESIS_W: 5000,
            CONF_SHED_DELAY_S: 30,
            CONF_RESTORE_DELAY_S: 120,
            CONF_PEAK_START: "25:99",
            CONF_PEAK_END: "21:00",
            CONF_PRICE_LIMIT: 3.0,
            CONF_PAUSE_ON_PEAK: True,
            CONF_FLEXIBLE_LOADS: ["switch.ev_charger"],
        },
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"][CONF_HYSTERESIS_W] == "hysteresis_too_high"
    assert result["errors"][CONF_PEAK_START] == "invalid_time"

    # Valid submission
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_POWER_SENSOR: "sensor.house_power",
            CONF_PRICE_SENSOR: "sensor.el_price",
            CONF_POWER_LIMIT_W: 10000,
            CONF_HYSTERESIS_W: 1000,
            CONF_SHED_DELAY_S: 30,
            CONF_RESTORE_DELAY_S: 120,
            CONF_PEAK_START: "17:00",
            CONF_PEAK_END: "21:00",
            CONF_PRICE_LIMIT: 3.0,
            CONF_PAUSE_ON_PEAK: True,
            CONF_FLEXIBLE_LOADS: ["switch.ev_charger", "climate.heat_pump"],
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_POWER_LIMIT_W] == 10000

    # Single instance guard
    dup = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert dup["type"] is FlowResultType.ABORT
    assert dup["reason"] == "single_instance_allowed"


async def test_options_flow(hass: HomeAssistant) -> None:
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=DOMAIN,
        data={
            CONF_POWER_SENSOR: "sensor.house_power",
            CONF_PRICE_SENSOR: "sensor.el_price",
            CONF_POWER_LIMIT_W: 10000,
            CONF_HYSTERESIS_W: 1000,
            CONF_SHED_DELAY_S: 30,
            CONF_RESTORE_DELAY_S: 120,
            CONF_PEAK_START: "17:00",
            CONF_PEAK_END: "21:00",
            CONF_PRICE_LIMIT: 3.0,
            CONF_PAUSE_ON_PEAK: True,
            CONF_FLEXIBLE_LOADS: [],
        },
    )
    entry.add_to_hass(hass)

    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "init"

    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            CONF_POWER_SENSOR: "sensor.house_power",
            CONF_PRICE_SENSOR: "sensor.el_price",
            CONF_POWER_LIMIT_W: 12000,
            CONF_HYSTERESIS_W: 1500,
            CONF_SHED_DELAY_S: 20,
            CONF_RESTORE_DELAY_S: 60,
            CONF_PEAK_START: "17:00",
            CONF_PEAK_END: "20:00",
            CONF_PRICE_LIMIT: 2.5,
            CONF_PAUSE_ON_PEAK: False,
            CONF_FLEXIBLE_LOADS: ["switch.pool_pump"],
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options[CONF_POWER_LIMIT_W] == 12000
    assert entry.options[CONF_PAUSE_ON_PEAK] is False
