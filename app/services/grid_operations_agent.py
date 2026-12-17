"""Bounded, auditable grid-operations agent. It recommends; it never dispatches loads."""
from datetime import datetime, timezone
from itertools import combinations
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

    def run_live_overload(self, zone_id: str) -> dict:
        """Triage a fresh overload reading without requiring hourly forecast history."""
        now = self._utc(self.clock())
        trace = []

        def response(status, reason, actions, **extra):
            return {
                "agent_version": "2.1", "status": status, "zone_id": zone_id,
                "reason": reason, "generated_at": now.isoformat(), "trace": trace,
                "approval_required": status == "awaiting_approval",
                "action_plan": {"outcome": "live_overload" if status == "awaiting_approval" else "live_check_blocked",
                                "actions": [{"action": action, "requires_human": True} for action in actions]},
                **extra,
            }

        try:
            zone = self.repo.get_or_create_zone(zone_id)
            reading = self.repo.get_latest_reading(zone_id)
            trace.append({"step": "retrieve_latest", "result": "reading found" if reading else "missing"})
            if reading is None:
                return response("blocked", "No meter reading is available.", ["Check the meter stream and retry."])
            age = (now - self._utc(reading.timestamp)).total_seconds()
            if age < -300 or age > 300 or not isfinite(reading.consumption_kw):
                return response("blocked", "Latest reading is stale or invalid.", ["Check meter time and data quality."])
            capacity = float(zone.capacity_kw)
            if not isfinite(capacity) or capacity <= 0:
                return response("blocked", "Zone capacity is invalid.", ["Verify the rated grid capacity."])
            load = float(reading.consumption_kw)
            show_power = (lambda kw: f"{kw * 1000:.1f} W") if capacity < 1 else (lambda kw: f"{kw:.2f} kW")
            trace.append({"step": "capacity_check", "result": f"{show_power(load)} vs {show_power(capacity)}"})
            if load <= capacity:
                return response("blocked", "Latest load does not exceed capacity.", ["Continue monitoring incoming readings."], current_load_kw=load, capacity_kw=capacity)

            reduction = round(load - capacity, 6)
            devices = [d for d in self.repo.get_zone_devices(zone_id) if d.is_flexible and isfinite(d.power_kw) and d.power_kw > 0]
            candidates = [{"name": d.name, "power_kw": round(d.power_kw, 6)} for d in devices]
            possible = round(sum(d["power_kw"] for d in candidates), 6)
            trace.append({"step": "identify_flexible_loads", "result": f"{len(candidates)} configured candidates"})
            actions = [f"Confirm the overload reading and reduce net demand by at least {show_power(reduction)}."]
            if candidates:
                if len(devices) <= 16:
                    options = (group for size in range(1, len(devices) + 1) for group in combinations(devices, size)
                               if sum(d.power_kw for d in group) >= reduction)
                    selected = min(options, key=lambda group: (sum(d.power_kw for d in group),
                                                                sum(5 - getattr(d, "priority", 3) for d in group)), default=())
                else:
                    selected = []
                    for device in sorted(devices, key=lambda d: (-getattr(d, "priority", 3), d.power_kw)):
                        selected.append(device)
                        if sum(d.power_kw for d in selected) >= reduction:
                            break
                if selected:
                    names = ", ".join(f"{d.name} ({show_power(d.power_kw)})" for d in selected)
                    actions.append(f"If running and safe to defer, review these candidates first: {names}. Their combined rated power meets the {show_power(reduction)} target on paper.")
                actions.append("Check which configured flexible loads are actually running, then defer or curtail eligible loads with operator approval. Their listed power is only a potential reduction.")
                if possible < reduction:
                    actions.append("Configured flexible load power is insufficient even if every candidate is running; arrange additional supply or other demand reduction.")
            else:
                actions.append("No verified flexible devices are configured for this zone. Identify controllable loads or arrange additional supply.")
            actions.append("Recheck the next meter reading after any approved intervention.")
            return response("awaiting_approval", "Live overload detected; operator action required.", actions,
                            current_load_kw=load, capacity_kw=capacity, required_reduction_kw=reduction,
                            candidate_flexible_loads=candidates, candidate_power_kw=possible,
                            warnings=["Configured devices may be illustrative. Candidate power does not prove a device is running or can be curtailed. No equipment command was sent."])
        except Exception:
            logger.exception("Live overload workflow failed for zone %s", zone_id)
            trace.append({"step": "error", "result": "workflow failure"})
            return response("blocked", "Live overload workflow failed; inspect server logs.", ["Investigate the workflow error."])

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
