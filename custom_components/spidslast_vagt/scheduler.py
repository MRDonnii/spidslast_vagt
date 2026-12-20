"""Cheapest-window job scheduler (pure logic, no Home Assistant I/O)."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from .const import (
    JOB_STATUS_CANCELLED,
    JOB_STATUS_COMPLETED,
    JOB_STATUS_RUNNING,
    JOB_STATUS_SCHEDULED,
)
from .prices import PriceSlot, find_cheapest_window


@dataclass
class ScheduledJob:
    """A load scheduled to run in the cheapest electricity price window."""

    job_id: str
    entity_id: str
    duration_hours: float
    deadline_hours: float
    window_start: float
    window_end: float
    avg_price: float
    status: str
    created_at: float

    def to_dict(self, tz=UTC) -> dict[str, object]:
        """Serialize job for sensor attributes and service responses."""
        return {
            "job_id": self.job_id,
            "entity_id": self.entity_id,
            "duration_hours": self.duration_hours,
            "deadline_hours": self.deadline_hours,
            "window_start": datetime.fromtimestamp(self.window_start, tz=tz).isoformat(),
            "window_end": datetime.fromtimestamp(self.window_end, tz=tz).isoformat(),
            "avg_price_kr_kwh": self.avg_price,
            "status": self.status,
        }


@dataclass(frozen=True)
class SchedulerAction:
    """Action emitted when a scheduled job starts or stops."""

    job_id: str
    entity_id: str
    action: str  # "start" | "stop"


class CheapestWindowScheduler:
    """Manages queued cheapest-window jobs and emits start/stop actions."""

    def __init__(self) -> None:
        self._jobs: dict[str, ScheduledJob] = {}

    @property
    def active_jobs(self) -> list[ScheduledJob]:
        """Return scheduled and currently running jobs ordered by window_start."""
        return sorted(
            (
                job
                for job in self._jobs.values()
                if job.status in (JOB_STATUS_SCHEDULED, JOB_STATUS_RUNNING)
            ),
            key=lambda j: j.window_start,
        )

    @property
    def all_jobs(self) -> list[ScheduledJob]:
        """Return all tracked jobs."""
        return list(self._jobs.values())

    def schedule_cheapest(
        self,
        entity_id: str,
        duration_hours: float,
        deadline_hours: float,
        slots: list[PriceSlot],
        now_ts: float,
    ) -> ScheduledJob:
        """Schedule `entity_id` in the cheapest contiguous window within `deadline_hours`."""
        if duration_hours <= 0:
            raise ValueError("duration_hours must be > 0")
        if deadline_hours < duration_hours:
            raise ValueError("deadline_hours must be >= duration_hours")

        window = find_cheapest_window(
            slots=slots,
            start_ts=now_ts,
            deadline_ts=now_ts + deadline_hours * 3600.0,
            duration_seconds=duration_hours * 3600.0,
        )
        if window is None:
            raise ValueError("No contiguous electricity price window available for the requested duration")

        # Cancel any existing scheduled job for the same entity_id
        for existing in list(self._jobs.values()):
            if existing.entity_id == entity_id and existing.status == JOB_STATUS_SCHEDULED:
                existing.status = JOB_STATUS_CANCELLED

        job = ScheduledJob(
            job_id=uuid.uuid4().hex[:8],
            entity_id=entity_id,
            duration_hours=round(duration_hours, 2),
            deadline_hours=round(deadline_hours, 2),
            window_start=window.start,
            window_end=window.end,
            avg_price=window.avg_price,
            status=JOB_STATUS_SCHEDULED,
            created_at=now_ts,
        )
        self._jobs[job.job_id] = job
        return job

    def cancel_job(
        self,
        job_id: str | None = None,
        entity_id: str | None = None,
    ) -> tuple[list[ScheduledJob], list[SchedulerAction]]:
        """Cancel matching active jobs; emit stop actions for any that were running."""
        cancelled: list[ScheduledJob] = []
        actions: list[SchedulerAction] = []

        for job in self.active_jobs:
            if job_id is not None and job.job_id != job_id:
                continue
            if entity_id is not None and job.entity_id != entity_id:
                continue
            was_running = job.status == JOB_STATUS_RUNNING
            job.status = JOB_STATUS_CANCELLED
            cancelled.append(job)
            if was_running:
                actions.append(
                    SchedulerAction(job_id=job.job_id, entity_id=job.entity_id, action="stop")
                )
        return cancelled, actions

    def tick(self, now_ts: float, paused_entities: set[str] | None = None) -> list[SchedulerAction]:
        """Advance job states based on `now_ts` and emit start/stop actions."""
        paused = paused_entities or set()
        actions: list[SchedulerAction] = []

        for job in self.active_jobs:
            if job.status == JOB_STATUS_SCHEDULED:
                if now_ts >= job.window_end:
                    job.status = JOB_STATUS_COMPLETED
                elif now_ts >= job.window_start and job.entity_id not in paused:
                    job.status = JOB_STATUS_RUNNING
                    actions.append(
                        SchedulerAction(job_id=job.job_id, entity_id=job.entity_id, action="start")
                    )
            elif job.status == JOB_STATUS_RUNNING and now_ts >= job.window_end:
                job.status = JOB_STATUS_COMPLETED
                actions.append(
                    SchedulerAction(job_id=job.job_id, entity_id=job.entity_id, action="stop")
                )

        # Keep memory bounded: prune old completed/cancelled jobs beyond last 20
        inactive = [
            j
            for j in self._jobs.values()
            if j.status in (JOB_STATUS_COMPLETED, JOB_STATUS_CANCELLED)
        ]
        if len(inactive) > 20:
            inactive.sort(key=lambda j: j.created_at)
            for old in inactive[:-20]:
                self._jobs.pop(old.job_id, None)

        return actions
