"""Number platform for Smart Spidslast- & Tarifvagt."""

from __future__ import annotations

from homeassistant.components.number import NumberDeviceClass, NumberEntity, NumberMode
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import UnitOfPower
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
    """Set up number entities."""
    coordinator: SpidslastVagtCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        [
            EffektgraenseNumber(coordinator),
            PrisgraenseNumber(coordinator),
        ]
    )


class EffektgraenseNumber(SpidslastVagtEntity, NumberEntity):
    """Configurable maximum power limit in watts."""

    _attr_device_class = NumberDeviceClass.POWER
    _attr_native_unit_of_measurement = UnitOfPower.WATT
    _attr_native_min_value = 1000.0
    _attr_native_max_value = 50000.0
    _attr_native_step = 100.0
    _attr_mode = NumberMode.BOX
    _attr_icon = "mdi:flash-outline"

    def __init__(self, coordinator: SpidslastVagtCoordinator) -> None:
        super().__init__(coordinator, "effektgraense", "number")

    @property
    def native_value(self) -> float:
        return self.coordinator.controller.config.power_limit_w

    async def async_set_native_value(self, value: float) -> None:
        await self.coordinator.async_set_power_limit(value)


class PrisgraenseNumber(SpidslastVagtEntity, NumberEntity):
    """Configurable high electricity price threshold in kr/kWh (0 disables)."""

    _attr_native_unit_of_measurement = "kr/kWh"
    _attr_native_min_value = 0.0
    _attr_native_max_value = 20.0
    _attr_native_step = 0.05
    _attr_mode = NumberMode.BOX
    _attr_icon = "mdi:currency-usd"

    def __init__(self, coordinator: SpidslastVagtCoordinator) -> None:
        super().__init__(coordinator, "prisgraense", "number")

    @property
    def native_value(self) -> float:
        return self.coordinator.controller.config.price_limit

    async def async_set_native_value(self, value: float) -> None:
        await self.coordinator.async_set_price_limit(value)
