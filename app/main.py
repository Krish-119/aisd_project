"""
Main FastAPI Application Entry Point for Intelligent Energy Grid Management.
"""

from pathlib import Path
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
import logging

from app.config import settings
from app.routers import (
    health,
    consumption,
    forecasting,
    anomaly,
    renewable,
    grid,
    optimization,
    dashboard,
    agent,
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("app.main")

PROJECT_ROOT = Path(__file__).resolve().parent.parent
FRONTEND_DIR = PROJECT_ROOT / "frontend"

app = FastAPI(
    title="Intelligent Energy Grid Forecasting & Optimization API",
    description="College Capstone Decision-Support API for electricity demand forecasting, anomaly detection, and PuLP load optimization.",
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
)

# CORS Middleware for browser dashboards
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include API Routers under /api/v1
API_V1_PREFIX = "/api/v1"
app.include_router(health.router, prefix=API_V1_PREFIX)
app.include_router(consumption.router, prefix=API_V1_PREFIX)
app.include_router(forecasting.router, prefix=API_V1_PREFIX)
app.include_router(anomaly.router, prefix=API_V1_PREFIX)
app.include_router(renewable.router, prefix=API_V1_PREFIX)
app.include_router(grid.router, prefix=API_V1_PREFIX)
app.include_router(optimization.router, prefix=API_V1_PREFIX)
app.include_router(dashboard.router, prefix=API_V1_PREFIX)
app.include_router(agent.router, prefix=API_V1_PREFIX)

# Mount Static Files (CSS, JS, Assets)
if FRONTEND_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")


@app.get("/", include_in_schema=False)
def serve_dashboard():
    """Serves the main frontend dashboard HTML."""
    index_file = FRONTEND_DIR / "index.html"
    if index_file.exists():
        return FileResponse(str(index_file))
    return {
        "message": "Intelligent Energy Grid System API is running. Access Swagger at /docs",
        "version": "1.0.0",
        "status": "healthy"
    }


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "app.main:app",
        host=settings.HOST,
        port=settings.PORT,
        reload=settings.DEBUG,
    )
