"""Unified CLI for iOS USB battery & process forensics."""

from __future__ import annotations

import argparse
import json
import re
import time
from pathlib import Path

from .analyzer import compare_audits, extract_powerstats_block, flag_processes, parse_ips_resource_log
from .device import (
    get_battery_telemetry,
    get_running_processes,
    redact_lockdown_data,
    resolve_udid,
    run_pmd3,
)
from .profile import build_ai_restriction_profile, write_mobileconfig


def cmd_audit(args: argparse.Namespace) -> int:
    udid = resolve_udid(args.udid)
    if not udid:
        print("[!] No USB-connected iOS device detected. Connect and unlock your device.")
        return 1

    print(f"[*] Target device UDID: {udid[:8]}...")
    batt = get_battery_telemetry(udid=udid)
    if "error" in batt:
        print(f"[!] Battery query failed: {batt['error']}")
        if batt.get("stderr"):
            print(f"    Details: {batt['stderr']}")
        return 1

    print(
        f" -> Battery: {batt['LevelPct']}% ({batt['RawCapacity_mAh']}/{batt['MaxCapacity_mAh']} mAh)"
        f" | Health: {batt['HealthPct']}% ({batt['CycleCount']} cycles)"
    )
    print(
        f" -> Temp: {batt['Temperature_C']} C | Load: {batt['SystemLoad_mW']} mW"
        f" | State: {'Charging' if batt['IsCharging'] == 1 else 'Discharging'}"
    )

    procs = get_running_processes(udid=udid)
    if "error" in procs:
        print(f"[!] Process query skipped: {procs['error']}")
    else:
        flagged = flag_processes(procs["all_processes"])
        procs["flagged_drainers"] = flagged
        print(f" -> Running processes: {procs['total_running']} | Flagged: {len(flagged)}")
        for item in flagged:
            print(f"    - {item['process']:<35} : {', '.join(item['reasons'])}")

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    ts = time.strftime("%Y%m%d_%H%M%S")
    out_file = out_dir / f"audit_{ts}.json"
    out_file.write_text(
        json.dumps({"timestamp": ts, "battery": batt, "processes": procs}, indent=2),
        encoding="utf-8",
    )
    print(f"[*] Saved audit: {out_file}")
    return 0


def cmd_compare(args: argparse.Namespace) -> int:
    before = json.loads(Path(args.before).read_text(encoding="utf-8"))
    after = json.loads(Path(args.after).read_text(encoding="utf-8"))
    diff = compare_audits(before, after)
    print(json.dumps(diff, indent=2))
    return 0


def cmd_logs_list(args: argparse.Namespace) -> int:
    udid = resolve_udid(args.udid)
    if not udid:
        print("[!] No USB-connected iOS device detected.")
        return 1
    if not args.no_flush:
        run_pmd3(["crash", "flush"], udid=udid, timeout=20)
    code, out, err = run_pmd3(["crash", "ls"], udid=udid, timeout=30)
    if code != 0:
        print(err.strip())
        return code
    lines = [line.strip() for line in out.splitlines() if line.strip()]
    if args.match:
        pattern = re.compile(args.match)
        lines = [line for line in lines if pattern.search(line)]
    print(f"[*] Matching crash/resource logs ({len(lines)}):")
    for line in lines:
        print(f"  {line}")
    return 0


def cmd_logs_inspect_app(args: argparse.Namespace) -> int:
    target = Path(args.ips_file)
    if not target.is_file():
        print(f"[!] File not found: {target}")
        return 1
    blocks = extract_powerstats_block(target, args.process)
    print(json.dumps(blocks, indent=2))
    return 0


def cmd_logs_pull(args: argparse.Namespace) -> int:
    udid = resolve_udid(args.udid)
    if not udid:
        print("[!] No USB-connected iOS device detected.")
        return 1
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    run_pmd3(["crash", "flush"], udid=udid, timeout=20)
    pmd_args = ["crash", "pull"]
    if args.match:
        pmd_args.extend(["--match", args.match])
    pmd_args.append(str(out_dir))
    code, out, err = run_pmd3(pmd_args, udid=udid, timeout=120)
    if out:
        print(out.strip())
    if code != 0 and err:
        print(err.strip())
    return code


def cmd_logs_analyze(args: argparse.Namespace) -> int:
    target = Path(args.path)
    files = [target] if target.is_file() else sorted(target.glob("*.ips"))
    if not files:
        print(f"[!] No .ips files found at {target}")
        return 1
    results = [parse_ips_resource_log(f) for f in files]
    print(json.dumps(results, indent=2))
    return 0


def cmd_profile_generate(args: argparse.Namespace) -> int:
    profile = build_ai_restriction_profile(identifier_prefix=args.prefix)
    written = write_mobileconfig(profile, Path(args.out))
    print(f"[*] Generated profile: {written}")
    return 0


def cmd_profile_install(args: argparse.Namespace) -> int:
    udid = resolve_udid(args.udid)
    if not udid:
        print("[!] No USB-connected iOS device detected.")
        return 1
    code, out, err = run_pmd3(["profile", "install", args.file], udid=udid, timeout=30)
    if out:
        print(out.strip())
    if err:
        print(err.strip())
    return code


def cmd_profile_status(args: argparse.Namespace) -> int:
    udid = resolve_udid(args.udid)
    if not udid:
        print("[!] No USB-connected iOS device detected.")
        return 1
    code, out, err = run_pmd3(["profile", "list"], udid=udid, timeout=30)
    if out:
        print(out.strip())
    if err:
        print(err.strip())
    return code


