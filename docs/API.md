# REST API Documentation: Intelligent Energy Grid

The backend provides a RESTful API built on FastAPI. When running locally, interactive OpenAPI documentation is accessible at:
* Swagger UI: `http://localhost:8000/docs`
* ReDoc: `http://localhost:8000/redoc`

---

## 1. System & Health Endpoints

### `GET /api/v1/health`
Checks API and database operational status.
* **Response `200 OK`**:
```json
{
  "status": "healthy",
  "environment": "development",
  "database": "connected",
  "timestamp": "2026-10-29T15:30:00Z"
}
```

---

## 2. Energy Consumption Endpoints

### `POST /api/v1/energy/consumption`
Ingests a single reading or a batch of meter readings from the simulator or IoT gateway.
* **Request Body**:
```json
{
  "zone_id": "ZONE_EAST_01",
  "timestamp": "2026-10-29T15:00:00Z",
  "consumption_kw": 342.5,
  "voltage_v": 230.1,
  "power_factor": 0.98,
  "is_simulated": true
}
```
* **Response `201 Created`**:
```json
{
  "id": 1042,
  "zone_id": "ZONE_EAST_01",
  "timestamp": "2026-10-29T15:00:00Z",
  "consumption_kw": 342.5,
  "is_anomaly": false,
  "anomaly_score": 0.12
}
```

### `GET /api/v1/energy/consumption`
Retrieves paginated historical consumption records.
* **Query Parameters**:
  * `zone_id` (optional, string): filter by zone.
  * `limit` (default: 100, max: 1000): number of records to return.
  * `offset` (default: 0): pagination offset.
* **Response `200 OK`**: List of consumption records.

### `GET /api/v1/energy/consumption/latest`
Retrieves the most recent reading for each zone or a specified zone.
* **Query Parameters**: `zone_id` (optional).
* **Response `200 OK`**: Most recent record details.

---

## 3. Demand Forecasting Endpoints

### `GET /api/v1/forecast/{zone_id}`
Returns the latest generated demand forecasts for the specified zone.
* **Query Parameters**: `horizon_hours` (default: 24).
* **Response `200 OK`**:
```json
{
  "zone_id": "ZONE_EAST_01",
  "model_version": "xgboost_v1.0",
  "forecasts": [
    {
      "timestamp": "2026-10-29T16:00:00Z",
      "predicted_demand_kw": 365.4,
      "lower_bound_kw": 345.0,
      "upper_bound_kw": 385.8
    }
  ]
}
```

### `POST /api/v1/forecast/run`
Triggers an on-demand forecasting pipeline execution based on recent historical readings.
* **Request Body**:
```json
{
  "zone_id": "ZONE_EAST_01",
  "horizon_hours": 24
}
```

---

## 4. Anomaly Detection Endpoints

### `GET /api/v1/anomalies`
Returns detected anomalies.
* **Query Parameters**: `zone_id` (optional), `limit` (default: 50).
* **Response `200 OK`**: List of flagged anomalous readings with severity scores and reasons.

### `POST /api/v1/anomalies/check`
Checks a reading against the selected zone's capacity. If it exceeds capacity, the response identifies a capacity-rule alert. Below capacity, the statistical anomaly model is used when available; otherwise the response states that the model is unavailable. This endpoint does not save a reading.
* **Request Body**: `{"consumption_kw": 820.0, "hour": 2, "day_of_week": 1}`
* **Response `200 OK`**: `{"is_anomaly": true, "anomaly_score": 0.88, "severity": "HIGH"}`

---

## 5. Grid Capacity & Status Endpoints

### `GET /api/v1/grid/status`
Returns real-time and predicted grid loading metrics.
* **Query Parameters**: `zone_id` (default: ZONE_EAST_01), `capacity_kw` (optional override).
* **Response `200 OK`**:
```json
{
  "zone_id": "ZONE_EAST_01",
  "grid_capacity_kw": 500.0,
  "current_load_kw": 342.5,
  "forecast_peak_kw": 535.2,
  "current_utilization_pct": 68.5,
  "forecast_utilization_pct": 107.0,
  "overload_warning": true,
  "potential_overload_kw": 35.2,
  "status": "WARNING_PREDICTED_OVERLOAD"
}
```

---

## 6. PuLP Optimization Endpoints

### `POST /api/v1/optimization/run`
Executes the PuLP Mixed-Integer Linear Program to reschedule flexible loads and shave peak demand.
* **Request Body**:
```json
{
  "zone_id": "ZONE_EAST_01",
  "horizon_hours": 24,
  "grid_capacity_kw": 500.0,
  "use_time_of_use_rates": true
}
```
* **Response `200 OK`**:
```json
{
  "status": "OPTIMAL",
  "is_feasible": true,
  "original_peak_kw": 535.2,
  "optimized_peak_kw": 468.0,
  "peak_reduction_kw": 67.2,
  "peak_reduction_pct": 12.56,
  "estimated_cost_savings_pct": 8.4,
  "scheduled_devices": [
    {
      "device_id": "EV_CHARGER_FLEET",
      "original_start_hour": 18,
      "optimized_start_hour": 23,
      "duration_hours": 4,
      "power_kw": 50.0
    }
  ]
}
```

### `GET /api/v1/optimization/results`
Returns recent optimization runs and historical performance metrics.

---

## 7. Dashboard Aggregation Endpoint

### `GET /api/v1/dashboard/summary`
Provides a consolidated payload powering the real-time front-end dashboard in a single round-trip.
