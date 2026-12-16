# Changing Demand Demonstration

This demonstration replays recorded PJM hourly demand through the existing meter API. The replay maps historical hours onto recent timestamps and delivers them rapidly. A sustained multiplier or one-hour spike is a **simulated scenario**, not a measured change in the PJM dataset. The replay sets `is_simulated=true` for every delivered reading.

## Run

From the project root, install requirements, initialize the database, and start the API:

```powershell
python -m pip install -r requirements.txt
python scripts/init_db.py
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

In a second terminal, replay a dedicated zone. Each delivered reading represents one hour, even though delivery is accelerated:

```powershell
python simulator/replay.py --zone ZONE_REPLAY_01 --hours 192 --interval 0.1 --change-at 168 --change-factor 1.15
```

Open the dashboard, enter `ZONE_REPLAY_01` in the agent's Zone field, and select **Prepare recommendation**. The agent compares the latest 24 hourly readings against the same hours on the previous day, forecasts demand, checks capacity, and proposes a schedule if feasible. A one-hour spike can be demonstrated with `--spike-at 180` in a fresh zone.

The demo zone defaults to 600 kW. If the load and required devices cannot fit within that limit, `blocked` is the correct answer. For a *separate capacity-upgrade scenario*, enter 750 in the dashboard capacity field and run again. This override is hypothetical; it must not be presented as an actual equipment change.

## Model update

A sustained shift is a reason to collect and evaluate new data, not to retrain on one abnormal hour. The candidate training command requires at least 720 consecutive hourly readings:

```powershell
python ml/retrain_from_db.py --zone ZONE_REPLAY_01 --hours 720
```

It compares the existing and candidate models on later holdout data using both one-step error and four 24-hour rollout windows. The candidate is saved separately. After reviewing the results, `--promote` replaces the serving model only if both metrics improve and keeps a backup. Restart the API after promotion. For an extended simulation, replay at least 720 hours and place the sustained change early enough to collect substantial post-change history. Use a fresh zone for each scenario to avoid duplicate timestamps.

## What to report

Show the source and timestamps of readings, the change point, demand-shift result, capacity status, proposed peak, and whether a schedule was feasible. Compare the same scenario before and after load scheduling. Cost and peak reductions are model estimates, and the forecast baseline may already include flexible-device consumption; confirm that separation before making savings claims. This application does not actuate real equipment.
