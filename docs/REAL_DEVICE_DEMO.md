# Real measured-device demonstration

## Purpose and equipment

Use **two TP-Link Tapo P110 energy-monitoring plugs** from the India product range: one measuring a desk lamp and one measuring a phone charger. The P110 measures current power in watts. Use the manufacturer app to set up each plug and verify that its live power reading changes when its attached device is used. The plugs and laptop must be reachable on the same local network. Check the exact plug and socket compatibility and load rating before purchase or use. Do not modify mains wiring.

This lab uses a configurable **software power budget** (for example, 15 W), not a claim about a transformer rating. It measures only the attached appliances, not a town or feeder. The phone's charging power is measured by its plug, not inferred from battery percentage.

## Configure the project

1. Install the optional integration dependencies in the existing Python 3.13 virtual environment:

   ```powershell
   .\.venv\Scripts\python.exe -m pip install -r requirements-hardware.txt
   ```

2. Copy `config/lab_devices.example.json` to `config/lab_devices.json`. Change the two `ip` values to the plugs' addresses on the local network. Keep `zone_id` as `LAB_REAL_01`. The example has a 15 W budget. After observing lamp-only and lamp-plus-charger readings, set the budget between those two measured totals for a repeatable demonstration. `rated_power_w` is an approximate device rating used only to prepare conditional balancing candidates; it is not treated as a live on/off measurement.

3. In the PowerShell window that will run the bridge, set Tapo account credentials for that process only. Do not add them to Git or the JSON config:

   ```powershell
   $env:TAPO_USERNAME = "your Tapo account email"
   $env:TAPO_PASSWORD = "your Tapo account password"
   ```

4. Start the FastAPI application in another window, then run:

   ```powershell
   .\.venv\Scripts\python.exe scripts\tapo_live_bridge.py --config config\lab_devices.json
   ```

The bridge reads the devices' `current_consumption` values, which python-kasa documents in watts. It rejects invalid readings and sends each device's measurement plus the combined load to the existing ingestion API, with `is_simulated=false`. If either device cannot be read, the bridge does not publish a new combined value. The dashboard marks the lab reading stale after ten seconds.

## Demonstrate

Open the dashboard at `http://127.0.0.1:8000`, enter `LAB_REAL_01` in the Zone field, and press Tab. The dashboard shows each device's measured watts, their combined load, the software power budget, and any capacity-rule alerts. Add the phone charger to cross the budget. The live agent calculates the excess and recommends reviewing the flexible charger. Manually stop or defer charging and show the next measured reading dropping below the budget. The application does not remotely switch the plug.

The lab zone hides the grid-scale PuLP chart and 24-hour forecast until a separate valid hourly dataset is available. The two-second physical readings demonstrate live measurement, alerts, and agent recommendations; they do not validate 24-hour forecasting. Keep the existing `ZONE_EAST_01` simulator as a separate grid-scale scenario.

## Boundaries

The device bridge and lab mode can be tested without physical hardware using unit and API tests. A claim of **real live measurements** requires the two plugs, their actual power readings, and a recorded demonstration. The software budget is intentionally small so a lamp and charger can cross it; it is not the plug's electrical safety limit. Candidate device power is a rating, so the operator still verifies current state before acting.
