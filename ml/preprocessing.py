"""
Time-series preprocessing and feature engineering module for energy demand forecasting.
Guarantees NO data leakage: future values are never used in past calculations.
"""

from typing import Tuple, List, Dict, Any, Optional
import numpy as np
import pandas as pd
import logging

logger = logging.getLogger("ml.preprocessing")

FEATURE_COLUMNS = [
    "hour",
    "dayofweek",
    "month",
    "quarter",
    "is_weekend",
    "sin_hour",
    "cos_hour",
    "sin_month",
    "cos_month",
    "lag_1",
    "lag_2",
    "lag_24",
    "lag_168",
    "rolling_mean_6",
    "rolling_std_6",
    "rolling_mean_24",
    "rolling_std_24",
]

TARGET_COLUMN = "consumption_kw"


def create_features(
    df: pd.DataFrame,
    target_col: str = TARGET_COLUMN,
    is_training: bool = True
) -> pd.DataFrame:
    """
    Constructs temporal, cyclical, lag, and rolling statistics features.
    
    Args:
        df: Input DataFrame containing 'datetime' and target_col.
        target_col: Name of the electricity consumption column.
        is_training: If True, drops initial NaN rows caused by lag/rolling windows.
        
    Returns:
        DataFrame enriched with all engineered features.
    """
    df_feat = df.copy()

    if "datetime" not in df_feat.columns:
        raise ValueError("Input DataFrame must contain 'datetime' column.")

    df_feat["datetime"] = pd.to_datetime(df_feat["datetime"])
    df_feat = df_feat.sort_values(by="datetime").reset_index(drop=True)

    # 1. Calendar Features
    df_feat["hour"] = df_feat["datetime"].dt.hour
    df_feat["dayofweek"] = df_feat["datetime"].dt.dayofweek
    df_feat["month"] = df_feat["datetime"].dt.month
    df_feat["quarter"] = df_feat["datetime"].dt.quarter
    df_feat["is_weekend"] = (df_feat["dayofweek"] >= 5).astype(int)

    # 2. Cyclical Transforms (Hour and Month)
    # Allows machine learning models to capture continuity between 23:00 and 00:00, and Dec to Jan
    df_feat["sin_hour"] = np.sin(2 * np.pi * df_feat["hour"] / 24.0)
    df_feat["cos_hour"] = np.cos(2 * np.pi * df_feat["hour"] / 24.0)
    df_feat["sin_month"] = np.sin(2 * np.pi * df_feat["month"] / 12.0)
    df_feat["cos_month"] = np.cos(2 * np.pi * df_feat["month"] / 12.0)

    # 3. Lag Features (Historical Past Observations)
    if target_col in df_feat.columns:
        df_feat["lag_1"] = df_feat[target_col].shift(1)
        df_feat["lag_2"] = df_feat[target_col].shift(2)
        df_feat["lag_24"] = df_feat[target_col].shift(24)
        df_feat["lag_168"] = df_feat[target_col].shift(168)  # 1 week lag

        # 4. Rolling Window Features (strictly shifted by 1 to prevent data leakage)
        shifted_series = df_feat[target_col].shift(1)
        df_feat["rolling_mean_6"] = shifted_series.rolling(window=6, min_periods=1).mean()
        df_feat["rolling_std_6"] = shifted_series.rolling(window=6, min_periods=1).std().fillna(0.0)

        df_feat["rolling_mean_24"] = shifted_series.rolling(window=24, min_periods=1).mean()
        df_feat["rolling_std_24"] = shifted_series.rolling(window=24, min_periods=1).std().fillna(0.0)

    if is_training:
        # Drop rows with NaN from lag_168 (first 168 hours)
        initial_len = len(df_feat)
        df_feat = df_feat.dropna(subset=FEATURE_COLUMNS + ([target_col] if target_col in df_feat.columns else []))
        df_feat = df_feat.reset_index(drop=True)
        logger.debug(f"Dropped {initial_len - len(df_feat)} warm-up rows from lag/rolling window calculation.")

    return df_feat


def chronological_train_test_split(
    df: pd.DataFrame,
    test_ratio: float = 0.2
) -> Tuple[pd.DataFrame, pd.DataFrame]:
    """
    Performs strict chronological splitting (Train: earlier records, Test: later records).
    NEVER shuffles time-series data.
    """
    split_index = int(len(df) * (1.0 - test_ratio))
    train_df = df.iloc[:split_index].copy().reset_index(drop=True)
    test_df = df.iloc[split_index:].copy().reset_index(drop=True)
    logger.info(f"Chronological split completed: {len(train_df):,} train rows, {len(test_df):,} test rows.")
    return train_df, test_df
