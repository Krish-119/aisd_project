"""
Unit tests for XGBoost demand forecasting pipeline and evaluation metrics.
"""

import pytest
import numpy as np
import pandas as pd
from datetime import datetime, timedelta

from ml.evaluation import calculate_metrics, compute_baseline_metrics
from ml.forecasting import DemandForecaster


def test_calculate_metrics_correctness():
    """Verifies standard mathematical formulas for MAE, RMSE, and R2."""
    y_true = np.array([100.0, 200.0, 300.0, 400.0])
    y_pred = np.array([110.0, 190.0, 305.0, 395.0])

    metrics = calculate_metrics(y_true, y_pred)
    assert metrics["mae"] == pytest.approx(7.5, 0.1)
    assert metrics["rmse"] == pytest.approx(8.06, 0.1)
    assert metrics["r2"] > 0.99
    assert metrics["mape_pct"] > 0.0


def test_demand_forecaster_inference():
    """Verifies that the serialized XGBoost forecaster produces multi-step rollouts."""
    forecaster = DemandForecaster()
    if not forecaster.is_ready:
        pytest.skip("Model artifact demand_forecaster.joblib not yet trained.")

    start = datetime(2026, 1, 1, 0, 0)
    history = pd.DataFrame([
        {"datetime": start + timedelta(hours=i), "consumption_kw": 300.0 + 30.0 * np.sin(i / 3.0)}
        for i in range(180)
    ])

    horizon = 12
    forecasts = forecaster.forecast_next_hours(history, horizon_hours=horizon)

    assert len(forecasts) == horizon
    for f in forecasts:
        assert "timestamp" in f
        assert "predicted_demand_kw" in f
        assert f["predicted_demand_kw"] > 0.0
        assert f["lower_bound_kw"] <= f["predicted_demand_kw"]
        assert f["upper_bound_kw"] >= f["predicted_demand_kw"]
