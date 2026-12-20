"""Unit tests for electricity price slot parsing and cheapest-window calculations."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from custom_components.spidslast_vagt.prices import (
    compute_cheapest_windows,
    find_cheapest_window,
    parse_price_attributes,
    parse_price_list,
    price_at,
)


def _hourly_stromligning(base: datetime, prices: list[float]) -> list[dict]:
    return [
        {
            "start": (base + timedelta(hours=i)).isoformat(),
            "end": (base + timedelta(hours=i + 1)).isoformat(),
            "price": p,
        }
        for i, p in enumerate(prices)
    ]


def test_parse_stromligning_prices():
    base = datetime(2026, 3, 1, 0, 0, tzinfo=UTC)
    attrs = {"prices": _hourly_stromligning(base, [2.1, 1.8, 0.9, 0.8, 1.5, 2.5])}
    slots = parse_price_attributes(attrs)
    assert len(slots) == 6
    assert price_at(slots, (base + timedelta(hours=2, minutes=30)).timestamp()) == 0.9


def test_parse_nordpool_and_eds_formats():
    base = datetime(2026, 3, 1, 0, 0, tzinfo=UTC)
    nordpool = {
        "raw_today": [
            {
                "start": (base + timedelta(hours=0)).isoformat(),
                "end": (base + timedelta(hours=1)).isoformat(),
                "value": 1.25,
            },
            {
                "start": (base + timedelta(hours=1)).isoformat(),
                "end": (base + timedelta(hours=2)).isoformat(),
                "value": 0.75,
            },
        ],
        "raw_tomorrow": [
            {
                "start": (base + timedelta(hours=2)).isoformat(),
                "end": (base + timedelta(hours=3)).isoformat(),
                "value": 0.50,
            }
        ],
    }
    slots = parse_price_attributes(nordpool)
    assert [s.price for s in slots] == [1.25, 0.75, 0.5]

    eds = [
        {"hour": (base + timedelta(hours=0)).isoformat(), "price": 2.0},
        {"hour": (base + timedelta(hours=1)).isoformat(), "price": 1.0},
    ]
    eds_slots = parse_price_list(eds)
    assert len(eds_slots) == 2
    assert eds_slots[0].end - eds_slots[0].start == 3600.0
    assert eds_slots[1].price == 1.0


def test_find_cheapest_window_and_horizons():
    base = datetime(2026, 3, 1, 0, 0, tzinfo=UTC)
    # Cheapest 2h is hours 3..5 (0.4, 0.5 -> avg 0.45)
    # Cheapest 1h is hour 3 (0.4)
    hourly = [2.5, 2.2, 1.5, 0.4, 0.5, 0.9, 1.8, 3.2, 3.5, 2.0, 1.9, 1.8]
    slots = parse_price_list(_hourly_stromligning(base, hourly))

    now_ts = base.timestamp()
    win2 = find_cheapest_window(slots, now_ts, now_ts + 12 * 3600, 2 * 3600)
    assert win2 is not None
    assert win2.start == (base + timedelta(hours=3)).timestamp()
    assert win2.end == (base + timedelta(hours=5)).timestamp()
    assert win2.avg_price == 0.45
    assert win2.min_price == 0.4
    assert win2.max_price == 0.5

    windows = compute_cheapest_windows(slots, now_ts, horizons_hours=(1, 2, 3, 4), lookahead_hours=12)
    assert windows[1] is not None and windows[1].avg_price == 0.4
    assert windows[2] is not None and windows[2].avg_price == 0.45
    assert windows[3] is not None and windows[3].avg_price == 0.6
    assert windows[4] is not None and windows[4].avg_price == 0.825


def test_quarter_hour_slots_cheapest_window():
    base = datetime(2026, 3, 1, 0, 0, tzinfo=UTC)
    # 8 quarters (2 hours): quarters 2..5 are cheapest (0.2 each)
    quarter_prices = [2.0, 2.0, 0.2, 0.2, 0.2, 0.2, 1.8, 1.8]
    items = [
        {
            "start": (base + timedelta(minutes=15 * i)).isoformat(),
            "end": (base + timedelta(minutes=15 * (i + 1))).isoformat(),
            "price": p,
        }
        for i, p in enumerate(quarter_prices)
    ]
    slots = parse_price_list(items)
    win = find_cheapest_window(slots, base.timestamp(), (base + timedelta(hours=2)).timestamp(), 3600)
    assert win is not None
    assert win.start == (base + timedelta(minutes=30)).timestamp()
    assert win.avg_price == 0.2
