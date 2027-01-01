# Personal Utility Scripts Toolkit

A curated collection of practical Windows, storage, media archival, and system administration utilities—migrated and refined incrementally from personal ad-hoc scripts.

## Find a tool

| I want to… | Tool |
| --- | --- |
| Verify archived files or refresh files on a Windows HDD | [disk-refresh](backup-and-drift/disk-refresh/) **(experimental)** |
| Compare a live folder with a backup before syncing | [Directory drift report](backup-and-drift/directory_drift_sync.py) |
| Check for changed, moved or renamed files using hashes | [File integrity checker](backup-and-drift/file_integrity.py) |
| Locate duplicate files | [Duplicate finder](backup-and-drift/find_duplicates.py) |
| Generate playlists from music tags | [Playlist generator](music-library-toolkit/generate_playlists.py) |
| Bundle saved web pages and their assets for offline use | [HTML bundler](web-and-media-archival/combine_html.py) |

> **Before using disk-refresh**, try it on disposable files. Use `verify` to check files without rewriting them. Refresh mode replaces files, so keep a separate, verified backup.

## Repository Structure

```text
personal-toolkit/
├── README.md
├── ahk-utilities/
│   ├── stealth-inactivity-lock/
│   │   ├── config.example.ini      # Template local config (passphrase, idle timeout, deadzone & target %)
│   │   ├── position.ahk            # Companion floating cursor-coordinate HUD for stealth-lock-mouse.ahk
│   │   ├── stealth-lock-keyboard.ahk # AutoHotkey v1 stealth movement-triggered keyboard lock
│   │   └── stealth-lock-mouse.ahk  # AutoHotkey v1 stealth cursor-coordinate HUD lock
│   └── web-page-scroller.ahk       # AutoHotkey v2 browser-agnostic page auto-scroller
├── backup-and-drift/
│   ├── cleanup_check.py            # Archive vs live drive survivor triage & diff tool
│   ├── directory_drift_sync.py     # Unified pre-sync drift adviser & backup realigner
│   ├── disk-refresh/               # FileFresh: copy-aside HDD refresher & SSD/flash bit-rot scrubber
│   │   ├── README.md               # Full usage guide & safety model for FileFresh
│   │   ├── Start-Here.cmd          # Windows launcher & drag-and-drop wrapper
│   │   └── diskrefresh.py          # Zero-dependency file refresher & SHA-256 journal tool
│   ├── file_integrity.py           # Hash-based file corruption (bit-rot) & move/rename checker
│   ├── find_duplicates.py          # 3-tier (size -> 1 MB partial -> full MD5) duplicate file scanner
│   └── tests/
│       ├── test_cleanup_check.py        # Automated unit tests for cleanup_check.py
│       └── test_directory_drift_sync.py # Automated unit & chaos-scramble test suite
├── music-library-toolkit/
│   ├── audio_tagger_with_dedupe.py # Unified exact/fuzzy playlist-folder ID3 tagger & deduplicator
│   ├── generate_playlists.py       # Rule-based smart .m3u8 playlist generator from JSON tags
│   ├── media_tag_indexer.py        # ID3 metadata, POPM star-rating & Mood JSON backup indexer
│   └── tests/
│       └── test_audio_tagger_with_dedupe.py # Automated unit tests for audio_tagger_with_dedupe.py
├── privacy-and-cleanup/
│   ├── discord_history_cleaner.py  # Targeted, resumable Discord channel/DM message history cleaner
│   └── tests/
│       └── test_discord_history_cleaner.py  # Automated unit tests for discord_history_cleaner.py
├── web-and-media-archival/
│   ├── combine_html.py             # Offline HTML & asset bundler / page stitcher
│   ├── file_sampler.py             # Media harvester & stratified random file sampler
│   ├── snap-frame/                 # SnapFrame: Per-Monitor DPI v2 click-through screenshot overlay
│   │   ├── README.md               # Usage guide, shortcuts & build instructions for SnapFrame
│   │   ├── app.manifest            # Per-Monitor DPI v2 & Windows 10/11 application manifest
│   │   ├── build.ps1               # Zero-dependency .NET Framework 4.x csc.exe build & self-test script
│   │   ├── preview.jpg             # Preview screenshot of SnapFrame overlay and control bar
│   │   └── src/                    # C# WinForms source (overlay, control bar, settings, capture engine)
│   ├── tests/
│   │   └── test_file_sampler.py    # Automated unit tests for file_sampler.py
│   └── yt-dlp/
│       ├── Save-MediaArchive.ps1   # Unified config-driven yt-dlp video/audio/URL archiver
│       └── channels.example.json   # Template video/audio subscription & path config
└── windows-admin/
    ├── Quarantine-MacOSJunk.ps1    # Reversible .DS_Store / AppleDouble / Thumbs.db quarantine tool
    ├── Rename-MediaFiles.ps1       # Unified camera/capture renamer, lowercase ext & Thumbs.db cleaner
    ├── Secure-AIServers.ps1        # Windows Firewall IP-restricted rules for local AI backends
    ├── Secure-SMBAccess.ps1        # Windows Firewall Port 445 audit & IP-allowlist toggle
    ├── Shortcut-Manager.ps1        # Unified audit / repair / export tool for shortcut collections
    └── trusted-ips.example.json    # Template IP/CIDR allowlist config for Secure-SMBAccess.ps1
```