DEFAULT_LOCKDOWN_DOMAINS = [
    "com.apple.international",
    "com.apple.mobile.battery",
    "com.apple.mobile.wireless_lockdown",
    "com.apple.mobile.software_behavior",
    "com.apple.Accessibility",
    "com.apple.disk_usage",
]


def cmd_snapshot(args: argparse.Namespace) -> int:
    udid = resolve_udid(args.udid)
    if not udid:
        print("[!] No USB-connected iOS device detected.")
        return 1
    code, out, err = run_pmd3(["lockdown", "get"], udid=udid, timeout=30)
    if code != 0 or not out.strip():
        print(f"[!] Lockdown snapshot failed: {err.strip()}")
        return 1
    payload: dict = {"global": json.loads(out)}
    if args.domains:
        domains_data: dict = {}
        for domain in DEFAULT_LOCKDOWN_DOMAINS:
            d_code, d_out, _ = run_pmd3(["lockdown", "get", "--domain", domain], udid=udid, timeout=15)
            if d_code == 0 and d_out.strip():
                try:
                    domains_data[domain] = json.loads(d_out)
                except json.JSONDecodeError:
                    domains_data[domain] = d_out.strip()
        payload["domains"] = domains_data
    if args.redact:
        payload = redact_lockdown_data(payload)
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    ts = time.strftime("%Y%m%d_%H%M%S")
    out_file = out_dir / f"lockdown_snapshot_{ts}.json"
    out_file.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(f"[*] Saved lockdown snapshot ({len(payload['global'])} global keys): {out_file}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ios-battery-forensics",
        description="Generic USB telemetry, process auditing, and .ips forensics for iOS.",
    )
    parser.add_argument("--udid", help="Optional target device UDID (auto-detects USB device if omitted)")
    sub = parser.add_subparsers(dest="command", required=True)

    p_audit = sub.add_parser("audit", help="Capture live battery telemetry and active process audit")
    p_audit.add_argument("--out-dir", default="audits", help="Output directory for JSON audit reports")
    p_audit.set_defaults(func=cmd_audit)

    p_cmp = sub.add_parser("compare", help="Compare two audit JSON files")
    p_cmp.add_argument("before", help="Path to earlier audit JSON")
    p_cmp.add_argument("after", help="Path to later audit JSON")
    p_cmp.set_defaults(func=cmd_compare)

    p_logs = sub.add_parser("logs", help="List, pull, and analyze .ips resource/crash logs")
    logs_sub = p_logs.add_subparsers(dest="logs_command", required=True)

    p_llist = logs_sub.add_parser("list", help="Flush and list .ips logs on device")
    p_llist.add_argument("--match", help="Optional regex filter (e.g. 2026-11-26)")
    p_llist.add_argument("--no-flush", action="store_true", help="Skip crash flush before listing")
    p_llist.set_defaults(func=cmd_logs_list)

    p_pull = logs_sub.add_parser("pull", help="Flush and pull .ips logs matching a regex")
    p_pull.add_argument("--match", default=r"\.(diskwrites|cpu)_resource", help="Regex filter on basename")
    p_pull.add_argument("--out-dir", default="crashes", help="Output directory")
    p_pull.set_defaults(func=cmd_logs_pull)

    p_ana = logs_sub.add_parser("analyze", help="Parse .ips resource logs for writes and Powerstats")
    p_ana.add_argument("path", help="Path to a .ips file or directory of .ips files")
    p_ana.set_defaults(func=cmd_logs_analyze)

    p_insp = logs_sub.add_parser("inspect-app", help="Extract detailed Powerstats for one process in a .ips file")
    p_insp.add_argument("ips_file", help="Path to a .ips file")
    p_insp.add_argument("process", help="Process name substring to inspect (e.g. searchd)")
    p_insp.set_defaults(func=cmd_logs_inspect_app)

    p_prof = sub.add_parser("profile", help="Generate, install, or verify restriction profiles")
    prof_sub = p_prof.add_subparsers(dest="profile_command", required=True)

    p_pgen = prof_sub.add_parser("generate", help="Generate a .mobileconfig AI/ML restriction profile")
    p_pgen.add_argument("--prefix", default="com.example.ios-battery-forensics", help="Reverse-DNS identifier prefix")
    p_pgen.add_argument("--out", default="profiles/disable_ai_ml.mobileconfig", help="Output .mobileconfig path")
    p_pgen.set_defaults(func=cmd_profile_generate)

    p_pins = prof_sub.add_parser("install", help="Install a .mobileconfig profile over USB")
    p_pins.add_argument("file", help="Path to .mobileconfig file")
    p_pins.set_defaults(func=cmd_profile_install)

    p_pstat = prof_sub.add_parser("status", help="List active configuration profiles on device")
    p_pstat.set_defaults(func=cmd_profile_status)

    p_snap = sub.add_parser("snapshot", help="Dump lockdown settings snapshot")
    p_snap.add_argument("--out-dir", default="audits", help="Output directory")
    p_snap.add_argument("--domains", action="store_true", help="Also query locale, battery, wifi, and accessibility domains")
    p_snap.add_argument("--redact", action="store_true", help="Redact IMEI, UDID, serials, and MACs")
    p_snap.set_defaults(func=cmd_snapshot)

    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
