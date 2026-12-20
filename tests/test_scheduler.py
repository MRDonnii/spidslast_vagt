"""Unit tests for the cheapest-window job scheduler."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from custom_components.spidslast_vagt.const import (
    JOB_STATUS_CANCELLED,
    JOB_STATUS_COMPLETED,
    JOB_STATUS_RUNNING,
    JOB_STATUS_SCHEDULED,
)
from custom_components.spidslast_vagt.prices import PriceSlot
from custom_components.spidslast_vagt.scheduler import CheapestWindowScheduler


def _slots(base: datetime, prices: list[float]) -> list[PriceSlot]:
    return [
        PriceSlot(
            start=(base + timedelta(hours=i)).timestamp(),
            end=(base + timedelta(hours=i + 1)).timestamp(),
            price=p,
        )
        for i, p in enumerate(prices)
    ]


def test_schedule_start_stop_lifecycle():
    base = datetime(2026, 3, 1, 0, 0, tzinfo=UTC)
    # Cheapest 2h is hours 2..4 (0.3, 0.4)
    slots = _slots(base, [2.0, 1.5, 0.3, 0.4, 1.8, 2.2])
    sched = CheapestWindowScheduler()

    job = sched.schedule_cheapest("switch.dishwasher", 2.0, 6.0, slots, base.timestamp())
    assert job.status == JOB_STATUS_SCHEDULED
    assert job.window_start == (base + timedelta(hours=2)).timestamp()
    assert job.window_end == (base + timedelta(hours=4)).timestamp()
    assert job.avg_price == 0.35

    # Before window: no action
    assert sched.tick((base + timedelta(hours=1)).timestamp()) == []

    # At window start, if entity is paused by overload guard -> wait
    assert sched.tick((base + timedelta(hours=2)).timestamp(), paused_entities={"switch.dishwasher"}) == []
    assert job.status == JOB_STATUS_SCHEDULED

    # Once not paused -> start
    actions = sched.tick((base + timedelta(hours=2, minutes=5)).timestamp())
    assert len(actions) == 1
    assert actions[0].action == "start"
    assert job.status == JOB_STATUS_RUNNING

    # At window end -> stop & complete
    actions = sched.tick((base + timedelta(hours=4)).timestamp())
    assert len(actions) == 1
    assert actions[0].action == "stop"
    assert job.status == JOB_STATUS_COMPLETED
    assert sched.active_jobs == []


def test_cancel_running_job_emits_stop():
    base = datetime(2026, 3, 1, 0, 0, tzinfo=UTC)
    slots = _slots(base, [0.5, 0.5, 2.0, 2.0])
    sched = CheapestWindowScheduler()

    job = sched.schedule_cheapest("switch.washer", 2.0, 4.0, slots, base.timestamp())
    start_actions = sched.tick(base.timestamp())
    assert len(start_actions) == 1
    assert job.status == JOB_STATUS_RUNNING

    cancelled, stop_actions = sched.cancel_job(job_id=job.job_id)
    assert len(cancelled) == 1
    assert cancelled[0].status == JOB_STATUS_CANCELLED
    assert len(stop_actions) == 1
    assert stop_actions[0].action == "stop"


def test_schedule_validation_errors():
    base = datetime(2026, 3, 1, 0, 0, tzinfo=UTC)
    sched = CheapestWindowScheduler()

    with pytest.raises(ValueError, match="duration_hours"):
        sched.schedule_cheapest("switch.washer", 0.0, 6.0, [], base.timestamp())

    with pytest.raises(ValueError, match="deadline_hours"):
        sched.schedule_cheapest("switch.washer", 4.0, 2.0, [], base.timestamp())

    with pytest.raises(ValueError, match="No contiguous"):
        sched.schedule_cheapest("switch.washer", 2.0, 6.0, [], base.timestamp())