## Available Tools

| Script | Current | Last Tested | Notes |
| :--- | :--- | :--- | :--- |
| [`stealth-lock-keyboard.ahk`](ahk-utilities/stealth-inactivity-lock/stealth-lock-keyboard.ahk) | `v1.2` | `v1.1.2` ([`cd157c7`](https://github.com/KnPk11/personal-toolkit/commit/cd157c7)) | New — to be tested (external `config.ini` via `IniRead`; core guard logic tested at `v1.1.2`) |
| [`stealth-lock-mouse.ahk`](ahk-utilities/stealth-inactivity-lock/stealth-lock-mouse.ahk) | `v1.1` | `v1.0.1` ([`46b9cde`](https://github.com/KnPk11/personal-toolkit/commit/46b9cde)) | New — to be tested (external `config.ini` + direct [`position.ahk`](ahk-utilities/stealth-inactivity-lock/position.ahk) fallback; core guard logic tested at `v1.0.1`) |
| [`web-page-scroller.ahk`](ahk-utilities/web-page-scroller.ahk) | `v2.1` | `v2.1` *(quick-tested)* | Quick-tested (clickable 3×2 GUI + `F6`–`F8` hotkeys, auto browser focus, speed slider, tray & INI state; `v1.0` at [`d61ab72`](https://github.com/KnPk11/personal-toolkit/commit/d61ab72)) |
| [`cleanup_check.py`](backup-and-drift/cleanup_check.py) | `v1.5` | `v1.3` ([`df04847`](https://github.com/KnPk11/personal-toolkit/commit/df04847)) | Unit-tested (`_TO_REVIEW`/`_TO_DELETE`, `--fast` vs full scan, `--leave-duplicates`, `--dry-run`, `--two-way`, `--hash`) |
| [`directory_drift_sync.py`](backup-and-drift/directory_drift_sync.py) | `v1.0` | *New — unit-tested* | Supersedes standalone drift suite at [`2bcf9db`](https://github.com/KnPk11/personal-toolkit/tree/2bcf9db/backup-and-drift) (`2bcf9db`) |
| [`diskrefresh.py`](backup-and-drift/disk-refresh/diskrefresh.py) | `v1.1` | `v1.1` | Live-tested on Windows 11 & self-tested (copy-aside HDD refresh, SSD/flash bit-rot verifier, configurable MB/s speed cap & single-line live speed progress bar) |
| [`file_integrity.py`](backup-and-drift/file_integrity.py) | `v1.0` | `v1.0` | Tested (hash-based bit-rot vs move/rename `[DRIFT]` audit with `index`/`check`/`repair`) |
| [`find_duplicates.py`](backup-and-drift/find_duplicates.py) | `v1.0` | `v1.0` | Tested (3-tier size -> 1 MB partial MD5 -> full MD5 duplicate scanner & wasted-space report) |
| [`audio_tagger_with_dedupe.py`](music-library-toolkit/audio_tagger_with_dedupe.py) | `v1.0` | *New — unit-tested* | Supersedes [`audio_tagger.py` & `audio_tagger_fuzzy.py` v1.0](https://github.com/KnPk11/personal-toolkit/tree/ea4ac71/music-library-toolkit) (`ea4ac71`) |
| [`generate_playlists.py`](music-library-toolkit/generate_playlists.py) | `v1.0` | `v1.0` | Tested (smart `.m3u8` playlist generator from JSON tag manifest using meta-genre keyword groups & recipes) |
| [`media_tag_indexer.py`](music-library-toolkit/media_tag_indexer.py) | `v1.0` | `v1.0` | Tested (exports MP3 ID3 tags, Windows `POPM` 1–5 star ratings, `TMOO`/`TXXX:Mood` & comments to JSON) |
| [`discord_history_cleaner.py`](privacy-and-cleanup/discord_history_cleaner.py) | `v1.0` | `v1.0` | Live-tested & unit-tested (dry-run UTF-8 manifest, `--oldest-first`, `--after`/`--before`, cursor pagination, resumable log) |
| [`combine_html.py`](web-and-media-archival/combine_html.py) | `v1.2` | `v1.2` | Tested (inline body CSS `url()` inlining & empty-body skip) |
| [`file_sampler.py`](web-and-media-archival/file_sampler.py) | `v2.0` | `v1.0` ([`f176a6a`](https://github.com/KnPk11/personal-toolkit/commit/f176a6a)) | Unit-tested (`harvest` `--all` & `sample` modes, OS/icon noise filters, hash-aware collision dedupe & `--dry-run`) |
| [`snap-frame`](web-and-media-archival/snap-frame/README.md) | `v1.0` | `v1.0` | Live-tested on Windows 11 & self-tested (Per-Monitor DPI v2 click-through overlay, global hotkeys, `YYYY-MM-DD`/`YYYY.MM.DD` auto-numbering, Ghost Strip, Undo) |
| [`Save-MediaArchive.ps1`](web-and-media-archival/yt-dlp/Save-MediaArchive.ps1) | `v1.3` | *New — to be tested* | Supersedes [`Save-YouTubeChannels.ps1`, `Save-SoundCloudChannels.ps1` & `Save-UrlBatch.ps1` v2.0](https://github.com/KnPk11/personal-toolkit/tree/33e6a96/web-and-media-archival/yt-dlp) (`33e6a96`); end-of-session downloaded/failed/warnings summary + `logs/failed_downloads.log`; interactive menu on no-arg launch |
| [`Quarantine-MacOSJunk.ps1`](windows-admin/Quarantine-MacOSJunk.ps1) | `v1.1` | `v1.0` ([`79f9d4c`](https://github.com/KnPk11/personal-toolkit/commit/79f9d4c)) | New — to be tested (single-pass scan, explicit root/system guardrail, `-LiteralPath` & `.junk_quarantine` exclusion) |
| [`Rename-MediaFiles.ps1`](windows-admin/Rename-MediaFiles.ps1) | `v2.1` | *New — to be tested* | Supersedes [`Rename-MediaFiles.ps1` v1.1 & `Optimize-PhotoArchive.ps1` v1.0](https://github.com/KnPk11/personal-toolkit/tree/c7659ff/windows-admin) (`c7659ff`); `-DryRun` preview with per-folder summary & unmatched-file report |
| [`Secure-AIServers.ps1`](windows-admin/Secure-AIServers.ps1) | `v1.0` | `v1.0` | Tested (Windows Firewall IP-restricted inbound rules for ComfyUI & LM Studio) |
| [`Secure-SMBAccess.ps1`](windows-admin/Secure-SMBAccess.ps1) | `v2.1` | `v2.0` ([`44bf070`](https://github.com/KnPk11/personal-toolkit/commit/44bf070)) | New — to be tested (external `trusted-ips.json` config, `-Mode Status/Secure/Standard`, `-WhatIf`) |
| [`Shortcut-Manager.ps1`](windows-admin/Shortcut-Manager.ps1) | `v1.0` | *New — to be tested* | Supersedes [`Repair-Shortcuts.ps1` v1.0 & `Copy-ShortcutTargets.ps1` v1.1](https://github.com/KnPk11/personal-toolkit/tree/7d74017/windows-admin) (`7d74017`) |

### AutoHotkey Utilities (`ahk-utilities/`)

* **[`stealth-inactivity-lock/stealth-lock-keyboard.ahk`](ahk-utilities/stealth-inactivity-lock/stealth-lock-keyboard.ahk)** *(v1.2 — new, to be tested; last live-tested version `v1.1.2` at [`cd157c7`](https://github.com/KnPk11/personal-toolkit/commit/cd157c7), AutoHotkey v1)*: Novelty anti-snooping lock for unattended laptops (Keyboard edition). Loads `Passphrase`, `IdleTimeoutMs`, and `DeadzonePx` from a local git-ignored `config.ini` (copy [`config.example.ini`](ahk-utilities/stealth-inactivity-lock/config.example.ini) to `config.ini`), runs hidden (`#NoTrayIcon`), checks `User32\OpenInputDesktop` so it stays dormant while Windows is already locked, and automatically arms after inactivity (or immediately via **`RAlt & F9`** with screen on / **`RAlt & F10`** with monitor powered off; **`RAlt & Esc`** for password-protected exit). Moving the mouse beyond the desk-bump deadzone opens a 10-second passphrase challenge before calling `LockWorkStation`. *(Intended as a lightweight anti-snooping deterrent rather than hardened security.)*
* **[`stealth-inactivity-lock/stealth-lock-mouse.ahk`](ahk-utilities/stealth-inactivity-lock/stealth-lock-mouse.ahk)** & **[`position.ahk`](ahk-utilities/stealth-inactivity-lock/position.ahk)** *(v1.1 — new, to be tested; last live-tested version `v1.0.1` at [`46b9cde`](https://github.com/KnPk11/personal-toolkit/commit/46b9cde), AutoHotkey v1)*: Mouse-coordinate edition of the stealth lock. Loads `TargetXPercent`, `TargetYPercent`, and general settings from `config.ini`, sharing the automatic inactivity guard, `OpenInputDesktop` check, **`RAlt & F9`** / **`RAlt & F10`** / **`RAlt & Esc`** hotkeys, and deadzone with the Keyboard edition—once triggered, starts a 10-second lock timer, waits 5 seconds silently, and launches the companion floating red percentage HUD (`position.exe` if compiled, or `position.ahk` directly via AutoHotkey); holding the cursor on the target screen percentage coordinates (`X%`, `Y%`, in 5% steps) for 2 seconds flashes green and aborts the lock.
* **[`web-page-scroller.ahk`](ahk-utilities/web-page-scroller.ahk)** *(v2.1 — quick-tested, AutoHotkey v2)*: Browser-agnostic auto-scroller and *"Load more"* clicker designed for pre-loading long lazy-loaded feeds, infinite-scroll pages, and chat histories prior to offline archival (pairs well with [`combine_html.py`](web-and-media-archival/combine_html.py)). Features a compact 3×2 clickable button GUI with automatic browser re-focusing, a 1–10 speed slider, tray integration, persistent `page-scroller.ini` settings (`.gitignore`d), and opt-in *Keep on top* and *Stop when mouse moves* toggles:
  * **Wheel Down (`F6`) / Wheel Up (`Shift+F6`)**: Scroll continuously under the pointer (or scroll the active browser window when clicked from the GUI).
  * **Page Down (`F7`) / Page Up (`Shift+F7`)**: Send `Page Down` / `Page Up` to the target browser window.
  * **Auto-Click (`F8`)**: Repeatedly click the button under the pointer (e.g. *"Load more"* / *"See more"*; gives a 3-second positioning countdown when triggered via the GUI button).
  * **Stop (`Esc`)** *(or clicking/pressing the active mode again)*: Stop immediately.

### Backup & Storage Triage (`backup-and-drift/`)

* **[`cleanup_check.py`](backup-and-drift/cleanup_check.py)** *(v1.5 — unit-tested via [`tests/test_cleanup_check.py`](backup-and-drift/tests/test_cleanup_check.py); last live-tested version `v1.3` at [`df04847`](https://github.com/KnPk11/personal-toolkit/commit/df04847))*: Compares an archive or trash folder against a live directory using a size-first, lazy-hash strategy (`md5` or `sha256`). Defaults to **Full Scan** (with a 1 MB head+tail pre-filter to reject non-matches >2 MB early, then full 100% hash verification before classifying duplicates) plus an opt-in **`--fast`** (`-f`) partial-hash mode. Supports non-interactive `argparse` CLI flags (with interactive fallback), read-only **`--dry-run`**, **`--two-way`** reverse diffing (`[LIVE ONLY]`), and active triage into `<Archive>/_TO_REVIEW/` (`Unique_Survivors` & `Updated_Versions`) and `<Archive>/_TO_DELETE/` (or pass **`--leave-duplicates`** to keep duplicates in place). Ignored OS/shortcut junk (`Thumbs.db`, `.DS_Store`, `desktop.ini`, `.lnk`) is also swept into `_TO_DELETE` and empty folders are pruned, leaving only `_TO_REVIEW` and `_TO_DELETE` at the archive root.
  * **Typical Use Case (Post-Reorganisation Safety Net):** When syncing large drives after major folder reorganisations (for example, using **FreeFileSync** with versioning enabled so deleted/moved files go to a timestamped archive folder), the archive typically mixes safe-to-delete duplicates (files that were simply moved or renamed on the live drive) with files that were accidentally deleted. Running `cleanup_check.py` before purging the timestamped archive separates those true survivors into a review directory while leaving verified duplicates behind for safe deletion.
* **[`directory_drift_sync.py`](backup-and-drift/directory_drift_sync.py)** *(v1.0 — unit-tested via [`tests/test_directory_drift_sync.py`](backup-and-drift/tests/test_directory_drift_sync.py); last live-tested standalone scripts at [`2bcf9db`](https://github.com/KnPk11/personal-toolkit/tree/2bcf9db/backup-and-drift))*: Unified pre-sync CLI combining `directory_drift_analyser.py` and `automated_drift_reorg.py` (with interactive fallback if run without arguments):
  * **`advise`**: Read-only folder-level report fingerprinting directories by `(total_size, file_count)` above `--min-size-mb` to spot moved or renamed folders before syncing.
  * **`realign`**: File-level backup realigner (safe dry-run by default; pass `--apply` to execute) that locks already-aligned files against duplicate theft, relocates moved files via `(filename, size, mtime)`, relocates moved-and-renamed files via 128 KB partial + full MD5 verification, and cleans up orphaned empty Backup folders.
  * **Why Use Alongside FreeFileSync / `rsync`:** While FreeFileSync has a native *"Use database file to detect changes"* (`sync.ffs_db`) tick-box, it only detects moves if you had already synced at least once with that option enabled *before* reorganising, and is specific to FreeFileSync. `directory_drift_sync.py` works retroactively on any existing mirror backup and remains completely tool-independent.

  ```bash
  python backup-and-drift/directory_drift_sync.py advise  "K:\My Documents" "Z:\My Documents" --min-size-mb 100
  python backup-and-drift/directory_drift_sync.py realign "K:\My Documents" "Z:\My Documents"          # dry-run
  python backup-and-drift/directory_drift_sync.py realign "K:\My Documents" "Z:\My Documents" --apply  # execute
  ```
* **[`disk-refresh/diskrefresh.py`](backup-and-drift/disk-refresh/diskrefresh.py)** *(v1.1 — live-tested on Windows 11 & self-tested via `self-test` — see [`disk-refresh/README.md`](backup-and-drift/disk-refresh/README.md))*: Zero-dependency file-level alternative to legacy sector refreshers (*DiskFresh*) for Windows 11 and Linux:
  * **Media-aware modes**: On spinning HDDs (`--media hdd`), writes a verified copy beside each file (`.diskrefresh.tmp`), flushes and reads back bypassing the OS RAM page cache (`FILE_FLAG_NO_BUFFERING` / `POSIX_FADV_DONTNEED`), atomically swaps via Win32 `ReplaceFileW` keeping a `.diskrefresh.bak` backup until post-swap verification succeeds, and restores original Windows `CreationTime`, `ModifiedTime`, and attributes. On SSDs and USB flash (`--media ssd|flash`), defaults to read-only `verify` to avoid unnecessary flash wear unless `--rewrite` is explicitly requested.
  * **Off-drive journal & stall protection**: Stores resumable SHA-256 journals in a gitignored `disk-refresh/.diskrefresh/jobs/` directory alongside the script (detecting silent bit-rot without overwriting damaged bytes), skips symlinks/junctions/cloud placeholders/EFS/sparse/hard-linked files by default, cools down automatically if a tired drive stalls, and pauses cleanly between files on `Ctrl+C` or a `PAUSE` file.

  ```powershell
  py -3 backup-and-drift\disk-refresh\diskrefresh.py self-test
  py -3 backup-and-drift\disk-refresh\diskrefresh.py verify  "D:\MyArchive"
  py -3 backup-and-drift\disk-refresh\diskrefresh.py refresh "D:\MyArchive" --media hdd --max-gb 1
  ```
* **[`file_integrity.py`](backup-and-drift/file_integrity.py)** *(v1.0 — tested)*: Zero-dependency bit-rot and drift auditor for protecting files on external NTFS/exFAT drives without native filesystem checksums. Maintains a `manifest.json` hash database across three modes (`index`, `check`, `repair`), explicitly distinguishing silent data corruption (`[CORRUPTED]` — hash changed at the same path) from reorganised/renamed files (`[DRIFT]`), deletions (`[MISSING]`), and additions (`[NEW]`).

  ```bash
  python backup-and-drift/file_integrity.py index  "Z:\MediaArchive"
  python backup-and-drift/file_integrity.py check  "Z:\MediaArchive"
  python backup-and-drift/file_integrity.py repair "Z:\MediaArchive"
  ```
* **[`find_duplicates.py`](backup-and-drift/find_duplicates.py)** *(v1.0 — tested)*: Zero-dependency duplicate file scanner using a three-tier I/O reduction pipeline (**exact byte size** → **first 1 MB partial MD5** → **full MD5 verification**) and reporting grouped duplicate paths alongside total wasted space in GB.

  ```bash
  python backup-and-drift/find_duplicates.py "D:\Media"
  ```

### Music Library & DJ Toolkit (`music-library-toolkit/`)

* **[`audio_tagger_with_dedupe.py`](music-library-toolkit/audio_tagger_with_dedupe.py)** *(v1.0 — unit-tested via [`music-library-toolkit/tests/test_audio_tagger_with_dedupe.py`](music-library-toolkit/tests/test_audio_tagger_with_dedupe.py); supersedes the last live-tested standalone `audio_tagger.py` & `audio_tagger_fuzzy.py` at [`ea4ac71`](https://github.com/KnPk11/personal-toolkit/tree/ea4ac71/music-library-toolkit))*: Migrates physical folder-based playlists (e.g. `Playlists\Peak Time\track.mp3`, `Playlists\Spotlight\track.mp3` containing duplicate MP3 copies) into ID3 tags on your single Master music library and removes the redundant copies (while leaving any unique tracks not yet in Master untouched):
  * **Exact + optional `--fuzzy` matching**: Reads `artist - title` signatures via `mutagen` alone (dropping the `music-tag` dependency) and supports interactive `[y/n/a/q]` fuzzy token-sort matching (using `thefuzz` if installed, or standard-library `difflib` automatically).
  * **Flexible metadata transfer & `mtime` preservation**: Appends subfolder names to `; `-delimited Comment tags (`--append-comment`), sets 1–5 star Windows Explorer `POPM` ratings (`--stars 1..5`), or performs both in one pass while preserving each Master track's original file modification timestamp by default.
  * **Safe by default**: Runs as a read-only dry-run unless `--apply` is passed (plus optional `--keep-duplicates` to tag Master files without deleting Folder A duplicates).

  ```bash
  python music-library-toolkit/audio_tagger_with_dedupe.py "D:\Playlists" "K:\Master" --append-comment --stars 4          # dry-run
  python music-library-toolkit/audio_tagger_with_dedupe.py "D:\Playlists" "K:\Master" --append-comment --fuzzy 85 --apply # execute
  ```
* **[`generate_playlists.py`](music-library-toolkit/generate_playlists.py)** *(v1.0 — tested)*: Lightweight smart `.m3u8` playlist generator designed for quickly assembling playlists on the fly (e.g. for guests or parties) from a JSON library tag dump—matching tracks across fuzzy meta-genre keyword groups (`Techno_All`, `House_All`, `Chillout_Lounge`, `Bass_Music`), star ratings, virtual playlist tags, and release years.
* **[`media_tag_indexer.py`](music-library-toolkit/media_tag_indexer.py)** *(v1.0 — tested)*: Lightweight ID3 metadata backup and indexing tool (`mutagen`). Snapshots curated MP3 tags—including Windows Explorer `POPM` byte-to-star ratings, standard `TMOO` and Mp3tag `TXXX:Mood` frames, and `COMM` comments—into `full_library_backup.json` (protecting hours of manual tagging against rogue media-player overwrites without duplicating gigabytes of audio, while powering fast offline queries for [`generate_playlists.py`](music-library-toolkit/generate_playlists.py)).

### Privacy & Account Cleanup (`privacy-and-cleanup/`)

* **[`discord_history_cleaner.py`](privacy-and-cleanup/discord_history_cleaner.py)** *(v1.0 — live-tested & unit-tested via [`privacy-and-cleanup/tests/test_discord_history_cleaner.py`](privacy-and-cleanup/tests/test_discord_history_cleaner.py))*: Targeted, resumable Discord message history cleaner for a single channel or DM (`httpx`, reads `DISCORD_TOKEN` strictly from the environment):
  * **Safe dry-run & confirmation**: Defaults to read-only dry-run (writing UTF-8 message previews to `.gitignore`d `candidates.json`), requires `--execute` plus typing the exact channel ID to delete, and logs every `deleted`, `missing`, and `skipped_system` (HTTP `403` code `50021` call/system message) ID to `deleted_log.jsonl` for resumability.
  * **Ordering, date ranges & full pagination**: Supports `--oldest-first` / `--earliest-first`, `--after` / `--before` (`YYYY-MM-DD` local-time inclusive bounds or ISO-8601 timestamps), and `min_id`/`max_id` cursor pagination (`--limit` / `--all`) with `202`/`429` backoff to bypass Discord search's 9,975 offset cap.

  ```powershell
  $env:DISCORD_TOKEN = "your-token-here"
  python privacy-and-cleanup/discord_history_cleaner.py --channel-id <CHANNEL_ID> --author-id <USER_ID> --limit 10
  python privacy-and-cleanup/discord_history_cleaner.py --channel-id <CHANNEL_ID> --author-id <USER_ID> --oldest-first --after 2024-01-01 --before 2024-06-30 --all --execute
  ```

### Web & Media Archival (`web-and-media-archival/`)

* **[`combine_html.py`](web-and-media-archival/combine_html.py)** *(v1.2 — tested)*: Converts saved `"Webpage, Complete"` dumps (`_files`, `_data`, or `" files"`) into self-contained standalone HTML files and stitches multi-page local HTML websites into a single portable document—inlining local CSS, inline body `url(...)` references, and base64-encoded images while preserving external stylesheet links and skipping embedded iframe targets and empty-body files.
* **[`file_sampler.py`](web-and-media-archival/file_sampler.py)** *(v2.0 — unit-tested via [`web-and-media-archival/tests/test_file_sampler.py`](web-and-media-archival/tests/test_file_sampler.py); last live-tested version `v1.0` at [`f176a6a`](https://github.com/KnPk11/personal-toolkit/commit/f176a6a))*: Media harvester and stratified random sampler for `video`, `images`, and `audio` across deeply nested folders or old hard drives (with interactive prompt fallback if run without arguments):
  * **`harvest` (`--all`)**: Single-pass case-insensitive extraction of all media off mixed drives—automatically pruning OS/app junk trees (`AppData`, `Windows`, `Program Files`, `node_modules`, `.junk_quarantine`, etc.) and filtering tiny app icons/UI sound effects (`--min-size-kb`).
  * **`sample`**: Stratified random batch sampling per category (`--count`, `--seed`).
  * **Hash-aware collision & duplicate handling**: When flattening multiple folders containing `IMG_0001.jpg`, skips byte-identical copies via lazy SHA-256 checks while renaming genuinely different colliding files to `IMG_0001_1.jpg` (plus optional `--dedupe` for cross-filename deduplication and `--dry-run`).

  ```bash
  python web-and-media-archival/file_sampler.py "E:\" "D:\ExtractedMedia" --all --dedupe --dry-run
  python web-and-media-archival/file_sampler.py "K:\Media" "D:\USB_Batch" --mode sample --count 25
  ```
* **[`snap-frame`](web-and-media-archival/snap-frame/README.md)** *(v1.0 — live-tested on Windows 11 & self-tested via `build.ps1 -Test` — see [`snap-frame/README.md`](web-and-media-archival/snap-frame/README.md))*: Zero-dependency C# WinForms screenshot overlay (compiled with Windows' built-in `.NET Framework 4.x csc.exe`) inspired by CropperCapture, tailored for selectively archiving Discord, Telegram, and WhatsApp chats:
  * **Per-Monitor DPI v2 click-through frame**: Hollow resizable border with translucent tint lets you scroll chats directly underneath; hides tint/ghost layers and flushes DWM before capturing clean 1:1 physical pixels without stealing focus.
  * **Smart naming & alignment helpers**: Persistent `YYYY-MM-DD` / `YYYY.MM.DD` toggle with auto-incrementing running numbers, Ghost Strip bottom-edge alignment overlay, Recycle Bin undo (`Shift+F9` / `Ctrl+Z`), size presets (`750×1050` default) with hold-to-repeat `-10` / `+10` height steppers, and a sticky accelerating `Arrows` pixel-nudge mode.

  ```powershell
  powershell -ExecutionPolicy Bypass -File .\web-and-media-archival\snap-frame\build.ps1 -Test
  ```
* **[`yt-dlp/Save-MediaArchive.ps1`](web-and-media-archival/yt-dlp/Save-MediaArchive.ps1)** *(v1.3 — new, to be tested; supersedes the last live-tested standalone `v2.0` wrappers at [`33e6a96`](https://github.com/KnPk11/personal-toolkit/tree/33e6a96/web-and-media-archival/yt-dlp))*: Unified PowerShell `yt-dlp` archiver driven by an external git-ignored `channels.json` (copy [`channels.example.json`](web-and-media-archival/yt-dlp/channels.example.json) to `channels.json`). Opens an interactive mode menu when double-clicked or launched with no arguments (including standalone one-off URL modes without requiring `channels.json`):
  * **Platform-agnostic profiles**: Groups subscriptions into **`video_sources`** (tiered `1440p` / `1080p` / `720p` video channels with `--break-on-existing`, anti-throttle jitter, portable `bin\deno.exe` `ejs:github` challenge solving, and per-source archive logs), **`audio_sources`** (DJ mixes, podcasts, and music feeds across SoundCloud, Mixcloud, Bandcamp, or YouTube—extracting audio with artwork/metadata/JSON sidecars while omitting `--break-on-existing` so pinned mixes don't hide newer uploads), and **`-Url`** (high-throughput one-off downloads).
  * **End-of-session summary & failure log**: Prints a per-source table of downloaded, failed, and warning counts (preserving live stdout progress bars), categorizes failures (including `Members-only`, `Private`, `Unavailable`, `Sign-in/age`, and `Other`), and appends failed items to `logs\failed_downloads.log`.
  * **Focused runtime overrides & dry-run**: `-Mode All|Video|Audio`, `-Url`, `-Resolution`, `-AudioOnly`, `-AudioFormat`, `-AudioQuality`, `-After` / `-Before` (`none` clears config defaults), `-Items` (e.g. `"1:24"` slice), `-Max`, `-NoUpdate`, `-NoPause`, and native PowerShell `-WhatIf`. *(Kept in native PowerShell for straightforward Windows maintenance; the language-agnostic `channels.json` schema can be shared with a Bash/Linux wrapper if needed later.)*

  ```powershell
  Copy-Item .\web-and-media-archival\yt-dlp\channels.example.json .\web-and-media-archival\yt-dlp\channels.json
  .\web-and-media-archival\yt-dlp\Save-MediaArchive.ps1                                   # Interactive menu
  .\web-and-media-archival\yt-dlp\Save-MediaArchive.ps1 -WhatIf                           # Preview all video + audio commands
  .\web-and-media-archival\yt-dlp\Save-MediaArchive.ps1 -Mode Video -After 20260101       # Video subscriptions from date onwards
  .\web-and-media-archival\yt-dlp\Save-MediaArchive.ps1 -Mode Audio                       # Audio / DJ mix feeds only
  .\web-and-media-archival\yt-dlp\Save-MediaArchive.ps1 -Url "https://..." -AudioOnly     # One-off DJ mix as MP3
  ```

### Windows Administration (`windows-admin/`)

* **[`Quarantine-MacOSJunk.ps1`](windows-admin/Quarantine-MacOSJunk.ps1)** *(v1.1 — new, to be tested; last live-tested version `v1.0` at [`79f9d4c`](https://github.com/KnPk11/personal-toolkit/commit/79f9d4c))*: Non-destructive PowerShell cleanup utility for shared drives and Obsidian vaults touched by macOS and Windows. Performs a single-pass recursive scan for `.DS_Store`, `._*` (AppleDouble), `.Spotlight-V100`, `__MACOSX`, and `Thumbs.db` files—excluding `.obsidian\` and `.junk_quarantine\` directories—and moves matches into a timestamped `.junk_quarantine\<timestamp>` folder (created lazily) with an `original_paths.log` audit trail, drive/UNC/system-root guardrails, `-LiteralPath` bracket safety, and `-WhatIf` previews.
* **[`Rename-MediaFiles.ps1`](windows-admin/Rename-MediaFiles.ps1)** *(v2.1 — new, to be tested; supersedes the last live-tested `Rename-MediaFiles.ps1` `v1.1` & `Optimize-PhotoArchive.ps1` `v1.0` at [`c7659ff`](https://github.com/KnPk11/personal-toolkit/tree/c7659ff/windows-admin))*: Unified PowerShell photo and media archive maintenance CLI (with interactive menu fallback if launched without arguments). Supports `-Recurse`, collision guards (including planned-target collision checks during preview), case-sensitive extension lowercasing (`-cne`), `-LiteralPath` bracket safety, and `-DryRun` (alias `-Preview`, also offered in the interactive menu; `-WhatIf` behaves the same way) listing relative old → new names, per-folder counts, unmatched media files, and un-scanned subfolders across six modes:
  * **`Camera`**: Normalises `PXL_*`, `IMG_*`, and `VID_*` filenames (preserving optional milliseconds and `.NIGHT` / `.MP` suffixes) into `YYYY-MM-DD - HHMMSS[-mmm]`.
  * **`Capture`**: Normalises `<App>_YYYY-MM-DD_HH-MM-SS.mmm_<Width>x<Height>` screenshots into `YYYY-MM-DD HH-MM-SS.mmm (WxH)`.
  * **`Extensions`** / **`Thumbs`** / **`Hygiene`** / **`All`**: Standardises uppercase extensions (`.JPG` → `.jpg`), removes legacy `Thumbs.db` caches, or runs everything in one pass.

  ```powershell
  .\windows-admin\Rename-MediaFiles.ps1 -Path "D:\Photos" -Mode All -Recurse -DryRun
  .\windows-admin\Rename-MediaFiles.ps1 -Path "D:\Photos\Import" -Mode Camera -LowercaseExtensions -WhatIf
  .\windows-admin\Rename-MediaFiles.ps1 -Path "D:\Photos" -Mode Hygiene -Recurse -WhatIf
  ```
* **[`Secure-AIServers.ps1`](windows-admin/Secure-AIServers.ps1)** *(v1.0 — tested)*: Elevated PowerShell helper for split-host local AI setups (such as a Windows GPU workstation serving backends to an Open WebUI server). Creates inbound TCP Windows Firewall rules allowing **ComfyUI** (`8188`) and **LM Studio** (`1234`) strictly from a designated LAN server IP.
* **[`Secure-SMBAccess.ps1`](windows-admin/Secure-SMBAccess.ps1)** *(v2.1 — new, to be tested; last live-tested version `v2.0` at [`44bf070`](https://github.com/KnPk11/personal-toolkit/commit/44bf070))*: PowerShell utility that audits active inbound Windows Firewall Port 445 (SMB) exposure and enforces a strict IP/CIDR allowlist loaded from an external `trusted-ips.json` config (copy [`trusted-ips.example.json`](windows-admin/trusted-ips.example.json) to `trusted-ips.json`, which is `.gitignore`d so private LAN/VPN topology stays out of Git). Validates all IP/CIDR entries with lockout protection before modifying rules, supports non-interactive CLI modes (`-Mode Status | Secure | Standard`), `-WhatIf` dry runs, and an interactive menu fallback:

  ```powershell
  Copy-Item .\windows-admin\trusted-ips.example.json .\windows-admin\trusted-ips.json
  .\windows-admin\Secure-SMBAccess.ps1 -Mode Status              # Read-only exposure audit (no elevation needed)
  .\windows-admin\Secure-SMBAccess.ps1 -Mode Secure -WhatIf      # Preview firewall lockdown (Run as Administrator)
  .\windows-admin\Secure-SMBAccess.ps1 -Mode Secure              # Enforce IP allowlist & hijack built-in Port 445 rules
  .\windows-admin\Secure-SMBAccess.ps1 -Mode Standard            # Restore default LocalSubnet LAN sharing
  ```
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
