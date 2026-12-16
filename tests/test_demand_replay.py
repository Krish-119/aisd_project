from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from app.services.demand_shift import detect_demand_shift
from simulator.replay import replay_points
from ml.retrain_from_db import validate_history
import pytest


def readings(values):
    return [SimpleNamespace(consumption_kw=value) for value in values]


def test_replay_preserves_hourly_spacing_and_labels_change():
    end = datetime(2026, 12, 17, 12, tzinfo=timezone.utc)
    points = list(replay_points([100] * 48, end, change_at=24, change_factor=1.2))
    assert points[0][0] == end - timedelta(hours=47)
    assert points[-1][0] == end
    assert all(b[0] - a[0] == timedelta(hours=1) for a, b in zip(points, points[1:]))
    assert [value for _, value in points[:24]] == [100] * 24
    assert [value for _, value in points[24:]] == [120] * 24


def test_sustained_increase_is_separate_from_single_spike():
    assert detect_demand_shift(readings([100] * 24 + [120] * 24))["status"] == "sustained_increase"
    assert detect_demand_shift(readings([100] * 24 + [120] + [100] * 23))["status"] == "stable_or_transient"


def test_retraining_rejects_insufficient_or_nonhourly_data():
    end = datetime(2026, 12, 17, 12, tzinfo=timezone.utc)
    hourly = [SimpleNamespace(timestamp=end - timedelta(hours=719 - i), consumption_kw=100)
              for i in range(720)]
    with pytest.raises(ValueError, match="at least 720"):
        validate_history(hourly[:719])
    hourly[-1].timestamp += timedelta(hours=1)
    with pytest.raises(ValueError, match="one reading per hour"):
        validate_history(hourly)
