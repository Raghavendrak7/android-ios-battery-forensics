# iOS Battery Forensics

Generic USB telemetry, process auditing, `.ips` microstackshot analysis, and configuration profile restriction tooling for diagnosing and eliminating hidden background battery drain on iOS devices via [`pymobiledevice3`](https://github.com/doronz88/pymobiledevice3).

> **Built with Antigravity by Google:** This entire forensic investigation, the automated USB diagnostics, and the generic toolkit in this repository were made possible by **Antigravity by Google**.  
> **For AI Agents:** See [AGENTS.md](AGENTS.md) for strict diagnostic workflows, `pymobiledevice3` gotchas, `.ips` microstackshot parsing rules, and privacy guardrails.  
> **Full Case Study:** See [docs/FINDINGS_AND_PROGRESS.md](docs/FINDINGS_AND_PROGRESS.md) for the complete chronological investigation, before/after metrics, and how each infinite loop was eliminated.  
> **Android Support:** Although the majority of our hands-on investigation focused on **iOS**, the exact same empirical methodology applies to **Android** (`adb dumpsys batterystats`, `jobscheduler`, `deviceidle`, `appops`) and is very helpful there too—see [docs/ANDROID_GUIDE.md](docs/ANDROID_GUIDE.md).

---

## Why This Exists

iOS **Settings > Battery** hides critical truth:
1. **App percentages are relative, not absolute:** A `12%` app entry during a `25%` total discharge means `12% × 25% = 3.0%` of physical battery—not `12%` of your battery capacity.
2. **System daemons are hidden from the UI:** Low-level processes like `spotlightknowledged`, `searchd`, `BackgroundShortcutRunner`, `ANECompilerService`, `MTLAssetUpgraderD`, `logd`, and `cfprefsd` can write **>1 GB** to disk or peg CPU cores without appearing as named culprits in Settings.
3. **Background App Refresh doesn't block everything:** Enterprise VoIP apps (`PushKit`) and `UNNotificationServiceExtension` binaries wake independently of the Background App Refresh toggle.

This toolkit pulls **empirical hardware telemetry, process tables, lockdown configs, and `.ips` microstackshots** directly over USB so you can measure what is actually running.

---

## Installation

```bash
git clone <your-repo-url>
cd ios-battery-forensics
pip install -r requirements.txt
# Or install as an editable CLI package:
pip install -e .
```

**Requirements:**
* Python 3.10+
* `pymobiledevice3>=4.0.0`
* iPhone connected via USB, **unlocked**, and trusted (`Trust This Computer`).

---

## Generic CLI Usage

All commands auto-detect the first USB-connected iOS device (or accept `--udid <UDID>`).

### 1. Run a Live Battery & Process Audit
Captures current charge %, raw mAh, cycle count, health %, core temperature (°C), system load (mW), and flags watched AI/indexing/network processes:
```bash
python -m ios_battery_forensics audit --out-dir audits
```

### 2. Compare Two Audits (Drain Rate & Process Delta)
Computes elapsed hours, `%/hr`, `mAh/hr`, and exactly which processes started or stopped between two timestamps:
```bash
python -m ios_battery_forensics compare audits/audit_before.json audits/audit_after.json
```

### 3. List, Pull & Analyze `.ips` Resource Exceptions
Flushes pending logs, lists or pulls only matching `.diskwrites_resource` / `.cpu_resource` logs (skipping 500 MB+ `sysdiagnose` archives), ranks top `Powerstats` consumers, or inspects a single app's foreground/background energy block:
```bash
python -m ios_battery_forensics logs list --match "2026-11-26"
python -m ios_battery_forensics logs pull --match "2026-11-25" --out-dir crashes
python -m ios_battery_forensics logs analyze crashes/
python -m ios_battery_forensics logs inspect-app crashes/searchd.ips searchd
```

### 4. Generate, Deploy & Verify an AI/ML Restriction Profile
Creates a clean `.mobileconfig` setting `allowAssistant=false`, `allowGenAI=false`, `allowPredictiveKeyboard=false`, and `allowDiagnosticSubmission=false`, deploys it over USB, and verifies `IsActive: true`:
```bash
python -m ios_battery_forensics profile generate --out profiles/disable_ai_ml.mobileconfig
python -m ios_battery_forensics profile install profiles/disable_ai_ml.mobileconfig
python -m ios_battery_forensics profile status
```

### 5. Capture a Redacted Lockdown Settings Snapshot
Dumps global device configuration keys plus locale (`en-IN`, etc.), battery, Wi-Fi, and accessibility domains while automatically redacting UDID, IMEI, IMSI, ICCID, serial numbers, and MAC addresses:
```bash
python -m ios_battery_forensics snapshot --domains --redact --out-dir audits
```

---

## Summary of Case Study Results (Nov 21 – Nov 26, 2026)

Tested on an **iPhone 16 Pro Max (`iPhone17,2`, A18 Pro)** moving from **iOS 27.2 (`24B119`)** to **iOS 27.2.1 (`24B156`)**:

| Issue / Loop Identified | Root Cause Found in Telemetry | Fix Applied | Verified Outcome |
| :--- | :--- | :--- | :--- |
| **`spotlightknowledged` Infinite CPU Loop** | Recursive SQLite loop; `.cpu_resource` spikes; SoC heated to `36.8 °C` | Dictionary reset + Siri app isolation (`344` apps excluded) | **0 runs** across all subsequent audits (`Nov 22–26`) |
| **Pending OTA Desync (`modelcatalogd` / `modelmanagerd`)** | Uninstalled iOS `27.2.1` update caused model reconciliation loops | Completed OTA update to `27.2.1` overnight on AC wall power | Model mismatch resolved; **0** crash cascades |
| **`BackgroundShortcutRunner` `1.07 GB` Write Spike** | `ToolKit` / `GRDBInternal` (`libsqlite3`) rebuilt App Intents DB for `344` apps (`siriactionsd` / `contextstored`) | Completed one-time rebuild; verified dormant afterwards | **0 runs** from `Nov 24–26` |
| **AI & Metal Shader Compilation on Battery** | `ANECompilerService`, `MTLAssetUpgraderD`, `AlchemistInferenceProvider` running during workday (`550` total procs) | Deployed `.mobileconfig` (`allowAssistant=false`, `allowGenAI=false`, `allowPredictiveKeyboard=false`) | Profile `IsActive: true` across reboots; `550 -> 470 -> 443` procs; `MTLAssetUpgraderD` & `Alchemist` blocked |
| **Daytime `searchd` / `Client` / `logd` / `cfprefsd` `1.07 GB` Writes** | `searchd` (`dasd` + `assetsd`) bypassed Low Power Mode (`ThermalPressure: 10`); Brave (`Client`) wrote `1.075 GB` in WebKit/JS | Identified exact `Powerstats` culprits; disabled per-app `Show Content in Search`, analytics, and pruned Brave tabs | **0** `.diskwrites_resource`, **0** `.cpu_resource`, **0** `JetsamEvent` logs on `Nov 26` |

---

## Running Tests

```bash
python -m unittest discover -s tests -v
```
