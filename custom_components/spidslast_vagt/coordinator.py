"""Coordinator for Smart Spidslast- & Tarifvagt."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import CALLBACK_TYPE, Event, HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import async_track_state_change_event, async_track_time_interval
from homeassistant.util import dt as dt_util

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
    DEFAULT_LOOKAHEAD_HOURS,
    DEFAULT_PAUSE_ON_PEAK,
    DEFAULT_PEAK_END,
    DEFAULT_PEAK_START,
    DEFAULT_POWER_LIMIT_W,
    DEFAULT_PRICE_LIMIT,
    DEFAULT_RESTORE_DELAY_S,
    DEFAULT_SHED_DELAY_S,
    DEFAULT_WINDOW_HORIZONS,
    DOMAIN,
    EVAL_INTERVAL_S,
    STATUS_OK,
)
from .controller import (
    ControllerConfig,
    EvaluationResult,
    LoadAction,
    PeakLoadController,
    normalize_power_to_watts,
)
from .prices import (
    CheapestWindow,
    PriceSlot,
    compute_cheapest_windows,
    parse_price_attributes,
    price_at,
)
from .scheduler import CheapestWindowScheduler, ScheduledJob, SchedulerAction

_LOGGER = logging.getLogger(__name__)


class SpidslastVagtCoordinator:
    """Coordinates sensors, peak-load protection, tariff shedding, and cheapest-window scheduling."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        self.signal_name = f"{DOMAIN}_update_{entry.entry_id}"

        self._unsub_listeners: list[CALLBACK_TYPE] = []
        self._cached_slots: list[PriceSlot] = []

        self.power_sensor: str | None = self._opt(CONF_POWER_SENSOR, None)
        self.price_sensor: str | None = self._opt(CONF_PRICE_SENSOR, None)

        self.controller = PeakLoadController(self._build_controller_config())
        self.scheduler = CheapestWindowScheduler()

        self.current_power_w: float | None = None
        self.current_price: float | None = None
        self.cheapest_windows: dict[int, CheapestWindow | None] = {
            h: None for h in DEFAULT_WINDOW_HORIZONS
        }
        self.last_result = EvaluationResult(
            status=STATUS_OK,
            overload_active=False,
            peak_tariff_active=False,
            peak_time_active=False,
            high_price_active=False,
            utilization_pct=None,
            paused_entities=(),
            actions=(),
        )

    def _opt(self, key: str, default: Any) -> Any:
        if key in self.entry.options:
            return self.entry.options[key]
        return self.entry.data.get(key, default)

    def _build_controller_config(
        self,
        power_limit_w: float | None = None,
        price_limit: float | None = None,
    ) -> ControllerConfig:
        raw_loads = self._opt(CONF_FLEXIBLE_LOADS, DEFAULT_FLEXIBLE_LOADS)
        loads = tuple(raw_loads) if isinstance(raw_loads, (list, tuple)) else ()
        return ControllerConfig(
            power_limit_w=float(
                power_limit_w
                if power_limit_w is not None
                else self._opt(CONF_POWER_LIMIT_W, DEFAULT_POWER_LIMIT_W)
            ),
            hysteresis_w=float(self._opt(CONF_HYSTERESIS_W, DEFAULT_HYSTERESIS_W)),
            shed_delay_s=int(self._opt(CONF_SHED_DELAY_S, DEFAULT_SHED_DELAY_S)),
            restore_delay_s=int(self._opt(CONF_RESTORE_DELAY_S, DEFAULT_RESTORE_DELAY_S)),
            peak_start=str(self._opt(CONF_PEAK_START, DEFAULT_PEAK_START)),
            peak_end=str(self._opt(CONF_PEAK_END, DEFAULT_PEAK_END)),
            price_limit=float(
                price_limit
                if price_limit is not None
                else self._opt(CONF_PRICE_LIMIT, DEFAULT_PRICE_LIMIT)
            ),
            pause_on_peak=bool(self._opt(CONF_PAUSE_ON_PEAK, DEFAULT_PAUSE_ON_PEAK)),
            flexible_loads=loads,
        )

    async def async_start(self) -> None:
        """Start state listeners and periodic evaluation."""
        watched: list[str] = []
        if self.power_sensor:
            watched.append(self.power_sensor)
        if self.price_sensor:
            watched.append(self.price_sensor)
        watched.extend(self.controller.config.flexible_loads)

        if watched:
            self._unsub_listeners.append(
                async_track_state_change_event(self.hass, watched, self._async_on_state_change)
            )

        self._unsub_listeners.append(
            async_track_time_interval(
                self.hass,
                self._async_on_timer,
                timedelta(seconds=EVAL_INTERVAL_S),
            )
        )

        await self.async_evaluate()

    async def async_stop(self) -> None:
        """Unsubscribe listeners and timers."""
        while self._unsub_listeners:
            unsub = self._unsub_listeners.pop()
            unsub()

    @callback
    def _async_on_state_change(self, _event: Event) -> None:
        self.hass.async_create_task(self.async_evaluate())

    async def _async_on_timer(self, _now: datetime) -> None:
        await self.async_evaluate()

    def _read_power_w(self) -> float | None:
        if not self.power_sensor:
            return None
        state = self.hass.states.get(self.power_sensor)
        if state is None or state.state in (STATE_UNKNOWN, STATE_UNAVAILABLE):
            return None
        try:
            raw = float(state.state)
        except (TypeError, ValueError):
            return None
        unit = state.attributes.get("unit_of_measurement")
        return normalize_power_to_watts(raw, unit)

    def _read_price_data(self, now_ts: float) -> tuple[float | None, list[PriceSlot]]:
        if not self.price_sensor:
            return None, self._cached_slots

        state = self.hass.states.get(self.price_sensor)
        if state is None:
            return price_at(self._cached_slots, now_ts), self._cached_slots

        slots = parse_price_attributes(dict(state.attributes))
        if slots:
            self._cached_slots = slots
        else:
            slots = self._cached_slots

        current_price: float | None = None
        if state.state not in (STATE_UNKNOWN, STATE_UNAVAILABLE):
            try:
                current_price = float(state.state)
            except (TypeError, ValueError):
                current_price = None

        if current_price is None and slots:
            current_price = price_at(slots, now_ts)

        return current_price, slots

    def _read_load_states(self) -> dict[str, str | None]:
        states: dict[str, str | None] = {}
        for entity_id in self.controller.config.flexible_loads:
            st = self.hass.states.get(entity_id)
            states[entity_id] = st.state if st is not None else None
        return states

    async def async_evaluate(self, now: datetime | None = None) -> EvaluationResult:
        """Run one evaluation cycle of peak-load, tariff guard, and scheduler."""
        local_now = dt_util.as_local(now) if now is not None else dt_util.now()
        now_ts = local_now.timestamp()

        self.current_power_w = self._read_power_w()
        self.current_price, slots = self._read_price_data(now_ts)
        self.cheapest_windows = compute_cheapest_windows(
            slots,
            now_ts,
            horizons_hours=DEFAULT_WINDOW_HORIZONS,
            lookahead_hours=DEFAULT_LOOKAHEAD_HOURS,
        )

        load_states = self._read_load_states()
        result = self.controller.evaluate(
            now_ts=now_ts,
            local_now=local_now,
            power_w=self.current_power_w,
            current_price=self.current_price,
            load_states=load_states,
        )
        self.last_result = result

        for action in result.actions:
            await self._async_execute_load_action(action)

        scheduler_actions = self.scheduler.tick(
            now_ts=now_ts,
            paused_entities=set(result.paused_entities),
        )
        for sched_action in scheduler_actions:
            await self._async_execute_scheduler_action(sched_action)

        async_dispatcher_send(self.hass, self.signal_name)
        return result

    async def _async_execute_load_action(self, action: LoadAction) -> None:
        entity_id = action.entity_id
        domain = entity_id.split(".", 1)[0] if "." in entity_id else ""

        if action.action == "pause":
            _LOGGER.info("Pausing %s (reason=%s)", entity_id, action.reason)
            if domain == "climate":
                await self.hass.services.async_call(
                    "climate",
                    "set_hvac_mode",
                    {"entity_id": entity_id, "hvac_mode": "off"},
                    blocking=True,
                )
            else:
                await self.hass.services.async_call(
                    "homeassistant",
                    "turn_off",
                    {"entity_id": entity_id},
                    blocking=True,
                )
        elif action.action == "restore":
            _LOGGER.info(
                "Restoring %s to %s (reason=%s)",
                entity_id,
                action.restore_state,
                action.reason,
            )
            if domain == "climate" and action.restore_state and action.restore_state not in ("off", "on"):
                await self.hass.services.async_call(
                    "climate",
                    "set_hvac_mode",
                    {"entity_id": entity_id, "hvac_mode": action.restore_state},
                    blocking=True,
                )
            else:
                await self.hass.services.async_call(
                    "homeassistant",
                    "turn_on",
                    {"entity_id": entity_id},
                    blocking=True,
                )

    async def _async_execute_scheduler_action(self, action: SchedulerAction) -> None:
        entity_id = action.entity_id
        domain = entity_id.split(".", 1)[0] if "." in entity_id else ""

        if action.action == "start":
            _LOGGER.info("Starting scheduled job %s for %s", action.job_id, entity_id)
            await self.hass.services.async_call(
                "homeassistant",
                "turn_on",
                {"entity_id": entity_id},
                blocking=True,
            )
        elif action.action == "stop":
            _LOGGER.info("Stopping scheduled job %s for %s", action.job_id, entity_id)
            if domain == "climate":
                await self.hass.services.async_call(
                    "climate",
                    "set_hvac_mode",
                    {"entity_id": entity_id, "hvac_mode": "off"},
                    blocking=True,
                )
            else:
                await self.hass.services.async_call(
                    "homeassistant",
                    "turn_off",
                    {"entity_id": entity_id},
                    blocking=True,
                )

    # ------------------------------------------------------------------ Interactive controls & services

    async def async_set_auto_control(self, enabled: bool) -> None:
        """Enable or disable automatic load shedding."""
        self.controller.auto_control = enabled
        await self.async_evaluate()

    async def async_set_manual_override(self, enabled: bool) -> None:
        """Enable or disable temporary manual override."""
        self.controller.manual_override = enabled
        await self.async_evaluate()

    async def async_set_power_limit(self, limit_w: float) -> None:
        """Update power limit (W) at runtime."""
        cfg = self.controller.config
        self.controller.update_config(
            self._build_controller_config(power_limit_w=limit_w, price_limit=cfg.price_limit)
        )
        await self.async_evaluate()

    async def async_set_price_limit(self, price_limit: float) -> None:
        """Update high-price threshold (kr/kWh) at runtime."""
        cfg = self.controller.config
        self.controller.update_config(
            self._build_controller_config(power_limit_w=cfg.power_limit_w, price_limit=price_limit)
        )
        await self.async_evaluate()

    async def async_restore_all(self) -> list[str]:
        """Immediately restore all loads paused by this integration."""
        actions = self.controller.restore_all(reason="service_restore_all")
        restored: list[str] = []
        for action in actions:
            await self._async_execute_load_action(action)
            restored.append(action.entity_id)
        await self.async_evaluate()
        return restored

    async def async_schedule_cheapest(
        self,
        entity_id: str,
        duration_hours: float,
        deadline_hours: float = 24.0,
        now: datetime | None = None,
    ) -> ScheduledJob:
        """Schedule `entity_id` in the cheapest electricity price window."""
        local_now = dt_util.as_local(now) if now is not None else dt_util.now()
        now_ts = local_now.timestamp()
        _, slots = self._read_price_data(now_ts)

        job = self.scheduler.schedule_cheapest(
            entity_id=entity_id,
            duration_hours=duration_hours,
            deadline_hours=deadline_hours,
            slots=slots,
            now_ts=now_ts,
        )
        await self.async_evaluate(now=local_now)
        return job

    async def async_cancel_job(
        self,
        job_id: str | None = None,
        entity_id: str | None = None,
    ) -> list[ScheduledJob]:
        """Cancel matching scheduled jobs."""
        cancelled, actions = self.scheduler.cancel_job(job_id=job_id, entity_id=entity_id)
        for action in actions:
            await self._async_execute_scheduler_action(action)
        async_dispatcher_send(self.hass, self.signal_name)
        return cancelled
