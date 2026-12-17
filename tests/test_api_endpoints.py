"""
API contract and endpoint integration tests using FastAPI TestClient.
"""

import pytest
from fastapi.testclient import TestClient
from app.main import app


@pytest.fixture(scope="module")
def client():
    return TestClient(app)


def test_health_endpoint(client):
    """GET /api/v1/health returns 200 OK and database status."""
    res = client.get("/api/v1/health")
    assert res.status_code == 200
    data = res.json()
    assert data["status"] in ["healthy", "degraded"]
    assert "database" in data


def test_consumption_ingestion_and_retrieval(client):
    """POST /api/v1/energy/consumption accepts valid readings and GET retrieves them."""
    payload = {
        "zone_id": "ZONE_TEST_01",
        "consumption_kw": 345.5,
        "voltage_v": 231.2,
        "power_factor": 0.97,
        "is_simulated": True,
    }
    # Ingest
    res_post = client.post("/api/v1/energy/consumption", json=payload)
    assert res_post.status_code == 201
    created = res_post.json()
    assert created["consumption_kw"] == 345.5
    assert created["zone_id"] == "ZONE_TEST_01"

    # Retrieve latest
    res_get = client.get("/api/v1/energy/consumption/latest?zone_id=ZONE_TEST_01")
    assert res_get.status_code == 200
    latest = res_get.json()
    assert latest["consumption_kw"] == 345.5


def test_consumption_validation_rejects_negative_load(client):
    """Negative or zero power consumption must be rejected by Pydantic validation."""
    invalid_payload = {
        "zone_id": "ZONE_TEST_01",
        "consumption_kw": -50.0,
    }
    res = client.post("/api/v1/energy/consumption", json=invalid_payload)
    assert res.status_code == 422


def test_capacity_overload_is_recorded_even_without_statistical_model(client):
    zone = "ZONE_CAPACITY_ALERT_TEST"
    response = client.post("/api/v1/energy/consumption", json={
        "zone_id": zone, "consumption_kw": 700.0, "is_simulated": True,
    })
    assert response.status_code == 201
    assert response.json()["is_anomaly"] is True
    alerts = client.get(f"/api/v1/anomalies?zone_id={zone}").json()
    assert any(alert["consumption_kw"] == 700.0 for alert in alerts)


def test_grid_status_endpoint(client):
    """GET /api/v1/grid/status returns complete headroom analysis."""
    res = client.get("/api/v1/grid/status?zone_id=ZONE_EAST_01")
    assert res.status_code == 200
    data = res.json()
    assert "grid_capacity_kw" in data
    assert "current_load_kw" in data
    assert "status" in data


def test_anomaly_check_endpoint(client):
    """POST /api/v1/anomalies/check returns on-the-fly score."""
    payload = {"consumption_kw": 850.0}
    res = client.post("/api/v1/anomalies/check", json=payload)
    assert res.status_code == 200
    data = res.json()
    assert "is_anomaly" in data
    assert "anomaly_score" in data


def test_optimization_run_endpoint(client):
    """POST /api/v1/optimization/run triggers PuLP solver."""
    payload = {
        "zone_id": "ZONE_EAST_01",
        "grid_capacity_kw": 700.0,
        "horizon_hours": 24,
    }
    res = client.post("/api/v1/optimization/run", json=payload)
    assert res.status_code == 200
    data = res.json()
    assert data["is_feasible"] is True
    assert "optimized_peak_kw" in data
