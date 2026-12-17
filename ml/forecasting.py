"""
Inference service for electricity demand forecasting using the trained XGBoost model.
Supports single-step and multi-horizon (e.g. 24-hour) autoregressive rollouts.
"""

import sys
from pathlib import Path
from typing import List, Dict, Any, Optional
from datetime import datetime, timedelta
import joblib
import xgboost as xgb
import numpy as np
import pandas as pd
import logging

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from ml.preprocessing import FEATURE_COLUMNS, create_features

logger = logging.getLogger("ml.forecasting")
DEFAULT_MODEL_PATH = PROJECT_ROOT / "artifacts" / "demand_forecaster.joblib"


class BoosterRegressor:
    """Adapter for a native XGBoost booster with the existing predict interface."""

    def __init__(self, booster):
        self.booster = booster

    def predict(self, features):
        return self.booster.predict(xgb.DMatrix(features))


class DemandForecaster:
    """
    Loads serialized XGBoost model and produces demand projections.
    """
    def __init__(self, model_path: Optional[Path] = None):
        self.model_path = model_path or DEFAULT_MODEL_PATH
        self.model = None
        self.feature_columns = FEATURE_COLUMNS
        self.metadata = {}
        self._load_model()

    def _load_model(self):
        if not self.model_path.exists():
            logger.warning(f"Forecaster artifact not found at {self.model_path}. Train the model first.")
            return

        payload = joblib.load(self.model_path)
        self.model = payload["model"]
        self.feature_columns = payload.get("feature_columns", FEATURE_COLUMNS)
        self.metadata = payload.get("metadata", {})
        logger.info(f"Loaded trained XGBoost forecaster from {self.model_path}")

    @property
    def is_ready(self) -> bool:
        return self.model is not None

    def forecast_next_hours(
        self,
        recent_history: pd.DataFrame,
        horizon_hours: int = 24
    ) -> List[Dict[str, Any]]:
        """
        Produces multi-hour future forecasts using iterative rolling lag prediction.
        
        Args:
            recent_history: DataFrame containing at least the past 168 hours of 'datetime' and 'consumption_kw'.
            horizon_hours: Number of future hours to predict (default 24).
            
        Returns:
            List of forecast dicts: [{'timestamp': str, 'predicted_demand_kw': float, 'lower_bound_kw': float, 'upper_bound_kw': float}]
        """
        if not self.is_ready:
            raise RuntimeError("Forecasting model is not loaded. Please train the model first.")

        if len(recent_history) < 168:
            logger.warning(f"History has {len(recent_history)} rows, which is less than 168. Forecasting may be less precise.")

        working_df = recent_history[["datetime", "consumption_kw"]].copy()
        working_df["datetime"] = pd.to_datetime(working_df["datetime"])
        working_df = working_df.sort_values(by="datetime").reset_index(drop=True)

        forecasts = []
        last_dt = working_df["datetime"].iloc[-1]

        # Uncertainty estimate based on model RMSE
        rmse_error = self.metadata.get("metrics", {}).get("rmse", 5.0)

        for step in range(1, horizon_hours + 1):
            next_dt = last_dt + timedelta(hours=step)
            
            # Append placeholder for feature extraction
            temp_row = pd.DataFrame([{"datetime": next_dt, "consumption_kw": np.nan}])
            combined = pd.concat([working_df, temp_row], ignore_index=True)

            # Compute features
            feats_df = create_features(combined, is_training=False)
            latest_features = feats_df.iloc[-1][self.feature_columns].values.reshape(1, -1)

            # Predict next hour
            pred_kw = float(self.model.predict(latest_features)[0])
            pred_kw = max(10.0, round(pred_kw, 2))  # Physical lower bound

            # Grow uncertainty with horizon
            uncertainty_band = rmse_error * (1.0 + 0.03 * step)
            lower_kw = max(0.0, round(pred_kw - uncertainty_band, 2))
            upper_kw = round(pred_kw + uncertainty_band, 2)

            forecasts.append({
                "timestamp": next_dt.isoformat(),
                "predicted_demand_kw": pred_kw,
                "lower_bound_kw": lower_kw,
                "upper_bound_kw": upper_kw,
                "horizon_step": step,
            })

            # Update working_df with predicted value to allow autoregressive rolling lags
            working_df = pd.concat([
                working_df,
                pd.DataFrame([{"datetime": next_dt, "consumption_kw": pred_kw}])
            ], ignore_index=True)

        return forecasts
