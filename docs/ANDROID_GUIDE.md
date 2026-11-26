# Android Applicability & Forensic Guide (`adb`)

Although the majority of our hands-on investigation in this repository was conducted on **iOS** (using `pymobiledevice3`), **the exact same empirical forensic methodology is directly applicable to Android devices and is very helpful for isolating hidden Android battery drain—with the added advantage that Android can be debugged directly using native `adb` without any Python workarounds.**

Android's user-facing **Settings > Battery** screen has the same limitation as iOS: it summarizes high-level app percentages while hiding kernel wakelocks, `JobScheduler` / `WorkManager` background loops, GMS/Play Services indexing, and modem paging drain.

---

## Concept Mapping: iOS vs. Android

| Diagnostic Concept | iOS (`pymobiledevice3`) | Android (`adb`) |
| :--- | :--- | :--- |
| **USB Device Discovery** | `usbmux list` | `adb devices` |
| **Battery & Thermal Telemetry** | `diagnostics battery single` | `adb shell dumpsys battery` & `adb shell dumpsys thermalservice` |
| **Background Task Scheduler** | Duet Activity Scheduler (`dasd`) | `JobScheduler` / `WorkManager` / `AlarmManager` (`dumpsys jobscheduler`, `dumpsys alarm`) |
| **Deep Sleep / Idle Gate** | Locked + AC Bypass (`DAS` green state) | Doze Mode (`adb shell dumpsys deviceidle`) |
| **Per-Daemon Energy & Wakelocks** | `.ips` `Powerstats` & `sysdiagnose` Powerlog | `adb shell dumpsys batterystats` & `adb bugreport` |
| **Live Process Inspection** | `processes ps` | `adb shell top -n 1` / `adb shell ps -A` |
| **Background Execution Limits** | Background App Refresh + `.mobileconfig` | `adb shell cmd appops set <pkg> RUN_IN_BACKGROUND ignore` / `RUN_ANY_IN_BACKGROUND ignore` |
| **Hidden System AI / Indexing** | `spotlightknowledged`, `searchd`, `ANECompilerService` | Google Play Services (`com.google.android.gms`), Android System Intelligence (`com.google.android.as`), MediaProvider |

---

## Essential `adb` Commands for Android Battery Forensics

### 1. Reset Stats Before an Overnight or Workday Test
```bash
adb shell dumpsys batterystats --reset
```
Unplug the phone, let it sit overnight (or run a normal workday), reconnect via USB, and pull the empirical breakdown.

### 2. Pull Hardware Battery & Thermal State
```bash
adb shell dumpsys battery
adb shell dumpsys thermalservice
```
Check `level`, `temperature` (in tenths of °C, e.g., `300` = `30.0 °C`), `charge counter` (µAh), and `status`.

### 3. Identify Top Battery Consumers, Wakelocks & Job Loops
```bash
adb shell dumpsys batterystats --charged
```
Look specifically for:
* **`Estimated power use (mAh)`** — compares Screen, Cell standby, Wi-Fi, and individual UIDs.
* **`All partial wake locks`** — catches apps or services holding the CPU awake with the screen off (similar to `PushKit` / `locationd` / `searchd` wakes on iOS).
* **`Jobs`** — catches `JobScheduler` tasks repeatedly waking and failing.

### 4. Inspect Scheduled Background Jobs & Alarms
```bash
adb shell dumpsys jobscheduler
adb shell dumpsys alarm
```

### 5. Enforce Background Restrictions (Without Root)
If a rogue app bypasses standard battery optimization:
```bash
# Restrict background execution for a specific package
adb shell cmd appops set <package_name> RUN_ANY_IN_BACKGROUND ignore
adb shell dumpsys deviceidle whitelist -<package_name>
```

### 6. Full Bugreport (Android Equivalent of `sysdiagnose`)
```bash
adb bugreport ./android_bugreport.zip
```
Load the resulting `.zip` into **Battery Historian** or **Perfetto UI** (`ui.perfetto.dev`) to visualize exact wakeups, CPU frequency spikes, and modem state transitions over time.
