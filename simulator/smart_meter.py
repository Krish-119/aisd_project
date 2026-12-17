"""
Real-Time Smart Meter Simulator.
Generates realistic continuous electricity consumption readings and streams them
via HTTP POST to the FastAPI ingestion endpoint.

NOTE: All readings produced by this simulator are SIMULATED / SYNTHETIC.
They are NOT real smart-meter measurements and are NOT connected to a real grid.

Includes:
- Realistic diurnal consumption curves (morning dip, daytime office load, evening peak).
- Gaussian noise and voltage fluctuations.
- Controlled anomaly injection mode for testing alert systems.
- Graceful shutdown on Ctrl+C.
"""

import sys
import io
from pathlib import Path
import time
import math
import random
import argparse
from datetime import datetime, timezone
import httpx

# Force UTF-8 for stdout so Unicode characters never cause codec errors on Windows.
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
else:
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_API_URL = "http://127.0.0.1:8000/api/v1/energy/consumption"


def generate_plausible_reading(
    dt: datetime,
    base_mean_kw: float = 320.0,
    seed_offset: float = 0.0,
    inject_anomaly: bool = False
) -> dict:
    """
    Computes a realistic electricity consumption reading based on time-of-day dynamics.
    Values are purely synthetic and represent a simulated microgrid substation.
    """
    hour = dt.hour + (dt.minute / 60.0) + (dt.second / 3600.0)

    # Diurnal multi-harmonic wave:
    # - Low baseline at night (01:00 - 05:00) ~ 220 kW
    # - Morning ramp-up (07:00 - 10:00) ~ 340 kW
    # - Afternoon sustained demand ~ 360 kW
    # - Evening domestic peak (18:00 - 21:00) ~ 430 kW
    harmonic_1 = -math.cos((hour - 4.0) * (2 * math.pi / 24.0)) * 60.0
    harmonic_2 = math.sin((hour - 12.0) * (4 * math.pi / 24.0)) * 25.0
    evening_peak = 70.0 * math.exp(-((hour - 19.0) ** 2) / 4.0)

    # Random noise (standard deviation ~ 8 kW)
    noise = random.gauss(0.0, 8.0)

    consumption_kw = base_mean_kw + harmonic_1 + harmonic_2 + evening_peak + noise + seed_offset

    if inject_anomaly:
        # Inject severe sudden equipment fault / abnormal surge
        surge_multiplier = random.choice([2.4, 2.8, -0.65])
        if surge_multiplier > 0:
            consumption_kw = base_mean_kw * surge_multiplier
        else:
            consumption_kw = max(20.0, base_mean_kw * 0.25)

    # Voltage fluctuations (nominal 230V +/- 3V)
    voltage = round(random.gauss(230.0, 2.5), 1)

    # Power factor (nominal 0.95 to 0.98 inductive)
    power_factor = round(max(0.85, min(0.99, random.gauss(0.96, 0.02))), 2)

    return {
        "consumption_kw": round(max(15.0, consumption_kw), 2),
        "voltage_v": voltage,
        "power_factor": power_factor,
    }


