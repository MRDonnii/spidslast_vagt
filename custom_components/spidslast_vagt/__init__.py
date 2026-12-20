"""The Smart Spidslast- & Tarifvagt integration."""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, ServiceCall, SupportsResponse
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv
from homeassistant.util import dt as dt_util

from .const import (
    DOMAIN,
    PLATFORMS,
    SERVICE_CANCEL_JOB,
    SERVICE_RESTORE_ALL,
    SERVICE_SCHEDULE_CHEAPEST,
)
from .coordinator import SpidslastVagtCoordinator

SERVICE_SCHEDULE_CHEAPEST_SCHEMA = vol.Schema(
    {
        vol.Required("entity_id"): cv.entity_id,
        vol.Required("duration_hours"): vol.All(vol.Coerce(float), vol.Range(min=0.25, max=24.0)),
        vol.Optional("deadline_hours", default=24.0): vol.All(
            vol.Coerce(float), vol.Range(min=0.25, max=48.0)
        ),
    }
)

SERVICE_CANCEL_JOB_SCHEMA = vol.Schema(
    {
        vol.Optional("job_id"): cv.string,
        vol.Optional("entity_id"): cv.entity_id,
    }
)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Smart Spidslast- & Tarifvagt from a config entry."""
    coordinator = SpidslastVagtCoordinator(hass, entry)
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator

    await coordinator.async_start()
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    _register_services(hass)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a Smart Spidslast- & Tarifvagt config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    coordinator: SpidslastVagtCoordinator | None = hass.data.get(DOMAIN, {}).pop(
        entry.entry_id, None
    )
    if coordinator is not None:
        await coordinator.async_stop()

    if not hass.data.get(DOMAIN):
        for service in (SERVICE_SCHEDULE_CHEAPEST, SERVICE_CANCEL_JOB, SERVICE_RESTORE_ALL):
            if hass.services.has_service(DOMAIN, service):
                hass.services.async_remove(DOMAIN, service)

    return unload_ok


async def _async_update_listener(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Reload integration when options are updated."""
    await hass.config_entries.async_reload(entry.entry_id)


def _get_coordinators(hass: HomeAssistant) -> list[SpidslastVagtCoordinator]:
    return list(hass.data.get(DOMAIN, {}).values())


def _register_services(hass: HomeAssistant) -> None:
    """Register domain services once."""
    if not hass.services.has_service(DOMAIN, SERVICE_SCHEDULE_CHEAPEST):

        async def _handle_schedule_cheapest(call: ServiceCall) -> dict[str, Any]:
            coordinators = _get_coordinators(hass)
            if not coordinators:
                raise HomeAssistantError("Smart Spidslast- & Tarifvagt is not configured")
            entity_id: str = call.data["entity_id"]
            duration_hours: float = call.data["duration_hours"]
            deadline_hours: float = call.data["deadline_hours"]
            try:
                job = await coordinators[0].async_schedule_cheapest(
                    entity_id=entity_id,
                    duration_hours=duration_hours,
                    deadline_hours=deadline_hours,
                )
            except ValueError as err:
                raise HomeAssistantError(str(err)) from err
            tz = dt_util.get_default_time_zone()
            return {"job": job.to_dict(tz=tz)}

        hass.services.async_register(
            DOMAIN,
            SERVICE_SCHEDULE_CHEAPEST,
            _handle_schedule_cheapest,
            schema=SERVICE_SCHEDULE_CHEAPEST_SCHEMA,
            supports_response=SupportsResponse.OPTIONAL,
        )

    if not hass.services.has_service(DOMAIN, SERVICE_CANCEL_JOB):

        async def _handle_cancel_job(call: ServiceCall) -> dict[str, Any]:
            job_id: str | None = call.data.get("job_id")
            entity_id: str | None = call.data.get("entity_id")
            tz = dt_util.get_default_time_zone()
            cancelled: list[dict[str, Any]] = []
            for coord in _get_coordinators(hass):
                jobs = await coord.async_cancel_job(job_id=job_id, entity_id=entity_id)
                cancelled.extend(j.to_dict(tz=tz) for j in jobs)
            return {"cancelled_jobs": cancelled}

        hass.services.async_register(
            DOMAIN,
            SERVICE_CANCEL_JOB,
            _handle_cancel_job,
            schema=SERVICE_CANCEL_JOB_SCHEMA,
            supports_response=SupportsResponse.OPTIONAL,
        )

    if not hass.services.has_service(DOMAIN, SERVICE_RESTORE_ALL):

        async def _handle_restore_all(_call: ServiceCall) -> dict[str, Any]:
            restored: list[str] = []
            for coord in _get_coordinators(hass):
                restored.extend(await coord.async_restore_all())
            return {"restored_entities": restored}

        hass.services.async_register(
            DOMAIN,
            SERVICE_RESTORE_ALL,
            _handle_restore_all,
            supports_response=SupportsResponse.OPTIONAL,
        )
