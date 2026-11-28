# Personal Utility Scripts Toolkit

A curated collection of practical Windows, storage, media archival, and system administration utilities—migrated and refined incrementally from personal ad-hoc scripts.

## Repository Structure

```text
personal-toolkit/
├── README.md
├── backup-and-drift/
│   └── cleanup_check.py            # Archive vs live drive survivor triage tool
└── windows-admin/
    ├── Copy-ShortcutTargets.ps1    # Collect target files from Windows shortcuts (.lnk)
    └── Repair-Shortcuts.ps1        # 3-tier broken Windows shortcut (.lnk) repair utility
```

## Available Tools

### Backup & Storage Triage (`backup-and-drift/`)

* **[`cleanup_check.py`](backup-and-drift/cleanup_check.py)** *(v1.0)*: Compares an archive or trash folder against a live directory using a size-first, lazy-MD5 strategy to isolate genuinely unique ("survivor") files before permanent deletion.
  * **Typical Use Case (Post-Reorganisation Safety Net):** When syncing large drives after major folder reorganisations (for example, using **FreeFileSync** with versioning enabled so deleted/moved files go to a timestamped archive folder), the archive typically mixes safe-to-delete duplicates (files that were simply moved or renamed on the live drive) with files that were accidentally deleted. Running `cleanup_check.py` before purging the timestamped archive separates those true survivors into a review directory while leaving verified duplicates behind for safe deletion.

### Windows Administration (`windows-admin/`)

* **[`Copy-ShortcutTargets.ps1`](windows-admin/Copy-ShortcutTargets.ps1)** *(v1.0)*: Recursively scans a directory of Windows shortcuts (`.lnk`) and copies their target files into a specified output folder with automatic duplicate filename numbering.
* **[`Repair-Shortcuts.ps1`](windows-admin/Repair-Shortcuts.ps1)** *(v1.0)*: Scans a directory tree of Windows shortcuts (`.lnk`), locates moved or renamed target files using a 3-tier matching strategy, updates the shortcut target, and renames the `.lnk` file to match:
  1. **Tier 1 (Exact Match):** Searches target directories for an identical filename.
  2. **Tier 2 (Loose / Normalised Match):** Strips punctuation and spaces (e.g., matching `File 01.jpg` to `File (01).jpg`).
  3. **Tier 3 (Timestamp Fuzzy Match):** Matches files sharing a `YYYY-MM-DD HH-MM-SS.mmm` timestamp prefix.
