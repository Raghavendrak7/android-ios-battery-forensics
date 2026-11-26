"""Process flagging, audit comparison, and .ips microstackshot parsing."""

from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any

DEFAULT_WATCH_RULES: dict[str, list[str]] = {
    "AI/Neural Engine": [
        "inference",
        "model",
        "intelligence",
        "photoanalysisd",
        "mediaanalysisd",
        "generative",
        "anecompiler",
        "alchemist",
    ],
    "Search/Indexing Loops": [
        "spotlightknowledged",
        "searchd",
        "backgroundshortcutrunner",
        "siriactionsd",
        "mtlassetupgraderd",
    ],
    "Proximity/Network Sharing": [
        "hotspot",
        "sharingd",
        "rapportd",
        "airdrop",
        "captiveagent",
    ],
}


def flag_processes(
    proc_names: list[str],
    rules: dict[str, list[str]] | None = None,
) -> list[dict[str, Any]]:
    """Flag running processes matching known high-overhead or watched daemon patterns."""
    active_rules = rules or DEFAULT_WATCH_RULES
    flagged: list[dict[str, Any]] = []
    for name in proc_names:
        lower = name.lower()
        reasons = [
            category
            for category, keywords in active_rules.items()
            if any(kw in lower for kw in keywords)
        ]
        if reasons:
            flagged.append({"process": name, "reasons": reasons})
    return flagged


def parse_audit_timestamp(ts: str) -> datetime | None:
    """Parse YYYYMMDD_HHMMSS audit timestamps."""
    try:
        return datetime.strptime(ts, "%Y%m%d_%H%M%S")
    except ValueError:
        return None


def compare_audits(before: dict[str, Any], after: dict[str, Any]) -> dict[str, Any]:
    """Compute battery drain rates and process deltas between two audit snapshots."""
    b_batt = before.get("battery", {})
    a_batt = after.get("battery", {})

    t_before = parse_audit_timestamp(before.get("timestamp", ""))
    t_after = parse_audit_timestamp(after.get("timestamp", ""))
    elapsed_hours = (
        round((t_after - t_before).total_seconds() / 3600.0, 2)
        if t_before and t_after and t_after > t_before
        else None
    )

    pct_before = b_batt.get("LevelPct")
    pct_after = a_batt.get("LevelPct")
    mah_before = b_batt.get("RawCapacity_mAh")
    mah_after = a_batt.get("RawCapacity_mAh")

    pct_delta = (pct_after - pct_before) if (pct_before is not None and pct_after is not None) else None
    mah_delta = (mah_after - mah_before) if (mah_before is not None and mah_after is not None) else None

    drain_pct_hr = (
        round((-pct_delta) / elapsed_hours, 2)
        if (pct_delta is not None and elapsed_hours)
        else None
    )
    drain_mah_hr = (
        round((-mah_delta) / elapsed_hours, 1)
        if (mah_delta is not None and elapsed_hours)
        else None
    )

    b_procs = set(before.get("processes", {}).get("all_processes", []))
    a_procs = set(after.get("processes", {}).get("all_processes", []))

    b_flagged = {p["process"] for p in before.get("processes", {}).get("flagged_drainers", [])}
    a_flagged = {p["process"] for p in after.get("processes", {}).get("flagged_drainers", [])}

    return {
        "elapsed_hours": elapsed_hours,
        "battery": {
            "before_pct": pct_before,
            "after_pct": pct_after,
            "delta_pct": pct_delta,
            "before_mAh": mah_before,
            "after_mAh": mah_after,
            "delta_mAh": mah_delta,
            "drain_pct_per_hour": drain_pct_hr,
            "drain_mAh_per_hour": drain_mah_hr,
            "before_temp_C": b_batt.get("Temperature_C"),
            "after_temp_C": a_batt.get("Temperature_C"),
        },
        "processes": {
            "before_total": len(b_procs),
            "after_total": len(a_procs),
            "started": sorted(a_procs - b_procs),
            "stopped": sorted(b_procs - a_procs),
            "flagged_started": sorted(a_flagged - b_flagged),
            "flagged_stopped": sorted(b_flagged - a_flagged),
        },
    }


