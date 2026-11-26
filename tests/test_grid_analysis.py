"""
Unit tests for Grid Headroom and Overload Warning Analysis.
"""

import pytest
from app.services.grid_service import GridCapacityService


@pytest.fixture
def grid_service():
    return GridCapacityService(default_capacity_kw=600.0)


def test_normal_grid_status(grid_service):
    """Safe demand well within transformer capacity limit."""
    res = grid_service.evaluate_grid_status(
        current_load_kw=350.0,
        forecast_peak_kw=420.0,
        grid_capacity_kw=600.0
    )
    assert res["status"] == "NORMAL"
    assert res["overload_warning"] is False
    assert res["remaining_capacity_kw"] == 250.0
    assert res["potential_overload_kw"] == 0.0


def test_predicted_overload_warning(grid_service):
    """Forecasted peak demand exceeds transformer capacity."""
    res = grid_service.evaluate_grid_status(
        current_load_kw=450.0,
        forecast_peak_kw=640.0,
        grid_capacity_kw=600.0
    )
    assert res["status"] == "WARNING_PREDICTED_OVERLOAD"
    assert res["overload_warning"] is True
    assert res["potential_overload_kw"] == 40.0


def test_critical_realtime_overload(grid_service):
    """Current real-time load breaches capacity."""
    res = grid_service.evaluate_grid_status(
        current_load_kw=650.0,
        forecast_peak_kw=680.0,
        grid_capacity_kw=600.0
    )
    assert res["status"] == "CRITICAL_CURRENT_OVERLOAD"
    assert res["overload_warning"] is True
    assert res["current_utilization_pct"] > 100.0


def test_solar_offset_net_demand(grid_service):
    """Local renewable solar power correctly reduces net grid utilization."""
    res = grid_service.evaluate_grid_status(
        current_load_kw=400.0,
        forecast_peak_kw=450.0,
        grid_capacity_kw=600.0,
        renewable_generation_kw=100.0
    )
    assert res["current_net_load_kw"] == 300.0
    assert res["net_utilization_pct"] == 50.0
