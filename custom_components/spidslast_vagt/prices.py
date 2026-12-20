"""Pure electricity price slot parsing and cheapest-window calculations.

Supports:
- Strømligning (`prices`: `start`, `end`, `price`)
- Nord Pool (`raw_today` / `raw_tomorrow`: `start`, `end`, `value`)
- Energi Data Service (`raw_today` / `raw_tomorrow`: `hour`, `price`)
- Generic `today_prices` / `tomorrow_prices` / `forecast` attributes
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime
from typing import Any


@dataclass(frozen=True)
class PriceSlot:
    """One electricity price interval with unix timestamps and price in kr/kWh."""

    start: float
    end: float
    price: float


@dataclass(frozen=True)
class CheapestWindow:
    """A contiguous cheapest window over electricity price slots."""

    start: float
    end: float
    avg_price: float
    min_price: float
    max_price: float
    duration_hours: float


def _to_timestamp(value: Any) -> float | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.timestamp()
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        try:
            return datetime.fromisoformat(text.replace("Z", "+00:00")).timestamp()
        except ValueError:
            return None
    return None


def _extract_price(item: dict[str, Any]) -> float | None:
    for key in ("price", "value", "total", "price_vat"):
        val = item.get(key)
        if isinstance(val, (int, float)) and not isinstance(val, bool):
            if math.isfinite(float(val)):
                return float(val)
        elif isinstance(val, str):
            try:
                parsed = float(val.replace(",", "."))
                if math.isfinite(parsed):
                    return parsed
            except ValueError:
                continue
    return None


def clean_slots(slots: list[PriceSlot]) -> list[PriceSlot]:
    """Deduplicate, sort, remove non-finite values, and clip overlaps."""
    ordered: list[PriceSlot] = []
    seen_starts: set[float] = set()
    for slot in sorted(slots, key=lambda s: s.start):
        if (
            slot.start in seen_starts
            or not math.isfinite(slot.start)
            or not math.isfinite(slot.end)
            or not math.isfinite(slot.price)
        ):
            continue
        seen_starts.add(slot.start)
        ordered.append(slot)

    result: list[PriceSlot] = []
    for idx, slot in enumerate(ordered):
        end = min(slot.end, ordered[idx + 1].start) if idx + 1 < len(ordered) else slot.end
        if end > slot.start:
            result.append(PriceSlot(slot.start, end, slot.price) if end != slot.end else slot)
    return result


def parse_price_list(items: Any) -> list[PriceSlot]:
    """Parse a list of price dicts into normalized PriceSlot entries."""
    if not isinstance(items, (list, tuple)):
        return []

    raw: list[tuple[float, float | None, float]] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        start = _to_timestamp(item.get("start", item.get("hour", item.get("time"))))
        price = _extract_price(item)
        if start is None or price is None:
            continue
        end = _to_timestamp(item.get("end"))
        raw.append((start, end, price))

    if not raw:
        return []

    raw.sort(key=lambda x: x[0])
    steps = [b[0] - a[0] for a, b in zip(raw, raw[1:], strict=False) if b[0] > a[0]]
    default_step = min(steps) if steps else 3600.0

    slots: list[PriceSlot] = []
    for idx, (start, end, price) in enumerate(raw):
        if end is None or end <= start:
            nxt = raw[idx + 1][0] if idx + 1 < len(raw) else None
            end = nxt if nxt is not None and nxt - start <= default_step else start + default_step
        slots.append(PriceSlot(start, end, price))
    return clean_slots(slots)


def merge_slots(*slot_lists: list[PriceSlot]) -> list[PriceSlot]:
    """Merge multiple slot lists; earlier lists take precedence for identical starts."""
    seen: set[float] = set()
    merged: list[PriceSlot] = []
    for slot_list in slot_lists:
        for slot in slot_list:
            if slot.start in seen:
                continue
            seen.add(slot.start)
            merged.append(slot)
    return clean_slots(merged)


def parse_price_attributes(attributes: dict[str, Any] | None) -> list[PriceSlot]:
    """Extract and merge all price slots from a HA price sensor's attributes."""
    if not attributes:
        return []

    primary_lists: list[list[PriceSlot]] = []
    for key in ("prices", "raw_today", "today_prices", "raw_tomorrow", "tomorrow_prices"):
        if key in attributes:
            parsed = parse_price_list(attributes.get(key))
            if parsed:
                primary_lists.append(parsed)

    if "forecast" in attributes:
        forecast = parse_price_list(attributes.get("forecast"))
        if forecast:
            primary_lists.append(forecast)

    if not primary_lists:
        return []
    return merge_slots(*primary_lists)


def price_at(slots: list[PriceSlot], timestamp: float) -> float | None:
    """Return the electricity price active at `timestamp`, or None."""
    for slot in slots:
        if slot.start <= timestamp < slot.end:
            return slot.price
    return None


def find_cheapest_window(
    slots: list[PriceSlot],
    start_ts: float,
    deadline_ts: float,
    duration_seconds: float,
    min_coverage: float = 0.9,
) -> CheapestWindow | None:
    """Find the cheapest contiguous window of `duration_seconds` fitting inside [start_ts, deadline_ts].

    Candidates are `start_ts` itself and every slot start inside `[start_ts, deadline_ts - duration_seconds]`.
    When multiple windows tie on average price (within 1e-9), the earliest window wins.
    """
    if duration_seconds <= 0 or deadline_ts <= start_ts or not slots:
        return None

    latest_start = deadline_ts - duration_seconds
    if latest_start < start_ts:
        return None

    candidates = [start_ts]
    candidates.extend(
        sorted({slot.start for slot in slots if start_ts < slot.start <= latest_start})
    )

    best_window: CheapestWindow | None = None
    for cand_start in candidates:
        cand_end = cand_start + duration_seconds
        cover = 0.0
        weighted_sum = 0.0
        min_p: float | None = None
        max_p: float | None = None

        for slot in slots:
            if slot.end <= cand_start:
                continue
            if slot.start >= cand_end:
                break
            overlap = min(slot.end, cand_end) - max(slot.start, cand_start)
            if overlap > 0:
                cover += overlap
                weighted_sum += overlap * slot.price
                min_p = slot.price if min_p is None else min(min_p, slot.price)
                max_p = slot.price if max_p is None else max(max_p, slot.price)

        if cover < duration_seconds * min_coverage or min_p is None or max_p is None:
            continue

        avg_price = weighted_sum / cover
        if best_window is None or avg_price < best_window.avg_price - 1e-9:
            best_window = CheapestWindow(
                start=cand_start,
                end=cand_end,
                avg_price=round(avg_price, 4),
                min_price=round(min_p, 4),
                max_price=round(max_p, 4),
                duration_hours=round(duration_seconds / 3600.0, 2),
            )

    return best_window


def compute_cheapest_windows(
    slots: list[PriceSlot],
    now_ts: float,
    horizons_hours: tuple[int, ...] = (1, 2, 3, 4),
    lookahead_hours: float = 24.0,
) -> dict[int, CheapestWindow | None]:
    """Compute cheapest contiguous windows for each requested duration within lookahead_hours."""
    deadline_ts = now_ts + lookahead_hours * 3600.0
    return {
        hours: find_cheapest_window(slots, now_ts, deadline_ts, hours * 3600.0)
        for hours in horizons_hours
    }
