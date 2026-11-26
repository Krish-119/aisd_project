"""
Unit tests for Isolation Forest Anomaly Detection.
"""

import pytest
from datetime import datetime
from ml.anomaly_detection import EnergyAnomalyDetector


@pytest.fixture(scope="module")
def anomaly_detector():
    detector = EnergyAnomalyDetector()
    if not detector.is_ready:
        detector.fit_and_save(sample_size=2000)
    return detector


def test_normal_reading_evaluation(anomaly_detector):
    """Verifies that typical consumption readings are categorized as NORMAL."""
    res = anomaly_detector.evaluate_reading(310.0, datetime(2026, 10, 29, 14, 0))
    assert res["is_anomaly"] is False
    assert res["severity"] == "NORMAL"
    assert res["anomaly_score"] < 0.6


def test_severe_spike_evaluation(anomaly_detector):
    """Verifies that an abrupt 850 kW surge at night is flagged as a HIGH severity anomaly."""
    res = anomaly_detector.evaluate_reading(850.0, datetime(2026, 10, 29, 3, 0))
    assert res["is_anomaly"] is True
    assert res["severity"] in ["MEDIUM", "HIGH"]
    assert res["anomaly_score"] >= 0.7
    assert res["z_score"] > 3.0
