# Agentic Grid Operations Workflow

## Purpose
The agent automates a bounded decision-support task: retrieve zone history, validate it, forecast 24 hours, propose a flexible-load schedule, verify constraints, and prepare a recommendation for human review. It does not send commands to meters, batteries, or other equipment.

## Architecture
`POST /api/v1/agent/recommendation` invokes `GridOperationsAgent`. The workflow calls the SQLAlchemy repository, the existing XGBoost forecaster, and the PuLP optimizer in a fixed order. Each step records a compact trace and either proceeds or returns `blocked` with a reason. A verified result returns `awaiting_approval` and `approval_required: true`.

| Step | Tool | Gate |
| --- | --- | --- |
| Retrieve | EnergyRepository | Zone and capacity available |
| Validate | Python checks | 168 readings, hourly spacing ±5 minutes, last reading at most 2 hours old, positive finite demand |
| Forecast | DemandForecaster | Model ready; exactly 24 positive finite outputs |
| Optimize | LoadOptimizer | Feasible result |
| Verify | Python checks | Capacity, device power, energy, and operating windows |
| Review | API response | Human approval required; no actuation endpoint |

## Example
```powershell
Invoke-RestMethod -Uri http://127.0.0.1:8000/api/v1/agent/recommendation -Method Post -ContentType application/json -Body '{"zone_id":"ZONE_EAST_01"}'
```

The two-second simulator stream will return `blocked` because it is not hourly history. This is intentional. Seed or ingest 168 genuinely hourly observations for a forecast demonstration.

## Safety and limitations
The workflow never executes a schedule. `awaiting_approval` means its internal checks passed, not that the plan is safe to apply to a real grid. The optimizer assumes its baseline forecast excludes the devices it schedules; confirm that assumption before interpreting peak or cost figures. Default devices are illustrative. The project's published forecast metrics evaluate one-step prediction, not the 24-hour rollout. The agent returns a warning for these limitations.

This implementation uses a custom tool-calling architecture with deterministic planning and verification. It needs no external LLM key. An LLM explanation can be added later, but must not override the code-level gates.

## Performance measurement
Record manual and agent-assisted time to prepare the same recommendation, successful workflow rate, blocked invalid plans, full 24-hour forecast error, and feasible peak reduction. The response includes `duration_ms` and a step trace. No improvement claim is made until these measurements are collected.
