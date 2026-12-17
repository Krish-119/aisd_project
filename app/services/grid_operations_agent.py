"""Bounded, auditable grid-operations agent. It recommends; it never dispatches loads."""
from datetime import datetime, timezone
from math import isfinite
import logging
from time import perf_counter

import pandas as pd

from app.repositories.energy_repository import EnergyRepository
from app.services.demand_shift import detect_demand_shift
from app.services.agent_action_plan import build_action_plan
from ml.forecasting import DemandForecaster
from optimization.load_optimizer import LoadOptimizer

logger = logging.getLogger(__name__)


class GridOperationsAgent:
    def __init__(self, repository: EnergyRepository, forecaster=None, optimizer=None, clock=None):
        self.repo = repository
        self.forecaster = forecaster or DemandForecaster()
        self.optimizer = optimizer or LoadOptimizer()
        self.clock = clock or (lambda: datetime.now(timezone.utc))

    def run(self, zone_id: str, capacity_override: float | None = None) -> dict:
        started = perf_counter()
        trace = []
        now = self._utc(self.clock())
        stage = "input_capacity"

        def finish(status, reason, **extra):
            plan = build_action_plan(status, stage, extra.get("demand_shift"), extra.get("device_source"))
            return {
                "agent_version": "2.0",
                "status": status,
                "zone_id": zone_id,
                "reason": reason,
                "generated_at": now.isoformat(),
                "duration_ms": round((perf_counter() - started) * 1000, 2),
                "trace": trace,
                "action_plan": plan,
                **extra,
            }

        try:
            zone = self.repo.get_or_create_zone(zone_id)
            capacity = capacity_override if capacity_override is not None else zone.capacity_kw
            if not isfinite(capacity) or capacity <= 0:
                return finish("blocked", "Grid capacity must be a positive finite number.")
            stage = "history"
            readings = self.repo.get_recent_history(zone_id, limit=168)
            trace.append({"step": "retrieve_history", "result": f"{len(readings)} readings"})
            if len(readings) != 168:
                return finish("blocked", "Need 168 hourly readings before forecasting.")
            times = [self._utc(r.timestamp) for r in readings]
            if any(t > now for t in times) or now - times[-1] > pd.Timedelta(hours=2):
                return finish("blocked", "Latest reading is stale or in the future.")
            if any(abs((b - a).total_seconds() - 3600) > 300 for a, b in zip(times, times[1:])):
                return finish("blocked", "Readings must be hourly, within five minutes per interval.")
            if any(not isfinite(r.consumption_kw) or r.consumption_kw <= 0 for r in readings):
                return finish("blocked", "History contains invalid demand values.")
            trace.append({"step": "validate_history", "result": "168 recent hourly readings"})
            demand_shift = detect_demand_shift(readings)
            trace.append({"step": "detect_demand_shift", "result": demand_shift["status"]})

            if not self.forecaster.is_ready:
                stage = "model"
                return finish("blocked", "Forecast model is unavailable.")
            stage = "forecast"
            history = pd.DataFrame({
                "datetime": [r.timestamp for r in readings],
                "consumption_kw": [r.consumption_kw for r in readings],
            })
            forecasts = self.forecaster.forecast_next_hours(history, horizon_hours=24)
            baseline = [float(f["predicted_demand_kw"]) for f in forecasts]
            if len(baseline) != 24 or any(not isfinite(v) or v <= 0 for v in baseline):
                return finish("blocked", "Forecast output failed validation.")
            trace.append({"step": "forecast", "result": "24 hourly demand estimates"})

            forecast_peak = max(baseline)
            if forecast_peak > capacity + 0.05:
                stage = "capacity"
                trace.append({"step": "capacity_precheck", "result": "forecast baseline exceeds capacity"})
                return finish(
                    "blocked", "Forecast demand exceeds grid capacity before flexible devices are scheduled.",
                    forecast=forecasts, demand_shift=demand_shift,
                    capacity_kw=capacity, forecast_peak_kw=forecast_peak,
                )

            stage = "optimization"
            devices_orm = self.repo.get_zone_devices(zone_id)
            if devices_orm:
                devices = [{
                    "id": d.device_id, "name": d.name, "is_flexible": d.is_flexible,
                    "power_kw": d.power_kw, "duration_hours": d.duration_hours,
                    "required_kwh": d.required_kwh, "start_hour": d.start_hour,
                    "deadline_hour": d.deadline_hour, "priority": d.priority,
                } for d in devices_orm]
                device_source = "configured"
            else:
                devices = self.optimizer.get_default_devices()
                device_source = "demo defaults"
            result = self.optimizer.optimize_schedule(
                baseline_forecast_kw=baseline, devices=devices, grid_capacity_kw=capacity
            )
            trace.append({"step": "optimize", "result": result["status"]})
            if not result.get("is_feasible"):
                return finish("blocked", result.get("message", "No feasible schedule."), forecast=forecasts, demand_shift=demand_shift)

            stage = "verification"
            schedules = result.get("device_schedules", {})
            curve = result.get("optimized_load_curve", [])
            if len(curve) != 24 or any(not isfinite(v) or v > capacity + 0.05 for v in curve):
                return finish("blocked", "Schedule exceeds capacity or has invalid values.", demand_shift=demand_shift)
            for device in devices:
                schedule = schedules.get(device["id"])
                if schedule is None or len(schedule) != 24:
                    return finish("blocked", "Device schedule is missing or incomplete.")
                if any(not isfinite(v) or v < -0.01 or v > device["power_kw"] + 0.01 for v in schedule):
                    return finish("blocked", "Device schedule violates power limits.")
                if device["is_flexible"]:
                    if abs(sum(schedule) - device["required_kwh"]) > 0.25:
                        return finish("blocked", "Device energy requirement is not met.")
                    if any(abs(v) > 0.01 for i, v in enumerate(schedule)
                           if i < device["start_hour"] or i >= device["deadline_hour"]):
                        return finish("blocked", "Device schedule violates its operating window.")
            if any(abs(curve[i] - baseline[i] - sum(schedules[d["id"]][i] for d in devices)) > 0.1 for i in range(24)):
                return finish("blocked", "Optimized curve does not match device schedules.")
            trace.append({"step": "verify", "result": "capacity, power, energy and windows passed"})
            warnings = [
                "Forecast accuracy reported by the project is for one-step prediction; this 24-hour rollout is not independently validated.",
                "Optimization assumes forecast demand excludes the scheduled devices. Confirm this before using peak or savings figures.",
            ]
            if device_source == "demo defaults":
                warnings.append("Device schedules use illustrative defaults, not verified physical devices.")
            if demand_shift["status"] in ("sustained_increase", "sustained_decrease"):
                warnings.append("Demand has changed across many hours. Collect and validate newer data before considering model retraining.")
            return finish(
                "awaiting_approval", "Recommendation verified; human review required.",
                forecast=forecasts, optimization=result, device_source=device_source,
                warnings=warnings, demand_shift=demand_shift, approval_required=True,
            )
        except Exception as exc:
            stage = "error"
            logger.exception("Grid operations workflow failed for zone %s", zone_id)
            trace.append({"step": "error", "result": type(exc).__name__})
            return finish("blocked", "Workflow failed; inspect server logs.")

    @staticmethod
    def _utc(value: datetime) -> datetime:
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)
