# AGENTS.md — AI Agent Guidance for iOS Battery Forensics

This document gives AI coding and diagnostic agents the exact rules, pitfalls, and analytical methods needed to diagnose iOS battery drain accurately over USB without guessing or hallucinating.

---

## 1. Core Principles

1. **Use Built-In CLI Commands First (No One-Off Scripts):** Every common diagnostic step is already implemented in `python -m ios_battery_forensics`. Do **not** write ad-hoc inline `python -c` scripts for auditing, diffing, `.ips` parsing, profile management, or lockdown dumps:
   * `python -m ios_battery_forensics audit --out-dir audits` — Battery telemetry + running process audit
   * `python -m ios_battery_forensics compare <before.json> <after.json>` — Drain rate (`%/hr`, `mAh/hr`) + process delta
   * `python -m ios_battery_forensics logs list --match <YYYY-MM-DD>` — Flush and list matching crash/resource logs
   * `python -m ios_battery_forensics logs pull --match <YYYY-MM-DD> --out-dir crashes` — Pull only matching `.ips` logs
   * `python -m ios_battery_forensics logs analyze crashes/` — Parse writes, Low Power Mode, `On Behalf Of`, and top `Powerstats`
   * `python -m ios_battery_forensics logs inspect-app <file.ips> <process>` — Extract `Start/End time`, `Energy`, and `Frontmost` vs `Non-Frontmost` state for one app
   * `python -m ios_battery_forensics profile {generate,install,status}` — Build, deploy, and verify `.mobileconfig` restrictions
   * `python -m ios_battery_forensics snapshot --domains --redact --out-dir audits` — Dump global + locale/battery/wifi domains with PII redacted
2. **Empirical Telemetry Only:** Never guess which process drained battery. Always inspect actual `diagnostics battery single`, `processes ps`, `profile list`, and `.ips` resource logs.
3. **Protect PII:** Never commit raw UDIDs, IMEIs, IMSIs, ICCIDs, serial numbers, or personal device names to git. Always use `snapshot --redact` before sharing lockdown dumps.
4. **Never Run Heavy Concurrent USB Operations:** Running `crash pull` (especially if a 500 MB `sysdiagnose` matches) concurrently with `processes ps` or `lockdown` can cause `Connection was terminated abruptly`. Run `crash pull --match <regex>` with narrow patterns.

---

## 2. `pymobiledevice3` Technical Gotchas

* **Async vs. CLI:** In modern `pymobiledevice3` (`>=4.x`), `create_using_usbmux()` and `CrashReportsManager.ls()` are `async` coroutines. Either invoke them inside `asyncio.run(...)` or call `sys.executable -m pymobiledevice3 ...` via `subprocess.run()`.
* **Command Name:** Use `pymobiledevice3 lockdown ...` (not `lockdownd`).
* **Locked Device Errors:**
  * `Device is password protected` -> Ask the user to unlock the screen with passcode/Face ID.
  * `processes ps` returning empty / `Connection was terminated abruptly` -> `com.apple.os_trace_relay` closes when the screen is locked or developer/trace trust drops. Do not claim 0 processes are running when `ps` fails; report the exact error.
* **Always Flush Before Listing Crashes:** Run `crash flush` before `crash ls` or `crash pull` so pending reports are moved into the readable crash directory.
* **Windows PowerShell Quoting:** Avoid inline `python -c "..."` with nested escaped double quotes inside PowerShell 5.1; also note PowerShell 5.1 does not support `&&` (use `;` or standalone `.py` scripts).

---

## 3. How to Read iOS Battery Data Correctly

### A. `Settings > Battery` Percentages
* The percentages under **Battery Usage by App** represent the **share of total battery discharged during that window**, **not** absolute percentages of total battery capacity.
* Formula:
  $$\text{Physical Battery Used (\%)} = \frac{\text{App Share (\%)}}{100} \times \text{Total Discharge (\%)}$$
* Example: If the phone dropped `26%` (`80% -> 54%`) and an app shows `8%`, it actually consumed $0.08 \times 26\% = 2.08\%$ of physical battery. If all visible user apps sum to `39%` of the chart (`~10.1%` physical), the remaining `61%` of the chart (`~15.9%` physical) was consumed by **hidden system daemons** (`searchd`, `ANECompilerService`, `MTLAssetUpgraderD`, cellular baseband) that Apple does not list in the UI.

### B. Reading `.ips` Microstackshots (`bug_type: 145`)
Resource exception logs (`*.diskwrites_resource-*.ips`, `*.cpu_resource-*.ips`) are goldmines because they include system-wide `Powerstats` samples across multi-hour windows:
* **Check `Writes:` and `Duration:`:** Confirms whether a process sustained writes over hours (e.g., `1,073.75 MB over 26,847s`).
* **Check `Low Power Mode:` and `Advisory levels:`:** Shows whether Low Power Mode was bypassed (`Enabled`) and whether `ThermalPressure` spiked (e.g., `ThermalPressure -> 10`).
* **Check `On Behalf Of:`:** Reveals the true initiator (e.g., `dasd` triggering `searchd` / `assetsd`, or `contextstored` triggering `siriactionsd` -> `BackgroundShortcutRunner`).
* **Check `Powerstats for:` + `Primary state:`:** Do **not** confuse foreground disk writes with background drain! Always inspect `Primary state:` (`Frontmost App` vs. `Non-Frontmost App`) and `Energy:` (`uWh`) before blaming an app.

### C. Why Background App Refresh Does Not Stop VoIP/Enterprise Apps
* `Settings > General > Background App Refresh` only controls opportunistic `BGAppRefreshTask` fetches.
* Apps like **Microsoft Teams**, **Webex**, and **WhatsApp** use **`PushKit` VoIP entitlements** and **`UNNotificationServiceExtension`** binaries (`TeamsNotificationServiceExtensi`, `WebexNotificationServiceExtensi`) that wake independently of Background App Refresh.

### D. Locale & Profile Behavior
* **Locale-gated UI:** On `en-IN` (and non-enrolled locales), iOS hides the **Apple Intelligence & Siri** menu and shows only **Siri** (`Settings > Siri`). Do not instruct users to tap toggles that do not exist in their locale—verify `Language` and `Locale` via `lockdown` first.
* **Unsupervised `.mobileconfig` Scope:** Installing `allowAssistant=false`, `allowGenAI=false`, `allowPredictiveKeyboard=false`, and `allowDiagnosticSubmission=false` persists across OTA updates (stored in `/var/mobile/Library/ConfigurationProfiles/`) and blocks assistant/generative daemons, but core frameworks (`ANECompilerService`, `searchd`, `photoanalysisd`) may still load for third-party apps and Spotlight unless Spotlight `Show Content in Search` is disabled per app.

---

## 4. Android Applicability

Although the majority of this project's hands-on tooling targets iOS (`pymobiledevice3`), the same empirical diagnostic methodology applies directly to **Android** via `adb` (`dumpsys batterystats`, `dumpsys jobscheduler`, `dumpsys deviceidle`, `cmd appops`, and `adb bugreport`) and is equally effective for isolating hidden wakelocks and background indexing loops. See [docs/ANDROID_GUIDE.md](docs/ANDROID_GUIDE.md) for the full Android command reference.
