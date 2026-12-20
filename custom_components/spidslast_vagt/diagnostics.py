"""Diagnostics support for Smart Spidslast- & Tarifvagt."""

from __future__ import annotations

from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from .const import DOMAIN
from .coordinator import SpidslastVagtCoordinator


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant,
    entry: ConfigEntry,
) -> dict[str, Any]:
    """Return diagnostics for a config entry."""
    coordinator: SpidslastVagtCoordinator | None = hass.data.get(DOMAIN, {}).get(entry.entry_id)
    if coordinator is None:
        return {"configured": False}

    tz = dt_util.get_default_time_zone()
    cfg = coordinator.controller.config
    return {
        "configured": True,
        "config": {
            "power_limit_w": cfg.power_limit_w,
            "hysteresis_w": cfg.hysteresis_w,
            "shed_delay_s": cfg.shed_delay_s,
            "restore_delay_s": cfg.restore_delay_s,
            "peak_start": cfg.peak_start,
            "peak_end": cfg.peak_end,
            "price_limit": cfg.price_limit,
            "pause_on_peak": cfg.pause_on_peak,
            "flexible_loads_count": len(cfg.flexible_loads),
        },
        "state": {
            "status": coordinator.last_result.status,
            "overload_active": coordinator.last_result.overload_active,
            "peak_tariff_active": coordinator.last_result.peak_tariff_active,
            "utilization_pct": coordinator.last_result.utilization_pct,
            "auto_control": coordinator.controller.auto_control,
            "manual_override": coordinator.controller.manual_override,
            "paused_count": len(coordinator.controller.paused_loads),
            "active_jobs": [job.to_dict(tz=tz) for job in coordinator.scheduler.active_jobs],
        },
    }