def parse_ips_resource_log(path: Path) -> dict[str, Any]:
    """Parse an iOS .ips resource log (diskwrites_resource / cpu_resource) for root causes."""
    text = path.read_text(encoding="utf-8", errors="ignore")
    lines = text.splitlines()
    header_meta: dict[str, Any] = {}
    if lines and lines[0].lstrip().startswith("{"):
        try:
            header_meta = json.loads(lines[0])
        except json.JSONDecodeError:
            header_meta = {}

    def _first_match(pattern: str) -> str | None:
        m = re.search(pattern, text, re.MULTILINE)
        return m.group(1).strip() if m else None

    coalition_samples: list[dict[str, Any]] = []
    current_proc: str | None = None
    for line in lines:
        if line.startswith("Powerstats for:"):
            current_proc = line.split(":", 1)[1].strip()
        elif current_proc and line.startswith("Resource Coalition:"):
            m = re.search(r"(\d+)\s+samples\s+\"([^\"]+)\"", line)
            if m:
                coalition_samples.append({
                    "process": current_proc,
                    "bundle_id": m.group(2),
                    "samples": int(m.group(1)),
                })
            current_proc = None

    coalition_samples.sort(key=lambda item: item["samples"], reverse=True)

    return {
        "file": path.name,
        "app_name": header_meta.get("app_name") or _first_match(r"^Command:\s+(.+)$"),
        "timestamp": header_meta.get("timestamp") or _first_match(r"^Date/Time:\s+(.+)$"),
        "os_version": header_meta.get("os_version") or _first_match(r"^OS Version:\s+(.+)$"),
        "event": _first_match(r"^Event:\s+(.+)$"),
        "writes": _first_match(r"^Writes:\s+(.+)$"),
        "duration": _first_match(r"^Duration:\s+(.+)$"),
        "low_power_mode": _first_match(r"^Low Power Mode:\s+(.+)$"),
        "advisory_levels": _first_match(r"^Advisory levels:\s+(.+)$"),
        "on_behalf_of": _first_match(r"^On Behalf Of:\s+(.+)$"),
        "models_loaded": re.findall(r"^Model:\s+(.+)$", text, re.MULTILINE),
        "top_powerstats": coalition_samples[:10],
    }


def extract_powerstats_block(path: Path, process_query: str) -> list[dict[str, Any]]:
    """Extract detailed Powerstats blocks (Start/End time, Energy, Primary state) for a process."""
    lines = path.read_text(encoding="utf-8", errors="ignore").splitlines()
    query_lower = process_query.lower()
    blocks: list[dict[str, Any]] = []
    i = 0
    while i < len(lines):
        if lines[i].startswith("Powerstats for:") and query_lower in lines[i].lower():
            block_lines: list[str] = [lines[i]]
            j = i + 1
            while j < len(lines) and not lines[j].startswith("Powerstats for:"):
                block_lines.append(lines[j])
                if len(block_lines) >= 35:
                    break
                j += 1
            block_text = "\n".join(block_lines)

            def _field(label: str) -> str | None:
                m = re.search(rf"^{re.escape(label)}:\s+(.+)$", block_text, re.MULTILINE)
                return m.group(1).strip() if m else None

            blocks.append({
                "process": lines[i].split(":", 1)[1].strip(),
                "bundle_id": _field("Identifier"),
                "start_time": _field("Start time"),
                "end_time": _field("End time"),
                "num_samples": _field("Num samples"),
                "energy": _field("Energy"),
                "primary_state": _field("Primary state"),
                "power_source": _field("Power Source"),
                "on_behalf_of": _field("On Behalf Of"),
            })
            i = j
        else:
            i += 1
    return blocks
