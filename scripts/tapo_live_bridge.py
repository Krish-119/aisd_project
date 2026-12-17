"""Read two real Tapo P110 power sensors and send measured loads to the grid API.

Requires python-kasa and physical plugs. Never issues device control commands.
"""

import argparse
import asyncio
import json
import os
import sys
from datetime import datetime, timezone
from ipaddress import ip_address
from math import isfinite
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.database import Base, SessionLocal, engine
from app.models import LoadDevice, Zone


def validate_config(config):
    zone_id = config["zone_id"]
    budget_w = float(config["budget_w"])
    interval = float(config.get("poll_seconds", 2))
    plugs = config["plugs"]
    if not zone_id.startswith("LAB_") or len(zone_id) > 35 or not isfinite(budget_w) or budget_w <= 0:
        raise ValueError("Use a LAB_ zone and a positive finite demo budget in watts")
    if not isfinite(interval) or interval < 1 or len(plugs) < 2:
        raise ValueError("Use at least two plugs and a polling interval of at least one second")
    names = set()
    for plug in plugs:
        name = plug["name"]
        address = ip_address(plug["ip"])
        if address.version != 4 or not address.is_private:
            raise ValueError("Plug IPs must be private local IPv4 addresses")
        rated = float(plug["rated_power_w"])
        if name in names or len(name) > 100 or not isfinite(rated) or rated <= 0:
            raise ValueError("Plug names must be unique and rated power must be positive")
        names.add(name)
    return zone_id, budget_w, interval, plugs


def configure_lab_zone(zone_id, budget_w, plugs):
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        zone = db.get(Zone, zone_id)
        if zone is None:
            zone = Zone(id=zone_id, name="Measured-device lab demo", capacity_kw=budget_w / 1000)
            db.add(zone)
        else:
            zone.capacity_kw = budget_w / 1000
        for index, plug in enumerate(plugs):
            device_id = f"{zone_id}_PLUG_{index + 1}"
            child_zone = db.get(Zone, device_id)
            if child_zone is None:
                db.add(Zone(id=device_id, name=f"Measured outlet: {plug['name']}",
                            capacity_kw=max(float(plug["rated_power_w"]) * 2, 50) / 1000))
            device = db.query(LoadDevice).filter(LoadDevice.device_id == device_id).first()
            if device is None:
                device = LoadDevice(device_id=device_id, zone_id=zone_id)
                db.add(device)
            device.name = plug["name"]
            device.is_flexible = bool(plug["flexible"])
            device.power_kw = float(plug["rated_power_w"]) / 1000
            device.duration_hours = 1
            device.required_kwh = device.power_kw
            device.start_hour = 0
            device.deadline_hour = 24
            device.priority = 3
        db.commit()


async def read_power_w(device):
    await device.update()
    feature = device.features.get("current_consumption")
    if feature is None:
        raise RuntimeError("Plug does not expose a current power sensor")
    watts = float(feature.value)
    if not isfinite(watts) or watts < 0:
        raise ValueError("Plug reported invalid watts")
    return watts


async def run(config, api_url, username, password):
    from kasa import Credentials, Discover

    zone_id, budget_w, interval, plugs = validate_config(config)
    configure_lab_zone(zone_id, budget_w, plugs)
    credentials = Credentials(username, password)
    devices = []
    for plug in plugs:
        device = await Discover.discover_single(plug["ip"], credentials=credentials)
        if device is None:
            raise RuntimeError(f"Could not discover {plug['name']} at {plug['ip']}")
        devices.append(device)
    print(f"Reading {len(devices)} physical plugs for {zone_id}; demo budget {budget_w:g} W")
    async with httpx.AsyncClient(timeout=10) as client:
        while True:
            try:
                watts = await asyncio.gather(*(read_power_w(device) for device in devices))
                total_w = sum(watts)
                payload = {
                    "zone_id": zone_id,
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                    "consumption_kw": round(total_w / 1000, 6),
                    "is_simulated": False,
                }
                for index, power in enumerate(watts):
                    device_payload = dict(payload, zone_id=f"{zone_id}_PLUG_{index + 1}",
                                          consumption_kw=round(power / 1000, 6))
                    device_response = await client.post(api_url, json=device_payload)
                    device_response.raise_for_status()
                response = await client.post(api_url, json=payload)
                response.raise_for_status()
                parts = ", ".join(f"{plug['name']} {power:.1f} W" for plug, power in zip(plugs, watts))
                print(f"{parts}; total {total_w:.1f} W; API {response.status_code}")
            except Exception as exc:
                print(f"Measurement not sent: {exc}", file=sys.stderr)
            await asyncio.sleep(interval)


def main():
    parser = argparse.ArgumentParser(description="Read real Tapo P110 power readings into the lab grid zone")
    parser.add_argument("--config", required=True, type=Path)
    parser.add_argument("--api-url", default="http://127.0.0.1:8000/api/v1/energy/consumption")
    args = parser.parse_args()
    username = os.environ.get("TAPO_USERNAME")
    password = os.environ.get("TAPO_PASSWORD")
    if not username or not password:
        parser.error("Set TAPO_USERNAME and TAPO_PASSWORD environment variables")
    try:
        config = json.loads(args.config.read_text(encoding="utf-8"))
        asyncio.run(run(config, args.api_url, username, password))
    except KeyboardInterrupt:
        print("Stopped reading physical plugs")


if __name__ == "__main__":
    main()
