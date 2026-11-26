"""
Training pipeline for XGBoost electricity demand forecasting model.
"""

import sys
from pathlib import Path

# Ensure project root is in sys.path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import json
import logging
import joblib
import numpy as np
import xgboost as xgb

from ml.data_loader import load_historical_data
from ml.preprocessing import (
    create_features,
    chronological_train_test_split,
    FEATURE_COLUMNS,
    TARGET_COLUMN,
)
from ml.evaluation import calculate_metrics, compute_baseline_metrics

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("ml.train_forecast")

ARTIFACTS_DIR = Path(__file__).resolve().parent.parent / "artifacts"
MODEL_PATH = ARTIFACTS_DIR / "demand_forecaster.joblib"
METRICS_PATH = ARTIFACTS_DIR / "forecast_metrics.json"


def train_forecasting_model(
    sample_size: int = 50000,
    test_ratio: float = 0.2,
    n_estimators: int = 150,
    max_depth: int = 6,
    learning_rate: float = 0.05,
    random_state: int = 42
) -> dict:
    """
    Trains and validates the XGBoost electricity demand forecasting model.
    """
    ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)

    logger.info("Step 1: Loading historical electricity consumption dataset...")
    df_raw = load_historical_data()
    
    # Take the most recent sample_size records for efficient training
    if len(df_raw) > sample_size:
        logger.info(f"Subsampling to the most recent {sample_size:,} records for fast CPU training...")
        df_raw = df_raw.iloc[-sample_size:].reset_index(drop=True)

    logger.info("Step 2: Constructing temporal, cyclical, and lag features...")
    df_features = create_features(df_raw, is_training=True)

    logger.info("Step 3: Performing strict chronological train/test split...")
    train_df, test_df = chronological_train_test_split(df_features, test_ratio=test_ratio)

    X_train = train_df[FEATURE_COLUMNS].values
    y_train = train_df[TARGET_COLUMN].values
    X_test = test_df[FEATURE_COLUMNS].values
    y_test = test_df[TARGET_COLUMN].values

    logger.info(f"Training set: {X_train.shape[0]} rows, Test set: {X_test.shape[0]} rows.")

    logger.info("Step 4: Training XGBoost Regressor...")
    model = xgb.XGBRegressor(
        n_estimators=n_estimators,
        max_depth=max_depth,
        learning_rate=learning_rate,
        subsample=0.8,
        colsample_bytree=0.8,
        random_state=random_state,
        n_jobs=-1,
        objective="reg:squarederror",
    )
    model.fit(X_train, y_train)

    logger.info("Step 5: Evaluating model on chronological holdout test set...")
    y_pred = model.predict(X_test)
    xgb_metrics = calculate_metrics(y_test, y_pred)

    # Compute baseline comparison (Predicting previous hour lag_1)
    lag_1_idx = FEATURE_COLUMNS.index("lag_1")
    naive_predictions = X_test[:, lag_1_idx]
    baseline_metrics = compute_baseline_metrics(y_test, naive_predictions)

    logger.info(f"=== FORECASTING PERFORMANCE EVALUATION ===")
    logger.info(f"XGBoost  -> MAE: {xgb_metrics['mae']:.2f} kW | RMSE: {xgb_metrics['rmse']:.2f} kW | R2: {xgb_metrics['r2']:.4f} | MAPE: {xgb_metrics['mape_pct']:.2f}%")
    logger.info(f"Baseline -> MAE: {baseline_metrics['mae']:.2f} kW | RMSE: {baseline_metrics['rmse']:.2f} kW | R2: {baseline_metrics['r2']:.4f} | MAPE: {baseline_metrics['mape_pct']:.2f}%")

    # Feature Importance
    feature_importances = dict(zip(FEATURE_COLUMNS, [round(float(v), 4) for v in model.feature_importances_]))
    sorted_importance = dict(sorted(feature_importances.items(), key=lambda x: x[1], reverse=True))

    evaluation_report = {
        "model_type": "XGBoostRegressor",
        "dataset_records_used": len(df_raw),
        "train_samples": len(X_train),
        "test_samples": len(X_test),
        "metrics": xgb_metrics,
        "baseline_metrics": baseline_metrics,
        "feature_columns": FEATURE_COLUMNS,
        "feature_importances": sorted_importance,
        "training_params": {
            "n_estimators": n_estimators,
            "max_depth": max_depth,
            "learning_rate": learning_rate,
            "random_state": random_state,
        }
    }

    logger.info(f"Step 6: Saving model artifacts to {MODEL_PATH}...")
    artifact_payload = {
        "model": model,
        "feature_columns": FEATURE_COLUMNS,
        "target_column": TARGET_COLUMN,
        "metadata": evaluation_report,
    }
    joblib.dump(artifact_payload, MODEL_PATH)

    with open(METRICS_PATH, "w", encoding="utf-8") as f:
        json.dump(evaluation_report, f, indent=2)

    logger.info(f"Model saved successfully. Metrics written to {METRICS_PATH}.")
    return evaluation_report


if __name__ == "__main__":
    train_forecasting_model()
