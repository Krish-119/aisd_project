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
    assert result["agent_version"] == "2.0"
    assert result["action_plan"]["outcome"] == "schedule_review"
    assert result["action_plan"]["actions"][0]["requires_human"] is True


def test_sustained_change_adds_model_review_action():
    now = datetime(2026, 12, 10, 12, tzinfo=timezone.utc)
    readings = make_readings(now, timedelta(hours=1))
    for reading in readings[-24:]:
        reading.consumption_kw = 360.0
    agent = GridOperationsAgent(FakeRepository(readings), FakeForecaster(), FakeOptimizer(), lambda: now)
    result = agent.run("ZONE_TEST")
    assert result["status"] == "awaiting_approval"
    assert result["action_plan"]["outcome"] == "demand_shift_review"
    assert any("retraining" in item["action"] for item in result["action_plan"]["actions"])


def test_forecast_capacity_shortfall_skips_optimizer():
    now = datetime(2026, 12, 10, 12, tzinfo=timezone.utc)

    class HighForecaster(FakeForecaster):
        def forecast_next_hours(self, history, horizon_hours):
            forecast = super().forecast_next_hours(history, horizon_hours)
            for hour in forecast:
                hour["predicted_demand_kw"] = 650.0
            return forecast

    class NeverRunOptimizer(FakeOptimizer):
        def optimize_schedule(self, *args, **kwargs):
            raise AssertionError("optimizer should not run when baseline exceeds capacity")

    agent = GridOperationsAgent(FakeRepository(make_readings(now, timedelta(hours=1))),
                                HighForecaster(), NeverRunOptimizer(), lambda: now)
    result = agent.run("ZONE_TEST")
    assert result["status"] == "blocked"
    assert result["action_plan"]["outcome"] == "capacity_shortfall"
    assert result["forecast_peak_kw"] == 650.0
    assert result["capacity_kw"] == 600.0
    assert result["trace"][-1]["step"] == "capacity_precheck"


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


def test_live_overload_recommends_required_reduction_without_hourly_history():
    now = datetime(2026, 12, 10, 12, tzinfo=timezone.utc)

    class LiveRepository(FakeRepository):
        def get_latest_reading(self, zone_id):
            return SimpleNamespace(timestamp=now, consumption_kw=700.0)

        def get_zone_devices(self, zone_id):
            return [SimpleNamespace(name="EV charging", is_flexible=True, power_kw=40.0)]

    agent = GridOperationsAgent(LiveRepository([]), FakeForecaster(), FakeOptimizer(), lambda: now)
    result = agent.run_live_overload("ZONE_TEST")
    assert result["status"] == "awaiting_approval"
    assert result["required_reduction_kw"] == 100.0
    assert result["candidate_power_kw"] == 40.0
    assert result["action_plan"]["outcome"] == "live_overload"
    assert all(item["requires_human"] for item in result["action_plan"]["actions"])
    assert "optimization" not in result
    assert any("insufficient" in item["action"] for item in result["action_plan"]["actions"])


def test_live_overload_rejects_stale_reading():
    now = datetime(2026, 12, 10, 12, tzinfo=timezone.utc)

    class StaleRepository(FakeRepository):
        def get_latest_reading(self, zone_id):
            return SimpleNamespace(timestamp=now - timedelta(minutes=10), consumption_kw=700.0)

    agent = GridOperationsAgent(StaleRepository([]), FakeForecaster(), FakeOptimizer(), lambda: now)
    result = agent.run_live_overload("ZONE_TEST")
    assert result["status"] == "blocked"
    assert "stale" in result["reason"]


def test_live_plan_changes_with_overload_size():
    now = datetime(2026, 12, 10, 12, tzinfo=timezone.utc)

    class VariableRepository(FakeRepository):
        load = 700.0

        def get_latest_reading(self, zone_id):
            return SimpleNamespace(timestamp=now, consumption_kw=self.load)

        def get_zone_devices(self, zone_id):
            return [SimpleNamespace(name=name, is_flexible=True, power_kw=power, priority=3)
                    for name, power in (("EV", 80.0), ("Pump", 50.0), ("Cooling", 60.0), ("Battery", 40.0))]

    repo = VariableRepository([])
    agent = GridOperationsAgent(repo, FakeForecaster(), FakeOptimizer(), lambda: now)
    first = agent.run_live_overload("ZONE_TEST")
    repo.load = 740.0
    second = agent.run_live_overload("ZONE_TEST")
    assert first["required_reduction_kw"] == 100.0
    assert second["required_reduction_kw"] == 140.0
    assert first["action_plan"]["actions"] != second["action_plan"]["actions"]


def test_live_agent_reports_lab_reduction_in_watts():
    now = datetime(2026, 12, 10, 12, tzinfo=timezone.utc)

    class LabRepository(FakeRepository):
        def get_or_create_zone(self, zone_id):
            return SimpleNamespace(capacity_kw=0.015)

        def get_latest_reading(self, zone_id):
            return SimpleNamespace(timestamp=now, consumption_kw=0.029)

        def get_zone_devices(self, zone_id):
            return [SimpleNamespace(name="Phone charger", is_flexible=True, power_kw=0.025, priority=3)]

    agent = GridOperationsAgent(LabRepository([]), FakeForecaster(), FakeOptimizer(), lambda: now)
    result = agent.run_live_overload("LAB_REAL_01")
    assert result["required_reduction_kw"] == 0.014
    assert "14.0 W" in result["action_plan"]["actions"][0]["action"]
