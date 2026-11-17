# 08 – Project File, Autosave and Project Setup

> Build units: 3.1–3.3 · Depends on: 00, 01, 02

## 1. Goal
Users can create, save, open and recover projects safely. Work is never lost beyond the last few seconds, even if the app crashes.

## 2. Design
- **One project = one SQLite file** (extension TBD, e.g. `.mtsd`). Tables: `meta` (schema_version, app_version, created, modified), `settings`, `grids`, `storeys`, `elements`, `loads`, `soils`, `results`, `overrides`, `drawing_edits`.
- **Migrations:** numbered scripts, so older files open in newer versions.
- **Autosave:** ~3 s after the last edit, written atomically (temp file → fsync → rename).
- **Backups:** after each autosave, copy to `<project>.backups/` and keep the newest 10. Hidden from normal UI.
- **Crash detection:** a lock file while the project is open. On next start, if the lock exists, offer "Recover latest snapshot".
- **Start screen:** New project · Open · Recent (last 10) · Recover.
- **Project setup screen:** name, client, engineer, design code (BS 8110 / EC2), concrete grade, steel grades (main and links), covers by element type, exposure class, display units. Changing the code later warns: "All results will be marked out of date".

## 3. Implementation

### Step 1: Schema and repository (unit 3.1)
```
Create engine/io/project_store.py: SQLite schema per spec 08 §2, schema_version,
migration runner, load/save of a Project model. Round-trip test: build a project
with every element type, save, load, compare equal. Endpoints: create, open,
save, close.
```

### Step 2: Autosave, backups, recovery (unit 3.2)
```
Implement debounced autosave (3 s) with atomic write, rolling 10 backups, lock
file and recovery. Tests: kill process mid-session (subprocess test) → restart →
latest snapshot recoverable; corrupt main file → open falls back to newest valid
backup with a clear message. Status bar shows "Saved ✓ 12:04" / "Saving…".
```

### Step 3: Start screen and project setup (unit 3.3)
```
Build the Start screen and Project Setup screen per spec 08 §2 using design
system components. Persist settings via the engine. Changing design code shows a
confirm modal. Recent projects list stored in app settings.
```

## 4. Dependencies
- Specs: 00, 01, 02
- Libraries: sqlite3 (stdlib)

## 5. Scope limits
- No cloud sync and no user-facing version history (decided)
- No multi-user locking
- No element editing yet (specs 09–10)

## 6. Check when done
- [ ] Save → close → open restores everything exactly
- [ ] Killing the app mid-edit loses no more than ~3 s of work (~5 s worst case during continuous editing, set by the forced save)
- [ ] Exactly 10 backups are kept
- [ ] A corrupted file opens from backup with a clear message
- [ ] Changing the code shows the warning
- [ ] progress-tracker.md updated for units 3.1–3.3
