"""Measured-device bridge validation without requiring physical plugs."""

import asyncio
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.database import Base
from app.models import EnergyConsumption, LoadDevice, Zone
from app.routers.dashboard import get_dashboard_summary
from app.services.grid_service import GridCapacityService
from scripts.tapo_live_bridge import read_power_w, validate_config


def test_lab_budget_keeps_watt_precision():
    status = GridCapacityService().evaluate_grid_status(
        current_load_kw=0.029, forecast_peak_kw=0.029, grid_capacity_kw=0.015, zone_id="LAB_REAL_01"
    )
    assert status["status"] == "CRITICAL_CURRENT_OVERLOAD"
    assert status["current_load_kw"] == 0.029
    assert "14.0 W" in status["message"]


def test_bridge_reads_measured_watts_and_rejects_invalid_data():
    class Device:
        features = {"current_consumption": SimpleNamespace(value=12.4)}

        async def update(self):
            pass

    device = Device()
    assert asyncio.run(read_power_w(device)) == 12.4
    device.features["current_consumption"].value = -1
    with pytest.raises(ValueError):
        asyncio.run(read_power_w(device))


def test_bridge_requires_two_valid_plugs():
    config = {"zone_id": "LAB_REAL_01", "budget_w": 15, "plugs": [
        {"name": "Lamp", "ip": "192.168.1.101", "rated_power_w": 10, "flexible": False},
        {"name": "Charger", "ip": "192.168.1.102", "rated_power_w": 25, "flexible": True},
    ]}
    assert validate_config(config)[1] == 15
    config["plugs"][1]["ip"] = "not-an-ip"
    with pytest.raises(ValueError):
        validate_config(config)


def test_lab_dashboard_shows_measured_device_and_aggregate_load():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    now = datetime.now(timezone.utc)
    with Session(engine) as db:
        db.add_all([
            Zone(id="LAB_TEST", name="Lab", capacity_kw=0.015),
            Zone(id="LAB_TEST_PLUG_1", name="Lamp", capacity_kw=0.05),
            LoadDevice(device_id="LAB_TEST_PLUG_1", zone_id="LAB_TEST", name="Lamp",
                       is_flexible=False, power_kw=0.01, duration_hours=1,
                       required_kwh=0.01, start_hour=0, deadline_hour=24, priority=3),
        ])
        db.commit()
        db.add_all([
            EnergyConsumption(zone_id="LAB_TEST", timestamp=now, consumption_kw=0.029, is_simulated=False),
            EnergyConsumption(zone_id="LAB_TEST_PLUG_1", timestamp=now, consumption_kw=0.009, is_simulated=False),
        ])
        db.commit()
        result = get_dashboard_summary(zone_id="LAB_TEST", db=db)
    assert result.grid_status.status == "CRITICAL_CURRENT_OVERLOAD"
    assert result.grid_status.renewable_generation_kw == 0
    assert result.latest_optimization is None
    assert result.device_readings[0].power_w == 9.0
    assert result.device_readings[0].is_simulated is False
