"""Pure peak-load & tariff guard controller logic (no Home Assistant I/O)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, time

from .const import (
    DEFAULT_HYSTERESIS_W,
    DEFAULT_PAUSE_ON_PEAK,
    DEFAULT_PEAK_END,
    DEFAULT_PEAK_START,
    DEFAULT_POWER_LIMIT_W,
    DEFAULT_PRICE_LIMIT,
    DEFAULT_RESTORE_DELAY_S,
    DEFAULT_SHED_DELAY_S,
    REASON_OVERLOAD,
    REASON_PEAK_TARIFF,
    STATUS_MANUAL_OVERRIDE,
    STATUS_OK,
    STATUS_OVERLOAD_SHEDDING,
    STATUS_PEAK_TARIFF,
)


def parse_hhmm(value: str) -> time:
    """Parse an HH:MM string into a time object."""
    parts = value.strip().split(":")
    if len(parts) != 2:
        raise ValueError(f"Invalid HH:MM time: {value!r}")
    hour = int(parts[0])
    minute = int(parts[1])
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        raise ValueError(f"Out-of-range HH:MM time: {value!r}")
    return time(hour=hour, minute=minute)


def is_in_time_window(current: time, start: time, end: time) -> bool:
    """Return True if `current` lies inside [start, end), supporting overnight windows."""
    if start == end:
        return False
    if start < end:
        return start <= current < end
    return current >= start or current < end


def normalize_power_to_watts(value: float | None, unit: str | None) -> float | None:
    """Convert power reading to watts based on unit_of_measurement."""
    if value is None:
        return None
    if unit and unit.strip().lower() == "kw":
        return value * 1000.0
    return value


@dataclass
class PausedLoad:
    """Tracks a flexible load paused by this integration for safe restoration."""

    entity_id: str
    reason: str
    paused_at: float
    previous_state: str


@dataclass(frozen=True)
class LoadAction:
    """An action emitted by the controller for the coordinator to execute."""

    entity_id: str
    action: str  # "pause" | "restore"
    reason: str
    restore_state: str | None = None


@dataclass(frozen=True)
class ControllerConfig:
    """Runtime parameters for the peak-load and tariff controller."""

    power_limit_w: float = DEFAULT_POWER_LIMIT_W
    hysteresis_w: float = DEFAULT_HYSTERESIS_W
    shed_delay_s: int = DEFAULT_SHED_DELAY_S
    restore_delay_s: int = DEFAULT_RESTORE_DELAY_S
    peak_start: str = DEFAULT_PEAK_START
    peak_end: str = DEFAULT_PEAK_END
    price_limit: float = DEFAULT_PRICE_LIMIT
    pause_on_peak: bool = DEFAULT_PAUSE_ON_PEAK
    flexible_loads: tuple[str, ...] = ()


@dataclass(frozen=True)
class EvaluationResult:
    """Outcome of a single controller evaluation cycle."""

    status: str
    overload_active: bool
    peak_tariff_active: bool
    peak_time_active: bool
    high_price_active: bool
    utilization_pct: float | None
    paused_entities: tuple[str, ...]
    actions: tuple[LoadAction, ...]


class PeakLoadController:
    """Stateful decision engine for main-fuse protection and peak-tariff shedding."""

    def __init__(self, config: ControllerConfig) -> None:
        self.config = config
        self.auto_control: bool = True
        self.manual_override: bool = False
        self.paused_loads: dict[str, PausedLoad] = {}
        self._overload_since: float | None = None
        self._safe_since: float | None = None
        self._last_shed_at: float | None = None
        self._last_restore_at: float | None = None

    def update_config(self, config: ControllerConfig) -> None:
        """Update controller configuration."""
        self.config = config

    def restore_all(self, reason: str = "manual_restore") -> list[LoadAction]:
        """Emit restore actions for all loads paused by this integration."""
        actions: list[LoadAction] = []
        for entity_id in list(self.paused_loads):
            paused = self.paused_loads.pop(entity_id)
            actions.append(
                LoadAction(
                    entity_id=entity_id,
                    action="restore",
                    reason=reason,
                    restore_state=paused.previous_state,
                )
            )
        self._last_shed_at = None
        self._last_restore_at = None
        return actions

    def evaluate(
        self,
        now_ts: float,
        local_now: datetime,
        power_w: float | None,
        current_price: float | None,
        load_states: dict[str, str | None],
    ) -> EvaluationResult:
        """Evaluate current power, tariff window, and price to compute status and load actions."""
        cfg = self.config
        limit_w = max(cfg.power_limit_w, 1.0)
        safe_limit_w = max(0.0, limit_w - max(cfg.hysteresis_w, 0.0))

        utilization_pct: float | None = None
        if power_w is not None:
            utilization_pct = round((power_w / limit_w) * 100.0, 1)

        peak_start = parse_hhmm(cfg.peak_start)
        peak_end = parse_hhmm(cfg.peak_end)
        peak_time_active = is_in_time_window(local_now.time(), peak_start, peak_end)
        high_price_active = (
            cfg.price_limit > 0
            and current_price is not None
            and current_price >= cfg.price_limit
        )
        peak_tariff_active = peak_time_active or high_price_active

        # Track overload / safe timers
        over_limit = power_w is not None and power_w > limit_w
        under_safe = power_w is None or power_w <= safe_limit_w

        if over_limit:
            if self._overload_since is None:
                self._overload_since = now_ts
            self._safe_since = None
        else:
            self._overload_since = None
            if under_safe:
                if self._safe_since is None:
                    self._safe_since = now_ts
            else:
                self._safe_since = None

        overload_confirmed = (
            over_limit
            and self._overload_since is not None
            and (now_ts - self._overload_since) >= cfg.shed_delay_s
        )
        has_overload_paused = any(
            p.reason == REASON_OVERLOAD for p in self.paused_loads.values()
        )
        overload_active = overload_confirmed or has_overload_paused

        actions: list[LoadAction] = []

        if self.manual_override:
            if self.paused_loads:
                actions.extend(self.restore_all(reason=STATUS_MANUAL_OVERRIDE))
            return EvaluationResult(
                status=STATUS_MANUAL_OVERRIDE,
                overload_active=overload_confirmed,
                peak_tariff_active=peak_tariff_active,
                peak_time_active=peak_time_active,
                high_price_active=high_price_active,
                utilization_pct=utilization_pct,
                paused_entities=tuple(self.paused_loads),
                actions=tuple(actions),
            )

        if self.auto_control:
            # 1. Overload shedding (highest priority, one load per shed_delay_s in configured order)
            if overload_confirmed and (
                self._last_shed_at is None or (now_ts - self._last_shed_at) >= cfg.shed_delay_s
            ):
                for entity_id in cfg.flexible_loads:
                    if entity_id in self.paused_loads:
                        continue
                    state = load_states.get(entity_id)
                    if _is_entity_active(state):
                        self.paused_loads[entity_id] = PausedLoad(
                            entity_id=entity_id,
                            reason=REASON_OVERLOAD,
                            paused_at=now_ts,
                            previous_state=state or "on",
                        )
                        actions.append(
                            LoadAction(
                                entity_id=entity_id,
                                action="pause",
                                reason=REASON_OVERLOAD,
                            )
                        )
                        self._last_shed_at = now_ts
                        break

            # 2. Peak tariff shedding (pause remaining active flexible loads during peak)
            if peak_tariff_active and cfg.pause_on_peak:
                for entity_id in cfg.flexible_loads:
                    if entity_id in self.paused_loads:
                        continue
                    state = load_states.get(entity_id)
                    if _is_entity_active(state):
                        self.paused_loads[entity_id] = PausedLoad(
                            entity_id=entity_id,
                            reason=REASON_PEAK_TARIFF,
                            paused_at=now_ts,
                            previous_state=state or "on",
                        )
                        actions.append(
                            LoadAction(
                                entity_id=entity_id,
                                action="pause",
                                reason=REASON_PEAK_TARIFF,
                            )
                        )

            # 3. Safe restoration when power is below hysteresis threshold
            if under_safe and self._safe_since is not None:
                safe_elapsed = now_ts - self._safe_since

                # 3a. Restore overload-paused loads one at a time (LIFO: highest priority last-shed first)
                overload_paused_ids = [
                    eid
                    for eid in reversed(cfg.flexible_loads)
                    if eid in self.paused_loads and self.paused_loads[eid].reason == REASON_OVERLOAD
                ]
                # Include any overload-paused entity removed from flexible_loads list
                for eid, paused in list(self.paused_loads.items()):
                    if paused.reason == REASON_OVERLOAD and eid not in overload_paused_ids:
                        overload_paused_ids.append(eid)

                if (
                    overload_paused_ids
                    and safe_elapsed >= cfg.restore_delay_s
                    and (
                        self._last_restore_at is None
                        or (now_ts - self._last_restore_at) >= cfg.restore_delay_s
                    )
                ):
                    target_id = overload_paused_ids[0]
                    if peak_tariff_active and cfg.pause_on_peak:
                        # Still in peak tariff: keep paused but reclassify to peak_tariff
                        self.paused_loads[target_id].reason = REASON_PEAK_TARIFF
                    else:
                        paused = self.paused_loads.pop(target_id)
                        actions.append(
                            LoadAction(
                                entity_id=target_id,
                                action="restore",
                                reason=REASON_OVERLOAD,
                                restore_state=paused.previous_state,
                            )
                        )
                        self._last_restore_at = now_ts

                # 3b. Restore peak-tariff-paused loads once peak tariff is over and safe
                if not peak_tariff_active and not over_limit:
                    peak_paused_ids = [
                        eid
                        for eid, paused in list(self.paused_loads.items())
                        if paused.reason == REASON_PEAK_TARIFF
                    ]
                    for eid in peak_paused_ids:
                        paused = self.paused_loads.pop(eid)
                        actions.append(
                            LoadAction(
                                entity_id=eid,
                                action="restore",
                                reason=REASON_PEAK_TARIFF,
                                restore_state=paused.previous_state,
                            )
                        )

        # Recompute final status after actions
        has_overload_paused = any(
            p.reason == REASON_OVERLOAD for p in self.paused_loads.values()
        )
        overload_active = overload_confirmed or has_overload_paused

        if overload_active:
            status = STATUS_OVERLOAD_SHEDDING
        elif peak_tariff_active:
            status = STATUS_PEAK_TARIFF
        else:
            status = STATUS_OK

        return EvaluationResult(
            status=status,
            overload_active=overload_active,
            peak_tariff_active=peak_tariff_active,
            peak_time_active=peak_time_active,
            high_price_active=high_price_active,
            utilization_pct=utilization_pct,
            paused_entities=tuple(self.paused_loads),
            actions=tuple(actions),
        )


def _is_entity_active(state: str | None) -> bool:
    """Return True if a switch or climate entity is currently active (not off/unavailable)."""
    if state is None:
        return False
    normalized = state.strip().lower()
    return normalized not in ("off", "unavailable", "unknown", "none", "")
