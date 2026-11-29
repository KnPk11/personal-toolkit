# Personal Utility Scripts Toolkit

A curated collection of practical Windows, storage, media archival, and system administration utilities—migrated and refined incrementally from personal ad-hoc scripts.

## Repository Structure

```text
personal-toolkit/
├── README.md
├── backup-and-drift/
│   └── cleanup_check.py            # Archive vs live drive survivor triage tool
├── web-and-media-archival/
│   └── combine_html.py             # Offline HTML & asset bundler / page stitcher
└── windows-admin/
    ├── Copy-ShortcutTargets.ps1    # Materialise Windows shortcuts (.lnk) into target copies in-place
    └── Repair-Shortcuts.ps1        # 3-tier broken Windows shortcut (.lnk) repair utility
```

## Available Tools

### Backup & Storage Triage (`backup-and-drift/`)

* **[`cleanup_check.py`](backup-and-drift/cleanup_check.py)** *(v1.0)*: Compares an archive or trash folder against a live directory using a size-first, lazy-MD5 strategy to isolate genuinely unique ("survivor") files before permanent deletion.
  * **Typical Use Case (Post-Reorganisation Safety Net):** When syncing large drives after major folder reorganisations (for example, using **FreeFileSync** with versioning enabled so deleted/moved files go to a timestamped archive folder), the archive typically mixes safe-to-delete duplicates (files that were simply moved or renamed on the live drive) with files that were accidentally deleted. Running `cleanup_check.py` before purging the timestamped archive separates those true survivors into a review directory while leaving verified duplicates behind for safe deletion.

### Web & Media Archival (`web-and-media-archival/`)

* **[`combine_html.py`](web-and-media-archival/combine_html.py)** *(v1.0)*: Converts saved `"Webpage, Complete"` dumps (`_files` / `_data`) into self-contained standalone HTML files and stitches multi-page local HTML websites into a single portable document, inlining local CSS and base64-encoded images while filtering out embedded iframe targets.

### Windows Administration (`windows-admin/`)

* **[`Copy-ShortcutTargets.ps1`](windows-admin/Copy-ShortcutTargets.ps1)** *(v1.1)*: Recursively scans a directory tree of Windows shortcuts (`.lnk`) and copies each target file directly alongside its shortcut in-place (preserving folder structure), with quote-trimmed input and automatic duplicate filename numbering.
* **[`Repair-Shortcuts.ps1`](windows-admin/Repair-Shortcuts.ps1)** *(v1.0)*: Scans a directory tree of Windows shortcuts (`.lnk`), locates moved or renamed target files using a 3-tier matching strategy, updates the shortcut target, and renames the `.lnk` file to match:
  1. **Tier 1 (Exact Match):** Searches target directories for an identical filename.
  2. **Tier 2 (Loose / Normalised Match):** Strips punctuation and spaces (e.g., matching `File 01.jpg` to `File (01).jpg`).
  3. **Tier 3 (Timestamp Fuzzy Match):** Matches files sharing a `YYYY-MM-DD HH-MM-SS.mmm` timestamp prefix.
