# System Architecture: Intelligent Energy Grid Demand Forecasting and Load Optimization System

## 1. High-Level Architectural Diagram

```mermaid
flowchart TB
    subgraph Data Sources
        RAW_CSV["Historical PJM Load Dataset\n(data/raw/PJME_hourly.csv)"]
        SIM_METERS["Real-Time Smart Meter Simulator\n(simulator/smart_meter.py)"]
    end

    subgraph FastAPI Application Layer
        INGEST["Ingestion Router\nPOST /api/v1/energy/consumption"]
        FORECAST_ROUTER["Forecasting Router\nGET /api/v1/forecast/{zone_id}"]
        ANOMALY_ROUTER["Anomaly Router\nGET /api/v1/anomalies"]
        GRID_ROUTER["Grid Analysis Router\nGET /api/v1/grid/status"]
        OPTIM_ROUTER["Optimization Router\nPOST /api/v1/optimization/run"]
        DASH_ROUTER["Dashboard Router\nGET /api/v1/dashboard/summary"]
    end

    subgraph Service & Machine Learning Layer
        SVC_INGEST["Ingestion Service & Pipeline"]
        SVC_FORECAST["Demand Forecaster (XGBoost Regressor)"]
        SVC_ANOMALY["Anomaly Detector (Isolation Forest)"]
        SVC_RENEWABLE["Renewable Energy Estimator"]
        SVC_GRID["Grid Capacity & Overload Analyzer"]
        SVC_OPTIM["PuLP Constrained Load Scheduler"]
    end

    subgraph Storage Layer
        DB_REPO["Repository Pattern (SQLAlchemy 2.x)"]
        DB[("PostgreSQL Database\n(with SQLite Dev Fallback)")]
        MODELS_DIR["Trained Models & Scalers\n(artifacts/)"]
    end

    subgraph Frontend User Interface
        UI["Web Dashboard (Bootstrap 5 + Plotly.js)"]
    end

    RAW_CSV -->|Batch Train| SVC_FORECAST
    RAW_CSV -->|Batch Train| SVC_ANOMALY
    SIM_METERS -->|HTTP Stream| INGEST

    INGEST --> SVC_INGEST
    SVC_INGEST --> DB_REPO
    SVC_INGEST --> SVC_ANOMALY
    
    FORECAST_ROUTER --> SVC_FORECAST
    ANOMALY_ROUTER --> SVC_ANOMALY
    GRID_ROUTER --> SVC_GRID
    OPTIM_ROUTER --> SVC_OPTIM
    DASH_ROUTER --> DB_REPO

    SVC_FORECAST <--> MODELS_DIR
    SVC_ANOMALY <--> MODELS_DIR
    
    SVC_GRID --> SVC_FORECAST
    SVC_GRID --> SVC_RENEWABLE
    SVC_OPTIM --> SVC_GRID
    
    DB_REPO <--> DB
    UI <-->|REST / JSON| FastAPI Application Layer
```

## 2. Layered Architecture Principles
The backend strictly adheres to a 4-tier clean architecture:
1. **Routers (`app/routers/`)**:
   * Pure HTTP transport layer.
   * Parses inputs, enforces Pydantic schemas, and returns standardized status codes.
2. **Services (`app/services/` & `ml/`, `optimization/`)**:
   * Contains pure business logic, ML inference, mathematical optimization, and grid calculations.
   * Completely decoupled from HTTP frameworks for effortless unit testing.
3. **Repositories (`app/repositories/`)**:
   * Mediates data operations between the database and business services.
   * Decouples raw SQL queries and ORM operations from business logic.
4. **Database Models (`app/models/`)**:
   * SQLAlchemy 2.0 declarative models specifying tables, data types, constraints, and relationships.

## 3. Data Flow Overview
1. **Simulated Ingestion**:
   * `simulator/smart_meter.py` generates periodic readings (e.g., every 2 seconds) and dispatches HTTP POST requests to `/api/v1/energy/consumption`.
2. **Persist & Analyze**:
   * Reading is stored in `energy_consumption` table.
   * Reading is passed to the real-time inference engine.
   * If consumption exceeds statistical anomaly thresholds, `anomalies` record is automatically populated.
3. **Forecasting**:
   * The trained XGBoost model evaluates the most recent historical windows to project future 24-hour demand.
4. **Grid Capacity Check**:
   * Grid status service compares forecast peaks with configured transformer/feeder capacity.
   * Computes remaining margin or excess overload (kW).
5. **Load Optimization**:
   * Administrator or automatic trigger runs PuLP Mixed-Integer Linear Program.
   * Flexible devices (EVs, batteries, HVAC, water heaters) are scheduled away from peak hours into valley/solar hours.
   * Schedule results, peak shaving percentage, and cost reduction are stored and returned to the dashboard.
