"""
End-to-End System Integration Test.
Verifies the complete workflow:
Simulated Meter -> FastAPI Ingestion -> Anomaly Detection -> Grid Overload Warning -> PuLP Load Optimization -> Dashboard Aggregation.
"""

import pytest
from datetime import datetime, timezone
from fastapi.testclient import TestClient
from app.main import app
from simulator.smart_meter import generate_plausible_reading


@pytest.fixture(scope="module")
def client():
    return TestClient(app)


def test_complete_end_to_end_workflow(client):
    test_zone = "ZONE_INTEGRATION_01"
    now = datetime.now(timezone.utc)

    # 1. Simulator Generates Standard Reading
    meter_packet = generate_plausible_reading(now, base_mean_kw=310.0, inject_anomaly=False)
    payload_normal = {
        "zone_id": test_zone,
        "timestamp": now.isoformat(),
        "consumption_kw": meter_packet["consumption_kw"],
        "voltage_v": meter_packet["voltage_v"],
        "power_factor": meter_packet["power_factor"],
        "is_simulated": True,
    }

    # 2. Ingest via API
    res_ingest = client.post("/api/v1/energy/consumption", json=payload_normal)
    assert res_ingest.status_code == 201
    ingest_data = res_ingest.json()
    assert ingest_data["is_anomaly"] is False

    # 3. Simulator Generates Sudden Massive Spike (Simulated Anomaly)
    spike_packet = generate_plausible_reading(now, base_mean_kw=320.0, inject_anomaly=True)
    payload_spike = {
        "zone_id": test_zone,
        "timestamp": now.isoformat(),
        "consumption_kw": 890.0,
        "voltage_v": 228.0,
        "power_factor": 0.94,
        "is_simulated": True,
    }
    res_spike = client.post("/api/v1/energy/consumption", json=payload_spike)
    assert res_spike.status_code == 201
    spike_data = res_spike.json()
    assert spike_data["is_anomaly"] is True

    # 4. Verify Anomaly Was Recorded in Database
    res_anom = client.get(f"/api/v1/anomalies?zone_id={test_zone}")
    assert res_anom.status_code == 200
    anomalies = res_anom.json()
    assert len(anomalies) >= 1
    assert any(a["consumption_kw"] == 890.0 for a in anomalies)

    # 5. Grid Status Check: Overload Flag Triggered
    res_grid = client.get(f"/api/v1/grid/status?zone_id={test_zone}&capacity_override=600.0")
    assert res_grid.status_code == 200
    grid_data = res_grid.json()
    assert grid_data["overload_warning"] is True
    assert "CRITICAL" in grid_data["status"] or "OVERLOAD" in grid_data["status"]

    # 6. Run PuLP Load Optimization Decision-Support Engine
    res_opt = client.post("/api/v1/optimization/run", json={
        "zone_id": test_zone,
        "grid_capacity_kw": 850.0,
        "horizon_hours": 24,
    })
    assert res_opt.status_code == 200
    opt_data = res_opt.json()
    assert opt_data["is_feasible"] is True
    assert opt_data["peak_reduction_kw"] >= 0.0

    # 7. Dashboard Consolidated Summary Endpoint
    res_dash = client.get(f"/api/v1/dashboard/summary?zone_id={test_zone}")
    assert res_dash.status_code == 200
    dash_data = res_dash.json()
    assert dash_data["zone_id"] == test_zone
    assert dash_data["total_anomalies_detected"] >= 1
    assert dash_data["latest_reading"] is not None
    assert dash_data["latest_optimization"] is not None
