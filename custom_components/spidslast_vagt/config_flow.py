"""Config and Options Flow for Smart Spidslast- & Tarifvagt."""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import callback
from homeassistant.helpers import selector

from .const import (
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
    DEFAULT_FLEXIBLE_LOADS,
    DEFAULT_HYSTERESIS_W,
    DEFAULT_PAUSE_ON_PEAK,
    DEFAULT_PEAK_END,
    DEFAULT_PEAK_START,
    DEFAULT_POWER_LIMIT_W,
    DEFAULT_PRICE_LIMIT,
    DEFAULT_RESTORE_DELAY_S,
    DEFAULT_SHED_DELAY_S,
    DOMAIN,
    NAME,
)
from .controller import parse_hhmm


def _validate_input(user_input: dict[str, Any]) -> dict[str, str]:
    errors: dict[str, str] = {}

    power_limit = float(user_input.get(CONF_POWER_LIMIT_W, DEFAULT_POWER_LIMIT_W))
    hysteresis = float(user_input.get(CONF_HYSTERESIS_W, DEFAULT_HYSTERESIS_W))
    if hysteresis >= power_limit:
        errors[CONF_HYSTERESIS_W] = "hysteresis_too_high"

    for key in (CONF_PEAK_START, CONF_PEAK_END):
        raw = str(user_input.get(key, ""))
        try:
            parse_hhmm(raw)
        except ValueError:
            errors[key] = "invalid_time"

    return errors


def _build_schema(defaults: dict[str, Any]) -> vol.Schema:
    power_default = defaults.get(CONF_POWER_SENSOR)
    price_default = defaults.get(CONF_PRICE_SENSOR)

    power_key = (
        vol.Required(CONF_POWER_SENSOR, default=power_default)
        if power_default
        else vol.Required(CONF_POWER_SENSOR)
    )
    price_key = (
        vol.Optional(CONF_PRICE_SENSOR, default=price_default)
        if price_default
        else vol.Optional(CONF_PRICE_SENSOR)
    )

    return vol.Schema(
        {
            power_key: selector.EntitySelector(
                selector.EntitySelectorConfig(domain="sensor")
            ),
            price_key: selector.EntitySelector(
                selector.EntitySelectorConfig(domain="sensor")
            ),
            vol.Required(
                CONF_POWER_LIMIT_W,
                default=float(defaults.get(CONF_POWER_LIMIT_W, DEFAULT_POWER_LIMIT_W)),
            ): selector.NumberSelector(
                selector.NumberSelectorConfig(
                    min=1000,
                    max=50000,
                    step=100,
                    unit_of_measurement="W",
                    mode=selector.NumberSelectorMode.BOX,
                )
            ),
            vol.Required(
                CONF_HYSTERESIS_W,
                default=float(defaults.get(CONF_HYSTERESIS_W, DEFAULT_HYSTERESIS_W)),
            ): selector.NumberSelector(
                selector.NumberSelectorConfig(
                    min=100,
                    max=10000,
                    step=100,
                    unit_of_measurement="W",
                    mode=selector.NumberSelectorMode.BOX,
                )
            ),
            vol.Required(
                CONF_SHED_DELAY_S,
                default=int(defaults.get(CONF_SHED_DELAY_S, DEFAULT_SHED_DELAY_S)),
            ): selector.NumberSelector(
                selector.NumberSelectorConfig(
                    min=0,
                    max=600,
                    step=5,
                    unit_of_measurement="s",
                    mode=selector.NumberSelectorMode.BOX,
                )
            ),
            vol.Required(
                CONF_RESTORE_DELAY_S,
                default=int(defaults.get(CONF_RESTORE_DELAY_S, DEFAULT_RESTORE_DELAY_S)),
            ): selector.NumberSelector(
                selector.NumberSelectorConfig(
                    min=0,
                    max=1800,
                    step=10,
                    unit_of_measurement="s",
                    mode=selector.NumberSelectorMode.BOX,
                )
            ),
            vol.Required(
                CONF_PEAK_START,
                default=str(defaults.get(CONF_PEAK_START, DEFAULT_PEAK_START)),
            ): selector.TextSelector(),
            vol.Required(
                CONF_PEAK_END,
                default=str(defaults.get(CONF_PEAK_END, DEFAULT_PEAK_END)),
            ): selector.TextSelector(),
            vol.Required(
                CONF_PRICE_LIMIT,
                default=float(defaults.get(CONF_PRICE_LIMIT, DEFAULT_PRICE_LIMIT)),
            ): selector.NumberSelector(
                selector.NumberSelectorConfig(
                    min=0.0,
                    max=20.0,
                    step=0.05,
                    unit_of_measurement="kr/kWh",
                    mode=selector.NumberSelectorMode.BOX,
                )
            ),
            vol.Required(
                CONF_PAUSE_ON_PEAK,
                default=bool(defaults.get(CONF_PAUSE_ON_PEAK, DEFAULT_PAUSE_ON_PEAK)),
            ): selector.BooleanSelector(),
            vol.Optional(
                CONF_FLEXIBLE_LOADS,
                default=list(defaults.get(CONF_FLEXIBLE_LOADS, DEFAULT_FLEXIBLE_LOADS)),
            ): selector.EntitySelector(
                selector.EntitySelectorConfig(
                    domain=["switch", "climate"],
                    multiple=True,
                )
            ),
        }
    )


class SpidslastVagtConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Smart Spidslast- & Tarifvagt."""

    VERSION = 1

    async def async_step_user(
        self,
        user_input: dict[str, Any] | None = None,
    ) -> ConfigFlowResult:
        """Handle the initial step."""
        await self.async_set_unique_id(DOMAIN)
        self._abort_if_unique_id_configured()

        errors: dict[str, str] = {}
        if user_input is not None:
            errors = _validate_input(user_input)
            if not errors:
                return self.async_create_entry(title=NAME, data=user_input)

        return self.async_show_form(
            step_id="user",
            data_schema=_build_schema(user_input or {}),
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        """Return the options flow."""
        return SpidslastVagtOptionsFlow(config_entry)


class SpidslastVagtOptionsFlow(OptionsFlow):
    """Handle options flow for Smart Spidslast- & Tarifvagt."""

    def __init__(self, config_entry: ConfigEntry) -> None:
        self._config_entry = config_entry

    async def async_step_init(
        self,
        user_input: dict[str, Any] | None = None,
    ) -> ConfigFlowResult:
        """Manage the options."""
        errors: dict[str, str] = {}
        current = {**self._config_entry.data, **self._config_entry.options}

        if user_input is not None:
            errors = _validate_input(user_input)
            if not errors:
                return self.async_create_entry(title="", data=user_input)
            current = {**current, **user_input}

        return self.async_show_form(
            step_id="init",
            data_schema=_build_schema(current),
            errors=errors,
        )
