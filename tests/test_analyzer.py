"""Unit tests for generic audit comparison, .ips parsing, redaction, and profile building."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from ios_battery_forensics.analyzer import (
    compare_audits,
    extract_powerstats_block,
    flag_processes,
    parse_ips_resource_log,
)
from ios_battery_forensics.device import redact_lockdown_data
from ios_battery_forensics.profile import build_ai_restriction_profile, write_mobileconfig


class AnalyzerTests(unittest.TestCase):
    def test_flag_processes(self) -> None:
        procs = ["launchd", "ANECompilerService", "searchd", "sharingd"]
        flagged = flag_processes(procs)
        names = {item["process"] for item in flagged}
        self.assertEqual(names, {"ANECompilerService", "searchd", "sharingd"})

    def test_compare_audits(self) -> None:
        before = {
            "timestamp": "20261124_070000",
            "battery": {"LevelPct": 80, "RawCapacity_mAh": 3500, "Temperature_C": 29.0},
            "processes": {
                "all_processes": ["launchd", "ANECompilerService"],
                "flagged_drainers": [{"process": "ANECompilerService", "reasons": ["AI/Neural Engine"]}],
            },
        }
        after = {
            "timestamp": "20261124_170000",
            "battery": {"LevelPct": 60, "RawCapacity_mAh": 2600, "Temperature_C": 31.0},
            "processes": {
                "all_processes": ["launchd", "searchd"],
                "flagged_drainers": [{"process": "searchd", "reasons": ["Search/Indexing Loops"]}],
            },
        }
        diff = compare_audits(before, after)
        self.assertEqual(diff["elapsed_hours"], 10.0)
        self.assertEqual(diff["battery"]["delta_pct"], -20)
        self.assertEqual(diff["battery"]["drain_pct_per_hour"], 2.0)
        self.assertEqual(diff["battery"]["drain_mAh_per_hour"], 90.0)
        self.assertEqual(diff["processes"]["started"], ["searchd"])
        self.assertEqual(diff["processes"]["stopped"], ["ANECompilerService"])

    def test_parse_ips_resource_log(self) -> None:
        sample = """{"app_name":"searchd","timestamp":"2026-11-25 18:08:09.00 +0530","os_version":"iPhone OS 27.2.1"}
Command:          searchd
Event:            disk writes
Writes:           1073.75 MB over 26847 seconds
Duration:         26847.14s
Low Power Mode:   Enabled
On Behalf Of:     37 samples dasd [87]
Model:            com.apple.fm.language.instruct_3b.tokenizer
Powerstats for:   Twitter (X)
Resource Coalition: 162 samples "com.atebits.Tweetie2"(1063)
Powerstats for:   WhatsApp
Resource Coalition: 104 samples "net.whatsapp.WhatsApp"(1008)
"""
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "sample.ips"
            p.write_text(sample, encoding="utf-8")
            parsed = parse_ips_resource_log(p)
        self.assertEqual(parsed["app_name"], "searchd")
        self.assertEqual(parsed["low_power_mode"], "Enabled")
        self.assertEqual(parsed["top_powerstats"][0]["process"], "Twitter (X)")
        self.assertEqual(parsed["top_powerstats"][0]["samples"], 162)

    def test_extract_powerstats_block(self) -> None:
        sample = """Powerstats for:   ExampleCompanionApp
Identifier:       com.example.companionApp
Start time:       2026-11-25 12:19:43.170 +0000
End time:         2026-11-25 12:33:11.636 +0000
Num samples:      82 (7%)
Energy:           7395.62 uWh
Primary state:    73 samples Frontmost App
Power Source:     82 samples on Battery, 0 samples on AC
"""
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "sample.ips"
            p.write_text(sample, encoding="utf-8")
            blocks = extract_powerstats_block(p, "ExampleCompanion")
        self.assertEqual(len(blocks), 1)
        self.assertEqual(blocks[0]["energy"], "7395.62 uWh")
        self.assertIn("Frontmost App", blocks[0]["primary_state"])

    def test_redact_lockdown_data(self) -> None:
        raw = {
            "DeviceClass": "iPhone",
            "DeviceName": "Example User's iPhone",
            "UniqueDeviceID": "0000-SECRET",
            "InternationalMobileEquipmentIdentity": "000000000000000",
        }
        redacted = redact_lockdown_data(raw)
        self.assertEqual(redacted["DeviceClass"], "iPhone")
        self.assertEqual(redacted["DeviceName"], "<REDACTED>")
        self.assertEqual(redacted["UniqueDeviceID"], "<REDACTED>")
        self.assertEqual(redacted["InternationalMobileEquipmentIdentity"], "<REDACTED>")

    def test_build_and_write_profile(self) -> None:
        profile = build_ai_restriction_profile(identifier_prefix="org.test")
        payload = profile["PayloadContent"][0]
        self.assertFalse(payload["allowAssistant"])
        self.assertFalse(payload["allowGenAI"])
        with tempfile.TemporaryDirectory() as tmp:
            out = write_mobileconfig(profile, Path(tmp) / "test.mobileconfig")
            self.assertTrue(out.exists())
            self.assertIn("<key>allowGenAI</key>", out.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
