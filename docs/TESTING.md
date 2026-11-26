# Testing & Verification Guide: Intelligent Energy Grid

This project emphasizes test-driven reliability across all functional components: data ingestion, preprocessing, ML model inference, optimization solvers, REST API contracts, and end-to-end integration.

## 1. Test Suite Structure
The automated test suite is located in `tests/`:

* `tests/test_preprocessing.py`:
  * Validates datetime indexing and monotonic chronological sorting.
  * Asserts proper calculation of cyclic features (sin/cos of hour).
  * Verifies lag and rolling features avoid lookahead data leakage.
  * Tests handling of missing, duplicated, and zero/negative power readings.
* `tests/test_forecasting.py`:
  * Tests XGBoost demand training pipeline on sample chronological data.
  * Tests model serialization and deserialization via Joblib.
  * Asserts forecast horizon length and output shape.
  * Validates evaluation metric calculations (MAE, RMSE, R²).
* `tests/test_anomaly_detection.py`:
  * Tests Isolation Forest feature fitting.
  * Verifies that synthetic standard readings produce non-anomalous scores.
  * Verifies that extreme load surges or off-peak anomalies produce flags.
* `tests/test_grid_analysis.py`:
  * Tests safe grid margin calculations (Demand < Capacity).
  * Tests warning triggering on threshold approaches.
  * Tests overload amount calculations when Demand > Capacity.
* `tests/test_load_optimizer.py`:
  * Tests PuLP optimization model with a known feasible scheduling problem.
  * Confirms critical fixed loads remain unchanged.
  * Asserts that flexible loads are shifted within their allowed start-deadline windows.
  * Confirms that total scheduled energy per device equals required energy.
  * Tests behavior when total power demand exceeds capacity (infeasible case).
* `tests/test_api_endpoints.py`:
  * Uses FastAPI TestClient and HTTPX.
  * Tests `/health` endpoint.
  * Tests ingestion validation: valid vs invalid payload structure.
  * Tests retrieval of latest readings and summary endpoints.
* `tests/test_integration.py`:
  * Tests end-to-end workflow: simulator packet generation -> API ingestion -> DB persistence -> anomaly detection -> grid overload warning -> optimization.

## 2. Running the Test Suite on Windows PowerShell

### Running All Tests
```powershell
# Activate local project environment
Set-Location "C:\Users\janag\.gemini\antigravity\scratch\energy-grid-optimization"
.\.venv\Scripts\Activate.ps1

# Run full pytest suite with concise tracebacks
pytest -v
```

### Running Specific Test Modules
```powershell
# Run only ML and forecasting tests
pytest tests/test_forecasting.py -v

# Run only optimization tests
pytest tests/test_load_optimizer.py -v

# Run only API endpoint tests
pytest tests/test_api_endpoints.py -v
```

## 3. Continuous Quality Checks
All tests must execute without errors, warnings must be explicit and explained, and zero synthetic shortcuts should be taken when testing core algorithms.
