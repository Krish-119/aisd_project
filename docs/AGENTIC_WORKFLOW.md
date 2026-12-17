# Agentic Grid Operations Workflow

## Purpose
The agent automates a bounded decision-support task: retrieve zone history, validate it, forecast 24 hours, propose a flexible-load schedule, verify constraints, and prepare a recommendation for human review. It does not send commands to meters, batteries, or other equipment.

## Architecture
`POST /api/v1/agent/recommendation` invokes `GridOperationsAgent` version 2.0. The workflow calls the SQLAlchemy repository, the existing XGBoost forecaster, and the PuLP optimizer. Each step records a compact trace and either proceeds or returns `blocked` with a reason. A verified result returns `awaiting_approval` and `approval_required: true`. A deterministic planner adds an `action_plan` with an outcome and operator next steps to every response.

| Step | Tool | Gate |
| --- | --- | --- |
| Retrieve | EnergyRepository | Zone and capacity available |
| Validate | Python checks | 168 readings, hourly spacing ±5 minutes, last reading at most 2 hours old, positive finite demand |
| Detect change | Demand-shift check | Compare the latest 24 hours with the same hours one day earlier; require broad, sustained movement |
| Forecast | DemandForecaster | Model ready; exactly 24 positive finite outputs |
| Capacity precheck | Python checks | If forecast baseline alone exceeds capacity, stop before optimization |
| Optimize | LoadOptimizer | Feasible result |
| Verify | Python checks | Capacity, device power, energy, and operating windows |
| Review | API response | Human approval required; no actuation endpoint |

## Version 2 decisions

| Situation | Outcome | Next step |
| --- | --- | --- |
| Missing, stale, or non-hourly readings | `invalid_history` | Obtain and validate 168 hourly readings |
| Forecast baseline above available capacity | `capacity_shortfall` | Review capacity and demand; optimizer is skipped because flexible devices cannot remove baseline load |
| No feasible or verified schedule | `no_feasible_schedule` or `invalid_schedule` | Review device constraints and optimizer output |
| Verified schedule with stable demand | `schedule_review` | Human reviews device inventory and assumptions; continue monitoring |
| Verified schedule with sustained demand change | `demand_shift_review` | Human reviews schedule and assesses newer measured data for model evaluation or retraining |

The planner does not retrain a model, claim extra capacity, approve a schedule, or dispatch loads. `actions[].requires_human` identifies steps that need an operator. The dashboard displays these actions below the recommendation. The `capacity_kw` and `forecast_peak_kw` fields appear on capacity shortfall responses.

## Continuous simulator and live overload response

The smart-meter simulator can send readings continuously. The dashboard refreshes every three seconds and, on a new `CRITICAL_CURRENT_OVERLOAD` reading, automatically calls `POST /api/v1/agent/live-overload`. This short workflow checks reading freshness (five minutes), compares current load with the zone capacity, calculates the minimum reduction, and lists configured flexible loads as **conditional candidates**. It works without 168 hourly readings. It does not know which loads are currently on, dispatch equipment, or claim the reduction is achievable. An operator must verify and approve an intervention. The existing `/recommendation` endpoint remains the separate 24-hour forecast and PuLP scheduling workflow.

For a repeatable live demo, start the API and run in another terminal:

```powershell
.\.venv\Scripts\python.exe simulator\smart_meter.py --zone ZONE_EAST_01 --interval 2 --anomaly-every 0 --overload-every 15 --overload-duration 3 --overload-kw 700
```

Every 15 readings, the simulator sends three consecutive high-load values near 700 kW, long enough for dashboard polling to show the overload and its agent recommendation. The value varies by up to 40 kW between overload events, so the required reduction and candidate selection can change. This is simulated demand. A capacity breach is recorded as a capacity-rule alert even if the statistical anomaly model is unavailable; the alert details identify that method. The seeded devices in `ZONE_EAST_01` are illustrative and must be checked before any operational use.

## Example
```powershell
Invoke-RestMethod -Uri http://127.0.0.1:8000/api/v1/agent/recommendation -Method Post -ContentType application/json -Body '{"zone_id":"ZONE_EAST_01"}'
```

The two-second simulator stream will return `blocked` because it is not hourly history. This is intentional. Seed or ingest 168 genuinely hourly observations for a forecast demonstration.

For an accelerated replay of recorded hourly values and a labelled changing-demand scenario, see [CHANGING_DEMAND_DEMO.md](CHANGING_DEMAND_DEMO.md).

## Safety and limitations
The workflow never executes a schedule. `awaiting_approval` means its internal checks passed, not that the plan is safe to apply to a real grid. The optimizer assumes its baseline forecast excludes the devices it schedules; confirm that assumption before interpreting peak or cost figures. Default devices are illustrative. The project's published forecast metrics evaluate one-step prediction, not the 24-hour rollout. The agent returns a warning for these limitations.

This implementation uses a custom tool-calling architecture with deterministic planning and verification. It needs no external LLM key. An LLM explanation can be added later, but must not override the code-level gates.

## Performance measurement
Record manual and agent-assisted time to prepare the same recommendation, successful workflow rate, blocked invalid plans, full 24-hour forecast error, and feasible peak reduction. The response includes `duration_ms` and a step trace. No improvement claim is made until these measurements are collected.

## Automation opportunities identified
| Manual process | Agent action | Current outcome |
| --- | --- | --- |
| Collect recent meter history | Retrieve zone readings and validate freshness/cadence | Implemented |
| Run forecast and load optimizer in sequence | Call both existing modules and carry output forward | Implemented |
| Check proposed device schedule | Verify capacity, power, energy, and windows | Implemented |
| Prepare an operator report | Return metrics, warnings, and step trace to the dashboard | Implemented |
| Apply a schedule to equipment | Requires a separate authenticated control integration and human authorization | Outside this prototype |

## Human review procedure
1. Select **Prepare recommendation** on the dashboard.
2. Read the status, proposed peak, warnings, and step trace.
3. If the result is `blocked`, resolve the stated data or model issue and rerun.
4. If the result is `awaiting_approval`, an operator reviews the schedule against the real device inventory and baseline assumptions. The application does not dispatch it. The dashboard therefore records no operational approval or physical action.

## Performance results
No end-to-end speedup or peak reduction is claimed yet. `duration_ms` measures a single agent run, and `peak_reduction_kw` is a modeled estimate when a feasible schedule exists. For the project report, run at least 20 comparable manual and assisted cases, record elapsed preparation time, block rate, approval outcomes, and actual versus forecast demand. Report median and range, along with the number of cases and hardware used.
