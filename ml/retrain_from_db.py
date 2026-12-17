"""Train and compare a candidate forecast model on recent hourly zone readings."""

import argparse
import copy
import json
import shutil
import sys
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import xgboost as xgb

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.database import SessionLocal
from app.repositories.energy_repository import EnergyRepository
from ml.forecasting import DEFAULT_MODEL_PATH, BoosterRegressor, DemandForecaster
from ml.preprocessing import FEATURE_COLUMNS, create_features


def mean_absolute_error(actual, predicted):
    return float(np.mean(np.abs(np.asarray(actual) - np.asarray(predicted))))


def validate_history(readings, minimum=720):
    if len(readings) < minimum:
        raise ValueError(f"Need at least {minimum} hourly readings; found {len(readings)}.")
    frame = pd.DataFrame({
        "datetime": [r.timestamp for r in readings],
        "consumption_kw": [r.consumption_kw for r in readings],
    }).sort_values("datetime").reset_index(drop=True)
    frame["datetime"] = pd.to_datetime(frame["datetime"], utc=True)
    if frame["datetime"].duplicated().any():
        raise ValueError("History contains duplicate timestamps.")
    gaps = frame["datetime"].diff().iloc[1:].dt.total_seconds()
    if not gaps.between(3300, 3900).all():
        raise ValueError("History must have one reading per hour, within five minutes.")
    if not (frame["consumption_kw"] > 0).all() or not np.isfinite(frame["consumption_kw"]).all():
        raise ValueError("History contains invalid demand values.")
    return frame


def compare_candidate(frame):
    features = create_features(frame)
    split = int(len(features) * 0.8)
    train, test = features.iloc[:split], features.iloc[split:]
    if len(test) < 24:
        raise ValueError("Holdout must contain at least 24 hours.")
    booster = xgb.train(
        {"max_depth": 6, "eta": 0.05, "subsample": 0.8,
         "colsample_bytree": 0.8, "seed": 42, "objective": "reg:squarederror"},
        xgb.DMatrix(train[FEATURE_COLUMNS].values, label=train["consumption_kw"].values),
        num_boost_round=150,
    )
    candidate = BoosterRegressor(booster)
    current_payload = joblib.load(DEFAULT_MODEL_PATH)
    current = current_payload["model"]
    target = test["consumption_kw"]
    current_mae = mean_absolute_error(target, current.predict(test[FEATURE_COLUMNS].values))
    candidate_mae = mean_absolute_error(target, candidate.predict(test[FEATURE_COLUMNS].values))
    current_service = DemandForecaster()
    candidate_service = copy.copy(current_service)
    candidate_service.model = candidate
    actual, old_rollout, new_rollout = [], [], []
    for start in range(len(frame) - 96, len(frame), 24):
        history = frame.iloc[start - 168:start]
        actual.extend(frame["consumption_kw"].iloc[start:start + 24].tolist())
        old_rollout.extend(p["predicted_demand_kw"] for p in current_service.forecast_next_hours(history))
        new_rollout.extend(p["predicted_demand_kw"] for p in candidate_service.forecast_next_hours(history))
    old_24h_mae = mean_absolute_error(actual, old_rollout)
    new_24h_mae = mean_absolute_error(actual, new_rollout)
    return candidate, {
        "train_hours": len(train), "test_hours": len(test),
        "current_one_step_mae_kw": round(float(current_mae), 3),
        "candidate_one_step_mae_kw": round(float(candidate_mae), 3),
        "current_24h_rollout_mae_kw": round(float(old_24h_mae), 3),
        "candidate_24h_rollout_mae_kw": round(float(new_24h_mae), 3),
        "candidate_improves": bool(candidate_mae < current_mae and new_24h_mae < old_24h_mae),
        "evaluation_limit": "Four non-overlapping 24-hour windows from the holdout period.",
    }


def main():
    parser = argparse.ArgumentParser(description="Evaluate a candidate forecast model for one zone")
    parser.add_argument("--zone", required=True)
    parser.add_argument("--hours", type=int, default=720)
    parser.add_argument("--promote", action="store_true", help="Explicitly replace the serving model if candidate wins")
    args = parser.parse_args()
    if args.hours < 720:
        parser.error("hours must be at least 720")
    with SessionLocal() as db:
        readings = EnergyRepository(db).get_recent_history(args.zone, limit=args.hours)
    frame = validate_history(readings)
    candidate, report = compare_candidate(frame)
    candidate_path = ROOT / "artifacts" / "candidate_forecaster.joblib"
    payload = {
        "model": candidate, "feature_columns": FEATURE_COLUMNS,
        "target_column": "consumption_kw", "metadata": {"comparison": report},
    }
    joblib.dump(payload, candidate_path)
    print(json.dumps(report, indent=2))
    print(f"Candidate saved: {candidate_path}")
    if args.promote:
        if not report["candidate_improves"]:
            raise SystemExit("Candidate did not improve both holdout metrics; model unchanged.")
        backup = ROOT / "artifacts" / "demand_forecaster.previous.joblib"
        shutil.copy2(DEFAULT_MODEL_PATH, backup)
        shutil.copy2(candidate_path, DEFAULT_MODEL_PATH)
        print("Candidate promoted. Restart the API to load it; previous model was backed up.")


if __name__ == "__main__":
    main()
