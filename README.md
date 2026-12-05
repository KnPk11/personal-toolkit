# Personal Utility Scripts Toolkit

A curated collection of practical Windows, storage, media archival, and system administration utilities—migrated and refined incrementally from personal ad-hoc scripts.

## Repository Structure

```text
personal-toolkit/
├── README.md
├── backup-and-drift/
│   ├── automated_drift_reorg.py    # Pre-sync file-level backup realigner
│   ├── cleanup_check.py            # Archive vs live drive survivor triage tool
│   ├── directory_drift_analyser.py # Read-only folder-level drift advisory report
│   └── tests/
│       └── file_scrambler.py       # Sandbox chaos helper for testing drift tools
├── web-and-media-archival/
│   └── combine_html.py             # Offline HTML & asset bundler / page stitcher
└── windows-admin/
    └── Shortcut-Manager.ps1        # Unified audit / repair / export tool for shortcut collections
```

## Available Tools

| Script | Current | Last Tested | Notes |
| :--- | :--- | :--- | :--- |
| [`automated_drift_reorg.py`](backup-and-drift/automated_drift_reorg.py) | `v1.0` | `v1.0` | Tested |
| [`cleanup_check.py`](backup-and-drift/cleanup_check.py) | `v1.1` | `v1.1` | Tested (interactive prompts & review-folder guard) |
| [`directory_drift_analyser.py`](backup-and-drift/directory_drift_analyser.py) | `v1.0` | `v1.0` | Tested |
| [`tests/file_scrambler.py`](backup-and-drift/tests/file_scrambler.py) | `v1.0` | `v1.0` | Tested (sandbox test helper for drift tools) |
| [`combine_html.py`](web-and-media-archival/combine_html.py) | `v1.0` | `v1.0` ([`841760b`](https://github.com/KnPk11/personal-toolkit/commit/841760b)) | Tested |
| [`Shortcut-Manager.ps1`](windows-admin/Shortcut-Manager.ps1) | `v1.0` | *New — to be tested* | Supersedes [`Repair-Shortcuts.ps1` v1.0 & `Copy-ShortcutTargets.ps1` v1.1](https://github.com/KnPk11/personal-toolkit/tree/7d74017/windows-admin) (`7d74017`) |

### Backup & Storage Triage (`backup-and-drift/`)

* **[`cleanup_check.py`](backup-and-drift/cleanup_check.py)** *(v1.1 — tested)*: Compares an archive or trash folder against a live directory using a size-first, lazy-MD5 strategy to isolate genuinely unique ("survivor") files before permanent deletion. Interactive path prompts validate inputs and skip the review folder if nested inside the archive.
  * **Typical Use Case (Post-Reorganisation Safety Net):** When syncing large drives after major folder reorganisations (for example, using **FreeFileSync** with versioning enabled so deleted/moved files go to a timestamped archive folder), the archive typically mixes safe-to-delete duplicates (files that were simply moved or renamed on the live drive) with files that were accidentally deleted. Running `cleanup_check.py` before purging the timestamped archive separates those true survivors into a review directory while leaving verified duplicates behind for safe deletion.
* **[`directory_drift_analyser.py`](backup-and-drift/directory_drift_analyser.py)** *(v1.0 — tested)*: Read-only pre-sync advisory tool that fingerprints folders by `(total_size, file_count)` to identify moved or renamed directories between a Source and Backup drive before running a heavy sync.
* **[`automated_drift_reorg.py`](backup-and-drift/automated_drift_reorg.py)** *(v1.0 — tested)*: Pre-sync backup realigner (`DRY_RUN` supported) that relocates moved files on a Backup drive in place via `(filename, size, mtime)` metadata matching and prunes orphaned empty Backup folders, accompanied by [`tests/file_scrambler.py`](backup-and-drift/tests/file_scrambler.py) for sandbox chaos testing.
  * **Why Use Alongside FreeFileSync / `rsync`:** While FreeFileSync has a native *"Use database file to detect changes"* (`sync.ffs_db`) tick-box, it only detects moves if you had already synced at least once with that option enabled *before* reorganising, and is specific to FreeFileSync. These drift scripts work retroactively on any existing mirror backup and remain completely tool-independent.

### Web & Media Archival (`web-and-media-archival/`)

* **[`combine_html.py`](web-and-media-archival/combine_html.py)** *(v1.0 — tested)*: Converts saved `"Webpage, Complete"` dumps (`_files` / `_data`) into self-contained standalone HTML files and stitches multi-page local HTML websites into a single portable document, inlining local CSS and base64-encoded images while filtering out embedded iframe targets.

### Windows Administration (`windows-admin/`)

* **[`Shortcut-Manager.ps1`](windows-admin/Shortcut-Manager.ps1)** *(v1.0 — new, to be tested)*: Unified PowerShell CLI combining and superseding `Repair-Shortcuts.ps1` and `Copy-ShortcutTargets.ps1` (last tested standalone versions preserved at [`7d74017`](https://github.com/KnPk11/personal-toolkit/tree/7d74017/windows-admin)). Supports `-WhatIf` dry runs for `repair` and `export`, and falls back to interactive prompts if parameters are omitted:
  * **`audit`**: Read-only scan reporting healthy, broken, folder, and empty shortcuts.
  * **`repair`**: Re-points broken `.lnk` targets using an up-front $O(N + M)$ hashtable index across three tiers (**Exact filename** → **Punctuation-normalised basename + extension** → **`YYYY-MM-DD HH-MM-SS.mmm` timestamp prefix**) and renames the `.lnk` file to match.
  * **`export`**: Copies healthy shortcut targets either alongside each shortcut (`-InPlace`) or into a single directory (`-Destination <path>`), with collision-safe ` (1)` numbering.

  ```powershell
  .\Shortcut-Manager.ps1 audit  -ShortcutPath "D:\Albums"
  .\Shortcut-Manager.ps1 repair -ShortcutPath "D:\Albums" -SearchPath "D:\Photos" -WhatIf
  .\Shortcut-Manager.ps1 export -ShortcutPath "D:\Albums" -InPlace
  .\Shortcut-Manager.ps1 export -ShortcutPath "D:\Albums" -Destination "E:\Export"
  ```
