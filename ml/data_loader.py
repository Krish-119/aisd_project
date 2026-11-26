"""
Data loader module for historical energy consumption datasets.
"""

from pathlib import Path
import logging
from typing import Optional, Union
import pandas as pd

logger = logging.getLogger("ml.data_loader")

DEFAULT_RAW_PATH = Path(__file__).resolve().parent.parent / "data" / "raw" / "PJME_hourly.csv"

def load_historical_data(
    filepath: Optional[Union[str, Path]] = None,
    target_col: str = "PJME_MW",
    datetime_col: str = "Datetime",
    scale_to_kw: bool = True,
    scale_factor: float = 0.01  # Scales regional MW (~30,000 MW) down to a representative microgrid feeder level (~300 kW)
) -> pd.DataFrame:
    """
    Loads, parses, validates, and sorts historical electricity consumption dataset.
    
    Args:
        filepath: Path to the raw CSV file.
        target_col: Expected column name for electricity demand.
        datetime_col: Expected column name for timestamps.
        scale_to_kw: If True, scales regional MW values to microgrid kW values.
        scale_factor: Multiplier to scale values (e.g., 0.01 converts 30,000 MW to 300 kW).
        
    Returns:
        pd.DataFrame with 'datetime' and 'consumption_kw' (or target_col) sorted chronologically.
    """
    path = Path(filepath) if filepath else DEFAULT_RAW_PATH
    if not path.exists():
        raise FileNotFoundError(f"Historical electricity data file not found at: {path}")

    logger.info(f"Loading electricity consumption dataset from: {path}")
    df = pd.read_csv(path)

    # 1. Column Validation
    if datetime_col not in df.columns:
        raise ValueError(f"Required datetime column '{datetime_col}' not found in {list(df.columns)}")
    if target_col not in df.columns:
        raise ValueError(f"Required target column '{target_col}' not found in {list(df.columns)}")

    # 2. Datetime Parsing & Monotonic Chronological Sorting
    df[datetime_col] = pd.to_datetime(df[datetime_col], errors="coerce")
    df = df.dropna(subset=[datetime_col])
    df = df.sort_values(by=datetime_col).reset_index(drop=True)

    # 3. Duplicate Timestamp Handling (e.g. Daylight Savings 1-hour overlap)
    initial_len = len(df)
    df = df.groupby(datetime_col, as_index=False)[target_col].mean()
    if len(df) < initial_len:
        logger.info(f"Averaged {initial_len - len(df)} duplicate timestamp entries.")

    # 4. Value Scaling and Normalization
    if scale_to_kw:
        df["consumption_kw"] = df[target_col] * scale_factor
    else:
        df["consumption_kw"] = df[target_col]

    df = df.rename(columns={datetime_col: "datetime"})
    df = df[["datetime", "consumption_kw"]].copy()

    # 5. Invalid Value Removal (e.g., negative or zero consumption)
    invalid_mask = df["consumption_kw"] <= 0
    if invalid_mask.any():
        logger.warning(f"Removing {invalid_mask.sum()} invalid zero/negative consumption records.")
        df = df[~invalid_mask].copy()

    logger.info(f"Loaded {len(df):,} valid chronological hourly records. Range: {df['datetime'].min()} to {df['datetime'].max()}")
    return df
