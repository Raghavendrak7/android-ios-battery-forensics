"""Generic USB device discovery and pymobiledevice3 wrappers."""

from __future__ import annotations

import json
import subprocess
import sys
from typing import Any

SENSITIVE_LOCKDOWN_KEYS = {
    "BasebandSerialNumber",
    "ChipSerialNo",
    "DeviceName",
    "DieID",
    "InternationalMobileEquipmentIdentity",
    "InternationalMobileEquipmentIdentity2",
    "InternationalMobileSubscriberIdentity",
    "IntegratedCircuitCardIdentity",
    "MLBSerialNumber",
    "PhoneNumber",
    "SerialNumber",
    "UniqueDeviceID",
    "WiFiAddress",
    "BluetoothAddress",
    "EthernetAddress",
    "WirelessBoardSerialNumber",
}


def run_pmd3(args: list[str], udid: str | None = None, timeout: int = 30) -> tuple[int, str, str]:
    """Execute a pymobiledevice3 CLI subcommand via the current Python interpreter."""
    cmd = [sys.executable, "-m", "pymobiledevice3"]
    cmd.extend(args)
    if udid:
        cmd.extend(["--udid", udid])
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    return proc.returncode, proc.stdout, proc.stderr


def discover_usb_devices() -> list[dict[str, Any]]:
    """Return all USB-connected iOS devices discovered via usbmux."""
    code, out, _ = run_pmd3(["usbmux", "list"])
    if code != 0 or not out.strip():
        return []
    devices = json.loads(out)
    return [d for d in devices if d.get("ConnectionType") == "USB"]


def resolve_udid(udid: str | None = None) -> str | None:
    """Resolve explicit UDID or auto-select the first USB-connected iPhone."""
    if udid:
        return udid
    usb_devices = discover_usb_devices()
    if not usb_devices:
        return None
    return usb_devices[0].get("Identifier") or usb_devices[0].get("UniqueDeviceID")


def get_battery_telemetry(udid: str | None = None) -> dict[str, Any]:
    """Query hardware battery and power telemetry from IORegistry."""
    code, out, err = run_pmd3(["diagnostics", "battery", "single"], udid=udid)
    if code != 0 or not out.strip():
        return {"error": "Failed to query battery telemetry", "stderr": err.strip()[:300]}
    try:
        data = json.loads(out)
    except json.JSONDecodeError as exc:
        return {"error": f"Invalid battery JSON: {exc}", "raw": out[:200], "stderr": err.strip()[:300]}

    batt_data = data.get("BatteryData", {})
    power_data = data.get("PowerTelemetryData", {})
    max_cap = batt_data.get("AppleRawMaxCapacity")
    design_cap = batt_data.get("DesignCapacity")
    health_pct = round((max_cap / design_cap) * 100, 1) if max_cap and design_cap else None

    return {
        "LevelPct": data.get("CurrentCapacity"),
        "RawCapacity_mAh": batt_data.get("AppleRawCurrentCapacity"),
        "MaxCapacity_mAh": max_cap,
        "DesignCapacity_mAh": design_cap,
        "HealthPct": health_pct,
        "CycleCount": data.get("CycleCount"),
        "Voltage_mV": data.get("Voltage"),
        "Amperage_mA": data.get("Amperage"),
        "Temperature_C": round(data.get("Temperature") / 100.0, 2) if data.get("Temperature") else None,
        "SystemLoad_mW": power_data.get("SystemLoad"),
        "EffectiveTotalLoad_mW": power_data.get("SystemEffectiveTotalLoad"),
        "IsCharging": data.get("ChargerData", {}).get("IsCharging"),
    }


def get_running_processes(udid: str | None = None) -> dict[str, Any]:
    """Query active process names via os_trace_relay, handling locked-screen disconnects."""
    code, out, err = run_pmd3(["processes", "ps"], udid=udid)
    if code != 0 or not out.strip():
        hint = "Device may be locked or os_trace_relay dropped the connection."
        return {"error": hint, "stderr": err.strip()[:300]}
    try:
        procs = json.loads(out)
    except json.JSONDecodeError as exc:
        return {"error": f"Invalid process JSON: {exc}", "stderr": err.strip()[:300]}

    proc_names = sorted({v.get("ProcessName") for v in procs.values() if v.get("ProcessName")})
    return {"total_running": len(proc_names), "all_processes": proc_names}


def redact_lockdown_data(data: Any) -> Any:
    """Recursively redact hardware identifiers (IMEI, UDID, serials) for safe sharing."""
    if isinstance(data, dict):
        return {
            k: ("<REDACTED>" if k in SENSITIVE_LOCKDOWN_KEYS else redact_lockdown_data(v))
            for k, v in data.items()
        }
    if isinstance(data, list):
        return [redact_lockdown_data(item) for item in data]
    return data
