"""
Data Download and Management Script for Energy Grid Demand Forecasting.

Dataset: PJM Hourly Energy Consumption (PJME Regional Transmission Zone)
Source: PJM Interconnection LLC via Kaggle Open Data / Academic Research Repository
License: Public Domain / Open Database License (ODbL)
Description: Hourly electricity power consumption (in Megawatts / scaled to kW for microgrid simulation)
covering multi-year time-series observations.
"""

import os
import sys
import urllib.request
import logging
from pathlib import Path

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("DatasetDownloader")

PRIMARY_URL = "https://raw.githubusercontent.com/archd3sai/Hourly-Energy-Consumption-Prediction/master/PJME_hourly.csv"
FALLBACK_URL = "https://raw.githubusercontent.com/poornachandra24/time_series_forecasting/master/PJME_hourly.csv"

RAW_DATA_DIR = Path(__file__).resolve().parent.parent / "data" / "raw"
TARGET_FILE = RAW_DATA_DIR / "PJME_hourly.csv"

def download_dataset():
    RAW_DATA_DIR.mkdir(parents=True, exist_ok=True)
    
    if TARGET_FILE.exists() and TARGET_FILE.stat().st_size > 10000:
        logger.info(f"Target dataset already exists at {TARGET_FILE} ({TARGET_FILE.stat().st_size:,} bytes). Skipping download.")
        return True

    logger.info(f"Attempting download from primary source: {PRIMARY_URL}")
    for url in [PRIMARY_URL, FALLBACK_URL]:
        try:
            req = urllib.request.Request(
                url, 
                headers={'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64)'}
            )
            with urllib.request.urlopen(req, timeout=30) as response, open(TARGET_FILE, 'wb') as out_file:
                chunk_size = 64 * 1024
                while True:
                    chunk = response.read(chunk_size)
                    if not chunk:
                        break
                    out_file.write(chunk)
            
            size = TARGET_FILE.stat().st_size
            logger.info(f"Successfully downloaded {size:,} bytes to {TARGET_FILE}")
            return True
        except Exception as e:
            logger.warning(f"Download failed from {url}: {e}")
            if TARGET_FILE.exists():
                TARGET_FILE.unlink(missing_ok=True)
    
    logger.error("Could not download real dataset from online mirrors. Check network connection.")
    return False

if __name__ == "__main__":
    success = download_dataset()
    sys.exit(0 if success else 1)
