# FileFresh

Reads every file in one folder and checks it. On a hard disk it can also write those same bytes back, so the copy stored on the platters is fresh. The original file is replaced only after the new copy has been read back and the SHA-256 matches.

This is a file-level stand-in for a tool like DiskFresh. It does not rewrite unused space, the file table, or sectors that no longer hold a file. It refreshes the bytes of the files you point it at.

Copy this whole folder to the Windows PC. Keep it on the internal disk, not on the drive you are refreshing. The log and the hash journal go in a gitignored `.diskrefresh\jobs\` folder inside this app directory, so a stall on the old drive does not take the record with it.

## Before the real disk

1. Install Python 3.8 or newer. The installer from [python.org](https://www.python.org/downloads/) needs "Add python.exe to PATH" ticked. Or:

   ```
   winget install -e --id Python.Python.3.12
   ```

   Nothing else is installed. The script uses only the Python standard library.

2. Open a terminal in this folder and run:

   ```
   py -3 diskrefresh.py self-test
   ```

   That builds a temporary folder, refreshes it, and checks the safety paths. It does not touch your files. On Windows it also checks that creation times survive a refresh.

3. Trial one gigabyte of the real folder:

   ```
   py -3 diskrefresh.py refresh "D:\MyArchive" --media hdd --max-gb 1
   ```

   It asks before it writes and saves a timestamped `%` checkpoint when it stops. Running the exact same command again fast-forwards past already-completed files and does the next 1 GB chunk (or drop `--max-gb 1` to finish the rest).

4. Refresh the rest:

   ```
   py -3 diskrefresh.py refresh "D:\MyArchive" --media hdd
   ```

Double-click `Start-Here.cmd` for the questions, or drop a folder onto that file. From a terminal, `py -3 diskrefresh.py` is the better way, because the `.cmd` waits for a key at the end.

## Resume or start fresh

| Launcher action | Command | What happens |
| --- | --- | --- |
| 1. Refresh | `refresh` | Continues a compatible unfinished refresh automatically. |
| 2. Verify | `verify` | Reads every eligible file in the selected scope again and compares saved hashes. |
| 3. Resume verification | `verify --resume` | Continues an unfinished verification, trusting files completed earlier. |
| 4. New refresh | `refresh --new-run` | Starts a new pass using the existing hashes and normal refresh interval. |

**Choose 2 for an integrity check.** Fast resume skips completed files when their size and exact modification time match. It cannot detect silent corruption in skipped files. The summary counts files completed earlier separately. Only one unfinished pass is tracked per history. Starting another pass replaces its checkpoint and retains the hash journal.

For 5 GB refresh trials, choose 1 each time. Leave the limit blank to finish everything remaining. A file larger than the limit is deferred whole. Raise or remove the limit when the app reports exit code 7. For forced trials repeat `--force` each time. Use `--new-run` only on the first invocation if you intend to restart.

FileFresh checks the target path, volume serial on Windows (device ID on POSIX) and folder identity. If a different drive reuses the same path, FileFresh stops. Reconnect the original or select a dedicated history on the internal disk for the other drive with `--state-dir`. Keep using that directory for that drive. Cloned serials are possible, so check the connected drive yourself. Older checkpoints without a volume ID retain their hashes but cannot skip files on the first run after upgrade.

## Hard disk, SSD, or flash

| Media | Default mode | Full rewrite | Default speed limit |
| --- | --- | --- | --- |
| `hdd` | Reads each file and writes the same bytes back | Default (`refresh`) | Uncapped (or `--max-mbps <N>`) |
| `ssd` | Reads and checks only (`verify`) | Opt-in (`refresh --rewrite`) | Uncapped (or `--max-mbps <N>`) |
| `flash` | Reads and checks only (`verify`) | Opt-in (`refresh --rewrite`) | `40 MB/s` (or `--max-mbps <N>`, `0` for uncapped) |

```
py -3 diskrefresh.py verify "E:\USB" --media flash
py -3 diskrefresh.py refresh "E:\USB" --media flash --rewrite
```

An SSD or a USB stick has no magnetic signal to refresh. Rewriting it uses wear and can make a cheap stick hot. A full read is the right check: if a file cannot be read, you hear about it before the stick dies. NAND that has sat unpowered for years can lose charge, and a rewrite helps that case. Pass `--rewrite` only when you want that and you accept the wear.

```
py -3 diskrefresh.py refresh "D:\SSD" --media ssd --rewrite
```

### Flash buffering and pacing

Choose **3 (flash)** in the launcher or pass `--media flash`. Verify and refresh have no fixed pause between files by default. The 40 MiB/s limit covers reads and writes combined. Use `--sleep` for an explicit delay or enter `0` at the speed prompt to remove the cap.

For a checked refresh of a file larger than 8 MiB, FileFresh fills a RAM buffer before switching to writes. It flushes the temporary copy once per batch and still verifies it before replacing the original. It checks for stop requests in 8 MiB steps. In-place rewrites use the original small chunks.

The buffer adjusts per file to about one-sixteenth of available RAM, rounded down to an 8 MiB step, with a minimum of 8 MiB and a maximum of 1 GiB or the file size, whichever is smaller. For example, 8 GiB available gives a 512 MiB batch. If the RAM query fails, the limit is 64 MiB. If allocation fails, the app halves the request down to 8 MiB.

During a batched copy, FileFresh measures consecutive 64 MiB write intervals. Once it has a baseline, two intervals below 45% of the recent median trigger a rest if data remains. The first rest defaults to 15 seconds. `--no-adapt` disables automatic rests and keeps batching enabled. A blocked device operation must return before the app can respond.

## Timestamps

Creation time and modified time are put back after each file. That is the right default.

Modified time is what backup and sync tools use. If it becomes "today", the next backup copies the whole archive again.

Creation time is what Explorer shows as "Date created", and some photo views sort by it. The refresh did not create a 15-year-old file today. The dates are metadata. Writing the bytes refreshes the data either way, and putting the old dates back does not undo that write.

`--no-preserve-times` leaves the new dates in place. Use it only if you want every file to look newly written.

On Windows, creation time, modified time, and access time are all restored. On other systems there is often no creation time to restore; modified time still is.

Keep the archive idle during refresh. Close editors and pause sync tools. Safe mode checks file identity, size, link count and exact modification time before replacement. Windows also blocks ordinary writers during copying and final verification. On POSIX the lock is advisory. Renames and uncooperative writers can still race these checks.

Verify leaves target files alone. It writes logs and the journal in the state folder, so keep that folder outside the archive. The filesystem may update access times on reads.

## Pause, and a drive that is struggling

Pause after the current file, not in the middle of it:

- Press `P`, or Ctrl+C once.
- Or create the `PAUSE` file whose path is printed when the run starts. Delete it to continue.
- Press `C` or Enter to continue. Press `Q`, or Ctrl+C again, to stop.

A stop during the copy leaves the original file as it was. A stop during post-replacement verification leaves the backup for inspection. Check the logged paths before resuming.

If a large transfer suddenly runs much slower than the ones before it, the script rests the drive (8 seconds on a hard disk, 15 on flash, then longer if it keeps stalling). You can also set a hard limit:

```
py -3 diskrefresh.py refresh "D:\MyArchive" --media hdd --max-mbps 30 --sleep 0.5 --cool-down 20
py -3 diskrefresh.py refresh "E:\USB" --media flash --rewrite --max-mbps 0 --rest-every 2m --rest-for 30s
```

`--sleep` is a fixed wait after every file. `--max-mbps` sets a read/write speed cap in MB/s on any media (pass `--max-mbps 0` to remove the default `40 MB/s` cap on `flash`; the interactive menu also asks for a custom MB/s limit or `0` for uncapped). `--rest-every` (e.g. `120` or `2m`) automatically pauses active I/O at safe chunk/file boundaries for `--rest-for` (default `30s`, or `manual` to wait until you press `C`/Enter; press `C` during a timed rest to skip it early) as a burst-and-cool alternative to continuous speed throttling. `--no-adapt` turns the automatic stall rest off. `--background` drops Windows disk priority so the PC stays usable. The default is already a lower process priority. `--foreground` leaves it normal.

The script asks Windows not to sleep while a refresh is running. The screen can still turn off. `--allow-sleep` disables that.

## What a later run does

The journal remembers each file's size, modified time, SHA-256, and when it was rewritten.

- Within 365 days, a later run reads the file and compares the hash. If it matches, it does not write it again.
- If the size and modified time are unchanged but the hash is not, that is reported as bit rot. The file is not overwritten. Compare it with another backup before you replace it. The paths are listed at the end and in `bitrot.txt` next to the journal.
- When both the hash and the size or modification time change, the refresh interval is measured from the file's modification time. Old edits are due immediately. A verify pass does not reset their age.
- `--force` rewrites anyway. `--interval-days 0` rewrites on every completed run. An interrupted run still resumes.
- `--new-run` ignores an unfinished run and starts over.

Check a folder without writing:

```
py -3 diskrefresh.py verify "D:\MyArchive"
py -3 diskrefresh.py report "D:\MyArchive"
```

`report` with no folder lists every job. You can compare one file yourself:

```
Get-FileHash -Algorithm SHA256 "D:\MyArchive\photo.jpg"
```

The journal stores the hash in lowercase. `Get-FileHash` prints uppercase. They are the same digest.

## Other useful switches

```
py -3 diskrefresh.py refresh "D:\MyArchive" --dry-run
py -3 diskrefresh.py refresh "D:\MyArchive" --exclude "*.tmp" --exclude "Thumbs.db"
py -3 diskrefresh.py refresh "D:\MyArchive" --start-at "2014/June"
py -3 diskrefresh.py refresh "D:\MyArchive" --max-files 20
py -3 diskrefresh.py refresh "D:\OnePhoto.jpg" --media hdd --yes
```

`--exclude` skips matching files and folders (including permission-denied subfolders you want to bypass).

`--dry-run` only counts. It does not read file contents.

These are skipped:

- Shortcuts, symbolic links, and junctions. The refresh cannot walk out of the folder.
- Another disk mounted inside the folder.
- Sparse files, because rewriting them can expand them to their full size. `--include-sparse` overrides that.
- Encrypted files (Windows EFS) and cloud placeholders that are not stored locally, such as an online-only OneDrive file. Reading those would download them.
- `$Recycle.Bin` and `System Volume Information`.
- Hard-linked files (skipped by default so they never trigger an unbacked in-place rewrite; pass `--include-hardlinks` to rewrite them in place so their linked names stay attached).

The root of a drive (`D:\`) is refused unless you pass `--allow-drive-root`. Point it at a folder.

## How the rewrite stays safe

For a normal hard-disk refresh, each file is handled like this:

1. The file is read and hashed. If a previous hash says the bytes have rotted, it stops for that file and does not write.
2. A temporary file with a random name ending in `.diskrefresh.tmp` is created exclusively in the same folder, flushed to disk and read back. The app requests cache bypass where supported. A mismatch stops replacement. A matching read cannot guarantee the physical condition of the media.
3. Before each replacement attempt, including retries, the app checks the original and temporary file again. Windows `ReplaceFile` (or a rename on other systems) installs the copy and keeps the original as `filename.diskrefresh.bak`.
4. By default the app reads the installed copy back and checks its hash. Windows logs a warning if it has to use buffered verification. The app checks file IDs across replacement unless Windows explicitly reports FAT, FAT32 or exFAT. Unknown filesystems and failed volume queries keep the strict checks.

On **FAT, FAT32 and exFAT**, file IDs can change on rename or be unavailable. Even with `--quick`, the app reads both the installed file and the backup and compares each with the original SHA-256 and byte count. This adds one full backup read per refreshed file. If either check fails, both files stay in place. Failed copies can leave a randomly named temporary file for manual inspection. Keep other programs off the archive until the pass is finished.

If final verification fails, the job stops and leaves both versions in place. **The normal filename may hold damaged data or a newer save.** The original should be beside it under `filename.diskrefresh.bak`. Check both before using either. There is no automatic rollback after a failed readback.

### After an interruption

The app leaves possible recovery files alone, including names ending in `.diskrefresh.tmp`, `.diskrefresh.bak`, `.diskrefresh.bad` or `.diskrefresh.write-test`. Refresh stops before writing if the scan finds these names or unreadable entries. Verify checks the other readable files and reports an incomplete pass.

Inspect the logged paths. Preserve all versions on another drive and compare them with a trusted backup or earlier checksum. If the original name is missing, the `.diskrefresh.bak` file may be the original. Restore a confirmed good copy and move remaining recovery files outside the target before retrying. A filename alone cannot establish which copy is good.

This needs free space at least as large as the biggest file, plus about 64 MB. Files that do not fit are skipped and listed. Free some space and run the same command again.

`--in-place` rewrites inside the file and needs no extra space. A power cut during that file can damage it. The script asks you to type `INPLACE`, and a scripted run also needs `--i-accept-risk`.

Safe replace preserves NTFS alternate streams not present on the temp copy (such as `:Zone.Identifier`) and keeps access control lists when Windows can merge them. Leave `--ignore-acl-errors` off unless you accept losing the original permissions. A rename failure can indicate a partial replacement. Inspect the logged paths before retrying. In-place refresh keeps existing streams and ACLs directly.

Outside FAT compatibility mode, `--quick` skips the extra read after the swap when the write time is unchanged. It can miss same-size edits that preserve the timestamp. Leave it off for important files. The temp file is still checked before the original is touched.

## If the drive is already failing

Clicks, disconnects, or files that will not read mean the drive is dying. Rewriting it is the wrong job. Copy the files off, with a recovery tool if reads are failing. This script reports a file it cannot read and, in the normal mode, leaves that file as it was. It will not invent the missing bytes.

Bit rot that is already in a file is reported, not repaired. Rewriting would only store the damaged bytes again.

## Where the record is

```
<disk-refresh>\.diskrefresh\jobs\YYYY-MM-DD_HH-MM-SS-mmm_<id>\
  journal.jsonl    one line per file, including the SHA-256
  session.log
  summary.txt
  bitrot.txt
  errors.txt
  status.json      live progress
  PAUSE            you create this to pause
```

`--state-dir D:\logs\photos-job` stores that job somewhere else. If you put it on the disk you are refreshing, the script warns you.

Exit codes are `0` for success, `1` for refusal or cancellation, `2` for bit rot or critical refresh failure, `3` for file errors, unreadable scan entries or possible recovery files, `4` for a user stop, `5` for insufficient space, `6` for a history, checkpoint or job I/O failure and `7` when remaining files exceed the trial limit. Inspect the reported paths before retrying. A failed checkpoint write can leave an older checkpoint on disk; if a hard power cut truncates the final line of `journal.jsonl` (exit code `6`), back up `journal.jsonl` and remove only that incomplete trailing line before resuming.

## What this is not

DiskFresh reads and rewrites every sector of a partition, including free space, while Windows is running. FileFresh only walks real files in one folder. Unused space does not hold your files, so leaving it alone does not leave your photos stale. The file table itself is not rewritten. Do not point this at `C:\Windows`.

It is not a backup. Keep another copy of anything you cannot lose.
