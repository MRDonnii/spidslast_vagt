"""Binary sensor platform for Smart Spidslast- & Tarifvagt."""

from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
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
    """Set up binary sensors."""
    coordinator: SpidslastVagtCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        [
            SpidslastAktivBinarySensor(coordinator),
            KogespidsAktivBinarySensor(coordinator),
            BelastningPausetBinarySensor(coordinator),
        ]
    )


class SpidslastAktivBinarySensor(SpidslastVagtEntity, BinarySensorEntity):
    """Indicates whether overload / peak-load protection is active."""

    _attr_device_class = BinarySensorDeviceClass.PROBLEM
    _attr_icon = "mdi:flash-alert"

    def __init__(self, coordinator: SpidslastVagtCoordinator) -> None:
        super().__init__(coordinator, "spidslast_aktiv", "binary_sensor")

    @property
    def is_on(self) -> bool:
        return self.coordinator.last_result.overload_active

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {
            "current_power_w": self.coordinator.current_power_w,
            "power_limit_w": self.coordinator.controller.config.power_limit_w,
            "hysteresis_w": self.coordinator.controller.config.hysteresis_w,
            "utilization_pct": self.coordinator.last_result.utilization_pct,
        }


class KogespidsAktivBinarySensor(SpidslastVagtEntity, BinarySensorEntity):
    """Indicates whether peak-tariff time window or high electricity price is active."""

    _attr_icon = "mdi:clock-alert-outline"

    def __init__(self, coordinator: SpidslastVagtCoordinator) -> None:
        super().__init__(coordinator, "kogespids_aktiv", "binary_sensor")

    @property
    def is_on(self) -> bool:
        return self.coordinator.last_result.peak_tariff_active

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        cfg = self.coordinator.controller.config
        return {
            "peak_time_active": self.coordinator.last_result.peak_time_active,
            "high_price_active": self.coordinator.last_result.high_price_active,
            "peak_window": f"{cfg.peak_start}-{cfg.peak_end}",
            "current_price_kr_kwh": self.coordinator.current_price,
            "price_limit_kr_kwh": cfg.price_limit,
        }


class BelastningPausetBinarySensor(SpidslastVagtEntity, BinarySensorEntity):
    """Indicates whether one or more flexible loads are currently paused by this integration."""

    _attr_icon = "mdi:pause-circle-outline"

    def __init__(self, coordinator: SpidslastVagtCoordinator) -> None:
        super().__init__(coordinator, "belastning_pauset", "binary_sensor")

    @property
    def is_on(self) -> bool:
        return bool(self.coordinator.last_result.paused_entities)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        paused = self.coordinator.controller.paused_loads
        return {
            "paused_count": len(paused),
            "paused_entities": list(paused.keys()),
            "reasons": {eid: item.reason for eid, item in paused.items()},
        }