def run_simulator(
    api_url: str = DEFAULT_API_URL,
    zone_id: str = "ZONE_EAST_01",
    interval: float = 2.0,
    max_readings: int = 0,
    anomaly_interval: int = 15,
    seed: int = 42,
    overload_interval: int = 0,
    overload_duration: int = 3,
    overload_kw: float = 700.0,
    overload_variation_kw: float = 40.0,
):
    """
    Continuously sends simulated readings to the ingestion API.
    All readings are flagged is_simulated=True in the database.
    """
    random.seed(seed)
    print("=" * 70)
    print("INTELLIGENT ENERGY GRID - SMART METER SIMULATOR (SIMULATED DATA)")
    print(f"Target Ingestion URL : {api_url}")
    print(f"Target Substation Zone: {zone_id}")
    print(f"Sending Interval     : {interval} seconds")
    if anomaly_interval > 0:
        print(f"Periodic Anomaly     : Every {anomaly_interval} readings")
    else:
        print("Anomalies            : Disabled")
    if overload_interval > 0:
        print(f"Simulated high load : {overload_kw} +/- {overload_variation_kw} kW for {overload_duration} readings every {overload_interval} readings")
    print("NOTE: All readings are SIMULATED. Not connected to a real grid.")
    print("=" * 70)

    client = httpx.Client(timeout=5.0)
    counter = 0
    current_overload_kw = overload_kw

    try:
        while True:
            counter += 1
            now = datetime.now(timezone.utc)

            # Check if this step should inject a deliberate test anomaly
            should_inject_anomaly = (anomaly_interval > 0 and counter % anomaly_interval == 0)

            reading_data = generate_plausible_reading(
                dt=now,
                base_mean_kw=320.0,
                inject_anomaly=should_inject_anomaly
            )
            if overload_interval > 0 and (counter - 1) % overload_interval >= overload_interval - overload_duration:
                if (counter - 1) % overload_interval == overload_interval - overload_duration:
                    current_overload_kw = round(overload_kw + random.uniform(-overload_variation_kw, overload_variation_kw), 2)
                reading_data["consumption_kw"] = current_overload_kw

            payload = {
                "zone_id": zone_id,
                "timestamp": now.isoformat(),
                "consumption_kw": reading_data["consumption_kw"],
                "voltage_v": reading_data["voltage_v"],
                "power_factor": reading_data["power_factor"],
                "is_simulated": True,
            }

            try:
                response = client.post(api_url, json=payload)
                if response.status_code == 201:
                    res_body = response.json()
                    is_anom = res_body.get("is_anomaly", False)
                    anom_flag = "[!! ANOMALY DETECTED !!]" if is_anom else "[OK - NORMAL]"
                    print(
                        f"[{now.strftime('%H:%M:%S')}] #{counter:04d} -> "
                        f"Load: {payload['consumption_kw']:6.1f} kW | "
                        f"V: {payload['voltage_v']} V | "
                        f"PF: {payload['power_factor']} | "
                        f"HTTP {response.status_code} {anom_flag}"
                    )
                else:
                    print(
                        f"[{now.strftime('%H:%M:%S')}] #{counter:04d} -> "
                        f"HTTP Error {response.status_code}: {response.text}"
                    )
            except httpx.ConnectError:
                print(
                    f"[{now.strftime('%H:%M:%S')}] #{counter:04d} -> "
                    f"[WARNING] API unreachable at {api_url}. "
                    f"Is FastAPI running? Retrying in {interval}s..."
                )
            except Exception as e:
                print(f"[{now.strftime('%H:%M:%S')}] #{counter:04d} -> Request failed: {e}")

            if max_readings > 0 and counter >= max_readings:
                print(f"Completed specified limit of {max_readings} readings. Exiting simulator.")
                break

            time.sleep(interval)

    except KeyboardInterrupt:
        print("\nSimulator stopped by user (Ctrl+C). Terminating gracefully.")
    finally:
        client.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Real-Time Smart Meter Simulator (Simulated Data)")
    parser.add_argument("--url", type=str, default=DEFAULT_API_URL, help="FastAPI endpoint URL")
    parser.add_argument("--zone", type=str, default="ZONE_EAST_01", help="Target Zone ID")
    parser.add_argument("--interval", type=float, default=2.0, help="Interval in seconds between readings")
    parser.add_argument("--limit", type=int, default=0, help="Stop after N readings (0 = infinite)")
    parser.add_argument("--anomaly-every", type=int, default=15, help="Inject anomaly every N readings (0 to disable)")
    parser.add_argument("--seed", type=int, default=42, help="Random seed for reproducible demonstration")
    parser.add_argument("--overload-every", type=int, default=0, help="Inject a guaranteed overload every N readings (0 disables)")
    parser.add_argument("--overload-duration", type=int, default=3, help="Number of consecutive overload readings")
    parser.add_argument("--overload-kw", type=float, default=700.0, help="Simulated overload reading in kW")
    parser.add_argument("--overload-variation-kw", type=float, default=40.0, help="Variation around overload-kw for each overload event")

    args = parser.parse_args()
    if args.overload_every < 0 or args.overload_duration < 1 or (args.overload_every and args.overload_duration > args.overload_every) or args.overload_kw <= 0 or args.overload_variation_kw < 0:
        parser.error("invalid overload settings")
    run_simulator(
        api_url=args.url,
        zone_id=args.zone,
        interval=args.interval,
        max_readings=args.limit,
        anomaly_interval=args.anomaly_every,
        seed=args.seed,
        overload_interval=args.overload_every,
        overload_duration=args.overload_duration,
        overload_kw=args.overload_kw,
        overload_variation_kw=args.overload_variation_kw,
    )
