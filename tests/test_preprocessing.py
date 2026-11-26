"""
Unit tests for data preprocessing and feature engineering.
"""

import pytest
import pandas as pd
import numpy as np
from datetime import datetime, timedelta

from ml.preprocessing import (
    create_features,
    chronological_train_test_split,
    FEATURE_COLUMNS,
    TARGET_COLUMN,
)


@pytest.fixture
def synthetic_energy_df():
    """Generates 200 hours of synthetic hourly time-series."""
    start = datetime(2026, 1, 1, 0, 0, 0)
    timestamps = [start + timedelta(hours=i) for i in range(200)]
    consumption = [300.0 + 50.0 * np.sin(i * 2 * np.pi / 24.0) for i in range(200)]
    return pd.DataFrame({"datetime": timestamps, TARGET_COLUMN: consumption})


def test_create_features_structure(synthetic_energy_df):
    """Verifies that all required feature columns are created with correct types."""
    df_feat = create_features(synthetic_energy_df, is_training=True)
    for col in FEATURE_COLUMNS:
        assert col in df_feat.columns, f"Missing feature: {col}"

    assert len(df_feat) > 0
    assert not df_feat[FEATURE_COLUMNS].isna().any().any(), "Features contain unexpected NaNs"


def test_chronological_split_no_leakage(synthetic_energy_df):
    """Verifies strict chronological order: train max datetime < test min datetime."""
    df_feat = create_features(synthetic_energy_df, is_training=True)
    train_df, test_df = chronological_train_test_split(df_feat, test_ratio=0.2)

    assert len(train_df) > 0
    assert len(test_df) > 0
    assert train_df["datetime"].max() < test_df["datetime"].min(), "Data leakage: train time overlaps test time!"


def test_cyclical_encoding_bounds(synthetic_energy_df):
    """Verifies sine and cosine temporal features remain strictly bounded in [-1, 1]."""
    df_feat = create_features(synthetic_energy_df, is_training=False)
    for col in ["sin_hour", "cos_hour", "sin_month", "cos_month"]:
        assert df_feat[col].min() >= -1.0 - 1e-6
        assert df_feat[col].max() <= 1.0 + 1e-6
