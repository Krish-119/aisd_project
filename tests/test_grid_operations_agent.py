"""Focused tests for the agent's safety boundaries."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from app.services.grid_operations_agent import GridOperationsAgent


class FakeRepository:
    def __init__(self, readings):
        self.readings = readings

    def get_or_create_zone(self, zone_id):
        return SimpleNamespace(capacity_kw=600.0)

    def get_recent_history(self, zone_id, limit):
        return self.readings[-limit:]

    def get_zone_devices(self, zone_id):
        return []


class FakeForecaster:
    is_ready = True

    def forecast_next_hours(self, history, horizon_hours):
        return [
            {"timestamp": (history["datetime"].iloc[-1] + timedelta(hours=i + 1)).isoformat(),
             "predicted_demand_kw": 300.0}
            for i in range(horizon_hours)
        ]


class FakeOptimizer:
    def get_default_devices(self):
        return [{"id": "EV", "name": "EV", "is_flexible": True, "power_kw": 10.0,
                 "duration_hours": 2, "required_kwh": 20.0, "start_hour": 0,
                 "deadline_hour": 4}]

    def optimize_schedule(self, baseline_forecast_kw, devices, grid_capacity_kw):
        return {"status": "OPTIMAL", "is_feasible": True,
                "device_schedules": {"EV": [10.0, 10.0] + [0.0] * 22},
                "optimized_load_curve": [310.0, 310.0] + [300.0] * 22,
                "original_peak_kw": 320.0, "optimized_peak_kw": 310.0}


def make_readings(now, interval):
    first = now - interval * 167
    return [SimpleNamespace(timestamp=first + interval * i, consumption_kw=300.0)
            for i in range(168)]


def test_blocks_two_second_simulator_history():
    now = datetime(2026, 12, 10, 12, tzinfo=timezone.utc)
    agent = GridOperationsAgent(FakeRepository(make_readings(now, timedelta(seconds=2))),
                                FakeForecaster(), FakeOptimizer(), lambda: now)
    result = agent.run("ZONE_TEST")
    assert result["status"] == "blocked"
    assert "hourly" in result["reason"]
    assert "forecast" not in result


def test_verified_result_requires_human_approval():
    now = datetime(2026, 12, 10, 12, tzinfo=timezone.utc)
    agent = GridOperationsAgent(FakeRepository(make_readings(now, timedelta(hours=1))),
                                FakeForecaster(), FakeOptimizer(), lambda: now)
    result = agent.run("ZONE_TEST")
    assert result["status"] == "awaiting_approval"
    assert result["approval_required"] is True
    assert len(result["forecast"]) == 24
    assert result["trace"][-1]["step"] == "verify"


def test_blocks_schedule_above_capacity():
    now = datetime(2026, 12, 10, 12, tzinfo=timezone.utc)

    class BadOptimizer(FakeOptimizer):
        def optimize_schedule(self, *args, **kwargs):
            result = super().optimize_schedule(*args, **kwargs)
            result["optimized_load_curve"][0] = 700.0
            return result

    agent = GridOperationsAgent(FakeRepository(make_readings(now, timedelta(hours=1))),
                                FakeForecaster(), BadOptimizer(), lambda: now)
    assert agent.run("ZONE_TEST")["status"] == "blocked"
