"""
Anomaly Detection module using Pure-Python Isolation Forest.
Identifies suspicious consumption surges, unexpected equipment loads, or unusual off-peak activity.

Uses a custom pure-Python Isolation Forest implementation (ml/isolation_forest_pure.py)
that requires only NumPy — no scikit-learn compiled DLLs needed. This avoids
Windows WDAC (Application Control) policy issues that block sklearn .pyd files.
"""

import sys
from pathlib import Path
from typing import Dict, Any, Optional
from datetime import datetime, timezone
import joblib
import numpy as np
import pandas as pd
import logging

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from ml.isolation_forest_pure import PureIsolationForest
from ml.data_loader import load_historical_data

logger = logging.getLogger("ml.anomaly_detection")

ARTIFACTS_DIR = PROJECT_ROOT / "artifacts"
ANOMALY_MODEL_PATH = ARTIFACTS_DIR / "anomaly_detector.joblib"


class EnergyAnomalyDetector:
    """
    Unsupervised Anomaly Detector using a pure-Python Isolation Forest.
    No scikit-learn dependency required.
    """
    def __init__(self, model_path: Optional[Path] = None):
        self.model_path = model_path or ANOMALY_MODEL_PATH
        self.model: Optional[PureIsolationForest] = None
        self.hourly_means: Dict[int, float] = {}
        self.hourly_stds: Dict[int, float] = {}
        self._load_model()

    def _load_model(self):
        if not self.model_path.exists():
            logger.info("Anomaly detector model artifact not found. Needs training.")
            return

        try:
            payload = joblib.load(self.model_path)
            model = payload.get("model")
            # Accept both our PureIsolationForest and sklearn's IsolationForest
            if model is not None:
                self.model = model
                self.hourly_means = payload.get("hourly_means", {})
                self.hourly_stds = payload.get("hourly_stds", {})
                logger.info(f"Loaded anomaly detector model from {self.model_path}")
            else:
                logger.warning("Artifact loaded but no model found inside.")
        except Exception as e:
            logger.warning(f"Could not load anomaly detector artifact: {e}. Will retrain.")
            self.model = None

    @property
    def is_ready(self) -> bool:
        return self.model is not None

    def fit_and_save(
        self,
        sample_size: int = 40000,
        contamination: float = 0.015,
        random_state: int = 42
    ) -> Dict[str, Any]:
        """
        Fits the Pure Isolation Forest model on historical representative data.
        """
        ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)
        logger.info("Loading representative historical data for Anomaly Detector...")
        df = load_historical_data()

        if len(df) > sample_size:
            df = df.iloc[-sample_size:].reset_index(drop=True)

        df["datetime"] = pd.to_datetime(df["datetime"])
        df["hour"] = df["datetime"].dt.hour
        df["dayofweek"] = df["datetime"].dt.dayofweek
        df["is_weekend"] = (df["dayofweek"] >= 5).astype(int)

        # Compute empirical hourly baselines
        hourly_stats = df.groupby("hour")["consumption_kw"].agg(["mean", "std"]).to_dict("index")
        self.hourly_means = {h: stats["mean"] for h, stats in hourly_stats.items()}
        self.hourly_stds = {h: max(1.0, stats["std"]) for h, stats in hourly_stats.items()}

        # Feature matrix for Isolation Forest
        df["hourly_mean"] = df["hour"].map(self.hourly_means)
        df["hourly_std"] = df["hour"].map(self.hourly_stds)
        df["z_score"] = (df["consumption_kw"] - df["hourly_mean"]) / df["hourly_std"]

        X = df[["consumption_kw", "hour", "is_weekend", "z_score"]].values

        logger.info(f"Training Pure Isolation Forest with contamination={contamination} on {len(X):,} points...")
        self.model = PureIsolationForest(
            n_estimators=100,
            contamination=contamination,
            random_state=random_state,
        )
        self.model.fit(X)

        # Inspect detected anomaly counts on training data
        preds = self.model.predict(X)
        anomaly_count = int(np.sum(preds == -1))
        logger.info(f"Anomaly Detector trained. Identified {anomaly_count:,} anomalous points ({anomaly_count/len(X)*100:.2f}%).")

        payload = {
            "model": self.model,
            "hourly_means": self.hourly_means,
            "hourly_stds": self.hourly_stds,
            "contamination": contamination,
            "train_samples": len(X),
            "anomaly_count": anomaly_count,
            "implementation": "PureIsolationForest (pure Python + NumPy)",
        }
        joblib.dump(payload, self.model_path)
        logger.info(f"Saved anomaly detector model to {self.model_path}")

        return {
            "status": "trained",
            "samples": len(X),
            "contamination": contamination,
            "anomalies_flagged": anomaly_count,
        }

    def train_from_dataset(self):
        """Convenience method — calls fit_and_save with defaults."""
        return self.fit_and_save()

    def evaluate_reading(
        self,
        consumption_kw: float,
        timestamp: Optional[datetime] = None
    ) -> Dict[str, Any]:
        """
        Evaluates a single reading for abnormal consumption patterns.

        Returns:
            Dict: {
                "is_anomaly": bool,
                "anomaly_score": float (0.0 to 1.0, where higher is more anomalous),
                "severity": "NORMAL" | "LOW" | "MEDIUM" | "HIGH",
                "expected_mean_kw": float,
                "z_score": float,
                "details": str
            }
        """
        if not self.is_ready:
            raise RuntimeError("Anomaly detection model is not trained/loaded.")

        dt = timestamp or datetime.now(timezone.utc)
        hour = dt.hour
        is_weekend = 1 if dt.weekday() >= 5 else 0

        mean_kw = self.hourly_means.get(hour, 320.0)
        std_kw = self.hourly_stds.get(hour, 45.0)
        z_score = (consumption_kw - mean_kw) / std_kw

        feature_vector = np.array([[consumption_kw, hour, is_weekend, z_score]])

        # Isolation Forest raw score (lower = more anomalous; < 0 is anomaly)
        raw_score = float(self.model.decision_function(feature_vector)[0])
        pred = int(self.model.predict(feature_vector)[0])
        is_anomaly = bool(pred == -1 or abs(z_score) >= 3.5)

        # Normalize score into a friendly 0.0 (perfectly normal) to 1.0 (extreme anomaly)
        # decision_function typically ranges from about -0.3 to +0.2
        normalized_score = max(0.0, min(1.0, round((0.2 - raw_score) / 0.5, 3)))
        if abs(z_score) >= 3.5:
            normalized_score = max(normalized_score, 0.85)

        # Determine severity
        if not is_anomaly and normalized_score < 0.4:
            severity = "NORMAL"
        elif normalized_score < 0.6:
            severity = "LOW"
        elif normalized_score < 0.8:
            severity = "MEDIUM"
        else:
            severity = "HIGH"

        reason = "Normal consumption"
        if is_anomaly:
            if z_score > 3.0:
                reason = f"Severe demand surge: {consumption_kw:.1f} kW is {z_score:.1f} standard deviations above normal ({mean_kw:.1f} kW) for hour {hour:02d}:00."
            elif z_score < -3.0:
                reason = f"Abnormal consumption drop: {consumption_kw:.1f} kW is {abs(z_score):.1f} standard deviations below normal for hour {hour:02d}:00."
            else:
                reason = f"Unusual off-pattern activity detected by Isolation Forest (score: {normalized_score})."

        return {
            "is_anomaly": is_anomaly,
            "anomaly_score": normalized_score,
            "severity": severity,
            "expected_mean_kw": round(mean_kw, 2),
            "z_score": round(z_score, 2),
            "details": reason,
        }


if __name__ == "__main__":
    detector = EnergyAnomalyDetector()
    if not detector.is_ready:
        print("Training anomaly detector from dataset...")
        result = detector.fit_and_save()
        print(f"Training result: {result}")

    # Test sample readings
    test_normal = detector.evaluate_reading(310.0, datetime(2026, 10, 29, 14, 0))
    test_spike = detector.evaluate_reading(780.0, datetime(2026, 10, 29, 3, 0))
    print("\n--- SAMPLE NORMAL TEST ---")
    print(test_normal)
    print("\n--- SAMPLE ANOMALY SPIKE TEST ---")
    print(test_spike)
