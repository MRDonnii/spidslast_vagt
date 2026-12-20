"""Sensor platform for Smart Spidslast- & Tarifvagt."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import PERCENTAGE
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util import dt as dt_util

from .const import DOMAIN, STATUS_OPTIONS
from .coordinator import SpidslastVagtCoordinator
from .entity import SpidslastVagtEntity
from .prices import CheapestWindow


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up sensors."""
    coordinator: SpidslastVagtCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        [
            StatusSensor(coordinator),
            EffektUdnyttelseSensor(coordinator),
            BilligsteVindue2tSensor(coordinator),
            PlanlagteJobsSensor(coordinator),
        ]
    )


def _format_window_dict(window: CheapestWindow | None) -> dict[str, Any] | None:
    if window is None:
        return None
    tz = dt_util.get_default_time_zone()
    start_dt = datetime.fromtimestamp(window.start, tz=tz)
    end_dt = datetime.fromtimestamp(window.end, tz=tz)
    return {
        "label": f"{start_dt.strftime('%H:%M')}-{end_dt.strftime('%H:%M')}",
        "start": start_dt.isoformat(),
        "end": end_dt.isoformat(),
        "avg_price_kr_kwh": window.avg_price,
        "min_price_kr_kwh": window.min_price,
        "max_price_kr_kwh": window.max_price,
        "duration_hours": window.duration_hours,
    }


class StatusSensor(SpidslastVagtEntity, SensorEntity):
    """Overall operating status of Smart Spidslast- & Tarifvagt."""

    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = STATUS_OPTIONS
    _attr_icon = "mdi:shield-check-outline"

    def __init__(self, coordinator: SpidslastVagtCoordinator) -> None:
        super().__init__(coordinator, "status", "sensor")

    @property
    def native_value(self) -> str:
        return self.coordinator.last_result.status

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {
            "auto_control": self.coordinator.controller.auto_control,
            "manual_override": self.coordinator.controller.manual_override,
            "paused_entities": list(self.coordinator.last_result.paused_entities),
            "current_power_w": self.coordinator.current_power_w,
            "current_price_kr_kwh": self.coordinator.current_price,
        }


class EffektUdnyttelseSensor(SpidslastVagtEntity, SensorEntity):
    """Current power utilization in percent of the configured power limit."""

    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_icon = "mdi:gauge"

    def __init__(self, coordinator: SpidslastVagtCoordinator) -> None:
        super().__init__(coordinator, "effekt_udnyttelse", "sensor")

    @property
    def native_value(self) -> float | None:
        return self.coordinator.last_result.utilization_pct

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        limit_w = self.coordinator.controller.config.power_limit_w
        power_w = self.coordinator.current_power_w
        headroom_w = round(limit_w - power_w, 1) if power_w is not None else None
        return {
            "current_power_w": power_w,
            "power_limit_w": limit_w,
            "headroom_w": headroom_w,
        }


class BilligsteVindue2tSensor(SpidslastVagtEntity, SensorEntity):
    """Cheapest contiguous 2-hour window in the next 24h (with 1h/2h/3h/4h in attributes)."""

    _attr_icon = "mdi:calendar-clock"

    def __init__(self, coordinator: SpidslastVagtCoordinator) -> None:
        super().__init__(coordinator, "billigste_vindue_2t", "sensor")

    @property
    def native_value(self) -> str | None:
        win = self.coordinator.cheapest_windows.get(2)
        if win is None:
            return None
        formatted = _format_window_dict(win)
        return formatted["label"] if formatted else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        win2 = _format_window_dict(self.coordinator.cheapest_windows.get(2))
        windows = {
            f"{hours}t": _format_window_dict(win)
            for hours, win in self.coordinator.cheapest_windows.items()
        }
        attrs: dict[str, Any] = {"windows": windows}
        if win2:
            attrs["start"] = win2["start"]
            attrs["end"] = win2["end"]
            attrs["avg_price_kr_kwh"] = win2["avg_price_kr_kwh"]
        return attrs


class PlanlagteJobsSensor(SpidslastVagtEntity, SensorEntity):
    """Number of active scheduled cheapest-window jobs and the full job queue."""

    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_icon = "mdi:playlist-play"

    def __init__(self, coordinator: SpidslastVagtCoordinator) -> None:
        super().__init__(coordinator, "planlagte_jobs", "sensor")

    @property
    def native_value(self) -> int:
        return len(self.coordinator.scheduler.active_jobs)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        tz = dt_util.get_default_time_zone()
        active = [job.to_dict(tz=tz) for job in self.coordinator.scheduler.active_jobs]
        next_job = active[0] if active else None
        return {
            "jobs": active,
            "next_job": next_job,
        }
