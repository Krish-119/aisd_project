"""
Database initialization and seeding script.
Creates all database tables and seeds default zones, devices, and baseline historical records.
"""

import sys
from pathlib import Path
from datetime import datetime, timedelta

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import logging
from app.database import engine, Base, SessionLocal
from app.models import Zone, LoadDevice, EnergyConsumption
from optimization.load_optimizer import LoadOptimizer
from ml.data_loader import load_historical_data

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("scripts.init_db")


def init_database():
    logger.info("Step 1: Creating database schema and tables...")
    Base.metadata.create_all(bind=engine)
    logger.info("Tables created successfully.")

    db = SessionLocal()
    try:
        # Step 2: Seed default Zone
        default_zone_id = "ZONE_EAST_01"
        zone = db.query(Zone).filter(Zone.id == default_zone_id).first()
        if not zone:
            logger.info(f"Seeding default electrical distribution zone: {default_zone_id}")
            zone = Zone(
                id=default_zone_id,
                name="Eastern Metro Grid Substation #4",
                capacity_kw=600.0,
                location="District Substation 4B, Sector 7",
            )
            db.add(zone)
            db.commit()

        # Step 3: Seed default Load Devices
        existing_devices = db.query(LoadDevice).filter(LoadDevice.zone_id == default_zone_id).count()
        if existing_devices == 0:
            logger.info("Seeding configurable load devices for PuLP optimization...")
            optimizer = LoadOptimizer()
            devices_data = optimizer.get_default_devices()
            for dev in devices_data:
                device_orm = LoadDevice(
                    device_id=dev["id"],
                    zone_id=default_zone_id,
                    name=dev["name"],
                    is_flexible=dev["is_flexible"],
                    power_kw=dev["power_kw"],
                    duration_hours=dev["duration_hours"],
                    required_kwh=dev["required_kwh"],
                    start_hour=dev["start_hour"],
                    deadline_hour=dev["deadline_hour"],
                    priority=dev["priority"],
                )
                db.add(device_orm)
            db.commit()
            logger.info(f"Seeded {len(devices_data)} load devices.")

        # Step 4: Seed Initial Historical Baseline Readings (Past 7 days) if empty
        readings_count = db.query(EnergyConsumption).filter(EnergyConsumption.zone_id == default_zone_id).count()
        if readings_count == 0:
            logger.info("Seeding past 168 hours (7 days) of baseline electricity readings from PJM dataset...")
            raw_df = load_historical_data()
            recent_subset = raw_df.iloc[-168:].copy().reset_index(drop=True)
            
            # Align timestamps ending right now
            now = datetime.utcnow().replace(minute=0, second=0, microsecond=0)
            start_time = now - timedelta(hours=168)
            
            for i, row in recent_subset.iterrows():
                reading_time = start_time + timedelta(hours=i)
                reading = EnergyConsumption(
                    zone_id=default_zone_id,
                    timestamp=reading_time,
                    consumption_kw=round(float(row["consumption_kw"]), 2),
                    voltage_v=230.0,
                    power_factor=0.96,
                    is_simulated=False,
                    is_anomaly=False,
                    anomaly_score=0.05,
                )
                db.add(reading)
            db.commit()
            logger.info("Seeded 168 baseline hourly records.")

        logger.info("Database initialization completed successfully.")
    except Exception as e:
        db.rollback()
        logger.error(f"Error during database initialization: {e}")
        raise
    finally:
        db.close()


if __name__ == "__main__":
    init_database()
