# Findings & Progress Report (Nov 21 – Nov 26, 2026)

*Investigation, root-cause log parsing, and tooling built with **Antigravity by Google**.*

## Device Baseline Profile
* **Hardware:** iPhone 16 Pro Max (`iPhone17,2`, A18 Pro 3nm N3E, `t8140` / `D94AP`)
* **OS Transition:** iOS `27.2` (`24B119`) $\rightarrow$ iOS `27.2.1` (`24B156`), Firmware `mBoot-20457.42.5`
* **Battery Hardware Health:** `93.9% – 94.6%` (`4,347 – 4,448 mAh` / `4,630 mAh` design), `367 – 370` cycles
* **User Baseline Constraints:** ProMotion capped at 60Hz (`Limit Frame Rate`), Always-On Display OFF, cellular locked to LTE, non-US English locale, `344` installed user apps.

---

## Chronological Investigation & Results

### Phase 1: Eliminating Infinite CPU Thrashing (`Nov 21 – Nov 22`)
* **Discovery:** Historical `.ips` logs showed repeated `spotlightknowledged.cpu_resource` spikes (`Nov 6–10`) alongside `JetsamEvent` kills and elevated SoC temperatures (`~36.8 °C`).
* **Root Cause:** Recursive SQLite indexing loop in `spotlightknowledged` + continuous GPS polling (third-party companion app) + MAC randomization DHCP churn (`Private Wi-Fi Address`).
* **Fix Applied:**
  1. Triggered keyboard dictionary reset to break `spotlightknowledged` recursion.
  2. Excluded all `344` user apps from Siri Suggestions.
  3. Disabled Private Wi-Fi Address on home Wi-Fi (locked static MAC).
  4. Changed the third-party companion app's location permission to **While Using**.
* **Result:** `spotlightknowledged` remained **0% / completely absent** in every single subsequent audit (`Nov 22–26`), and `JetsamEvent` crashes dropped to **0**.

---

### Phase 2: Resolving Pending OTA Model Desync (`Nov 22 – Nov 23`)
* **Discovery:** After Layer 1 thermals cooled (`30.09 °C`), `dasd` unmasked Layer 2: `modelcatalogd` and `modelmanagerd` looping trying to reconcile ML assets against an uninstalled OTA build.
* **Fix Applied:** Installed **iOS 27.2.1 (`24B156`)** overnight on AC wall power (`Nov 22 -> Nov 23`).
* **Result:**
  * `Nov 23` morning (`06:05`): `96%`, `539` processes, `30.09 °C`, `1,031 mW`.
  * `Nov 23` evening (`18:45`): `40%`, `430` processes (`-109` transient migration daemons unloaded), `30.00 °C`, **0** crash logs.
  * Confirmed via `lockdown` (`com.apple.international`) that device locale is non-US English, meaning Apple Intelligence UI is hidden/inactive by default.

---

### Phase 3: Catching the One-Time `ToolKit` Rebuild (`Nov 23 – Nov 24`)
* **Discovery:** Unplugged overnight (`Nov 23 -> Nov 24`) dropped ~15% (`~80% -> 63%` at `07:07`). Pulling crash logs revealed `BackgroundShortcutRunner.diskwrites_resource-2026-11-23-191238.ips` (`1,073.74 MB` written over `574s`).
* **Root Cause:** Stack trace (`libswift_Concurrency -> ToolKit -> GRDBInternal -> libsqlite3.dylib`) showed `siriactionsd` (triggered by `contextstored`) rebuilding the new iOS `27.2.1` App Intents SQLite database across `344` apps, loading `instruct_3b` / `instruct_300m` tokenizers.
* **Result:** One-time rebuild finished at `19:12` on `Nov 23` and recorded **0 runs** across `Nov 24–26`.

---

### Phase 4: Workday Drain & Kernel Restriction Profile (`Nov 24`)
* **Discovery:** Unplugged workday (`80% -> 54%`, `-26%` over ~10h with `33m` SOT) showed `Settings > Battery` apps accounted for only **`10.14%`** physical battery (`39%` of chart). Process diff (`430 -> 550`, `+155` new processes) exposed `ANECompilerService`, `MTLAssetUpgraderD`, `AlchemistInferenceProvider`, `PrivateMLClientInferenceProvide`, and `captiveagent`.
* **Fix Applied:** Generated and deployed an Apple Configuration Profile (`allowAssistant=false`, `allowGenAI=false`, `allowPredictiveKeyboard=false`, `allowDiagnosticSubmission=false`) via `pymobiledevice3 profile install`, followed by reboot.
* **Result (Verified Post-Reboot at `18:05`):**
  * Profile status: `IsActive: true`, `Status: Acknowledged`.
  * Active processes dropped **`550 -> 470` (`-80`)**; flagged daemons dropped **`28 -> 17` (`-11`)**.
  * `MTLAssetUpgraderD`, `AlchemistInferenceProvider`, `PrivateMLClientInferenceProvide`, `TGOnDeviceInferenceProviderServ`, `intelligenceplatformd` failed to spawn on reboot.

---

### Phase 5: Isolating Remaining Disk-Write Culprits (`Nov 25 – Nov 26`)
* **Discovery (`Nov 25 22:38`):** Total processes dropped further to **`443`** (`56%`, `31.79 °C`), with `MTLAssetUpgraderD` and `AlchemistInferenceProvider` still absent. However, `5` `.diskwrites_resource` logs occurred during `Nov 25` (`80% -> 32%` on Wi-Fi + Low Power Mode, then `74% -> 56%` in ~1h evening):
  1. `searchd` (`10:40 – 18:08`): `1,073.75 MB` writes driven by `dasd` (`37` samples) + `assetsd` (`12` samples) even in Low Power Mode (`ThermalPressure: 10`).
  2. `Client` / Brave Browser (`12:04 – 19:37`): `1,075.42 MB` writes in `JavaScriptCore` / `WebKit`.
  3. `logd` (`09:55 – 16:09`): `1,073.82 MB` writes.
  4. `cfprefsd` (`13:04 – 22:37`): `1,073.75 MB` writes alongside evening `Powerstats` leaders: **Twitter/X (`162` samples)**, **WhatsApp (`104`)**, **Outlook (`98`)**, **Brave (`86`)**.
  5. **Foreground App Clarification:** Inspecting the third-party companion app's Powerstats block inside `searchd` proved it was **not** a background loop—all `73` primary samples were `Frontmost App` (`12:19 – 12:33`), consuming just **`7.4 mWh`**.
* **Mitigations Applied / Recommended:** Disabled per-app `Show Content in Search` for heavy apps, pruned Brave tabs/sync, and turned off iPhone Analytics & Significant Locations.
* **Latest Check (`Nov 26 17:09`):** **0** crash logs, **0** `.diskwrites_resource` logs, **0** `.cpu_resource` logs, and **0** `JetsamEvent` logs all day (`0` alerts vs. `5` the day before).
