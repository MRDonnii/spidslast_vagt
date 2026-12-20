"""Switch platform for Smart Spidslast- & Tarifvagt."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .coordinator import SpidslastVagtCoordinator
from .entity import SpidslastVagtEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up switches."""
    coordinator: SpidslastVagtCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        [
            AutoStyringSwitch(coordinator),
            MidlertidigTilsidesaettelseSwitch(coordinator),
        ]
    )


class AutoStyringSwitch(SpidslastVagtEntity, SwitchEntity):
    """Enables or disables automatic peak-load and peak-tariff shedding."""

    _attr_icon = "mdi:auto-fix"

    def __init__(self, coordinator: SpidslastVagtCoordinator) -> None:
        super().__init__(coordinator, "auto_styring", "switch")

    @property
    def is_on(self) -> bool:
        return self.coordinator.controller.auto_control

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self.coordinator.async_set_auto_control(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.coordinator.async_set_auto_control(False)


class MidlertidigTilsidesaettelseSwitch(SpidslastVagtEntity, SwitchEntity):
    """Manual override switch that immediately restores paused loads and suspends shedding."""

    _attr_icon = "mdi:hand-back-right-outline"

    def __init__(self, coordinator: SpidslastVagtCoordinator) -> None:
        super().__init__(coordinator, "midlertidig_tilsidesaettelse", "switch")

    @property
    def is_on(self) -> bool:
        return self.coordinator.controller.manual_override

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self.coordinator.async_set_manual_override(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.coordinator.async_set_manual_override(False)
