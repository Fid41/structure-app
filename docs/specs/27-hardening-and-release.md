# 27 – Hardening and Release

> Build units: 7.1–7.5 · Depends on: all previous specs · **Milestone B: v1.0**

## 1. Goal
Prove the software is correct, fast and robust on real buildings, then package it as an installable Windows app and put it in front of a real firm.

## 2. Design
- **Verification pack** (`/docs/verification/`): one real 4-storey building, designed in both codes. For every element type, at least 2 elements are hand-calculated independently, with a comparison table (software vs hand, % difference).
- **Performance targets:** 15 storeys, ~2,000 elements. Validate + analyse + design < 60 s. 2D pan ≥ 50 fps. 3D ≥ 40 fps. Open/save < 3 s.
- **Robustness:** engine crash → the UI restarts the engine and reloads from autosave. Corrupt file → recovery from backup. Disk full → clear message, with no partial write.
- **Packaging:** PyInstaller sidecar + Electron Builder NSIS installer, with app icon, version and an uninstaller. Runs on a clean Windows 10/11 machine with no Python.
- **Pilot:** at least one external engineer completes a real job. Feedback is logged as v1.1 issues.

## 3. Implementation

### Step 1: Full-building verification (unit 7.1)
```
Create the verification pack per spec 27 §2. Add an automated regression test
that designs the fixture in both codes and compares against stored expected
results (so future changes can't silently alter results).
```

### Step 2: Performance (unit 7.2)
```
Generate a 15-storey ~2,000-element model; profile engine and UI; optimise
hotspots until targets in spec 27 §2 are met; record results.
```

### Step 3: Error handling (unit 7.3)
```
Engine watchdog in Electron (restart + reload autosave). Disk-full and
permission-denied handling in project_store. Global error boundary in UI with
"copy diagnostic info". Tests for each scenario.
```

### Step 4: Installer (unit 7.4)
```
Bundle engine with PyInstaller (one-folder), wire production engine path into
Electron main, build NSIS installer with electron-builder. Test install,
run, uninstall on a clean Windows VM.
```

### Step 5: Pilot (unit 7.5)
```
Prepare a short user guide (PDF) and a feedback form. Log every issue from the
pilot as a v1.1 item in progress-tracker.md.
```

## 4. Dependencies
- Specs: 00–26
- Libraries: PyInstaller, electron-builder

## 5. Scope limits
- No licensing or activation (v2, decided)
- No auto-update in v1 (manual installer updates)
- No macOS/Linux build in v1

## 6. Check when done
- [ ] The verification pack shows every element within 2% in both codes
- [ ] All performance targets are met
- [ ] Crash, corrupt file and disk full are all handled without data loss beyond autosave
- [ ] The installer works on a clean machine
- [ ] A pilot engineer completed a real job
- [ ] ✅ **v1.0 definition of done** in project-overview.md is met
- [ ] progress-tracker.md updated for units 7.1–7.5
