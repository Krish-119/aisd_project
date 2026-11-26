"""
Unit tests for PuLP Constrained Load Optimization Engine.
"""

import pytest
from optimization.load_optimizer import LoadOptimizer


@pytest.fixture
def optimizer():
    return LoadOptimizer(time_horizon_hours=24)


def test_feasible_load_optimization(optimizer):
    """Verifies that PuLP solves a feasible load-shifting problem and delivers peak reduction."""
    baseline = [
        250, 240, 235, 230, 235, 250, 280, 310, 330, 340, 350, 355,
        360, 355, 350, 370, 390, 420, 410, 390, 360, 320, 290, 260
    ]
    res = optimizer.optimize_schedule(baseline_forecast_kw=baseline, grid_capacity_kw=700.0)

    assert res["is_feasible"] is True
    assert res["status"] == "OPTIMAL"
    assert res["optimized_peak_kw"] <= res["original_peak_kw"]
    assert res["peak_reduction_kw"] >= 0.0
    assert len(res["optimized_load_curve"]) == 24


def test_critical_loads_remain_fixed(optimizer):
    """Confirms that non-flexible critical baseloads are never shifted."""
    baseline = [300.0] * 24
    res = optimizer.optimize_schedule(baseline_forecast_kw=baseline, grid_capacity_kw=700.0)

    # Check CRITICAL_BASELOAD schedule is identical in every hour
    critical_sched = res["device_schedules"]["CRITICAL_BASELOAD"]
    assert all(p == 120.0 for p in critical_sched)


def test_infeasible_capacity_handling(optimizer):
    """Verifies that an impossible capacity threshold is honestly reported as Infeasible."""
    baseline = [450.0] * 24  # Base alone is 450 kW + 120 kW critical = 570 kW
    res = optimizer.optimize_schedule(baseline_forecast_kw=baseline, grid_capacity_kw=400.0)

    assert res["is_feasible"] is False
    assert res["status"] == "Infeasible"
    assert "Feasible schedule not found" in res["message"]
