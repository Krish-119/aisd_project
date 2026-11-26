"""
Evaluation metrics module for electricity demand forecasting models.
"""

from typing import Dict, Any, Union
import numpy as np


def calculate_metrics(
    y_true: Union[np.ndarray, list],
    y_pred: Union[np.ndarray, list]
) -> Dict[str, float]:
    """
    Computes regression evaluation metrics: MAE, RMSE, R-squared, and MAPE.
    
    Args:
        y_true: Ground truth actual values.
        y_pred: Model predicted values.
        
    Returns:
        Dict containing MAE, RMSE, R2, and MAPE.
    """
    y_t = np.asarray(y_true, dtype=float)
    y_p = np.asarray(y_pred, dtype=float)

    if len(y_t) == 0 or len(y_p) == 0:
        raise ValueError("Cannot calculate metrics on empty arrays.")

    mae = float(np.mean(np.abs(y_t - y_p)))
    rmse = float(np.sqrt(np.mean((y_t - y_p) ** 2)))

    # R-squared (Coefficient of Determination)
    ss_total = np.sum((y_t - np.mean(y_t)) ** 2)
    ss_residual = np.sum((y_t - y_p) ** 2)
    r2 = float(1.0 - (ss_residual / ss_total)) if ss_total > 0 else 0.0

    # Mean Absolute Percentage Error (avoid division by zero)
    mask = y_t != 0
    mape = float(np.mean(np.abs((y_t[mask] - y_p[mask]) / y_t[mask])) * 100.0) if np.any(mask) else 0.0

    return {
        "mae": round(mae, 3),
        "rmse": round(rmse, 3),
        "r2": round(r2, 4),
        "mape_pct": round(mape, 2),
    }


def compute_baseline_metrics(
    y_test: np.ndarray,
    lag_1_baseline: np.ndarray
) -> Dict[str, float]:
    """
    Computes benchmark metrics for a naive persistence model (predicting t-1).
    """
    return calculate_metrics(y_test, lag_1_baseline)
