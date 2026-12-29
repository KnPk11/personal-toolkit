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

   It asks before it writes. The same command again continues where it left off.

4. Refresh the rest:

   ```
   py -3 diskrefresh.py refresh "D:\MyArchive" --media hdd
   ```

Double-click `Start-Here.cmd` for the questions, or drop a folder onto that file. From a terminal, `py -3 diskrefresh.py` is the better way, because the `.cmd` waits for a key at the end.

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

## Timestamps

Creation time and modified time are put back after each file. That is the right default.

Modified time is what backup and sync tools use. If it becomes "today", the next backup copies the whole archive again.

Creation time is what Explorer shows as "Date created", and some photo views sort by it. The refresh did not create a 15-year-old file today. The dates are metadata. Writing the bytes refreshes the data either way, and putting the old dates back does not undo that write.

`--no-preserve-times` leaves the new dates in place. Use it only if you want every file to look newly written.

On Windows, creation time, modified time, and access time are all restored. On other systems there is often no creation time to restore; modified time still is.

Dates are only put back on files the refresh actually rewrote. A `verify`, or a file that is skipped, is not written to at all, not even its timestamps. If a file is edited while it is being read, the refresh leaves it alone and it keeps its new modified time, so backup tools still see the edit.

## Pause, and a drive that is struggling

Pause after the current file, not in the middle of it:

- Press `P`, or Ctrl+C once.
- Or create the `PAUSE` file whose path is printed when the run starts. Delete it to continue.
- Press `C` or Enter to continue. Press `Q`, or Ctrl+C again, to stop.

A stop during the copy leaves the original file as it was. A stop during the final replace finishes that one file first, because that is the moment the name is being swapped.

If a large transfer suddenly runs much slower than the ones before it, the script rests the drive (8 seconds on a hard disk, 15 on flash, then longer if it keeps stalling). You can also set a hard limit:

```
py -3 diskrefresh.py refresh "D:\MyArchive" --media hdd --max-mbps 30 --sleep 0.5 --cool-down 20
```

`--sleep` is a fixed wait after every file. `--max-mbps` sets a read/write speed cap in MB/s on any media (pass `--max-mbps 0` to remove the default `40 MB/s` cap on `flash`; the interactive menu also asks for a custom MB/s limit or `0` for uncapped). `--no-adapt` turns the automatic rest off. `--background` drops Windows disk priority so the PC stays usable. The default is already a lower process priority. `--foreground` leaves it normal.

The script asks Windows not to sleep while a refresh is running. The screen can still turn off. `--allow-sleep` disables that.

## What a later run does

The journal remembers each file's size, modified time, SHA-256, and when it was rewritten.

- Within 365 days, a later run reads the file and compares the hash. If it matches, it does not write it again.
- If the size and modified time are unchanged but the hash is not, that is reported as bit rot. The file is not overwritten. Compare it with another backup before you replace it. The paths are listed at the end and in `bitrot.txt` next to the journal.
- If you edited the file (the modified time or the size moved), the new bytes are recorded and not rewritten. That write is already fresh.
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
2. The bytes are written to `filename.diskrefresh.tmp` in the same folder, flushed to disk (`fsync`), and read back bypassing the OS RAM page cache (`FILE_FLAG_NO_BUFFERING` on Windows / `POSIX_FADV_DONTNEED` on Linux) so the physical media sectors are genuinely verified. If they differ, the temp file is deleted and the original is untouched.
3. Windows `ReplaceFile` (or a rename, on other systems) swaps it into place and keeps a `filename.diskrefresh.bak` until the swapped file has also been read back bypassing the OS RAM cache.
4. The backup is deleted only after that check. Creation time, modified time, and attributes (including read-only, hidden, and system flags) are put back.

A crash before the swap leaves the original and a temp file. The next run deletes the temp file. A crash after the swap leaves the backup; the next run restores it if the original name is missing, or keeps both and refuses to touch them if they differ.

This needs free space at least as large as the biggest file, plus about 64 MB. Files that do not fit are skipped and listed. Free some space and run the same command again.

`--in-place` rewrites inside the file and needs no extra space. A power cut during that file can damage it. The script asks you to type `INPLACE`, and a scripted run also needs `--i-accept-risk`.

Safe replace can drop NTFS alternate streams, such as the "downloaded from the internet" mark. In-place refresh keeps them. Access control lists are kept when Windows can merge them.

`--quick` skips the extra read after the swap. The temp file is still checked before the original is touched.

## If the drive is already failing

Clicks, disconnects, or files that will not read mean the drive is dying. Rewriting it is the wrong job. Copy the files off, with a recovery tool if reads are failing. This script reports a file it cannot read and, in the normal mode, leaves that file as it was. It will not invent the missing bytes.

Bit rot that is already in a file is reported, not repaired. Rewriting would only store the damaged bytes again.

## Where the record is

```
<disk-refresh>\.diskrefresh\jobs\<id>\
  journal.jsonl    one line per file, including the SHA-256
  session.log
  summary.txt
  bitrot.txt
  errors.txt
  status.json      live progress
  PAUSE            you create this to pause
```

`--state-dir D:\logs\photos-job` stores that job somewhere else. If you put it on the disk you are refreshing, the script warns you.

Exit codes: `0` finished, `1` refused or cancelled, `2` bit rot or a rewrite that did not check out, `3` a file could not be read, `4` you stopped it, `5` nothing could be refreshed because the disk is too full.

## What this is not

DiskFresh reads and rewrites every sector of a partition, including free space, while Windows is running. FileFresh only walks real files in one folder. Unused space does not hold your files, so leaving it alone does not leave your photos stale. The file table itself is not rewritten. Do not point this at `C:\Windows`.

It is not a backup. Keep another copy of anything you cannot lose.
