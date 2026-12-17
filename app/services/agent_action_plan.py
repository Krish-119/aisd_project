"""Deterministic next-step planning for grid recommendation outcomes."""


def build_action_plan(status, stage, demand_shift=None, device_source=None):
    """Return operator actions without granting the agent control of equipment."""
    if status == "blocked":
        blocked_actions = {
            "capacity": ("capacity_shortfall", "Review forecast demand and available grid capacity; arrange additional supply or reduce demand before scheduling."),
            "history": ("invalid_history", "Collect and validate 168 recent hourly meter readings, then rerun the agent."),
            "model": ("model_unavailable", "Restore or validate the forecasting model, then rerun the agent."),
            "forecast": ("invalid_forecast", "Inspect forecast outputs and model inputs before retrying."),
            "optimization": ("no_feasible_schedule", "Review capacity, device inventory, and operating windows before retrying."),
            "verification": ("invalid_schedule", "Inspect the optimizer result and device constraints before retrying."),
            "error": ("workflow_error", "Inspect server logs and retry after resolving the failure."),
        }
        outcome, action = blocked_actions.get(stage, ("invalid_capacity", "Verify the zone capacity and retry."))
        return {"outcome": outcome, "actions": [{"action": action, "requires_human": True}]}

    actions = [{
        "action": "Review the proposed schedule, actual device inventory, and forecast assumptions before any operational use.",
        "requires_human": True,
    }]
    if device_source == "demo defaults":
        actions.append({"action": "Replace illustrative devices with verified zone devices.", "requires_human": True})
    shifted = demand_shift and demand_shift.get("status") in ("sustained_increase", "sustained_decrease")
    if shifted:
        actions.append({
            "action": "Collect newer measured demand, evaluate forecast error, and consider retraining only after validation.",
            "requires_human": True,
        })
    else:
        actions.append({"action": "Continue monitoring hourly readings for a sustained demand change.", "requires_human": False})
    return {"outcome": "demand_shift_review" if shifted else "schedule_review", "actions": actions}
