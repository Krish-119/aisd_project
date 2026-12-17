"""Distinguish a sustained change in hourly demand from a one-hour spike."""

from math import isfinite


def detect_demand_shift(readings, threshold=0.10, minimum_hours=16):
    """Compare each of the latest 24 hours with the same hour one day earlier."""
    if len(readings) < 48:
        return {"status": "insufficient_data", "changed_hours": 0}
    previous = [float(r.consumption_kw) for r in readings[-48:-24]]
    current = [float(r.consumption_kw) for r in readings[-24:]]
    if any(not isfinite(v) or v <= 0 for v in previous + current):
        return {"status": "invalid_data", "changed_hours": 0}
    changes = [(new - old) / old for old, new in zip(previous, current)]
    rising = sum(change >= threshold for change in changes)
    falling = sum(change <= -threshold for change in changes)
    average_change = sum(current) / sum(previous) - 1
    if rising >= minimum_hours and average_change >= threshold:
        status = "sustained_increase"
        changed_hours = rising
    elif falling >= minimum_hours and average_change <= -threshold:
        status = "sustained_decrease"
        changed_hours = falling
    else:
        status = "stable_or_transient"
        changed_hours = max(rising, falling)
    return {
        "status": status,
        "changed_hours": changed_hours,
        "threshold_pct": round(threshold * 100, 1),
        "average_change_pct": round(average_change * 100, 2),
    }
