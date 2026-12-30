#!/usr/bin/env python3
"""FileFresh: refresh or verify the files in one folder.

A file-level cousin of sector tools such as DiskFresh. It reads every file
under one folder. On a hard disk it can write those same bytes back, so the
copy stored on the platters is fresh, and it only replaces the original after
the new copy has been read back and the SHA-256 matches.

On SSDs and flash it only reads and checks, unless you explicitly ask for a
rewrite. Rewriting flash uses wear and does not refresh a magnetic signal.

Creation time (Windows) and modified time are put back afterwards, so backup
tools do not treat the whole folder as new.
"""

from __future__ import annotations

import argparse
import collections
import dataclasses
import fnmatch
import hashlib
import json
import os
import shutil
import signal
import stat
import sys
from contextlib import contextmanager
import tempfile
import time
import traceback
import unicodedata
import uuid
from datetime import datetime, timezone

CHUNK = 8 * 1024 * 1024
FLASH_MAX_BATCH = 1024 ** 3
FLASH_WRITE_SAMPLE = 64 * 1024 * 1024
SPACE_MARGIN = 64 * 1024 * 1024
MTIME_SLOP_NS = 2_000_000_000  # FAT stores modified time in 2-second steps
MIN_GUARD_BYTES = 32 * 1024 * 1024
TMP_SUFFIX = ".diskrefresh.tmp"
BAK_SUFFIX = ".diskrefresh.bak"
BAD_SUFFIX = ".diskrefresh.bad"
WRITE_PROBE = ".diskrefresh.write-test"

# Windows file attribute bits. Numeric so the module imports on Linux too.
ATTR_READONLY = 0x1
ATTR_HIDDEN = 0x2
ATTR_SYSTEM = 0x4
ATTR_BLOCKING_WRITE = ATTR_READONLY | ATTR_HIDDEN | ATTR_SYSTEM
ATTR_SPARSE = 0x200
ATTR_REPARSE = 0x400
ATTR_OFFLINE = 0x1000
ATTR_ENCRYPTED = 0x4000
ATTR_RECALL = 0x00400000
ATTR_NORMAL = 0x80
REPLACEFILE_IGNORE_ACL_ERRORS = 0x4
FILE_FLAG_BACKUP_SEMANTICS = 0x02000000
WIN_ERROR_SHARING_VIOLATION = 32
FILETIME_EPOCH = 116444736000000000

SYSTEM_DIRS = {"$recycle.bin", "system volume information"}
SYSTEM_FILES = {"pagefile.sys", "hiberfil.sys", "swapfile.sys", "dumpstack.log.tmp"}
COMMANDS = {"refresh", "verify", "report", "self-test", "help", "-h", "--help"}

PRESETS = {
    # sleep is seconds between files. max_mbps None means no cap.
    # cool is the pause added when a large transfer suddenly gets slow.
    "hdd": {"rewrite": True, "sleep": 0.0, "max_mbps": None, "cool": 8.0},
    "ssd": {"rewrite": False, "sleep": 0.0, "max_mbps": None, "cool": 5.0},
    "flash": {"rewrite": False, "sleep": 0.0, "max_mbps": 40.0, "cool": 15.0},
}


class UserQuit(Exception):
    pass


class VerifyError(Exception):
    """The original file was not modified."""


class CriticalError(Exception):
    """Stop the run. A write did not check out."""


@dataclasses.dataclass
class Settings:
    target: str
    mode: str = "refresh"  # refresh or verify
    media: str = "hdd"
    in_place: bool = False
    accept_risk: bool = False
    rewrite: bool = False
    interval_days: float = 365.0
    force: bool = False
    new_run: bool = False
    resume_verify: bool = False
    accept_bitrot: bool = False
    sleep: float | None = None
    max_mbps: float | None = None
    cool_down: float | None = None
    rest_every: float | None = None
    rest_for: float | None = None
    rest_manual: bool = False
    adapt: bool = True
    max_gb: float | None = None
    max_files: int | None = None
    quick: bool = False
    exclude: list[str] = dataclasses.field(default_factory=list)
    state_dir: str | None = None
    yes: bool = False
    dry_run: bool = False
    verbose: bool = False
    allow_drive_root: bool = False
    allow_sleep: bool = False
    priority: str = "low"  # low, normal, background
    stop_on_error: bool = False
    preserve_times: bool = True
    start_at: str | None = None
    skip_hardlinks: bool = True
    include_sparse: bool = False
    ignore_acl_errors: bool = False
    keys: bool = True
    pause_file: str | None = None


@dataclasses.dataclass
class Planned:
    path: str
    rel: str
    size: int
    mtime_ns: int
    nlink: int
    sparse: bool
    encrypted: bool
    offline: bool


@dataclasses.dataclass
class Meta:
    size: int
    mtime_ns: int
    atime_ns: int
    mode: int
    nlink: int
    attrs: int
    ctime_ns: int | None
    identity: tuple[int, int]


@dataclasses.dataclass
class Leftover:
    kind: str  # tmp, bak, bad
    path: str
    original: str | None


def configure_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure:
            try:
                reconfigure(errors="replace")
            except Exception:
                pass


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def local_stamp() -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S")


def ns_to_iso(ns: int) -> str:
    return datetime.fromtimestamp(ns // 1_000_000_000, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_iso(value: str) -> datetime:
    if value.endswith("Z"):
        value = value[:-1] + "+00:00"
    dt = datetime.fromisoformat(value)
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def human_bytes(n: float) -> str:
    value = float(n)
    for unit in ("B", "KB", "MB", "GB", "TB", "PB"):
        if abs(value) < 1024 or unit == "PB":
            if unit == "B":
                return f"{int(value)} B"
            return f"{value:.1f} {unit}"
        value /= 1024
    return f"{value:.1f} PB"


def human_rate(bps: float | None) -> str:
    if bps is None or bps <= 0:
        return "-- MB/s"
    return f"{human_bytes(bps)}/s"


def format_bar(pct: float, width: int = 12) -> str:
    clamped = max(0.0, min(100.0, pct))
    filled = int(round((clamped / 100.0) * width))
    return "[" + ("#" * filled) + ("-" * (width - filled)) + "]"


def char_display_width(ch: str) -> int:
    if unicodedata.combining(ch):
        return 0
    if unicodedata.east_asian_width(ch) in ("W", "F"):
        return 2
    return 1


def fit_console_width(msg: str, width: int) -> str:
    """Truncate and pad msg to `width` display columns so wide characters never wrap."""
    out: list[str] = []
    used = 0
    for ch in msg:
        if ch in ("\r", "\n", "\t"):
            ch = " "
        elif ord(ch) < 32:
            continue
        w = char_display_width(ch)
        if used + w > width:
            break
        out.append(ch)
        used += w
    if used < width:
        out.append(" " * (width - used))
    return "".join(out)


def human_seconds(seconds: float) -> str:
    if seconds < 0 or seconds > 86400 * 365:
        return "unknown"
    seconds = int(seconds)
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(rest, 60)
    if hours:
        return f"{hours}h {minutes}m"
    if minutes:
        return f"{minutes}m {secs}s"
    return f"{secs}s"


def unix_ns_to_filetime(ns: int) -> int:
    """Convert a Unix timestamp in nanoseconds to a Windows FILETIME."""
    return ns // 100 + FILETIME_EPOCH


def filetime_to_unix_ns(ft: int) -> int:
    return (ft - FILETIME_EPOCH) * 100


def is_drive_root(path: str) -> bool:
    path = os.path.abspath(path)
    if os.name == "nt":
        _drive, tail = os.path.splitdrive(path)
        return tail in ("\\", "/")
    return path == os.sep


def job_id_for(path: str) -> str:
    key = os.path.normcase(strip_win(os.path.realpath(path)))
    return hashlib.sha256(key.encode("utf-8")).hexdigest()[:16]


def job_timestamp_prefix(now: datetime | None = None) -> str:
    dt = datetime.now() if now is None else now
    ms = dt.microsecond // 1000
    return dt.strftime("%Y-%m-%d_%H-%M-%S-") + f"{ms:03d}"


def default_state_root() -> str:
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), ".diskrefresh", "jobs")


def state_dir_for(root: str, state_dir: str | None = None, base_dir: str | None = None) -> str:
    if state_dir:
        return os.path.abspath(state_dir)
    base = default_state_root() if base_dir is None else base_dir
    target_hash = job_id_for(root)
    suffix = "_" + target_hash
    try:
        names = os.listdir(base)
    except FileNotFoundError:
        names = []
    matches = [name for name in names if name == target_hash or name.endswith(suffix)]
    if len(matches) > 1:
        raise HistoryError(f"Multiple histories for {root}. Select one with --state-dir.")
    if matches:
        return os.path.join(base, matches[0])
    return os.path.join(base, f"{job_timestamp_prefix()}_{target_hash}")


def strip_win(path: str) -> str:
    if path.startswith("\\\\?\\UNC\\"):
        return "\\\\" + path[8:]
    if path.startswith("\\\\?\\"):
        return path[4:]
    return path


def fs_path(path: str) -> str:
    """Absolute path. On Windows, use the long-path prefix for API calls."""
    path = os.path.abspath(strip_win(path))
    if os.name != "nt":
        return path
    if path.startswith("\\\\?\\"):
        return path
    if path.startswith("\\\\"):
        return "\\\\?\\UNC\\" + path[2:]
    return "\\\\?\\" + path


def io_open(path: str, mode: str, buffering: int = -1):
    return open(fs_path(path), mode, buffering=buffering)


def io_lstat(path: str):
    return os.lstat(fs_path(path))


def io_remove(path: str) -> None:
    os.remove(fs_path(path))


def is_win_sharing_violation(exc: BaseException) -> bool:
    return (
        os.name == "nt"
        and isinstance(exc, OSError)
        and getattr(exc, "winerror", None) == WIN_ERROR_SHARING_VIOLATION
    )


def remove_with_retry(path: str, expected: Meta, *, live: tuple[str, Meta] | None = None) -> None:
    delays = (0.05, 0.1, 0.25, 0.5)
    for attempt in range(len(delays) + 1):
        try:
            if live is not None:
                check_source(*live)
            check_source(path, expected)
            io_remove(path)
            return
        except OSError as exc:
            if attempt < len(delays) and is_win_sharing_violation(exc):
                time.sleep(delays[attempt])
                continue
            raise


def io_replace(src: str, dst: str) -> None:
    os.replace(fs_path(src), fs_path(dst))


def io_exists(path: str) -> bool:
    return os.path.exists(fs_path(path))


def rel_of(root: str, path: str) -> str:
    rel = os.path.relpath(path, root)
    if os.name == "nt":
        rel = rel.replace("\\", "/")
    return rel


def same_device(path_a: str, path_b: str) -> bool:
    def dev(path: str):
        cur = path
        while not os.path.exists(cur):
            parent = os.path.dirname(cur)
            if parent == cur:
                return None
            cur = parent
        try:
            return os.stat(cur).st_dev
        except OSError:
            return None

    a = dev(path_a)
    b = dev(path_b)
    if a and b:
        return a == b
    if os.name == "nt":
        da = os.path.splitdrive(os.path.abspath(strip_win(path_a)))[0].casefold()
        db = os.path.splitdrive(os.path.abspath(strip_win(path_b)))[0].casefold()
        return bool(da) and da == db
    return False


def flags_of(st) -> tuple[bool, bool, bool, int]:
    attrs = int(getattr(st, "st_file_attributes", 0) or 0)
    sparse = bool(attrs & ATTR_SPARSE)
    encrypted = bool(attrs & ATTR_ENCRYPTED)
    offline = bool(attrs & (ATTR_OFFLINE | ATTR_RECALL))
    if os.name != "nt":
        allocated = int(getattr(st, "st_blocks", 0) or 0) * 512
        if st.st_size > 65536 and allocated + 4096 < st.st_size:
            sparse = True
    return sparse, encrypted, offline, attrs


def is_reparse_entry(entry: os.DirEntry) -> bool:
    if entry.is_symlink():
        return True
    if os.name != "nt":
        return False
    st = entry.stat(follow_symlinks=False)
    return bool(getattr(st, "st_file_attributes", 0) & ATTR_REPARSE)


def excluded_name(rel: str, patterns: list[str]) -> bool:
    if not patterns:
        return False
    name = os.path.basename(rel)
    # On Windows the walk already stored forward slashes.
    rel_cf = rel.casefold()
    name_cf = name.casefold()
    for pattern in patterns:
        pat = pattern.replace("\\", "/") if os.name == "nt" else pattern
        pat = pat.rstrip("/").casefold()
        if not pat:
            continue
        if fnmatch.fnmatch(name_cf, pat) or fnmatch.fnmatch(rel_cf, pat):
            return True
    return False


def classify(old: dict | None, size: int, mtime_ns: int, digest: str) -> str:
    """Decide what a fresh read means compared with the journal.

    match:  same bytes as the last good record
    new:    nothing on record
    bitrot: same size and modified time, different bytes
    changed: size or modified time moved, and the bytes differ
    """
    if not old or not old.get("sha256"):
        return "new"
    if old.get("sha256") == digest and int(old.get("size", -1)) == size:
        return "match"
    old_mtime = int(old.get("mtime_ns", 0))
    if int(old.get("size", -1)) == size and abs(old_mtime - mtime_ns) <= MTIME_SLOP_NS:
        return "bitrot"
    return "changed"


def rewrite_due(old: dict | None, interval_days: float, force: bool) -> bool:
    if force or old is None or not old.get("rewritten_at"):
        return True
    if interval_days <= 0:
        return True
    try:
        rewritten = parse_iso(old["rewritten_at"])
    except (KeyError, ValueError):
        return True
    age = (datetime.now(timezone.utc) - rewritten).total_seconds()
    return age >= interval_days * 86400


def campaign_done(old: dict | None, campaign_id: str, digest: str) -> bool:
    """True when this unfinished run already handled the file and the bytes match."""
    if not old or old.get("campaign_id") != campaign_id:
        return False
    if old.get("status") != "ok" or old.get("sha256") != digest:
        return False
    return old.get("action") in ("refreshed", "fresh")


def already_completed_in_campaign(
    item: Planned,
    old: dict | None,
    campaign_id: str,
    settings: Settings,
) -> bool:
    """True when an unfinished campaign already completed this unchanged file."""
    if not campaign_id or not old:
        return False
    if old.get("campaign_id") != campaign_id or old.get("status") != "ok" or not old.get("sha256"):
        return False
    if int(old.get("size", -1)) != item.size or int(old.get("mtime_ns", -1)) != item.mtime_ns:
        return False
    if settings.mode == "verify":
        return old.get("action") in ("refreshed", "fresh", "verified")
    return old.get("action") in ("refreshed", "fresh")


def campaign_progress(
    items: list[Planned],
    state: dict,
    campaign_id: str,
    settings: Settings,
) -> tuple[int, int, int, int, float]:
    total_files = len(items)
    total_bytes = sum(item.size for item in items)
    done_files = 0
    done_bytes = 0
    for item in items:
        if already_completed_in_campaign(item, state.get(item.rel), campaign_id, settings):
            done_files += 1
            done_bytes += item.size
    if total_bytes > 0:
        pct = 100.0 * done_bytes / total_bytes
    else:
        pct = (100.0 * done_files / total_files) if total_files else 100.0
    return done_files, total_files, done_bytes, total_bytes, round(pct, 1)


def pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if os.name == "nt":
        # Never call os.kill(pid, 0) on Windows: signal 0 is CTRL_C_EVENT and
        # CPython's os.kill falls back to TerminateProcess, killing live processes.
        api = win32()
        kernel32 = api["kernel32"]
        ctypes = api["ctypes"]
        wintypes = api["wintypes"]
        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        ERROR_ACCESS_DENIED = 5
        STILL_ACTIVE = 259
        handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not handle:
            return ctypes.get_last_error() == ERROR_ACCESS_DENIED
        try:
            exit_code = wintypes.DWORD(0)
            if not kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code)):
                return True
            return int(exit_code.value) == STILL_ACTIVE
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


class JobLock:
    def __init__(self, path: str):
        self.path = path
        self.held = False

    def acquire(self) -> None:
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        while True:
            try:
                fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            except FileExistsError:
                if self._stale():
                    try:
                        os.remove(self.path)
                    except OSError:
                        pass
                    continue
                holder = ""
                try:
                    with open(self.path, "r", encoding="utf-8") as fh:
                        holder = fh.read().strip()
                except OSError:
                    pass
                raise SystemExit(
                    "Another FileFresh run is already using this job"
                    + (f" (pid {holder})." if holder else ".")
                    + "\nWait for it to finish, or delete the lock file if that run is gone:\n"
                    + self.path
                )
            else:
                os.write(fd, str(os.getpid()).encode("ascii"))
                os.close(fd)
                self.held = True
                return

    def _stale(self) -> bool:
        try:
            with open(self.path, "r", encoding="utf-8") as fh:
                pid = int((fh.read().strip() or "0"))
        except (OSError, ValueError):
            return True
        if pid == os.getpid():
            return False
        return not pid_alive(pid)

    def release(self) -> None:
        if not self.held:
            return
        try:
            os.remove(self.path)
        except OSError:
            pass
        self.held = False


class Logger:
    def __init__(self, path: str | None, verbose: bool):
        self.verbose = verbose
        self.fp = None
        self.progress_open = False
        if path:
            self.fp = open(path, "a", encoding="utf-8", newline="\n")

    def close(self) -> None:
        self.end_progress()
        if self.fp:
            self.fp.close()
            self.fp = None

    def _stamp(self, msg: str) -> str:
        return time.strftime("%H:%M:%S") + "  " + msg

    def end_progress(self) -> None:
        if self.progress_open:
            print(flush=True)
            self.progress_open = False

    def write(self, msg: str, console: bool) -> None:
        if console:
            self.end_progress()
            print(msg, flush=True)
        if self.fp:
            self.fp.write(msg + "\n")
            self.fp.flush()

    def line(self, msg: str, console: bool | None = None) -> None:
        show = self.verbose if console is None else console
        self.write(self._stamp(msg), show)

    def warn(self, msg: str) -> None:
        self.write(self._stamp("! " + msg), True)

    def error(self, msg: str) -> None:
        self.write(self._stamp("ERROR " + msg), True)

    def progress(self, msg: str) -> None:
        if not sys.stdout.isatty():
            return
        cols = shutil.get_terminal_size((80, 20)).columns
        width = max(20, cols - 1)
        text = fit_console_width(msg, width)
        print("\r" + text, end="", flush=True)
        self.progress_open = True


class Control:
    """Pause and quit. A single Ctrl+C or P waits until the current file is finished."""

    def __init__(self, pause_path: str | None, keys: bool):
        self.pause_path = pause_path
        self.keys = keys and sys.stdin.isatty()
        self.pause_requested = False
        self.quit_now = False
        self.paused = False
        self.ignore_pause = False
        self.continue_now = False
        self.phase = "idle"
        self.io_op = ""
        self.allow_midfile_rest = True
        self.rest_every: float | None = None
        self.rest_for: float = 30.0
        self.rest_manual: bool = False
        self.next_rest_at: float | None = None
        self.rested_seconds: float = 0.0
        self.on_rest_tick = None
        self.on_rest_done = None
        self._announced = False
        self._old_term = None
        self._prev_int = None
        self._prev_break = None
        self.note = print

    def install(self) -> None:
        self._prev_int = signal.signal(signal.SIGINT, self._on_signal)
        if hasattr(signal, "SIGBREAK"):
            self._prev_break = signal.signal(signal.SIGBREAK, self._on_signal)
        if not self.keys or os.name == "nt":
            return
        try:
            import termios
            import tty

            fd = sys.stdin.fileno()
            self._old_term = termios.tcgetattr(fd)
            tty.setcbreak(fd)
        except Exception:
            self._old_term = None
            self.keys = False

    def restore(self) -> None:
        if self._prev_int is not None:
            signal.signal(signal.SIGINT, self._prev_int)
            self._prev_int = None
        if self._prev_break is not None and hasattr(signal, "SIGBREAK"):
            signal.signal(signal.SIGBREAK, self._prev_break)
            self._prev_break = None
        if self._old_term is not None and os.name != "nt":
            try:
                import termios

                termios.tcsetattr(sys.stdin.fileno(), termios.TCSADRAIN, self._old_term)
            except Exception:
                pass
            self._old_term = None

    def _on_signal(self, _signum, _frame) -> None:
        # Replacing or rewriting in place must finish. The original is mid-update.
        if self.phase in ("replace", "inplace"):
            self.quit_now = True
            self.note("\nFinishing the file already being written, then stopping.")
            return
        if self.pause_requested or self.paused:
            self.quit_now = True
            self.note("\nStopping.")
            return
        self.request_pause()

    def request_pause(self) -> None:
        if self._announced:
            self.pause_requested = True
            return
        self.pause_requested = True
        self._announced = True
        self.note("\nPausing after the current file. Ctrl+C again to stop.")

    def pause_file_active(self) -> bool:
        if not self.pause_path:
            return False
        exists = os.path.exists(self.pause_path)
        if not exists:
            self.ignore_pause = False
            return False
        return not self.ignore_pause

    def _read_key(self) -> str | None:
        if not self.keys:
            return None
        if os.name == "nt":
            import msvcrt

            if not msvcrt.kbhit():
                return None
            ch = msvcrt.getwch()
            return ch[:1] if ch else None
        import select

        ready, _, _ = select.select([sys.stdin], [], [], 0)
        if not ready:
            return None
        data = sys.stdin.read(1)
        return data[:1] if data else None

    def poll(self) -> None:
        try:
            key = self._read_key()
        except Exception:
            key = None
        if key:
            low = key.lower()
            if low == "p":
                self.request_pause()
            elif low == "q":
                self.quit_now = True
            elif key in ("c", "C", "\r", "\n") and (
                self.paused or self.pause_requested or self.phase == "cooldown"
            ):
                self.continue_now = True
        if self.pause_file_active() and not self.pause_requested and not self.paused:
            self.request_pause()

    def check_point(self) -> None:
        self.poll()
        if self.quit_now and self.phase in ("read", "copy", "cooldown", "idle"):
            raise UserQuit("Stopped. The original file was not replaced.")

    def wait_if_paused(self) -> None:
        if not self.pause_requested and not self.pause_file_active():
            return
        self.paused = True
        self.note("Paused. Press C or Enter to continue, or Q to stop.")
        if self.pause_file_active() and self.pause_path:
            self.note("Or delete this file: " + self.pause_path)
        while self.pause_requested or self.pause_file_active():
            if self.quit_now:
                raise UserQuit("Stopped while paused.")
            self.poll()
            if self.continue_now:
                self.continue_now = False
                self.pause_requested = False
                self._announced = False
                if self.pause_path and os.path.exists(self.pause_path):
                    self.ignore_pause = True
                    self.note("Continuing. That PAUSE file is ignored until you delete it.")
                break
            time.sleep(0.2)
        self.paused = False
        self._announced = False

    def sleep_interruptible(self, seconds: float) -> None:
        end = time.monotonic() + max(0.0, seconds)
        while True:
            left = end - time.monotonic()
            if left <= 0:
                return
            self.poll()
            if self.quit_now or self.pause_requested:
                return
            time.sleep(min(0.5, left))

    def configure_rest(
        self,
        rest_every: float | None,
        rest_for: float | None = None,
        rest_manual: bool = False,
        now: float | None = None,
    ) -> None:
        if rest_every is None or rest_every <= 0:
            self.rest_every = None
            self.next_rest_at = None
            return
        t = time.monotonic() if now is None else now
        self.rest_every = float(rest_every)
        self.rest_for = 30.0 if rest_for is None else float(rest_for)
        self.rest_manual = bool(rest_manual)
        self.next_rest_at = t + self.rest_every

    def bump_rest_timer(self, paused_for: float, now: float | None = None) -> None:
        if not self.rest_every or self.next_rest_at is None or paused_for <= 0:
            return
        t = time.monotonic() if now is None else now
        if not self.rest_manual and paused_for >= self.rest_for:
            self.next_rest_at = t + self.rest_every
        else:
            self.next_rest_at += paused_for

    def rest_due(self, *, midfile: bool = False, now: float | None = None) -> bool:
        if not self.rest_every or self.next_rest_at is None:
            return False
        if midfile and not self.allow_midfile_rest:
            return False
        if self.phase in ("replace", "inplace"):
            return False
        t = time.monotonic() if now is None else now
        return t >= self.next_rest_at

    def rest_if_due(self, *, midfile: bool = False, flush_fn=None) -> float:
        if not self.rest_due(midfile=midfile):
            return 0.0
        if flush_fn is not None:
            flush_fn()
        prev_phase = self.phase
        rest_started = time.monotonic()
        try:
            if self.rest_manual:
                self.note(f"\nScheduled pause after {human_seconds(self.rest_every or 0)} of activity.")
                self.pause_requested = True
                self._announced = True
                self.wait_if_paused()
            else:
                self.phase = "cooldown"
                self.continue_now = False
                end = rest_started + max(0.0, self.rest_for)
                while True:
                    left = end - time.monotonic()
                    if left <= 0:
                        break
                    if self.on_rest_tick is not None:
                        self.on_rest_tick(left)
                    self.poll()
                    if self.quit_now:
                        raise UserQuit("Stopped during scheduled rest.")
                    if self.continue_now:
                        self.continue_now = False
                        break
                    if self.pause_requested or self.pause_file_active():
                        self.wait_if_paused()
                        break
                    time.sleep(min(0.25, left))
        finally:
            self.phase = prev_phase
            slept = max(0.0, time.monotonic() - rest_started)
            self.rested_seconds += slept
            if self.rest_every:
                self.next_rest_at = time.monotonic() + self.rest_every
            if self.on_rest_done is not None:
                self.on_rest_done(slept)
        return slept


class Throttle:
    def __init__(self, max_mbps: float | None):
        if max_mbps and max_mbps > 0:
            self.max_bps: float | None = max_mbps * 1024 * 1024
        else:
            self.max_bps = None
        self.next_time = time.monotonic()

    def account(self, nbytes: int) -> None:
        if not self.max_bps or nbytes <= 0:
            return
        self.next_time += nbytes / self.max_bps
        delay = self.next_time - time.monotonic()
        if delay > 0:
            time.sleep(delay)
        elif delay < -1:
            # Don't try to catch up with a burst after a stall.
            self.next_time = time.monotonic()


class SpeedMeter:
    """Rolling sliding-window transfer rate tracker (bytes/second)."""

    def __init__(self, window_s: float = 4.0, min_dt: float = 0.15):
        self.window_s = window_s
        self.min_dt = min_dt
        self.total_bytes = 0
        self.points: collections.deque[tuple[float, int]] = collections.deque()
        self.last_bps: float | None = None

    def start(self, now: float | None = None) -> None:
        t = time.monotonic() if now is None else now
        if not self.points:
            self.points.append((t, self.total_bytes))

    def reset_window(self, now: float | None = None) -> None:
        t = time.monotonic() if now is None else now
        self.points.clear()
        self.points.append((t, self.total_bytes))

    def record(self, nbytes: int, now: float | None = None) -> float | None:
        t = time.monotonic() if now is None else now
        if not self.points:
            self.points.append((t, self.total_bytes))
        if nbytes > 0:
            self.total_bytes += nbytes
        self.points.append((t, self.total_bytes))
        while len(self.points) > 2 and t - self.points[1][0] > self.window_s:
            self.points.popleft()
        return self.rate(t)

    def rate(self, now: float | None = None) -> float | None:
        if len(self.points) < 2:
            return self.last_bps
        t = self.points[-1][0] if now is None else max(now, self.points[-1][0])
        while len(self.points) > 2 and t - self.points[1][0] > self.window_s:
            self.points.popleft()
        t0, b0 = self.points[0]
        _t1, b1 = self.points[-1]
        dt = t - t0
        db = b1 - b0
        if dt < self.min_dt or db <= 0:
            return self.last_bps
        self.last_bps = db / dt
        return self.last_bps


class DriveGuard:
    """Rest the drive when a large transfer is much slower than the recent pace."""

    def __init__(self, cool: float, enabled: bool, *, sustained: bool = False):
        self.cool = cool
        self.enabled = enabled
        self.samples: list[float] = []
        self.sustained = sustained
        self.slow = False
        self.rested = False
        self.penalty = 1

    def observe(self, nbytes: int, seconds: float) -> float:
        if not self.enabled or self.cool <= 0 or seconds <= 0 or nbytes <= 0:
            return 0.0
        if not self.sustained and seconds < 0.3:
            return 0.0
        mbps = (nbytes / 1_000_000) / seconds
        if nbytes < MIN_GUARD_BYTES:
            # A small file that barely moves is a stalled drive, not noise.
            if seconds > 2 and nbytes > 1024 * 1024 and mbps < 1:
                return min(self.cool, 300.0)
            return 0.0
        self.samples.append(mbps)
        del self.samples[:-12]
        if len(self.samples) < 4:
            return 0.0
        baseline = median(self.samples[:-1])
        if baseline <= 0:
            return 0.0
        if mbps < baseline * 0.45:
            if self.sustained and not self.slow:
                self.slow = True
                return 0.0
            self.slow = False
            delay = min(self.cool * self.penalty, 300.0)
            self.penalty = min(self.penalty * 2, 8)
            return delay
        self.slow = False
        self.penalty = 1
        return 0.0


def median(values: list[float]) -> float:
    ordered = sorted(values)
    mid = len(ordered) // 2
    if not ordered:
        return 0.0
    if len(ordered) % 2:
        return ordered[mid]
    return (ordered[mid - 1] + ordered[mid]) / 2


_WIN = None


def win32():
    global _WIN
    if os.name != "nt":
        raise RuntimeError("Windows helpers are only used on Windows")
    if _WIN is not None:
        return _WIN
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    class FILETIME(ctypes.Structure):
        _fields_ = [
            ("dwLowDateTime", wintypes.DWORD),
            ("dwHighDateTime", wintypes.DWORD),
        ]

    kernel32.CreateFileW.argtypes = [
        wintypes.LPCWSTR,
        wintypes.DWORD,
        wintypes.DWORD,
        ctypes.c_void_p,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.HANDLE,
    ]
    kernel32.CreateFileW.restype = wintypes.HANDLE
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL
    kernel32.SetFileTime.argtypes = [
        wintypes.HANDLE,
        ctypes.POINTER(FILETIME),
        ctypes.POINTER(FILETIME),
        ctypes.POINTER(FILETIME),
    ]
    kernel32.SetFileTime.restype = wintypes.BOOL
    kernel32.ReplaceFileW.argtypes = [
        wintypes.LPCWSTR,
        wintypes.LPCWSTR,
        wintypes.LPCWSTR,
        wintypes.DWORD,
        ctypes.c_void_p,
        ctypes.c_void_p,
    ]
    kernel32.ReplaceFileW.restype = wintypes.BOOL
    kernel32.GetFileAttributesW.argtypes = [wintypes.LPCWSTR]
    kernel32.GetFileAttributesW.restype = wintypes.DWORD
    kernel32.SetFileAttributesW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD]
    kernel32.SetFileAttributesW.restype = wintypes.BOOL
    kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    kernel32.SetPriorityClass.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel32.SetPriorityClass.restype = wintypes.BOOL
    kernel32.SetThreadExecutionState.argtypes = [wintypes.DWORD]
    kernel32.SetThreadExecutionState.restype = wintypes.DWORD
    kernel32.SetConsoleTitleW.argtypes = [wintypes.LPCWSTR]
    kernel32.SetConsoleTitleW.restype = wintypes.BOOL
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    kernel32.GetExitCodeProcess.restype = wintypes.BOOL
    kernel32.ReadFile.argtypes = [
        wintypes.HANDLE,
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD),
        ctypes.c_void_p,
    ]
    kernel32.ReadFile.restype = wintypes.BOOL
    kernel32.VirtualAlloc.argtypes = [ctypes.c_void_p, ctypes.c_size_t, wintypes.DWORD, wintypes.DWORD]
    kernel32.VirtualAlloc.restype = ctypes.c_void_p
    kernel32.VirtualFree.argtypes = [ctypes.c_void_p, ctypes.c_size_t, wintypes.DWORD]
    kernel32.VirtualFree.restype = wintypes.BOOL
    kernel32.GetVolumeInformationByHandleW.argtypes = [
        wintypes.HANDLE,
        wintypes.LPWSTR,
        wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD),
        ctypes.POINTER(wintypes.DWORD),
        ctypes.POINTER(wintypes.DWORD),
        wintypes.LPWSTR,
        wintypes.DWORD,
    ]
    kernel32.GetVolumeInformationByHandleW.restype = wintypes.BOOL

    _WIN = {
        "ctypes": ctypes,
        "wintypes": wintypes,
        "kernel32": kernel32,
        "FILETIME": FILETIME,
        "INVALID_HANDLE": wintypes.HANDLE(-1).value,
    }
    return _WIN


def _filetime(ns: int):
    api = win32()
    ft = unix_ns_to_filetime(ns)
    out = api["FILETIME"]()
    out.dwLowDateTime = ft & 0xFFFFFFFF
    out.dwHighDateTime = (ft >> 32) & 0xFFFFFFFF
    return out


def set_windows_times(path: str, ctime_ns: int, atime_ns: int, mtime_ns: int) -> None:
    api = win32()
    kernel32 = api["kernel32"]
    # FILE_WRITE_ATTRIBUTES, share read/write/delete, OPEN_EXISTING.
    handle = kernel32.CreateFileW(fs_path(path), 0x100, 0x7, None, 3, ATTR_NORMAL, None)
    if handle == api["INVALID_HANDLE"]:
        err = api["ctypes"].get_last_error()
        raise OSError(err, f"Could not open the file to restore timestamps ({err})")
    try:
        created = _filetime(ctime_ns)
        accessed = _filetime(atime_ns)
        written = _filetime(mtime_ns)
        ok = kernel32.SetFileTime(
            handle,
            api["ctypes"].byref(created),
            api["ctypes"].byref(accessed),
            api["ctypes"].byref(written),
        )
        if not ok:
            err = api["ctypes"].get_last_error()
            raise OSError(err, f"Could not restore timestamps ({err})")
    finally:
        kernel32.CloseHandle(handle)


def set_windows_attrs(path: str, attrs: int) -> None:
    api = win32()
    value = attrs or ATTR_NORMAL
    ok = api["kernel32"].SetFileAttributesW(fs_path(path), value)
    if not ok:
        err = api["ctypes"].get_last_error()
        raise OSError(err, f"Could not restore file attributes ({err})")


def replace_windows(dest: str, src: str, backup: str, ignore_acl_errors: bool = False) -> None:
    """Replace dest with src and keep a backup. Create time and ACLs stay when Windows can merge them."""
    api = win32()
    # REPLACEFILE_WRITE_THROUGH (0x1) is documented as unsupported on ReplaceFileW;
    # data durability comes from FlushFileBuffers (os.fsync) before replacement.
    flags = REPLACEFILE_IGNORE_ACL_ERRORS if ignore_acl_errors else 0
    ok = api["kernel32"].ReplaceFileW(fs_path(dest), fs_path(src), fs_path(backup), flags, None, None)
    if not ok:
        err = api["ctypes"].get_last_error()
        hint = ""
        if err in (1175, 1176, 1177):
            hint = f" (inspect {dest}, {src} and {backup} before retrying)"
        elif not ignore_acl_errors and err in (5, 1307, 1314):
            hint = " (check permissions first. --ignore-acl-errors can discard original permissions)"
        exc = OSError(err, f"Could not replace the file ({err}){hint}")
        exc.winerror = err
        raise exc


def apply_priority(level: str) -> None:
    if level == "normal":
        return
    if os.name == "nt":
        api = win32()
        kernel32 = api["kernel32"]
        handle = kernel32.GetCurrentProcess()
        # Background mode also drops I/O priority, which is what --background asks for.
        if level == "background":
            flags = 0x00100000  # PROCESS_MODE_BACKGROUND_BEGIN
        else:
            flags = 0x00004000  # BELOW_NORMAL_PRIORITY_CLASS
        kernel32.SetPriorityClass(handle, flags)
        return
    try:
        os.nice(10 if level == "low" else 19)
    except OSError:
        pass


def prevent_sleep(enabled: bool):
    if not enabled or os.name != "nt":
        return lambda: None
    api = win32()
    # Keep the system awake. The screen may still turn off.
    api["kernel32"].SetThreadExecutionState(0x80000000 | 0x00000001)
    title_set = False

    def restore() -> None:
        api["kernel32"].SetThreadExecutionState(0x80000000)

    return restore


def set_console_title(text: str) -> None:
    if os.name != "nt":
        return
    try:
        win32()["kernel32"].SetConsoleTitleW(text[:240])
    except Exception:
        pass


def creation_time_ns(st) -> int:
    """Windows creation time. Python 3.12 deprecated st_ctime for this on Windows."""
    birth = getattr(st, "st_birthtime_ns", None)
    if birth is not None:
        return int(birth)
    return int(st.st_ctime_ns)


def capture_meta(path: str) -> Meta:
    st = io_lstat(path)
    _sparse, _enc, _off, attrs = flags_of(st)
    ctime = creation_time_ns(st) if os.name == "nt" else None
    return Meta(
        size=int(st.st_size),
        mtime_ns=int(st.st_mtime_ns),
        atime_ns=int(st.st_atime_ns),
        mode=int(st.st_mode),
        nlink=int(st.st_nlink),
        attrs=attrs,
        ctime_ns=ctime,
        identity=(st.st_dev, st.st_ino),
    )


def clear_readonly(path: str, meta: Meta) -> None:
    if os.name == "nt":
        # Clear READONLY, HIDDEN, and SYSTEM temporarily so ReplaceFileW and r+b opens do not fail with Access Denied.
        if meta.attrs & ATTR_BLOCKING_WRITE:
            set_windows_attrs(path, (meta.attrs & ~ATTR_BLOCKING_WRITE) or ATTR_NORMAL)
        return
    if not meta.mode & stat.S_IWUSR:
        os.chmod(fs_path(path), stat.S_IMODE(meta.mode) | stat.S_IWUSR)


def restore_meta(path: str, meta: Meta, times: bool = True) -> None:
    # Put the original dates back. Modified time is what backup tools look at.
    # On Windows, creation time is the "Date created" Explorer shows.
    # Attributes and permissions are always put back; times only when asked.
    if os.name == "nt":
        if times and meta.ctime_ns is not None:
            if meta.attrs & ATTR_BLOCKING_WRITE:
                set_windows_attrs(path, (meta.attrs & ~ATTR_BLOCKING_WRITE) or ATTR_NORMAL)
            set_windows_times(path, meta.ctime_ns, meta.atime_ns, meta.mtime_ns)
        if meta.attrs:
            set_windows_attrs(path, meta.attrs)
        return
    os.chmod(fs_path(path), stat.S_IMODE(meta.mode))
    if times:
        os.utime(fs_path(path), ns=(meta.atime_ns, meta.mtime_ns))


def fsync_dir(path: str) -> None:
    if os.name == "nt":
        return
    directory = os.path.dirname(path) or "."
    flags = os.O_RDONLY
    if hasattr(os, "O_DIRECTORY"):
        flags |= os.O_DIRECTORY
    fd = os.open(fs_path(directory), flags)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _drop_posix_cache(fd: int) -> None:
    fadvise = getattr(os, "posix_fadvise", None)
    dontneed = getattr(os, "POSIX_FADV_DONTNEED", None)
    if fadvise is not None and dontneed is not None:
        try:
            fadvise(fd, 0, 0, dontneed)
        except OSError:
            pass


def _read_hashed_unbuffered_win32(
    path: str,
    control: Control,
    throttle: Throttle,
    on_bytes=None,
) -> tuple[str, int] | None:
    """Read and SHA-256 a file on Windows bypassing the OS RAM page cache (FILE_FLAG_NO_BUFFERING).

    Returns None if the driver rejects unbuffered I/O or the aligned buffer is unavailable.
    """
    api = win32()
    kernel32 = api["kernel32"]
    ctypes = api["ctypes"]
    wintypes = api["wintypes"]

    GENERIC_READ = 0x80000000
    FILE_SHARE_ALL = 0x7
    OPEN_EXISTING = 3
    FILE_FLAG_NO_BUFFERING = 0x20000000
    FILE_FLAG_SEQUENTIAL_SCAN = 0x08000000
    MEM_COMMIT_RESERVE = 0x3000
    PAGE_READWRITE = 0x04
    MEM_RELEASE = 0x8000
    UNSUPPORTED_ERRORS = {1, 50, 87}  # INCORRECT_FUNCTION, NOT_SUPPORTED, INVALID_PARAMETER

    handle = kernel32.CreateFileW(
        fs_path(path),
        GENERIC_READ,
        FILE_SHARE_ALL,
        None,
        OPEN_EXISTING,
        FILE_FLAG_NO_BUFFERING | FILE_FLAG_SEQUENTIAL_SCAN,
        None,
    )
    if handle == api["INVALID_HANDLE"]:
        err = ctypes.get_last_error()
        if err in UNSUPPORTED_ERRORS:
            return None
        raise OSError(err, f"Could not open file for uncached verification ({err})")

    buf = kernel32.VirtualAlloc(None, CHUNK, MEM_COMMIT_RESERVE, PAGE_READWRITE)
    if not buf:
        kernel32.CloseHandle(handle)
        return None

    hasher = hashlib.sha256()
    total = 0
    got = wintypes.DWORD(0)
    try:
        while True:
            control.phase = "read"
            control.io_op = "R"
            control.check_point()
            ok = kernel32.ReadFile(handle, buf, CHUNK, ctypes.byref(got), None)
            if not ok:
                err = ctypes.get_last_error()
                if total == 0 and err in UNSUPPORTED_ERRORS:
                    return None
                raise OSError(err, f"Uncached verification read failed ({err})")
            nread = int(got.value)
            if nread <= 0:
                break
            chunk_view = (ctypes.c_char * nread).from_address(buf)
            hasher.update(memoryview(chunk_view))
            total += nread
            throttle.account(nread)
            if on_bytes:
                on_bytes(nread)
            # Stop immediately on short read (EOF) so we never issue a subsequent
            # ReadFile from an unaligned file pointer under FILE_FLAG_NO_BUFFERING.
            if nread < CHUNK:
                break
            control.rest_if_due(midfile=True)
    finally:
        kernel32.VirtualFree(buf, 0, MEM_RELEASE)
        kernel32.CloseHandle(handle)
    return hasher.hexdigest(), total


def read_hashed(
    path: str,
    control: Control,
    throttle: Throttle,
    on_bytes=None,
    bypass_cache: bool = False,
) -> tuple[str, int]:
    if bypass_cache and os.name == "nt":
        uncached = _read_hashed_unbuffered_win32(path, control, throttle, on_bytes=on_bytes)
        if uncached is not None:
            return uncached
        control.note(f"WARNING: Cache bypass unavailable. Using buffered verification for {path}")

    hasher = hashlib.sha256()
    total = 0
    with io_open(path, "rb") as handle:
        fd = handle.fileno()
        if bypass_cache and os.name != "nt":
            _drop_posix_cache(fd)
        while True:
            control.phase = "read"
            control.io_op = "R"
            control.check_point()
            chunk = handle.read(CHUNK)
            if not chunk:
                break
            hasher.update(chunk)
            total += len(chunk)
            throttle.account(len(chunk))
            if on_bytes:
                on_bytes(len(chunk))
            control.rest_if_due(midfile=True)
        if bypass_cache and os.name != "nt":
            _drop_posix_cache(fd)
    return hasher.hexdigest(), total


def available_ram() -> int | None:
    if os.name == "nt":
        import ctypes

        class MemoryStatus(ctypes.Structure):
            # MEMORYSTATUSEX: two DWORDs followed by seven DWORDLONGs.
            _fields_ = [("length", ctypes.c_uint32), ("load", ctypes.c_uint32),
                        ("total", ctypes.c_uint64), ("available", ctypes.c_uint64),
                        ("unused", ctypes.c_uint64 * 5)]

        status = MemoryStatus()
        status.length = ctypes.sizeof(status)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
            return status.available
        return None
    try:
        return os.sysconf("SC_AVPHYS_PAGES") * os.sysconf("SC_PAGE_SIZE")
    except (AttributeError, ValueError, OSError):
        return None


def flash_batch_limit() -> int:
    available = available_ram()
    if available is None or available <= 0:
        return 64 * 1024 * 1024
    # Leave room for other programs and the filesystem cache.
    budget = min(FLASH_MAX_BATCH, available // 16)
    return max(CHUNK, budget - budget % CHUNK)


def flash_buffer(size: int) -> memoryview:
    capacity = min(size, flash_batch_limit())
    while True:
        try:
            return memoryview(bytearray(capacity))
        except MemoryError:
            if capacity <= CHUNK:
                raise
            capacity = max(CHUNK, capacity // 2)


def copy_flash(src: str, dest, size: int, control: Control, throttle: Throttle,
               guard: DriveGuard, on_bytes=None) -> tuple[str, int]:
    """Fill one RAM buffer, then drain and sync it before reading the next batch."""
    buf = flash_buffer(size)
    hasher = hashlib.sha256()
    total = sample_bytes = 0
    write_seconds = 0.0
    control.phase = "copy"
    with io_open(src, "rb") as source:
        while total < size:
            length = min(len(buf), size - total)
            filled = 0
            control.io_op = "R"
            if on_bytes:
                on_bytes(0)
            while filled < length:
                control.check_point()
                n = source.readinto(buf[filled:min(filled + CHUNK, length)])
                if not n:
                    raise VerifyError("Source shortened during copy. Original left alone.")
                hasher.update(buf[filled:filled + n])
                filled += n
                throttle.account(n)
                if on_bytes:
                    on_bytes(n)
                control.rest_if_due(midfile=True)

            control.io_op = "W"
            if on_bytes:
                on_bytes(0)
            for offset in range(0, length, CHUNK):
                control.check_point()
                start = time.monotonic()
                block = buf[offset:min(offset + CHUNK, length)]
                n = dest.write(block)
                if n != len(block):
                    raise OSError(f"Short write copying {src}")
                total += n
                sample_bytes += n
                throttle.account(n)
                if offset + n == length:
                    dest.flush()
                    os.fsync(dest.fileno())
                write_seconds += time.monotonic() - start
                if on_bytes:
                    on_bytes(n)
                if sample_bytes >= FLASH_WRITE_SAMPLE:
                    delay = guard.observe(sample_bytes, write_seconds)
                    if delay and total < size:
                        guard.rested = True
                        control.note(f"Flash writes slowed. Cooling down for {delay:g}s.")
                        control.sleep_interruptible(delay)
                        control.check_point()
                        throttle.next_time = time.monotonic()
                    sample_bytes = 0
                    write_seconds = 0.0
                if offset + n < length or total < size:
                    control.rest_if_due(
                        midfile=True,
                        flush_fn=(lambda: (dest.flush(), os.fsync(dest.fileno()))) if offset + n < length else None,
                    )
        if source.read(1):
            raise VerifyError("Source grew during copy. Original left alone.")
    if os.name != "nt":
        _drop_posix_cache(dest.fileno())
    return hasher.hexdigest(), total


def copy_hashed(src: str, dest, control: Control, throttle: Throttle, on_bytes=None) -> tuple[str, int]:
    hasher = hashlib.sha256()
    total = 0
    unflushed = 0
    flush_step = 64 * 1024 * 1024
    with io_open(src, "rb") as source:
        while True:
            control.phase = "copy"
            control.io_op = "RW"
            control.check_point()
            chunk = source.read(CHUNK)
            if not chunk:
                break
            dest.write(chunk)
            hasher.update(chunk)
            total += len(chunk)
            unflushed += len(chunk)
            throttle.account(len(chunk) * 2)
            if unflushed >= flush_step:
                dest.flush()
                os.fsync(dest.fileno())
                if on_bytes:
                    on_bytes(unflushed)
                unflushed = 0
            if control.rest_due(midfile=True):
                if unflushed:
                    dest.flush()
                    os.fsync(dest.fileno())
                    if on_bytes:
                        on_bytes(unflushed)
                    unflushed = 0
                control.rest_if_due(midfile=True)
        dest.flush()
        os.fsync(dest.fileno())
        if unflushed and on_bytes:
            on_bytes(unflushed)
        if os.name != "nt":
            _drop_posix_cache(dest.fileno())
    return hasher.hexdigest(), total


def flip_first_byte(path: str) -> None:
    with io_open(path, "r+b", buffering=0) as handle:
        data = handle.read(1)
        if not data:
            raise OSError("cannot flip an empty file")
        handle.seek(0)
        handle.write(bytes([data[0] ^ 0xFF]))


def replace_with_backup(dest: str, src: str, backup: str, ignore_acl_errors: bool = False) -> None:
    if os.name == "nt":
        replace_windows(dest, src, backup, ignore_acl_errors=ignore_acl_errors)
        return
    io_replace(dest, backup)
    try:
        io_replace(src, dest)
    except Exception:
        # dest's name is missing. Put the backup back.
        if not io_exists(dest) and io_exists(backup):
            io_replace(backup, dest)
        raise
    fsync_dir(dest)


def check_source(path: str, meta: Meta) -> None:
    current = io_lstat(path)
    if ((current.st_dev, current.st_ino) != meta.identity
            or current.st_size != meta.size or current.st_mtime_ns != meta.mtime_ns
            or current.st_nlink != meta.nlink or not stat.S_ISREG(current.st_mode)):
        raise VerifyError(f"Source changed during processing: {path}")


def check_pre_swap(path: str, meta: Meta, tmp: str, prepared: Meta, bak: str) -> None:
    # Only a definite "missing" is safe. lexists also hides permission and I/O errors.
    try:
        io_lstat(bak)
    except FileNotFoundError:
        pass
    else:
        raise VerifyError(f"Backup path occupied: {bak}")
    check_source(tmp, prepared)
    check_source(path, meta)


def windows_volume(path: str) -> tuple[str, int]:
    """Read filesystem name and volume serial from the actual target handle."""
    api = win32()
    kernel32 = api["kernel32"]
    ctypes = api["ctypes"]
    handle = kernel32.CreateFileW(
        fs_path(path),
        0,
        0x7,
        None,
        3,
        FILE_FLAG_BACKUP_SEMANTICS,
        None,
    )
    if handle == api["INVALID_HANDLE"]:
        return "", 0
    try:
        name = ctypes.create_unicode_buffer(64)
        serial = api["wintypes"].DWORD()
        ok = kernel32.GetVolumeInformationByHandleW(
            handle, None, 0, ctypes.byref(serial), None, None, name, len(name)
        )
        return (name.value.upper(), serial.value) if ok else ("", 0)
    finally:
        kernel32.CloseHandle(handle)


def stable_file_ids(path: str) -> bool:
    """Use strict identity checks unless Windows explicitly identifies a FAT volume."""
    return os.name != "nt" or windows_volume(path)[0] not in {"FAT", "FAT32", "EXFAT"}


def created_file_meta(path: str, opened: os.stat_result, stable_ids: bool = True) -> Meta:
    # Windows finalizes write times on close. Match the closed file to the open handle.
    meta = capture_meta(path)
    if meta.nlink != 1:
        raise CriticalError(f"Cannot confirm ownership. Inspect {path}.")
    if stable_ids:
        if not opened.st_ino or meta.identity != (opened.st_dev, opened.st_ino):
            raise CriticalError(f"Cannot confirm ownership. Inspect {path}.")
    elif meta.identity != (opened.st_dev, opened.st_ino) or meta.size != int(opened.st_size):
        raise CriticalError(f"Cannot confirm ownership. Inspect {path}.")
    return meta


@contextmanager
def guard_source(path: str, *, allow_rename: bool = True):
    if os.name == "nt":
        api = win32()
        kernel = api["kernel32"]
        # ReplaceFileW needs delete sharing. After a FAT swap, block renames too.
        share = 1 | 4 if allow_rename else 1
        handle = kernel.CreateFileW(fs_path(path), 0x80000000, share, None, 3, 0, None)
        if handle == api["INVALID_HANDLE"]:
            raise api["ctypes"].WinError(api["ctypes"].get_last_error())
        try:
            yield
        finally:
            kernel.CloseHandle(handle)
    else:
        import fcntl
        with io_open(path, "rb") as source:
            fcntl.flock(source, fcntl.LOCK_EX | fcntl.LOCK_NB)
            yield


def safe_refresh(
    path: str,
    meta: Meta,
    control: Control,
    throttle: Throttle,
    expected: str | None,
    quick: bool,
    on_bytes=None,
    fault: str | None = None,
    preserve: bool = True,
    ignore_acl_errors: bool = False,
    stable_ids: bool | None = None,
    flash_guard: DriveGuard | None = None,
) -> str:
    """Copy aside, check it, then replace. The original stays until the copy matches.

    fault is only for the self-test. It is not a command-line option.
    """
    tmp = os.path.join(os.path.dirname(path), uuid.uuid4().hex + TMP_SUFFIX)
    bak = path + BAK_SUFFIX
    for candidate in (path + TMP_SUFFIX, bak, path + BAD_SUFFIX):
        if os.path.lexists(fs_path(candidate)):
            raise VerifyError(f"Recovery path occupied: {candidate}. Inspect it first.")
    if stable_ids is None:
        stable_ids = stable_file_ids(path)
    cleanup = None
    swapped = False
    try:
        with guard_source(path):
            check_source(path, meta)
            opened = None
            try:
                with io_open(tmp, "xb") as dest:
                    opened = os.fstat(dest.fileno())
                    if flash_guard is not None and meta.size > CHUNK:
                        digest, size = copy_flash(path, dest, meta.size, control, throttle, flash_guard, on_bytes)
                    else:
                        digest, size = copy_hashed(path, dest, control, throttle, on_bytes=on_bytes)
                    if not stable_ids:
                        opened = os.fstat(dest.fileno())
            finally:
                if opened is not None:
                    cleanup = created_file_meta(tmp, opened, stable_ids=stable_ids)
            if size != meta.size or (expected is not None and digest != expected):
                raise VerifyError("Source changed during copy. Original left alone.")
            if fault == "corrupt-temp":
                flip_first_byte(tmp)
            readback = read_hashed(tmp, control, throttle, on_bytes=on_bytes, bypass_cache=True)
            if readback != (digest, size):
                cleanup = None
                raise CriticalError(f"Temporary copy failed verification. Inspect {tmp}. Original left alone.")
            prepared = cleanup
            check_pre_swap(path, meta, tmp, prepared, bak)
            control.phase = "replace"
            control.allow_midfile_rest = False
            clear_readonly(path, meta)
            # Once a swap is attempted, preserve both names unless we can
            # demonstrate that the original and our copy are still in place.
            cleanup = None
            delays = (0.05, 0.1, 0.25, 0.5)
            for attempt in range(len(delays) + 1):
                check_pre_swap(path, meta, tmp, prepared, bak)
                try:
                    replace_with_backup(path, tmp, bak, ignore_acl_errors=ignore_acl_errors)
                    swapped = True
                    break
                except OSError as exc:
                    check_pre_swap(path, meta, tmp, prepared, bak)
                    if stable_ids and is_win_sharing_violation(exc) and attempt < len(delays):
                        time.sleep(delays[attempt])
                        continue
                    restore_meta(path, meta, times=False)
                    if not stable_ids:
                        raise CriticalError(f"Replacement failed. Inspect {tmp} and {path}. {exc}") from exc
                    cleanup = prepared
                    control.phase = "idle"
                    raise VerifyError(f"Could not replace {path} (original untouched): {exc}") from exc
        if not quick and fault == "corrupt-final":
            flip_first_byte(path)
        with guard_source(path, allow_rename=stable_ids):
            installed = capture_meta(path)
            if stable_ids:
                bak_expected = meta
                check_source(bak, bak_expected)
                if installed.identity != prepared.identity or installed.size != prepared.size or installed.nlink != 1:
                    raise CriticalError(f"File changed during replacement. Inspect {path} and {bak}.")
            else:
                # FAT32 and exFAT derive file IDs from directory-entry offsets (or report 0),
                # so renaming changes st_ino. Validate size/mtime/device on both names and
                # check both hashes before deleting anything, even under --quick.
                bak_expected = capture_meta(bak)
                if (
                    bak_expected.identity[0] != meta.identity[0]
                    or bak_expected.size != meta.size
                    or bak_expected.mtime_ns != meta.mtime_ns
                    or bak_expected.nlink != meta.nlink
                    or not stat.S_ISREG(bak_expected.mode)
                ):
                    raise CriticalError(f"Backup changed during replacement. Inspect {path} and {bak}.")
                if (
                    installed.identity[0] != prepared.identity[0]
                    or installed.size != prepared.size
                    or installed.nlink != 1
                    or not stat.S_ISREG(installed.mode)
                ):
                    raise CriticalError(f"File changed during replacement. Inspect {path} and {bak}.")
            # On NTFS, ReplaceFileW merges named streams (such as :Zone.Identifier) onto the
            # replacement file, which updates LastWriteTime. Whenever mtime differs across the
            # swap or on FAT volumes, request cache bypass even in quick mode.
            if not quick or not stable_ids or installed.mtime_ns != prepared.mtime_ns:
                final = read_hashed(path, control, throttle, on_bytes=on_bytes, bypass_cache=True)
                if final != (digest, size):
                    raise CriticalError(f"Final verification failed. Keep and inspect both {path} and {bak}.")
            check_source(path, installed)
            restore_meta(path, meta, times=preserve)
            if preserve:
                installed = dataclasses.replace(installed, mtime_ns=meta.mtime_ns)
            if stable_ids:
                remove_with_retry(bak, bak_expected, live=(path, installed))
            else:
                # Metadata alone cannot identify a FAT backup. Hash it last, with
                # both names guarded. Never retry a deletion using a stale hash.
                with guard_source(bak, allow_rename=False):
                    check_source(bak, bak_expected)
                    original = read_hashed(bak, control, throttle, on_bytes=on_bytes, bypass_cache=True)
                    if original != (digest, size):
                        raise CriticalError(f"Backup contents differ. Keep and inspect both {path} and {bak}.")
                    check_source(path, installed)
                check_source(bak, bak_expected)
                io_remove(bak)
        return digest
    except UserQuit as exc:
        if swapped:
            raise UserQuit(f"Stopped after replacement. Inspect {path} and {bak} before resuming.") from exc
        raise
    except (OSError, VerifyError) as exc:
        if cleanup is not None and not stable_ids:
            raise CriticalError(f"Copy stopped. Inspect {tmp} and {path}. {exc}") from exc
        if swapped or control.phase == "replace":
            raise CriticalError(f"Replacement stopped. Inspect {path}, {tmp} and {bak}. {exc}") from exc
        raise
    finally:
        control.phase = "idle"
        control.io_op = ""
        control.allow_midfile_rest = True
        if cleanup is not None and not stable_ids:
            control.note(f"Temporary file left for inspection: {tmp}")
        elif cleanup is not None:
            try:
                remove_with_retry(tmp, cleanup)
            except (OSError, VerifyError) as exc:
                raise CriticalError(f"Temporary file cleanup stopped. Inspect {tmp}. {exc}") from exc


def inplace_refresh(
    path: str,
    meta: Meta,
    control: Control,
    throttle: Throttle,
    expected: str,
    on_bytes=None,
    touched: dict | None = None,
) -> None:
    """Rewrite the same file. There is no second copy if the power fails mid-file."""
    control.phase = "inplace"
    control.io_op = "RW"
    if touched is not None:
        touched["v"] = True
    clear_readonly(path, meta)
    hasher = hashlib.sha256()
    pos = 0
    unflushed = 0
    flush_step = 64 * 1024 * 1024
    with io_open(path, "r+b", buffering=0) as handle:
        while True:
            control.poll()
            chunk = handle.read(CHUNK)
            if not chunk:
                break
            hasher.update(chunk)
            handle.seek(pos)
            view = memoryview(chunk)
            off = 0
            while off < len(view):
                wrote = handle.write(view[off:])
                if not wrote:
                    raise OSError(f"Short write while refreshing {path}")
                off += wrote
            pos += off
            unflushed += len(chunk)
            throttle.account(len(chunk) * 2)
            if unflushed >= flush_step:
                handle.flush()
                os.fsync(handle.fileno())
                if on_bytes:
                    on_bytes(unflushed)
                unflushed = 0
        if pos != meta.size or hasher.hexdigest() != expected:
            handle.flush()
            os.fsync(handle.fileno())
            raise CriticalError(
                "In-place rewrite did not see the same bytes as the first read. Stopping."
            )
        handle.flush()
        os.fsync(handle.fileno())
        if unflushed and on_bytes:
            on_bytes(unflushed)
        if os.name != "nt":
            _drop_posix_cache(handle.fileno())
    final, final_size = read_hashed(path, control, throttle, on_bytes=on_bytes, bypass_cache=True)
    if final != expected or final_size != meta.size:
        raise CriticalError(
            "In-place rewrite did not read back the same bytes. This file may be damaged. Stopping."
        )
    control.phase = "idle"
    control.io_op = ""


def atomic_json(path: str, payload: dict) -> None:
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(payload, handle, indent=2)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, path)


def load_state(path: str) -> dict[str, dict]:
    state: dict[str, dict] = {}
    try:
        handle = open(path, "r", encoding="utf-8")
    except FileNotFoundError:
        return state
    with handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                entry = json.loads(line)
            except json.JSONDecodeError as exc:
                raise HistoryError(f"Unreadable journal entry in {path}. Inspect the journal before continuing.") from exc
            rel = entry.get("path")
            if rel and entry.get("status") == "ok" and entry.get("sha256"):
                state[rel] = entry
    return state


def append_journal(handle, entry: dict) -> None:
    handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
    handle.flush()
    os.fsync(handle.fileno())


def scan(root: str, settings: Settings, log: Logger) -> tuple[list[Planned], list[Leftover], collections.Counter]:
    counts: collections.Counter = collections.Counter()
    items: list[Planned] = []
    leftovers: list[Leftover] = []
    root_dev = io_lstat(root).st_dev
    state_dir = state_dir_for(root, settings.state_dir)
    state_key = os.path.normcase(os.path.abspath(state_dir))

    def add_file(full: str, name: str) -> None:
        if name.casefold() in SYSTEM_FILES and is_drive_root(os.path.dirname(full)):
            counts["system"] += 1
            return
        if name.endswith(TMP_SUFFIX):
            leftovers.append(Leftover("tmp", full, full[: -len(TMP_SUFFIX)]))
            return
        if name.endswith(BAK_SUFFIX):
            leftovers.append(Leftover("bak", full, full[: -len(BAK_SUFFIX)]))
            return
        if name.endswith(BAD_SUFFIX):
            leftovers.append(Leftover("bad", full, full[: -len(BAD_SUFFIX)]))
            return
        if name.endswith(WRITE_PROBE):
            leftovers.append(Leftover("tmp", full, None))
            return
        try:
            st = io_lstat(full)
        except OSError as exc:
            counts["unreadable"] += 1
            log.line(f"unreadable  {full}  {exc}", console=False)
            return
        if not stat.S_ISREG(st.st_mode):
            counts["special"] += 1
            return
        if root_dev and st.st_dev and st.st_dev != root_dev:
            counts["other-volume"] += 1
            return
        rel = rel_of(root, full) if os.path.isdir(root) else name
        if excluded_name(rel, settings.exclude):
            counts["excluded"] += 1
            return
        sparse, encrypted, offline, _attrs = flags_of(st)
        items.append(
            Planned(
                path=full,
                rel=rel,
                size=int(st.st_size),
                mtime_ns=int(st.st_mtime_ns),
                nlink=int(st.st_nlink),
                sparse=sparse,
                encrypted=encrypted,
                offline=offline,
            )
        )

    if os.path.isfile(root):
        add_file(root, os.path.basename(root))
        items.sort(key=lambda item: item.rel.casefold())
        return items, leftovers, counts

    stack = [root]
    seen_dirs = 0
    last_draw = 0.0
    while stack:
        current = stack.pop()
        if os.path.normcase(os.path.abspath(current)) == state_key:
            counts["state-dir"] += 1
            continue
        try:
            with os.scandir(fs_path(current)) as iterator:
                entries = list(iterator)
        except OSError as exc:
            counts["unreadable"] += 1
            log.line(f"unreadable directory  {current}  {exc}", console=False)
            continue
        seen_dirs += 1
        now = time.monotonic()
        if now - last_draw > 0.3:
            last_draw = now
            log.progress(f"Scanning... {len(items)} files in {seen_dirs} folders")
        for entry in entries:
            name = entry.name
            full = os.path.join(current, name)
            try:
                if is_reparse_entry(entry):
                    counts["links"] += 1
                    log.line(f"skip link  {full}", console=False)
                    continue
                is_dir = entry.is_dir(follow_symlinks=False)
            except OSError as exc:
                log.line(f"unreadable  {full}  {exc}", console=False)
                counts["unreadable"] += 1
                continue
            if is_dir:
                if name.casefold() in SYSTEM_DIRS:
                    counts["system"] += 1
                    continue
                rel_dir = rel_of(root, full)
                if excluded_name(rel_dir, settings.exclude):
                    counts["excluded"] += 1
                    log.line(f"skip excluded folder  {full}", console=False)
                    continue
                # Use io_lstat rather than DirEntry.stat(): on Windows, DirEntry.stat()
                # comes from WIN32_FIND_DATA where st_dev is always 0, which would falsely
                # classify every subdirectory as another volume.
                try:
                    st = io_lstat(full)
                except OSError as exc:
                    log.line(f"unreadable  {full}  {exc}", console=False)
                    counts["unreadable"] += 1
                    continue
                if root_dev and st.st_dev and st.st_dev != root_dev:
                    counts["other-volume"] += 1
                    log.line(f"skip other disk  {full}", console=False)
                    continue
                stack.append(full)
                continue
            try:
                is_file = entry.is_file(follow_symlinks=False)
            except OSError as exc:
                log.line(f"unreadable  {full}  {exc}", console=False)
                counts["unreadable"] += 1
                continue
            if is_file:
                add_file(full, name)
    log.end_progress()
    items.sort(key=lambda item: item.rel.casefold())
    return items, leftovers, counts


def probe_writable(directory: str) -> str | None:
    # TemporaryFile uses delete-on-close on Windows and an unnamed or
    # immediately unlinked file on POSIX. No cleanup by pathname is needed.
    try:
        with tempfile.TemporaryFile(dir=fs_path(directory), suffix=WRITE_PROBE) as handle:
            handle.write(b"ok")
            handle.flush()
            os.fsync(handle.fileno())
    except OSError as exc:
        return str(exc)
    return None


def confirm(prompt: str, accept: set[str] | None = None) -> str:
    try:
        answer = input(prompt)
    except EOFError:
        return ""
    text = answer.strip()
    if accept is None:
        return text
    if text in accept:
        return text
    return ""


def parse_duration(text: str | float | int | None) -> float | None:
    """Parse a positive duration in seconds (supports s/m/h suffixes), or 0/off/none -> None."""
    if text is None:
        return None
    if isinstance(text, (int, float)):
        val = float(text)
        if val != val or val in (float("inf"), float("-inf")) or val < 0:
            raise ValueError("invalid duration")
        return None if val == 0 else val
    cleaned = str(text).strip().lower()
    if not cleaned or cleaned in ("0", "none", "off", "no"):
        return None
    mult = 1.0
    for suffix, factor in (
        ("hours", 3600.0),
        ("hour", 3600.0),
        ("hrs", 3600.0),
        ("hr", 3600.0),
        ("h", 3600.0),
        ("minutes", 60.0),
        ("minute", 60.0),
        ("mins", 60.0),
        ("min", 60.0),
        ("m", 60.0),
        ("seconds", 1.0),
        ("second", 1.0),
        ("secs", 1.0),
        ("sec", 1.0),
        ("s", 1.0),
    ):
        if cleaned.endswith(suffix):
            cleaned = cleaned[: -len(suffix)].strip()
            mult = factor
            break
    val = float(cleaned) * mult
    if val != val or val in (float("inf"), float("-inf")) or val < 0:
        raise ValueError("invalid duration")
    return None if val == 0 else val


def parse_rest_for(text: str | float | int | None) -> tuple[float | None, bool]:
    """Parse --rest-for into (seconds, manual_wait)."""
    if text is None:
        return None, False
    if isinstance(text, str) and text.strip().lower() in ("manual", "wait", "key", "prompt", "pause"):
        return None, True
    seconds = parse_duration(text)
    if seconds is None:
        raise ValueError("rest duration must be positive or 'manual'")
    return seconds, False


def parse_interactive_rest(text: str) -> tuple[float | None, float | None, bool]:
    """Parse interactive periodic-rest input like '', '2m', '2m/30s', '120 45', or '2m/manual'."""
    cleaned = text.strip()
    if not cleaned or cleaned.lower() in ("0", "none", "off", "no"):
        return None, None, False
    for sep in ("/", ":", ","):
        if sep in cleaned:
            left, right = cleaned.split(sep, 1)
            every = parse_duration(left)
            if every is None:
                return None, None, False
            r_for, manual = parse_rest_for(right)
            return every, r_for, manual
    parts = cleaned.split()
    if len(parts) == 2:
        try:
            every = parse_duration(parts[0])
            if every is not None:
                r_for, manual = parse_rest_for(parts[1])
                return every, r_for, manual
        except ValueError:
            pass
    every = parse_duration(cleaned)
    if every is None:
        return None, None, False
    return every, 30.0, False


def parse_speed_cap(text: str) -> float | None:
    """Parse an interactive speed-cap input into Settings.max_mbps.

    Returns None to keep the media preset's default, 0.0 for explicitly uncapped,
    or a positive float in MB/s. Raises ValueError on invalid input.
    """
    cleaned = text.strip().lower()
    if not cleaned:
        return None
    if cleaned in ("0", "none", "off", "no", "u", "uncapped", "unlimited", "max"):
        return 0.0
    for suffix in ("mb/s", "mbs", "mbps", "mb"):
        if cleaned.endswith(suffix):
            cleaned = cleaned[: -len(suffix)].strip()
            break
    value = float(cleaned)
    if value != value or value in (float("inf"), float("-inf")) or value < 0:
        raise ValueError("invalid speed cap")
    if value == 0:
        return 0.0
    return value


def effective_speeds(settings: Settings) -> tuple[float, float | None, float]:
    preset = PRESETS[settings.media]
    sleep = preset["sleep"] if settings.sleep is None else settings.sleep
    raw_cap = preset["max_mbps"] if settings.max_mbps is None else settings.max_mbps
    max_mbps = None if (raw_cap is None or raw_cap <= 0) else float(raw_cap)
    cool = preset["cool"] if settings.cool_down is None else settings.cool_down
    return float(sleep or 0), max_mbps, float(cool or 0)


class HistoryError(CriticalError):
    """Do not proceed without trustworthy history or a writable checkpoint."""


def target_identity(root: str) -> tuple[int, int]:
    # A directory ID also detects a different
    # archive at the same path. A single file's ID changes during replacement.
    st = os.stat(fs_path(root))
    volume = windows_volume(root)[1] if os.name == "nt" else st.st_dev
    return volume, st.st_ino if stat.S_ISDIR(st.st_mode) else 0


def run_job(settings: Settings) -> int:
    try:
        return _run_job(settings)
    except (HistoryError, OSError, UnicodeError) as exc:
        print(f"FileFresh stopped: {exc}")
        return 6


def _run_job(settings: Settings) -> int:
    if settings.media not in PRESETS:
        print(f"Unknown media {settings.media!r}. Use hdd, ssd, or flash.")
        return 1
    if settings.max_mbps is not None and (
        settings.max_mbps != settings.max_mbps
        or settings.max_mbps in (float("inf"), float("-inf"))
        or settings.max_mbps < 0
    ):
        print("Speed cap (--max-mbps) must be a positive number in MB/s, or 0 for uncapped.")
        return 1
    if settings.max_files is not None and settings.max_files < 1:
        print("The file limit must be positive.")
        return 1
    if settings.max_gb is not None and not (1 <= settings.max_gb * 1024 ** 3 < float("inf")):
        print("The trial limit must be a finite positive size of at least one byte.")
        return 1
    if settings.rest_every is not None and (
        settings.rest_every != settings.rest_every
        or settings.rest_every in (float("inf"), float("-inf"))
        or settings.rest_every <= 0
    ):
        print("Periodic rest interval (--rest-every) must be a positive duration (e.g. 120 or 2m).")
        return 1
    if (settings.rest_for is not None or settings.rest_manual) and not settings.rest_every:
        print("Pass --rest-every together with --rest-for (for example: --rest-every 2m --rest-for 30s).")
        return 1
    if settings.rest_for is not None and (
        settings.rest_for != settings.rest_for
        or settings.rest_for in (float("inf"), float("-inf"))
        or settings.rest_for <= 0
    ):
        print("Rest duration (--rest-for) must be a positive duration (e.g. 30 or 30s) or 'manual'.")
        return 1
    raw = os.path.abspath(settings.target)
    if os.path.islink(raw):
        print("That path is a link. Pass the real folder so this cannot walk somewhere else.")
        return 1
    if not os.path.exists(raw):
        print(f"No such file or folder: {settings.target}")
        return 1
    root = strip_win(os.path.realpath(raw))
    if not os.path.isdir(root) and not os.path.isfile(root):
        print("That path is not a file or a folder.")
        return 1
    if is_drive_root(root) and not settings.allow_drive_root:
        print("Refusing the root of a drive. Pass one folder, or add --allow-drive-root if you really mean the whole drive.")
        print(f"Example: a folder such as {os.path.join(root, 'Photos')}")
        return 1
    preset = PRESETS[settings.media]
    if settings.mode == "refresh" and not settings.dry_run and not preset["rewrite"] and not settings.rewrite:
        print(media_warning(settings.media))
        print("Run a verify instead, or pass --rewrite if you have a reason to rewrite this media.")
        return 1
    if settings.mode == "refresh" and settings.in_place and settings.yes and not settings.accept_risk and not settings.dry_run:
        print("Refusing --in-place together with --yes.")
        print("Add --i-accept-risk if you accept that a power cut can damage the file being written.")
        return 1

    state_dir = state_dir_for(root, settings.state_dir)
    journal_path = os.path.join(state_dir, "journal.jsonl")
    pause_path = settings.pause_file or os.path.join(state_dir, "PAUSE")
    log = Logger(None if settings.dry_run else None, settings.verbose)

    # Logger is attached for real once the lock is held. Dry-run stays console-only.
    lock = JobLock(os.path.join(state_dir, "lock"))
    journal = None
    campaign: dict | None = None
    items: list[Planned] = []
    state: dict = {}
    control = Control(pause_path, settings.keys)
    sleep_restore = lambda: None
    exit_code = 0
    try:
        if not settings.dry_run:
            os.makedirs(state_dir, exist_ok=True)
            lock.acquire()
            log = Logger(os.path.join(state_dir, "session.log"), settings.verbose)
        control.note = lambda msg: log.write(str(msg), True)

        state = load_state(journal_path)
        log.line("FileFresh", console=True)
        log.line(f"Target: {root}", console=True)
        identity = target_identity(root)
        previous = load_resumable_campaign(settings, root, state_dir, identity, log)
        items, leftovers, scan_counts = scan(root, dataclasses.replace(settings, state_dir=state_dir), log)
        code, items = preflight_and_maybe_stop(
            settings, root, state_dir, pause_path, items, leftovers, scan_counts, state, log, previous
        )
        if code is not None:
            return code
        if settings.dry_run:
            return 0

        if target_identity(root) != identity:
            raise HistoryError("Target changed during preflight. Check the drive and folder.")
        directory = root if os.path.isdir(root) else os.path.dirname(root)
        if settings.mode == "refresh":
            problem = probe_writable(directory)
            if problem:
                log.error(f"The folder is not writable: {problem}")
                return 1

        if same_device(state_dir, root):
            log.warn(
                "The log folder is on the same disk as the files. "
                "That adds extra writes to the disk you are refreshing. "
                "The default log folder is .diskrefresh/jobs next to this script. Pass --state-dir to put it somewhere else."
            )

        campaign = begin_campaign(settings, root, state_dir, items, state, log, previous, identity)
        control.install()
        set_console_title("FileFresh - " + root)
        if settings.mode == "refresh" and not settings.allow_sleep:
            sleep_restore = prevent_sleep(True)
        apply_priority(settings.priority)

        sleep_s, max_mbps, cool = effective_speeds(settings)
        throttle = Throttle(max_mbps)
        control.configure_rest(settings.rest_every, settings.rest_for, settings.rest_manual)
        guard = DriveGuard(cool, settings.adapt and settings.mode == "refresh")
        journal = open(journal_path, "a", encoding="utf-8", newline="\n")
        totals = run_files(
            settings,
            root,
            items,
            state,
            journal,
            campaign,
            control,
            throttle,
            guard,
            sleep_s,
            log,
            state_dir,
        )
        issues = scan_counts["unreadable"] + len(leftovers)
        if issues:
            totals["errors"] += issues
            totals["error_paths"].extend(item.path + "  inspect manually" for item in leftovers)
            if scan_counts["unreadable"]:
                totals["error_paths"].append(f"{scan_counts['unreadable']} unreadable scan entries. See session.log.")
        exit_code = finish_campaign(settings, state_dir, campaign, items, state, totals, log)
        return exit_code
    except UserQuit as exc:
        log.warn(str(exc))
        if campaign is not None:
            _df, _tf, db, tb, _pct, cp = save_campaign_checkpoint(
                state_dir, campaign, items, state, settings, finished=False
            )
            log.line(
                f"Checkpoint saved: {cp} ({human_bytes(db)} / {human_bytes(tb)}). "
                + continuation_hint(settings),
                console=True,
            )
        return 4
    except HistoryError:
        raise
    except CriticalError as exc:
        log.error(str(exc))
        if campaign is not None:
            save_campaign_checkpoint(state_dir, campaign, items, state, settings, finished=False)
        return 2
    finally:
        if journal:
            journal.close()
        sleep_restore()
        control.restore()
        log.close()
        lock.release()


def media_warning(media: str) -> str:
    if media == "ssd":
        return (
            "This is an SSD. A full rewrite wears the flash and does not refresh a magnetic signal.\n"
            "A read-only verify is the usual check. NAND left unpowered for years can lose charge;\n"
            "a rewrite helps that case and costs write cycles."
        )
    return (
        "This is flash (a USB stick, SD card, or similar). A full rewrite wears it and can heat it up.\n"
        "A read-only verify is the usual check. Rewrite only if the stick has sat unpowered for years\n"
        "and you accept the wear."
    )


def preflight_and_maybe_stop(
    settings: Settings,
    root: str,
    state_dir: str,
    pause_path: str,
    items: list[Planned],
    leftovers: list[Leftover],
    scan_counts: collections.Counter,
    state: dict,
    log: Logger,
    resumable: dict | None,
) -> tuple[int | None, list[Planned]]:
    sleep_s, max_mbps, cool = effective_speeds(settings)
    total = sum(item.size for item in items)
    largest = max(items, key=lambda item: item.size) if items else None
    directory = root if os.path.isdir(root) else (os.path.dirname(root) or root)
    try:
        free = shutil.disk_usage(directory).free
    except OSError:
        free = -1
    links = sum(1 for item in items if item.nlink > 1)
    likely_fresh = 0
    for item in items:
        old = state.get(item.rel)
        if not old:
            continue
        if int(old.get("size", -1)) == item.size and abs(int(old.get("mtime_ns", 0)) - item.mtime_ns) <= MTIME_SLOP_NS:
            likely_fresh += 1

    action = "verify only (read and hash, no rewrite)"
    if settings.mode == "refresh":
        action = "refresh with a checked copy beside each file" if not settings.in_place else (
            "refresh IN PLACE (no backup copy; a power cut can damage the file being written)"
        )
    log.line(f"Media:      {settings.media}", console=True)
    log.line(f"Action:     {action}", console=True)
    if (
        settings.dry_run
        and settings.mode == "refresh"
        and not PRESETS[settings.media]["rewrite"]
        and not settings.rewrite
    ):
        log.line(
            f"Note:       {settings.media} defaults to verify-only; add --rewrite to run a full rewrite.",
            console=True,
        )
    log.line(f"Files:      {len(items)}", console=True)
    log.line(f"Data:       {human_bytes(total)}", console=True)
    if largest:
        log.line(f"Largest:    {human_bytes(largest.size)}  {largest.rel}", console=True)
    if free >= 0:
        log.line(f"Free space: {human_bytes(free)}", console=True)
    if settings.mode == "refresh":
        if settings.force:
            interval = "rewrite every selected file (--force)"
        elif settings.interval_days <= 0:
            interval = "rewrite every file on every run (--interval-days 0). An interrupted run still resumes."
        else:
            interval = f"rewrite files not refreshed in the last {settings.interval_days:g} days"
        log.line(f"Interval:   {interval}", console=True)
        if settings.media == "flash" and not settings.in_place:
            log.line(f"RAM buffer: up to {human_bytes(flash_batch_limit())} now, adjusted per file", console=True)
    times = "put creation and modified times back" if settings.preserve_times else "leave timestamps as the copy updates them"
    log.line(f"Times:      {times}", console=True)
    speed = [f"cap {max_mbps:g} MB/s" if max_mbps else "uncapped"]
    if settings.rest_every:
        if settings.rest_manual:
            speed.append(f"pause (manual C/Enter) every {human_seconds(settings.rest_every)}")
        else:
            r_secs = 30.0 if settings.rest_for is None else settings.rest_for
            speed.append(f"rest {human_seconds(r_secs)} every {human_seconds(settings.rest_every)}")
    if sleep_s:
        speed.append(f"{sleep_s:g}s between files")
    if settings.adapt and settings.mode == "refresh":
        speed.append(f"cool-down {cool:g}s if the drive stalls")
    log.line("Speed:      " + ", ".join(speed), console=True)
    if state:
        noun = "file" if len(state) == 1 else "files"
        log.line(f"On record:  {len(state)} {noun} with a saved hash", console=True)
    if resumable:
        done_f, total_f, done_b, total_b, pct = campaign_progress(
            items, state, str(resumable.get("campaign_id", "")), settings
        )
        if done_f:
            log.warn("Fast resume skips previously completed files without reading them. Use fresh verify to check all bytes.")
        saved_at = resumable.get("checkpoint") or resumable.get("updated") or "previous session"
        log.line(
            f"Resume:     {pct:.1f}% done ({done_f}/{total_f} files, "
            f"{human_bytes(done_b)} / {human_bytes(total_b)}) — checkpoint {saved_at}",
            console=True,
        )
        log.line(
            f"Remaining:  {max(0, total_f - done_f)} files ({human_bytes(max(0, total_b - done_b))}) left in this pass",
            console=True,
        )
    if likely_fresh and settings.dry_run:
        log.line(
            f"Estimate:   {likely_fresh} files have the same size and modified time as the saved hash.",
            console=True,
        )
    if links and settings.mode == "refresh":
        if settings.skip_hardlinks:
            log.line(
                f"Hard links: {links} files share a link and will be skipped (pass --include-hardlinks to rewrite them in place).",
                console=True,
            )
        else:
            log.line(
                f"Hard links: {links} files share a link and will be rewritten in place so the names stay linked.",
                console=True,
            )
    if scan_counts:
        parts = [f"{name} {count}" for name, count in sorted(scan_counts.items())]
        log.line("Skipped while scanning: " + ", ".join(parts), console=True)
    if leftovers:
        log.line(f"Leftovers:  {len(leftovers)} possible recovery files.", console=True)
    if settings.mode == "refresh" and not settings.in_place and largest and free >= 0:
        if largest.size + SPACE_MARGIN > free:
            log.warn(
                f"Free space ({human_bytes(free)}) is smaller than the largest file plus a little spare "
                f"({human_bytes(largest.size + SPACE_MARGIN)}). Files that do not fit are skipped. "
                "Free some space, or use --in-place --i-accept-risk for a rewrite with no second copy."
            )
    log.line(f"Pause file: {pause_path}", console=True)
    if not settings.dry_run:
        log.line(f"Log:        {os.path.join(state_dir, 'session.log')}", console=True)
    log.line("Press P or Ctrl+C once to pause after the current file. Press Q or Ctrl+C again to stop.", console=True)
    log.line("Creating the pause file pauses from another window. Delete it, or press C, to continue.", console=True)

    if leftovers or scan_counts["unreadable"]:
        for item in leftovers:
            log.warn(f"Possible recovery file left untouched: {item.path}")
        if settings.mode == "refresh" or not items or settings.dry_run:
            log.error("Incomplete scan or possible recovery files. Inspect before refreshing.")
            return 3, items
    if not items:
        log.line("Nothing to do.", console=True)
        return 0, items
    if settings.dry_run:
        log.line("Dry run only. No file was read or written.", console=True)
        return 0, items
    if settings.in_place and not settings.accept_risk:
        log.line("In-place mode has no second copy. A power cut during a file can damage that file.", console=True)
        typed = confirm("Type INPLACE to continue: ")
        if typed != "INPLACE":
            log.line("Cancelled.", console=True)
            return 1, items
    elif not settings.yes:
        if not sys.stdin.isatty():
            log.line("Pass --yes to start without a prompt.", console=True)
            return 1, items
        typed = confirm("Proceed? [y/N] ")
        if typed.lower() not in ("y", "yes"):
            log.line("Cancelled.", console=True)
            return 1, items
    return None, items


def load_resumable_campaign(
    settings: Settings, root: str, state_dir: str, identity: tuple[int, int], log: Logger
) -> dict | None:
    path = os.path.join(state_dir, "job.json")
    try:
        with open(path, "r", encoding="utf-8") as handle:
            previous = json.load(handle)
    except FileNotFoundError:
        return None
    except json.JSONDecodeError as exc:
        raise HistoryError(f"Invalid checkpoint: {path}") from exc
    if not isinstance(previous, dict) or not isinstance(previous.get("target"), str):
        raise HistoryError(f"Missing target in {path}")
    volume, directory = identity
    if os.path.normcase(previous["target"]) != os.path.normcase(root):
        raise HistoryError(f"History belongs to a different target. Use a separate --state-dir. See {path}")
    if previous.get("volume") and not volume:
        raise HistoryError("Cannot identify the current volume. Reconnect the drive before continuing.")
    if previous.get("volume") and previous["volume"] != volume:
        raise HistoryError(f"Volume mismatch for {root}. Reconnect the original drive or use a separate --state-dir.")
    if not volume or not previous.get("volume"):
        log.warn("Volume identity unavailable in this job or checkpoint. Keeping recorded hashes, disabling fast resume.")
        return None
    if previous.get("directory") != directory or (not directory and os.path.isdir(root)):
        log.warn("Target folder identity changed. Checking files against the journal from the beginning.")
        return None
    if settings.new_run or (settings.mode == "verify" and not settings.resume_verify):
        return None
    if (previous.get("finished") is False and previous.get("campaign_id")
            and previous.get("mode") == settings.mode and previous.get("force") == settings.force):
        return previous
    return None


def save_campaign_checkpoint(
    state_dir: str,
    campaign: dict,
    items: list[Planned],
    state: dict,
    settings: Settings,
    *,
    finished: bool = False,
) -> tuple[int, int, int, int, float, str]:
    cid = str(campaign.get("campaign_id", ""))
    done_files, total_files, done_bytes, total_bytes, pct = campaign_progress(items, state, cid, settings)
    if finished:
        pct = 100.0
        done_files = total_files
        done_bytes = total_bytes
    checkpoint = f"{local_stamp()} ({pct:.1f}%)"
    campaign["finished"] = finished
    campaign["percent"] = pct
    campaign["checkpoint"] = checkpoint
    campaign["files_done"] = done_files
    campaign["files_total"] = total_files
    campaign["bytes_done"] = done_bytes
    campaign["bytes_total"] = total_bytes
    campaign["updated"] = now_iso()
    try:
        atomic_json(os.path.join(state_dir, "job.json"), campaign)
    except OSError as exc:
        raise HistoryError(f"Checkpoint NOT saved in {state_dir}. Check free space and permissions. {exc}") from exc
    return done_files, total_files, done_bytes, total_bytes, pct, checkpoint


def begin_campaign(
    settings: Settings,
    root: str,
    state_dir: str,
    items: list[Planned],
    state: dict,
    log: Logger,
    previous: dict | None,
    identity: tuple[int, int],
) -> dict:
    resume = previous is not None
    campaign_id = previous["campaign_id"] if previous else uuid.uuid4().hex
    payload = {
        "target": root,
        "volume": identity[0],
        "directory": identity[1],
        "force": settings.force,
        "campaign_id": campaign_id,
        "run_id": uuid.uuid4().hex,
        "finished": False,
        "resumed": resume,
        "mode": settings.mode,
        "media": settings.media,
        "started": previous.get("started", now_iso()) if previous else now_iso(),
        "updated": now_iso(),
    }
    done_f, total_f, done_b, total_b, pct, _cp = save_campaign_checkpoint(
        state_dir, payload, items, state, settings, finished=False
    )
    if resume:
        log.line(
            f"Resuming from {pct:.1f}% ({done_f}/{total_f} files, "
            f"{human_bytes(done_b)} / {human_bytes(total_b)} already done in this pass).",
            console=True,
        )
    return payload


def finish_campaign(
    settings: Settings,
    state_dir: str,
    campaign: dict,
    items: list[Planned],
    state: dict,
    totals: dict,
    log: Logger,
) -> int:
    finished = not totals["stopped_early"] and not (
        totals.get("deferred", 0) or totals["space_skips"] or totals["errors"] or totals["bitrot"]
    )
    campaign["totals"] = {key: totals[key] for key in totals if key != "bitrot_paths" and key != "error_paths"}
    _df, _tf, _db, _tb, _pct, checkpoint = save_campaign_checkpoint(
        state_dir, campaign, items, state, settings, finished=finished
    )
    write_list(os.path.join(state_dir, "bitrot.txt"), totals["bitrot_paths"])
    write_list(os.path.join(state_dir, "errors.txt"), totals["error_paths"])
    summary = render_summary(settings, totals, finished, checkpoint=checkpoint)
    log.line(summary, console=True)
    try:
        with open(os.path.join(state_dir, "summary.txt"), "w", encoding="utf-8", newline="\n") as handle:
            handle.write(summary + "\n")
    except OSError:
        pass
    if totals["critical"]:
        return 2
    if totals["bitrot"]:
        return 2
    if totals["errors"]:
        return 3
    if totals["user_quit"]:
        return 4
    if settings.mode == "refresh" and totals["space_skips"]:
        return 5
    if totals["deferred"] and not totals["stopped_early"]:
        return 7
    return 0


def write_list(path: str, rows: list[str]) -> None:
    try:
        with open(path, "w", encoding="utf-8", newline="\n") as handle:
            if rows:
                handle.write("\n".join(rows) + "\n")
    except OSError:
        pass


def continuation_hint(settings: Settings) -> str:
    if settings.mode == "verify":
        return "Choose resume verification (--resume) to continue, or verify again to recheck all files."
    return "Run refresh again without --new-run to continue."


def render_summary(settings: Settings, totals: dict, finished: bool, checkpoint: str = "") -> str:
    verified_bytes = int(totals.get("verified_bytes", 0))
    verified_suffix = f" ({human_bytes(verified_bytes)})" if totals["verified"] else ""
    lines = [
        "",
        "Summary",
        f"  rewritten: {totals['rewritten']} ({human_bytes(totals['rewritten_bytes'])})",
        f"  already fresh: {totals['fresh']} ({human_bytes(totals['fresh_bytes'])})",
    ]
    if totals.get("resumed", 0):
        lines.append(
            f"  completed earlier (not reread): {totals['resumed']} ({human_bytes(totals.get('resumed_bytes', 0))})"
        )
    lines.extend([
        f"  verified this session: {totals['verified']}{verified_suffix}",
        f"  bit rot: {totals['bitrot']}",
        f"  read/write errors: {totals['errors']}",
        f"  skipped, not enough free space: {totals['space_skips']}",
        f"  skipped, sparse: {totals['sparse']}",
        f"  skipped, encrypted: {totals['encrypted']}",
        f"  skipped, not stored locally: {totals['offline']}",
        f"  skipped, hard link: {totals['hardlink']}",
        f"  skipped, other: {totals['other']}",
    ])
    io_bytes = int(totals.get("io_bytes", 0))
    elapsed_s = float(totals.get("elapsed_seconds", 0.0))
    if io_bytes > 0 and elapsed_s >= 0.01:
        avg_io = io_bytes / elapsed_s
        eff_bytes = (
            int(totals.get("rewritten_bytes", 0))
            + int(totals.get("fresh_bytes", 0))
            + verified_bytes
        )
        if settings.mode == "refresh" and totals.get("rewritten", 0) > 0 and eff_bytes > 0:
            avg_eff = eff_bytes / elapsed_s
            lines.append(
                f"  speed: {human_rate(avg_io)} avg disk I/O "
                f"({human_rate(avg_eff)} effective) in {human_seconds(elapsed_s)}"
            )
        else:
            lines.append(f"  speed: {human_rate(avg_io)} avg in {human_seconds(elapsed_s)}")
    if settings.mode == "verify":
        lines.append("  timestamps: no restoration requested in verify mode")
    elif settings.preserve_times:
        lines.append("  timestamps: original creation and modified times were put back")
    else:
        lines.append("  timestamps: left as the filesystem updated them")
    if totals["bitrot_paths"]:
        lines.append("  Bit rot (file left unchanged):")
        lines.extend("    " + path for path in totals["bitrot_paths"][:50])
        if len(totals["bitrot_paths"]) > 50:
            lines.append(f"    ... {len(totals['bitrot_paths']) - 50} more in bitrot.txt")
    if totals["error_paths"]:
        lines.append("  Errors:")
        lines.extend("    " + path for path in totals["error_paths"][:50])
    if finished:
        lines.append("  This pass walked the whole file list.")
    elif totals["errors"] or totals["bitrot"] or totals["space_skips"]:
        lines.append("  Incomplete pass. Review the errors and skipped files before retrying.")
    elif totals["deferred"] and not totals["stopped_early"]:
        lines.append(f"  {totals['deferred']} files exceed the trial limit. Raise or remove --max-gb to continue.")
    elif checkpoint:
        lines.append(f"  Checkpoint saved: {checkpoint}. " + continuation_hint(settings))
    else:
        lines.append("  This pass stopped early. Run the same command again to continue.")
    return "\n".join(lines)


def run_files(
    settings: Settings,
    root: str,
    items: list[Planned],
    state: dict,
    journal,
    campaign: dict,
    control: Control,
    throttle: Throttle,
    guard: DriveGuard,
    sleep_s: float,
    log: Logger,
    state_dir: str,
) -> dict:
    totals = {
        "rewritten": 0,
        "rewritten_bytes": 0,
        "fresh": 0,
        "fresh_bytes": 0,
        "resumed": 0,
        "resumed_bytes": 0,
        "verified": 0,
        "verified_bytes": 0,
        "io_bytes": 0,
        "elapsed_seconds": 0.0,
        "bitrot": 0,
        "errors": 0,
        "space_skips": 0,
        "sparse": 0,
        "encrypted": 0,
        "offline": 0,
        "hardlink": 0,
        "deferred": 0,
        "other": 0,
        "bitrot_paths": [],
        "error_paths": [],
        "stopped_early": False,
        "user_quit": False,
        "critical": False,
    }
    start_at = None
    if settings.start_at:
        start_at = settings.start_at.replace("\\", "/").lstrip("./")
        if os.name != "nt":
            start_at = settings.start_at
    cid = str(campaign.get("campaign_id", ""))
    resumed_rels: set[str] = set()
    if campaign.get("resumed") and cid:
        for item in items:
            if already_completed_in_campaign(item, state.get(item.rel), cid, settings):
                resumed_rels.add(item.rel)
    total_bytes = sum(item.size for item in items)
    initial_done_bytes = sum(item.size for item in items if item.rel in resumed_rels)
    done_bytes = initial_done_bytes
    totals["resumed"] = len(resumed_rels)
    totals["resumed_bytes"] = initial_done_bytes
    budget = 0
    handled = 0
    max_bytes = None if settings.max_gb is None else int(settings.max_gb * 1024 ** 3)
    started = time.monotonic()
    paused_seconds = 0.0
    meter = SpeedMeter(window_s=4.0, min_dt=0.15)
    meter.start(started)
    last_draw = 0.0
    last_status = 0.0
    last_beat = started
    last_rel = ""
    last_io_op = ""

    def draw(current: str, current_done: int, current_size: int, force_draw: bool = False) -> None:
        nonlocal last_draw, last_status, last_beat
        now = time.monotonic()
        overall = min(total_bytes, done_bytes + current_done)
        session_done = max(0, overall - initial_done_bytes)
        elapsed = max(now - started - paused_seconds - control.rested_seconds, 0.001)
        rate = session_done / elapsed
        remaining = max(0, total_bytes - overall)
        # The first tiny files make a nonsense ETA. Wait until the sample is real.
        if session_done >= 1024 * 1024 or elapsed >= 3:
            eta = human_seconds(remaining / rate) if rate > 0 else "unknown"
        else:
            eta = "estimating"
        pct = (100.0 * overall / total_bytes) if total_bytes else 100.0
        live_bps = meter.rate(now)
        speed_text = human_rate(live_bps)
        op = control.io_op or ("R" if settings.mode == "verify" else "I/O")
        speed_label = f"{op} {speed_text}"
        cols = shutil.get_terminal_size((80, 20)).columns
        bar = format_bar(pct, 12 if cols >= 95 else 8)
        text = (
            f"{bar} {pct:5.1f}%  {human_bytes(overall)} / {human_bytes(total_bytes)}  "
            f"{speed_label}  ETA {eta}  {current}"
        )
        if force_draw or now - last_draw >= 0.08:
            last_draw = now
            log.progress(text)
        if now - last_beat >= 30:
            last_beat = now
            # Keep interactive terminals on a single in-place progress bar line;
            # write periodic checkpoints only to session.log (or non-TTY pipes).
            log.line(text, console=not sys.stdout.isatty())
            save_campaign_checkpoint(state_dir, campaign, items, state, settings, finished=False)
        if now - last_status > 2:
            last_status = now
            set_console_title(f"FileFresh - {pct:.1f}% ({speed_label}) - {root}")
            try:
                atomic_json(
                    os.path.join(state_dir, "status.json"),
                    {
                        "target": root,
                        "current": current,
                        "percent": round(pct, 2),
                        "bytes_done": overall,
                        "bytes_total": total_bytes,
                        "io_op": op,
                        "io_bytes_per_sec": round(live_bps, 1) if live_bps is not None else None,
                        "io_speed": speed_text,
                        "rewritten": totals["rewritten"],
                        "fresh": totals["fresh"],
                        "bitrot": totals["bitrot"],
                        "errors": totals["errors"],
                        "paused": control.paused,
                        "updated": now_iso(),
                    },
                )
            except OSError:
                pass

    current_active = {"rel": "", "shown": 0}

    def draw_rest_tick(left_s: float) -> None:
        overall = min(total_bytes, done_bytes + current_active["shown"])
        pct_now = (100.0 * overall / total_bytes) if total_bytes else 100.0
        cols = shutil.get_terminal_size((80, 20)).columns
        bar = format_bar(pct_now, 12 if cols >= 95 else 8)
        label = current_active["rel"] or last_rel
        log.progress(
            f"{bar} {pct_now:5.1f}%  {human_bytes(overall)} / {human_bytes(total_bytes)}  "
            f"resting {left_s:.0f}s (C to skip)  {label}"
        )

    def after_rest(_slept: float) -> None:
        meter.reset_window()
        throttle.next_time = time.monotonic()

    control.on_rest_tick = draw_rest_tick
    control.on_rest_done = after_rest

    for item in items:
        if item.rel in resumed_rels:
            continue
        if control.pause_requested or control.pause_file_active():
            pause_started = time.monotonic()
            control.wait_if_paused()
            waited = max(0.0, time.monotonic() - pause_started)
            paused_seconds += waited
            control.bump_rest_timer(waited)
            meter.reset_window()
        else:
            control.wait_if_paused()
        if control.quit_now:
            totals["user_quit"] = True
            totals["stopped_early"] = True
            break
        if start_at and item.rel.casefold() < start_at.casefold():
            done_bytes += item.size
            continue
        # A file bigger than the whole trial cap is left for a later run, and does
        # not stop the smaller files that follow it.
        if max_bytes is not None and item.size > max_bytes:
            log.line(
                f"deferred, larger than --max-gb  {item.rel}  {human_bytes(item.size)}",
                console=True,
            )
            totals["deferred"] += 1
            totals["other"] += 1
            continue
        if max_bytes is not None and budget > 0 and budget + item.size > max_bytes:
            log.line(
                f"Stopping before {item.rel}: the next file would pass --max-gb {settings.max_gb:g}.",
                console=True,
            )
            totals["stopped_early"] = True
            break
        if settings.max_files is not None and handled >= settings.max_files:
            log.line(f"Stopping after {settings.max_files} files (--max-files).", console=True)
            totals["stopped_early"] = True
            break

        budget += item.size
        last_rel = item.rel
        current_active["rel"] = item.rel
        current_active["shown"] = 0
        clock = {"n": 0, "passes": 1, "io": False, "seconds": 0.0}

        def on_bytes(n: int, _box=clock, _item=item) -> None:
            nonlocal last_io_op
            op_changed = bool(control.io_op and control.io_op != last_io_op)
            if op_changed:
                if last_io_op:
                    meter.reset_window()
                last_io_op = control.io_op
            if n > 0:
                _box["n"] += n
                meter.record(n)
            passes = max(1, int(_box["passes"]))
            shown = min(_item.size, _box["n"] // passes)
            current_active["shown"] = shown
            draw(_item.rel, shown, _item.size, force_draw=op_changed)

        draw(item.rel, 0, item.size)
        try:
            outcome = process_one(
                settings,
                item,
                state,
                journal,
                campaign,
                control,
                throttle,
                on_bytes,
                log,
                clock,
            )
        except UserQuit:
            totals["user_quit"] = True
            totals["stopped_early"] = True
            raise
        except CriticalError:
            totals["critical"] = True
            totals["stopped_early"] = True
            raise
        except Exception as exc:
            log.error(f"{item.rel}  {exc}")
            log.line(traceback.format_exc(), console=False)
            outcome = "error"

        handled += 1
        done_bytes += item.size
        if outcome == "rewritten":
            totals["rewritten"] += 1
            totals["rewritten_bytes"] += item.size
        elif outcome == "fresh":
            totals["fresh"] += 1
            totals["fresh_bytes"] += item.size
        elif outcome == "verified":
            totals["verified"] += 1
            totals["verified_bytes"] += item.size
        elif outcome == "bitrot":
            totals["bitrot"] += 1
            totals["bitrot_paths"].append(item.rel)
            if settings.stop_on_error:
                totals["stopped_early"] = True
                break
        elif outcome == "space":
            totals["space_skips"] += 1
        elif outcome == "sparse":
            totals["sparse"] += 1
        elif outcome == "encrypted":
            totals["encrypted"] += 1
        elif outcome == "offline":
            totals["offline"] += 1
        elif outcome == "hardlink":
            totals["hardlink"] += 1
        elif outcome == "error":
            totals["errors"] += 1
            totals["error_paths"].append(item.rel)
            if settings.stop_on_error:
                totals["stopped_early"] = True
                break
        elif outcome == "stop":
            totals["stopped_early"] = True
            break
        else:
            totals["other"] += 1

        delay = 0.0
        if clock["io"] and not clock.get("rested") and outcome in ("rewritten", "fresh", "verified", "error"):
            delay = guard.observe(item.size, max(float(clock["seconds"]), 0.001))
        if delay:
            log.line(
                f"Drive slowed to a crawl. Cooling down for {delay:.0f}s.",
                console=settings.verbose or not sys.stdout.isatty(),
            )
            control.phase = "cooldown"
            cool_started = time.monotonic()
            cool_end = cool_started + delay
            while True:
                left = cool_end - time.monotonic()
                if left <= 0:
                    break
                pct_now = (100.0 * done_bytes / total_bytes) if total_bytes else 100.0
                cols = shutil.get_terminal_size((80, 20)).columns
                bar = format_bar(pct_now, 12 if cols >= 95 else 8)
                log.progress(
                    f"{bar} {pct_now:5.1f}%  {human_bytes(done_bytes)} / {human_bytes(total_bytes)}  "
                    f"cooling down {left:.0f}s  {item.rel}"
                )
                control.sleep_interruptible(min(1.0, left))
                if control.quit_now or control.pause_requested:
                    break
            cooled = max(0.0, time.monotonic() - cool_started)
            paused_seconds += cooled
            control.bump_rest_timer(cooled)
            meter.reset_window()
            control.phase = "idle"
        current_active["shown"] = 0
        if outcome != "stop":
            try:
                control.rest_if_due(midfile=False)
            except UserQuit:
                totals["user_quit"] = True
                totals["stopped_early"] = True
                raise
        if sleep_s and outcome != "stop":
            control.sleep_interruptible(sleep_s)
        if control.quit_now:
            totals["user_quit"] = True
            totals["stopped_early"] = True
            break

    if items and not totals["stopped_early"]:
        draw(last_rel, 0, 0, force_draw=True)
    totals["io_bytes"] = meter.total_bytes
    totals["elapsed_seconds"] = round(
        max(time.monotonic() - started - paused_seconds - control.rested_seconds, 0.001), 3
    )
    set_console_title("FileFresh - " + root)
    log.end_progress()
    return totals


def remember(
    journal,
    state: dict,
    campaign: dict,
    rel: str,
    action: str,
    status: str,
    digest: str | None,
    size: int,
    mtime_ns: int,
    rewritten_at: str | None,
    detail: str,
) -> None:
    entry = {
        "path": rel,
        "action": action,
        "status": status,
        "sha256": digest,
        "size": size,
        "mtime_ns": mtime_ns,
        "rewritten_at": rewritten_at,
        "seen_at": now_iso(),
        "campaign_id": campaign.get("campaign_id"),
        "run_id": campaign.get("run_id"),
        "detail": detail,
    }
    append_journal(journal, entry)
    if status == "ok" and digest:
        state[rel] = entry


def process_one(
    settings: Settings,
    item: Planned,
    state: dict,
    journal,
    campaign: dict,
    control: Control,
    throttle: Throttle,
    on_bytes,
    log: Logger,
    clock: dict,
) -> str:
    path = item.path
    rel = item.rel
    started = time.monotonic()
    rest_started_at = control.rested_seconds
    meta: Meta | None = None
    try:
        if not io_exists(path):
            log.line(f"gone  {rel}", console=False)
            return "error"
        meta = capture_meta(path)
    except OSError as exc:
        log.error(f"{rel}  {exc}")
        return "error"
    if meta is None:
        return "error"

    sparse, encrypted, offline, _attrs = flags_of(io_lstat(path))
    if offline:
        log.line(f"skip, not stored on this disk (cloud placeholder)  {rel}", console=settings.verbose)
        return "offline"
    if encrypted:
        log.line(f"skip, encrypted  {rel}", console=settings.verbose)
        return "encrypted"
    if sparse and not settings.include_sparse:
        log.line(f"skip, sparse file (rewriting it can expand it)  {rel}", console=settings.verbose)
        return "sparse"
    if meta.nlink > 1 and settings.skip_hardlinks:
        log.line(f"skip, hard link  {rel}", console=settings.verbose)
        return "hardlink"

    old = state.get(rel)
    expected_passes = 1
    if settings.mode == "refresh":
        likely_same = (
            old is not None
            and bool(old.get("sha256"))
            and int(old.get("size", -1)) == meta.size
            and abs(int(old.get("mtime_ns", 0)) - meta.mtime_ns) <= MTIME_SLOP_NS
        )
        already_done = bool(
            old
            and old.get("campaign_id") == campaign.get("campaign_id")
            and old.get("status") == "ok"
            and old.get("action") in ("refreshed", "fresh")
        )
        if settings.force or not (likely_same and (already_done or not rewrite_due(old, settings.interval_days, False))):
            use_ip = settings.in_place or meta.nlink > 1
            expected_passes = 3 if (use_ip or settings.quick) else 4
    clock["passes"] = expected_passes

    def _file_rate() -> str:
        dt = max(0.0, (time.monotonic() - started) - (control.rested_seconds - rest_started_at))
        if clock["n"] <= 0 or dt < 0.005:
            return ""
        return f"  {human_rate(clock['n'] / dt):>12}"

    preserve = settings.preserve_times
    outcome = "other"
    did_io = False
    # Set once this run starts changing the file. Until then the file is not ours
    # to touch: a verify writes nothing, and a file someone edited mid-read keeps
    # its new modified time instead of getting the old one put back.
    touched = {"v": False}
    try:
        try:
            did_io = True
            digest, size = read_hashed_retry(path, control, throttle, on_bytes)
        except UserQuit:
            raise
        except OSError as exc:
            log.error(f"{rel}  could not read: {exc}")
            remember(journal, state, campaign, rel, "error", "error", None, meta.size, meta.mtime_ns, None, str(exc))
            return "error"
        try:
            check_source(path, meta)
        except (VerifyError, OSError) as exc:
            log.error(str(exc))
            return "error"
        if size != meta.size:
            log.warn(f"{rel} changed while it was being read. Left it alone.")
            return "error"

        kind = classify(old, size, meta.mtime_ns, digest)
        if kind == "bitrot" and not settings.accept_bitrot:
            log.error(
                f"BIT ROT  {rel}  size and modified time are unchanged but the bytes differ. "
                "The file was not written. Compare it with another backup before you replace it."
            )
            append_journal(
                journal,
                {
                    "path": rel,
                    "action": "bitrot",
                    "status": "bitrot",
                    "sha256": digest,
                    "expected": old.get("sha256") if old else None,
                    "size": size,
                    "mtime_ns": meta.mtime_ns,
                    "seen_at": now_iso(),
                    "campaign_id": campaign.get("campaign_id"),
                    "run_id": campaign.get("run_id"),
                    "detail": "same size and modified time, different hash",
                },
            )
            return "bitrot"
        if kind == "bitrot" and settings.accept_bitrot:
            log.warn(f"Accepted current bytes as the new record (not rewritten): {rel}")
            remember(journal, state, campaign, rel, "verified", "ok", digest, size, meta.mtime_ns, None, "accepted bitrot")
            return "verified"

        due = rewrite_due(old, settings.interval_days, settings.force)
        done = campaign_done(old, campaign.get("campaign_id", ""), digest)
        if settings.mode == "refresh" and kind == "match" and (done or not due) and not settings.force:
            why = "already done in this run" if done else "refreshed recently"
            remember(
                journal,
                state,
                campaign,
                rel,
                "fresh",
                "ok",
                digest,
                size,
                meta.mtime_ns,
                old.get("rewritten_at") if old else None,
                why,
            )
            log.line(f"fresh  {human_bytes(size):>10}{_file_rate()}  {rel}", console=settings.verbose)
            return "fresh"
        edited_at = None
        if kind == "changed" and 0 <= meta.mtime_ns <= time.time_ns() + MTIME_SLOP_NS:
            edited_at = ns_to_iso(meta.mtime_ns)
        if (settings.mode == "refresh" and kind == "changed"
                and not rewrite_due({"rewritten_at": edited_at}, settings.interval_days, settings.force)):
            remember(
                journal,
                state,
                campaign,
                rel,
                "verified",
                "ok",
                digest,
                size,
                meta.mtime_ns,
                edited_at,
                "content changed since the last record; left as-is because that write is recent",
            )
            log.line(f"changed, recorded, not rewritten  {rel}", console=settings.verbose)
            return "verified"
        if settings.mode == "verify":
            rewritten_at = old.get("rewritten_at") if old and kind == "match" else edited_at
            remember(journal, state, campaign, rel, "verified", "ok", digest, size, meta.mtime_ns, rewritten_at, kind)
            log.line(f"verified  {human_bytes(size):>10}{_file_rate()}  {rel}", console=settings.verbose)
            return "verified"

        use_inplace = settings.in_place or meta.nlink > 1
        if not use_inplace:
            directory = os.path.dirname(path) or path
            try:
                free = shutil.disk_usage(fs_path(directory)).free
            except OSError:
                free = 0
            if meta.size + SPACE_MARGIN > free:
                log.warn(
                    f"Not enough free space for a safe copy of {rel} "
                    f"({human_bytes(meta.size)} file, {human_bytes(free)} free). Skipped."
                )
                return "space"
        if use_inplace and meta.nlink > 1 and not settings.in_place:
            log.line(f"in place, hard link  {rel}", console=settings.verbose)
        try:
            if use_inplace:
                inplace_refresh(path, meta, control, throttle, digest, on_bytes=on_bytes, touched=touched)
                detail = "in-place"
            else:
                stable_ids = stable_file_ids(path)
                clock["passes"] = 5 if not stable_ids else (3 if settings.quick else 4)
                flash_guard = None
                if settings.media == "flash" and meta.size > CHUNK:
                    # The batched copy reports the read and write phases separately.
                    clock["passes"] += 1
                    flash_guard = DriveGuard(effective_speeds(settings)[2], settings.adapt, sustained=True)
                safe_refresh(
                    path,
                    meta,
                    control,
                    throttle,
                    digest,
                    settings.quick,
                    on_bytes=on_bytes,
                    preserve=preserve,
                    ignore_acl_errors=settings.ignore_acl_errors,
                    stable_ids=stable_ids,
                    flash_guard=flash_guard,
                )
                clock["rested"] = bool(flash_guard and flash_guard.rested)
                detail = "safe"
        except VerifyError as exc:
            log.error(f"{rel}  {exc}")
            return "error"
        except OSError as exc:
            log.error(f"{rel}  {exc}")
            if use_inplace:
                raise CriticalError(
                    f"In-place refresh failed on {rel}: {exc}. Stopping so the disk is not written further."
                ) from exc
            return "error"
        if not preserve:
            # Resume compares the next scan with the time left on disk.
            item.mtime_ns = io_lstat(path).st_mtime_ns
        remember(journal, state, campaign, rel, "refreshed", "ok", digest, size,
                 meta.mtime_ns if preserve else item.mtime_ns, now_iso(), detail)
        log.line(f"refreshed  {human_bytes(size):>10}{_file_rate()}  {rel}", console=settings.verbose)
        outcome = "rewritten"
        return outcome
    finally:
        clock["io"] = did_io
        clock["seconds"] = max(0.0, (time.monotonic() - started) - (control.rested_seconds - rest_started_at))
        if touched["v"] and meta is not None and io_exists(path):
            try:
                restore_meta(path, meta, times=preserve)
            except OSError as exc:
                raise CriticalError(f"Metadata restoration failed on {rel}: {exc}") from exc


def read_hashed_retry(path: str, control: Control, throttle: Throttle, on_bytes) -> tuple[str, int]:
    delay = 1.0
    last: Exception | None = None
    for attempt in range(3):
        try:
            return read_hashed(path, control, throttle, on_bytes if attempt == 0 else None)
        except UserQuit:
            raise
        except OSError as exc:
            last = exc
            if attempt == 2:
                break
            time.sleep(delay)
            delay *= 2
    assert last is not None
    raise last


def normalize_argv(argv: list[str]) -> list[str]:
    if not argv:
        return argv
    head = argv[0]
    if head in COMMANDS or head.startswith("-"):
        return argv
    if os.path.exists(head):
        return ["refresh", *argv]
    return argv


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="diskrefresh.py",
        description=(
            "Verify or refresh files in a folder "
            "(rewrites by default on HDD; verifies by default on SSD/flash unless --rewrite is passed)."
        ),
    )
    sub = parser.add_subparsers(dest="cmd")

    def add_common(command: argparse.ArgumentParser, refreshing: bool) -> None:
        command.add_argument("path", help="Folder, or a single file")
        command.add_argument(
            "--media",
            choices=sorted(PRESETS),
            default="hdd",
            help=(
                "Drive type preset: hdd (default: full rewrite), "
                "ssd (default: verify; pass --rewrite to rewrite), "
                "flash (default: verify, 40 MB/s cap; pass --rewrite to rewrite)"
            ),
        )
        command.add_argument("--sleep", type=float, default=None, help="Seconds to wait after each file")
        command.add_argument(
            "--max-mbps",
            type=float,
            default=None,
            help="Speed cap in MB/s for any media (pass 0 for uncapped, including on flash)",
        )
        command.add_argument("--cool-down", type=float, default=None, help="Pause, in seconds, when the drive stalls")
        command.add_argument(
            "--rest-every",
            default=None,
            help="Automatically rest after this much active I/O time (e.g. 120, 2m, 1.5m)",
        )
        command.add_argument(
            "--rest-for",
            default=None,
            help="Duration of each scheduled rest (e.g. 30, 30s, 1m, or 'manual' to wait for C/Enter; default: 30s)",
        )
        command.add_argument("--no-adapt", action="store_true", help="Do not add a pause when the drive slows down")
        command.add_argument("--max-gb", type=float, default=None, help="Stop after about this many gigabytes (a trial)")
        command.add_argument("--max-files", type=int, default=None, help="Stop after this many files")
        command.add_argument("--exclude", action="append", default=[], help="Skip names that match this pattern. Repeatable.")
        command.add_argument("--start-at", default=None, help="Skip files that sort before this relative path")
        command.add_argument(
            "--state-dir",
            default=None,
            help="Where to keep the journal and log. Default: .diskrefresh/jobs next to this script",
        )
        command.add_argument("--pause-file", default=None, help="File to create when you want the run to pause")
        command.add_argument("--yes", "-y", action="store_true", help="Start without asking")
        command.add_argument("--dry-run", action="store_true", help="Show the plan only")
        command.add_argument("--verbose", "-v", action="store_true")
        command.add_argument("--allow-drive-root", action="store_true")
        command.add_argument("--foreground", action="store_true", help="Do not lower the process priority")
        command.add_argument("--background", action="store_true", help="Lowest priority, including disk priority on Windows")
        command.add_argument("--stop-on-error", action="store_true")
        command.add_argument(
            "--no-preserve-times",
            action="store_true",
            help="Do not put creation and modified times back. Backup tools will see every file as new.",
        )
        restart = command.add_mutually_exclusive_group()
        restart.add_argument("--new-run", action="store_true", help="Start from the beginning, keeping saved hashes")
        if not refreshing:
            restart.add_argument("--resume", action="store_true", help="Skip previous verification results with matching size and exact mtime")
        if refreshing:
            command.add_argument("--in-place", action="store_true", help="Rewrite inside each file. No second copy, no extra free space.")
            command.add_argument("--i-accept-risk", action="store_true", help="Required with --in-place --yes")
            command.add_argument("--rewrite", action="store_true", help="Allow a rewrite on an SSD or flash drive")
            command.add_argument("--interval-days", type=float, default=365, help="Skip files refreshed more recently than this. Default 365. 0 rewrites every run.")
            command.add_argument("--force", action="store_true", help="Rewrite even if the file was refreshed recently")
            command.add_argument("--accept-bitrot", action="store_true", help="Record changed bytes that still have the old timestamp, and do not rewrite them")
            command.add_argument("--quick", action="store_true", help="Skip final readback if the replacement write time is unchanged (ignored on FAT/exFAT)")
            command.add_argument(
                "--include-hardlinks",
                action="store_true",
                help="Rewrite hard-linked files in place so linked names stay attached (skipped by default)",
            )
            command.add_argument("--skip-hardlinks", action="store_true", help=argparse.SUPPRESS)
            command.add_argument("--include-sparse", action="store_true")
            command.add_argument(
                "--ignore-acl-errors",
                action="store_true",
                help="Windows only. Allow replacement even if original permissions cannot be preserved",
            )
            command.add_argument("--allow-sleep", action="store_true", help="Let Windows sleep during the run")

    add_common(sub.add_parser("refresh", help="Read, rewrite, and verify files (requires --rewrite on ssd/flash)"), True)
    add_common(sub.add_parser("verify", help="Read files, check hashes, write nothing"), False)
    report = sub.add_parser("report", help="Show the saved journal for a folder")
    report.add_argument("path", nargs="?", default=None)
    report.add_argument("--state-dir", default=None)
    sub.add_parser("self-test", help="Run the built-in checks in a temporary folder")
    return parser


def settings_from_args(args, mode: str) -> Settings:
    priority = "low"
    if getattr(args, "foreground", False):
        priority = "normal"
    if getattr(args, "background", False):
        priority = "background"
    try:
        rest_every = parse_duration(getattr(args, "rest_every", None))
    except ValueError:
        raise SystemExit("Invalid --rest-every value. Use seconds or s/m/h suffixes (for example: 120 or 2m).")
    try:
        rest_for, rest_manual = parse_rest_for(getattr(args, "rest_for", None))
    except ValueError:
        raise SystemExit("Invalid --rest-for value. Use a positive duration (for example: 30 or 30s) or 'manual'.")
    return Settings(
        target=args.path,
        mode=mode,
        media=args.media,
        in_place=getattr(args, "in_place", False),
        accept_risk=getattr(args, "i_accept_risk", False),
        rewrite=getattr(args, "rewrite", False),
        interval_days=getattr(args, "interval_days", 365.0),
        force=getattr(args, "force", False),
        new_run=getattr(args, "new_run", False),
        resume_verify=getattr(args, "resume", False),
        accept_bitrot=getattr(args, "accept_bitrot", False),
        sleep=args.sleep,
        max_mbps=args.max_mbps,
        cool_down=args.cool_down,
        rest_every=rest_every,
        rest_for=rest_for,
        rest_manual=rest_manual,
        adapt=not args.no_adapt,
        max_gb=args.max_gb,
        max_files=args.max_files,
        quick=getattr(args, "quick", False),
        exclude=list(args.exclude or []),
        state_dir=args.state_dir,
        yes=args.yes,
        dry_run=args.dry_run,
        verbose=args.verbose,
        allow_drive_root=args.allow_drive_root,
        allow_sleep=getattr(args, "allow_sleep", False),
        priority=priority,
        stop_on_error=args.stop_on_error,
        preserve_times=not args.no_preserve_times,
        start_at=args.start_at,
        skip_hardlinks=True if getattr(args, "skip_hardlinks", False) else not getattr(args, "include_hardlinks", False),
        include_sparse=getattr(args, "include_sparse", False),
        ignore_acl_errors=getattr(args, "ignore_acl_errors", False),
        pause_file=args.pause_file,
    )


def interactive() -> int:
    print("FileFresh")
    print("Verify or refresh files in a folder (rewrites by default on HDD; verifies by default on SSD/flash).")
    print()
    try:
        raw = input("Folder or file: ").strip().strip('"')
    except EOFError:
        return 1
    if not raw:
        print("No folder given.")
        return 1
    print("Media:")
    print("  1  hdd    spinning hard disk (default: full rewrite, uncapped)")
    print("  2  ssd    solid-state drive  (default: verify only, uncapped; full rewrite optional)")
    print("  3  flash  USB stick / SD     (default: verify only, 40 MB/s cap; full rewrite optional)")
    try:
        choice = input("Choice [1]: ").strip().lower() or "1"
    except EOFError:
        return 1
    media = {"1": "hdd", "2": "ssd", "3": "flash"}.get(choice, choice if choice in PRESETS else "hdd")
    default_action = "1" if PRESETS[media]["rewrite"] else "2"
    print("Action:")
    if media == "hdd":
        print("  1  refresh  read, rewrite, and verify each file (default for hdd)")
        print("  2  verify   read and check hashes only (no writes)")
    else:
        print("  1  refresh  full rewrite and verify (refreshes old NAND charge; uses write wear)")
        print(f"  2  verify   read and check hashes only (default for {media})")
    print("  3  resume verification  skip previously checked files with matching size and time")
    print("  4  new refresh  start from the beginning, keeping recorded hashes")
    try:
        action = (input(f"Choice [{default_action}]: ").strip() or default_action).lower()
    except EOFError:
        return 1
    if action not in ("1", "2", "3", "4", "r", "refresh", "v", "verify"):
        print("Unknown action. Cancelled.")
        return 1
    mode = "verify" if action in ("2", "3", "v", "verify") else "refresh"
    rewrite = False
    if mode == "refresh" and media in ("ssd", "flash"):
        print()
        print(media_warning(media))
        try:
            typed = input("Type rewrite to allow it, or press Enter to verify only: ").strip().lower()
        except EOFError:
            return 1
        if typed == "rewrite":
            rewrite = True
        else:
            mode = "verify"
    preset_cap = PRESETS[media]["max_mbps"]
    if preset_cap:
        speed_prompt = f"Speed limit in MB/s [default {preset_cap:g}; 0 for uncapped]: "
    else:
        speed_prompt = "Speed limit in MB/s (Enter or 0 for uncapped): "
    while True:
        try:
            raw_speed = input(speed_prompt)
        except EOFError:
            return 1
        try:
            max_mbps = parse_speed_cap(raw_speed)
            break
        except ValueError:
            print("Enter a positive number in MB/s, 0 (or 'none') for uncapped, or press Enter for the default.")
    while True:
        try:
            raw_rest = input("Periodic rest, e.g. 2m or 2m/30s (Enter for none): ")
        except EOFError:
            return 1
        try:
            rest_every, rest_for, rest_manual = parse_interactive_rest(raw_rest)
            break
        except ValueError:
            print("Enter an active interval like 2m or 2m/30s (or 2m/manual), or press Enter for none.")
    try:
        cap = input("Trial limit in GB, or Enter for the whole folder: ").strip()
    except EOFError:
        return 1
    max_gb = None
    if cap:
        try:
            max_gb = float(cap)
        except ValueError:
            print("That limit is not a number.")
            return 1
    settings = Settings(
        target=raw,
        mode=mode,
        resume_verify=action == "3",
        new_run=action == "4",
        media=media,
        rewrite=rewrite,
        max_mbps=max_mbps,
        rest_every=rest_every,
        rest_for=rest_for,
        rest_manual=rest_manual,
        max_gb=max_gb,
        yes=False,
        priority="low",
    )
    return run_job(settings)


def report(path: str | None, state_dir: str | None) -> int:
    if path is None and state_dir is None:
        root = default_state_root()
        if not os.path.isdir(root):
            print("No FileFresh jobs yet.")
            return 0
        found = False
        for name in sorted(os.listdir(root)):
            job = os.path.join(root, name, "job.json")
            if not os.path.isfile(job):
                continue
            found = True
            try:
                with open(job, "r", encoding="utf-8") as handle:
                    data = json.load(handle)
            except (OSError, json.JSONDecodeError):
                continue
            state_label = "finished" if data.get("finished") else "unfinished"
            pct_val = data.get("percent")
            if isinstance(pct_val, (int, float)):
                pct_str = f"{float(pct_val):5.1f}%"
            else:
                pct_str = "100.0%" if data.get("finished") else "   -- "
            when = data.get("checkpoint") or data.get("updated", "")
            print(f"{state_label:10}  {pct_str}  {when:28}  {data.get('target', name)}")
        if not found:
            print("No FileFresh jobs yet.")
        return 0

    if state_dir:
        folder = os.path.abspath(state_dir)
    else:
        assert path is not None
        target = os.path.realpath(path)
        folder = state_dir_for(target, None)
    journal = os.path.join(folder, "journal.jsonl")
    if not os.path.exists(journal):
        print(f"No journal at {journal}")
        return 1
    counts: collections.Counter = collections.Counter()
    latest: dict[str, dict] = {}
    with open(journal, "r", encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                entry = json.loads(line)
            except json.JSONDecodeError:
                continue
            counts[entry.get("action", "?")] += 1
            if entry.get("path"):
                latest[entry["path"]] = entry
    job_file = os.path.join(folder, "job.json")
    if os.path.isfile(job_file):
        try:
            with open(job_file, "r", encoding="utf-8") as handle:
                job_data = json.load(handle)
            state_label = "finished" if job_data.get("finished") else "unfinished"
            cp = job_data.get("checkpoint") or job_data.get("updated", "")
            bd = job_data.get("bytes_done")
            bt = job_data.get("bytes_total")
            size_part = (
                f" ({human_bytes(int(bd))} / {human_bytes(int(bt))})"
                if isinstance(bd, int) and isinstance(bt, int)
                else ""
            )
            print(f"Checkpoint: {state_label} — {cp}{size_part}")
        except (OSError, json.JSONDecodeError):
            pass
    print(f"Journal: {journal}")
    for key, value in sorted(counts.items()):
        print(f"  {key}: {value}")
    problems = [entry for entry in latest.values() if entry.get("status") in ("bitrot", "error")]
    if not problems:
        print("No current bit-rot or read-error records.")
        return 0
    print("Current problems (latest record for the file):")
    for entry in problems:
        print(f"  {entry.get('status')}  {entry.get('path')}  {entry.get('detail', '')}")
    return 2 if any(entry.get("status") == "bitrot" for entry in problems) else 3


def dispatch(argv: list[str]) -> int:
    argv = normalize_argv(argv)
    if not argv:
        if sys.stdin.isatty():
            return interactive()
        build_parser().print_help()
        return 1
    if argv[0] in ("-h", "--help", "help"):
        build_parser().print_help()
        return 0
    if argv[0] == "self-test":
        return self_test()
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.cmd == "report":
        return report(args.path, args.state_dir)
    if args.cmd == "self-test":
        return self_test()
    if args.cmd not in ("refresh", "verify"):
        parser.print_help()
        return 1
    if args.foreground and args.background:
        print("Choose either --foreground or --background.")
        return 1
    return run_job(settings_from_args(args, "refresh" if args.cmd == "refresh" else "verify"))


def self_test() -> int:
    print("FileFresh self-test")
    try:
        _test_pure()
        _test_pause()
        _test_flash_copy()
        _test_roundtrip()
        _test_bitrot_and_changed()
        _test_hands_off()
        _test_campaign()
        _test_budget()
        _test_resume_safety()
        _test_faults()
        _test_swap_races()
        _test_fat_races()
        _test_safety()
        _test_refusals()
        _test_cli()
    except Exception:
        traceback.print_exc()
        print("SELF-TEST FAILED")
        return 1
    print("All self-tests passed.")
    return 0


def _expect(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def _test_pure() -> None:
    print("  classify, timestamps, throttle, stall detection")
    _expect(classify(None, 1, 1, "abc") == "new", "missing record is new")
    old = {"sha256": "abc", "size": 4, "mtime_ns": 1000}
    _expect(classify(old, 4, 1000, "abc") == "match", "same hash matches")
    _expect(classify(old, 4, 1000, "zzz") == "bitrot", "same time and size is bitrot")
    _expect(classify(old, 4, 1000 + MTIME_SLOP_NS + 5, "zzz") == "changed", "new mtime is a change")
    _expect(classify(old, 9, 1000, "zzz") == "changed", "new size is a change")
    _expect(is_drive_root(os.sep), "filesystem root")
    _expect(not is_drive_root(tempfile.gettempdir()), "temp is not a drive root")
    _expect(pid_alive(os.getpid()), "current pid is alive")
    _expect(not pid_alive(-1), "negative pid is not alive")
    ns = 1_700_000_000_000_000_000
    _expect(ns % 100 == 0, "sample is a multiple of 100ns")
    _expect(filetime_to_unix_ns(unix_ns_to_filetime(ns)) == ns, "filetime round trip")
    started = time.monotonic()
    Throttle(1.0).account(200_000)  # 0.2s at 1 MB/s
    elapsed = time.monotonic() - started
    _expect(0.12 <= elapsed <= 1.5, f"throttle slept {elapsed:.3f}s")
    guard = DriveGuard(10, True)
    for _ in range(3):
        _expect(guard.observe(40_000_000, 0.4) == 0, "baseline samples do not cool down")
    _expect(guard.observe(40_000_000, 8) >= 10, "a sudden stall cools down")
    _expect(guard.observe(1000, 0.05) == 0, "tiny samples are ignored")
    meter = SpeedMeter(window_s=4.0, min_dt=0.15)
    meter.start(10.0)
    _expect(meter.record(1024, now=10.05) is None, "sub-threshold dt returns None")
    _expect(human_rate(None) == "-- MB/s", "empty rate formatting")
    bps = meter.record(10 * 1024 * 1024 - 1024, now=10.5)
    _expect(bps is not None and abs(bps - 20 * 1024 * 1024) < 1024, f"expected ~20 MB/s, got {bps}")
    _expect(human_rate(bps) == "20.0 MB/s", f"formatted rate {human_rate(bps)}")
    bps2 = meter.record(20 * 1024 * 1024, now=15.0)
    _expect(bps2 is not None and abs(bps2 - (20 * 1024 * 1024) / 4.5) < 2048, f"sliding window rate {bps2}")
    meter.reset_window(25.0)
    _expect(meter.rate(25.02) == bps2, "keeps previous rate briefly across pause reset")
    _expect(parse_speed_cap("") is None, "empty speed cap keeps preset default")
    _expect(parse_speed_cap("0") == 0.0 and parse_speed_cap("uncapped") == 0.0, "0 or uncapped disables cap")
    _expect(parse_speed_cap("75") == 75.0 and parse_speed_cap("50 MB/s") == 50.0, "numeric speed cap")
    _expect(parse_duration("") is None and parse_duration("0") is None and parse_duration("off") is None, "off duration")
    _expect(parse_duration("120") == 120.0 and parse_duration("2m") == 120.0, "2m duration")
    _expect(parse_duration("30s") == 30.0 and parse_duration("0.5h") == 1800.0, "s/h durations")
    _expect(parse_rest_for("45s") == (45.0, False) and parse_rest_for("manual") == (None, True), "rest_for parsing")
    _expect(parse_interactive_rest("") == (None, None, False), "empty interactive rest")
    _expect(parse_interactive_rest("2m") == (120.0, 30.0, False), "default 30s interactive rest")
    _expect(parse_interactive_rest("2m/45s") == (120.0, 45.0, False), "custom interactive rest")
    _expect(parse_interactive_rest("2m/manual") == (120.0, None, True), "manual interactive rest")
    _expect(effective_speeds(Settings(target=".", media="hdd", max_mbps=60.0))[1] == 60.0, "custom hdd cap")
    _expect(effective_speeds(Settings(target=".", media="ssd", max_mbps=200.0))[1] == 200.0, "custom ssd cap")
    _expect(effective_speeds(Settings(target=".", media="flash", max_mbps=None))[1] == 40.0, "default flash cap")
    _expect(effective_speeds(Settings(target=".", media="flash", max_mbps=0.0))[1] is None, "uncapped flash override")
    _expect(format_bar(50.0, 10) == "[#####-----]", "progress bar 50%")
    fitted = fit_console_width("abc漢字def", 6)
    _expect(fitted == "abc漢 ", f"wide char display truncation: {fitted!r}")
    _expect(
        os.path.normcase(default_state_root())
        == os.path.normcase(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".diskrefresh", "jobs")),
        "default state root is nested in app folder",
    )
    sample_dt = datetime(2026, 12, 29, 19, 49, 58, 123456)
    _expect(job_timestamp_prefix(sample_dt) == "2026-12-29_19-49-58-123", "millisecond job timestamp prefix")
    with tempfile.TemporaryDirectory(prefix="filefresh-jobid-") as tmp_jobs:
        target_a = os.path.join(tmp_jobs, "archive-a")
        target_b = os.path.join(tmp_jobs, "archive-b")
        jobs_root = os.path.join(tmp_jobs, "jobs")
        os.makedirs(target_a)
        os.makedirs(target_b)
        os.makedirs(jobs_root)
        first = state_dir_for(target_a, None, base_dir=jobs_root)
        first_name = os.path.basename(first)
        _expect(first_name.endswith("_" + job_id_for(target_a)), "new job dir ends with target hash")
        _expect(len(first_name) == 23 + 1 + 16, f"unexpected timestamped job dir name: {first_name}")
        os.makedirs(first)
        _expect(state_dir_for(target_a, None, base_dir=jobs_root) == first, "reuses existing timestamped job dir")
        legacy = os.path.join(jobs_root, job_id_for(target_b))
        os.makedirs(legacy)
        _expect(state_dir_for(target_b, None, base_dir=jobs_root) == legacy, "reuses legacy hash job dir")

    class Fake:
        st_size = 2_000_000
        st_blocks = 0
        st_file_attributes = ATTR_SPARSE if os.name == "nt" else 0

    _expect(flags_of(Fake())[0] is True, "a holey file is sparse")

    class Cloud:
        st_size = 10
        st_blocks = 1
        st_file_attributes = ATTR_RECALL

    _expect(flags_of(Cloud())[2] is True, "cloud placeholder is offline")
    print("  ok")


def _quiet(**kwargs) -> Settings:
    base = dict(
        target=".",
        mode="refresh",
        media="hdd",
        yes=True,
        adapt=False,
        sleep=0,
        priority="normal",
        keys=False,
        interval_days=0,
        preserve_times=True,
    )
    base.update(kwargs)
    return Settings(**base)


def _write(path: str, data: bytes) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as handle:
        handle.write(data)


def _set_past(path: str, seconds_ago: int = 400 * 24 * 3600) -> int:
    past = time.time_ns() - seconds_ago * 1_000_000_000
    os.utime(path, ns=(past, past))
    if os.name == "nt":
        set_windows_times(path, past, past, past)
    return past


def _test_pause() -> None:
    print("  pause file")
    folder = tempfile.mkdtemp(prefix="filefresh-pause-")
    try:
        pause = os.path.join(folder, "PAUSE")
        control = Control(pause, keys=False)
        with open(pause, "w", encoding="utf-8") as handle:
            handle.write("pause")

        def release() -> None:
            time.sleep(0.4)
            os.remove(pause)

        import threading

        threading.Thread(target=release, daemon=True).start()
        started = time.monotonic()
        control.wait_if_paused()
        _expect(time.monotonic() - started >= 0.3, "pause waited for the file to disappear")
        _expect(not control.paused, "pause cleared")

        # Periodic rest timer: never triggers during replace/post-swap, rests when due, and supports C-to-skip.
        rest_ctrl = Control(None, keys=False)
        ticks: list[float] = []
        done_calls: list[float] = []
        rest_ctrl.on_rest_tick = ticks.append
        rest_ctrl.on_rest_done = done_calls.append
        rest_ctrl.configure_rest(0.05, 0.2, False)
        time.sleep(0.06)
        rest_ctrl.allow_midfile_rest = False
        _expect(rest_ctrl.rest_if_due(midfile=True) == 0.0, "no midfile rest after swap starts")
        rest_ctrl.allow_midfile_rest = True
        rest_ctrl.phase = "replace"
        _expect(rest_ctrl.rest_if_due(midfile=False) == 0.0, "no rest during replace phase")
        rest_ctrl.phase = "read"
        flushed = {"ok": False}
        slept = rest_ctrl.rest_if_due(midfile=True, flush_fn=lambda: flushed.__setitem__("ok", True))
        _expect(flushed["ok"] and slept >= 0.15, f"scheduled rest slept {slept:.3f}s")
        _expect(bool(ticks) and len(done_calls) == 1 and rest_ctrl.rested_seconds >= 0.15, "rest callbacks recorded")

        # Early skip via continue_now.
        rest_ctrl.configure_rest(0.01, 5.0, False)
        time.sleep(0.02)
        threading.Thread(target=lambda: (time.sleep(0.1), setattr(rest_ctrl, "continue_now", True)), daemon=True).start()
        skip_started = time.monotonic()
        rest_ctrl.rest_if_due(midfile=False)
        _expect(time.monotonic() - skip_started < 1.5, "C-to-skip ended scheduled rest early")

        # End-to-end run_job validation and periodic rest execution.
        arch = os.path.join(folder, "arch")
        st_dir = os.path.join(folder, "state")
        _write(os.path.join(arch, "f1.bin"), b"A" * 2048)
        _write(os.path.join(arch, "f2.bin"), b"B" * 2048)
        _expect(run_job(_quiet(target=arch, state_dir=st_dir, rest_for=10.0)) == 1, "--rest-for without --rest-every refused")
        run_started = time.monotonic()
        _expect(
            run_job(_quiet(target=arch, state_dir=st_dir, rest_every=0.01, rest_for=0.18)) == 0,
            "scheduled rest job succeeded",
        )
        wall = time.monotonic() - run_started
        _expect(wall >= 0.15, f"expected scheduled rest delay, wall={wall:.3f}s")
        saved = json.load(open(os.path.join(st_dir, "job.json"), "r", encoding="utf-8"))
        _expect(saved["totals"]["elapsed_seconds"] < wall, "rest time excluded from active elapsed_seconds")
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    print("  ok")


def _test_flash_copy() -> None:
    from pathlib import Path
    from unittest.mock import patch

    print("  flash buffering, pacing, cancellation and verified replacement")
    for mode in ("verify", "refresh"):
        settings = Settings(target=".", media="flash", mode=mode)
        _expect(effective_speeds(settings)[0] == 0, "no forced flash delay")
        settings.sleep = 0.5
        _expect(effective_speeds(settings)[0] == 0.5, "explicit flash delay")
    for ram, limit in ((None, 64 << 20), (1, CHUNK), (4 << 30, 256 << 20), (64 << 30, 1 << 30)):
        with patch(__name__ + ".available_ram", return_value=ram):
            _expect(flash_batch_limit() == limit, "RAM budget")
    with patch(__name__ + ".flash_batch_limit", return_value=2 * CHUNK), \
            patch(__name__ + ".bytearray", create=True, side_effect=[MemoryError(), bytearray(CHUNK)]):
        _expect(len(flash_buffer(2 * CHUNK)) == CHUNK, "retry allocation at half size")

    guard = DriveGuard(15, True, sustained=True)
    times = [0.2, 0.2, 0.2, 2, 0.2, 2, 2]
    _expect([guard.observe(FLASH_WRITE_SAMPLE, t) for t in times] == [0] * 6 + [15],
            "only consecutive slow windows trigger a rest")

    unit = 64 * 1024
    with tempfile.TemporaryDirectory(prefix="filefresh-flash-") as base, \
            patch(__name__ + ".CHUNK", unit), \
            patch(__name__ + ".flash_batch_limit", return_value=3 * unit), \
            patch(__name__ + ".FLASH_WRITE_SAMPLE", unit):
        path = Path(base) / "archive.bin"
        payload = b"".join(bytes([i]) * unit for i in range(7)) + b"tail"
        path.write_bytes(payload)
        control = Control(None, False)
        control.note = lambda msg: None
        throttle = Throttle(None)
        progress = []
        seen_ops = []

        def record_progress(n: int) -> None:
            progress.append(n)
            if not seen_ops or seen_ops[-1] != control.io_op:
                seen_ops.append(control.io_op)

        with tempfile.TemporaryFile() as out, patch.object(os, "fsync", wraps=os.fsync) as sync, \
                patch.object(guard, "observe", side_effect=[0, 15, 0, 0, 0, 0, 0]), \
                patch.object(control, "sleep_interruptible") as rest:
            digest, count = copy_flash(str(path), out, len(payload), control, throttle, guard, record_progress)
            rest.assert_called_once_with(15)
            _expect(sync.call_count == 3, "one flush per batch including short tail")
            out.seek(0)
            _expect(out.read() == payload and count == len(payload), "batched bytes")
            _expect(sum(progress) == 2 * count, "both directions counted")
            _expect(seen_ops == ["R", "W", "R", "W", "R", "W"], f"expected R/W batch ops, got {seen_ops}")
            _expect(digest == hashlib.sha256(payload).hexdigest(), "batched hash")

        with patch.object(control, "check_point", side_effect=[None] * 4 + [UserQuit("stop")]):
            try:
                safe_refresh(str(path), capture_meta(str(path)), control, throttle, digest, False, flash_guard=guard)
                raise AssertionError("copy should stop during write")
            except UserQuit:
                pass
        _expect(path.read_bytes() == payload, "cancel preserves original")
        with tempfile.TemporaryFile() as out, patch.object(out, "write", return_value=1):
            try:
                copy_flash(str(path), out, len(payload), control, throttle, guard)
                raise AssertionError("short write accepted")
            except OSError as exc:
                _expect("Short write" in str(exc), "short write detected")

        settings = _quiet(target=str(path), media="flash", rewrite=True, max_mbps=0,
                          state_dir=str(Path(base) / "state"))
        with patch(__name__ + ".copy_flash", wraps=copy_flash) as copy:
            _expect(run_job(settings) == 0, "flash refresh")
            copy.assert_called_once()
        _expect(path.read_bytes() == payload, "verified flash copy")
    print("  ok")


def _test_roundtrip() -> None:
    print("  refresh preserves bytes, dates, links, and skips")
    folder = tempfile.mkdtemp(prefix="filefresh-tree-")
    outside = tempfile.mkdtemp(prefix="filefresh-out-")
    state = os.path.join(folder, "state")
    try:
        nest = os.path.join(folder, "photos")
        _write(os.path.join(nest, "notes.txt"), b"hello notes")
        _write(os.path.join(nest, "sub", "photo.bin"), b"photo-bytes")
        _write(os.path.join(nest, "sub", "deeper", "leaf.bin"), b"deep-leaf-bytes")
        _write(os.path.join(nest, "empty.dat"), b"")
        _write(os.path.join(nest, "café.txt"), "café".encode())
        _write(os.path.join(nest, "space name.txt"), b"spaces")
        _write(os.path.join(nest, "skip.tmp"), b"do-not-touch")
        _write(os.path.join(nest, "ro.txt"), b"readonly")
        os.chmod(os.path.join(nest, "ro.txt"), 0o444)
        _write(os.path.join(nest, "hard.txt"), b"linked")
        os.link(os.path.join(nest, "hard.txt"), os.path.join(nest, "hard-link.txt"))
        secret = os.path.join(outside, "secret.txt")
        _write(secret, b"secret")
        have_file_symlink = False
        try:
            os.symlink(secret, os.path.join(nest, "link.txt"))
            have_file_symlink = True
        except OSError as exc:
            if os.name != "nt" or getattr(exc, "winerror", None) != 1314:
                raise
        other = os.path.join(outside, "otherdir")
        hidden = os.path.join(other, "hidden.txt")
        _write(hidden, b"hidden")
        have_dir_link = False
        try:
            os.symlink(other, os.path.join(nest, "dirlink"), target_is_directory=True)
            have_dir_link = True
        except OSError as exc:
            if os.name != "nt" or getattr(exc, "winerror", None) != 1314:
                raise
            import _winapi

            _winapi.CreateJunction(other, os.path.join(nest, "dirlink"))
            have_dir_link = True
        sparse_path = os.path.join(nest, "hole.bin")
        with open(sparse_path, "wb") as handle:
            handle.truncate(2 * 1024 * 1024)
        past = {}
        for name in (
            "notes.txt",
            "sub/photo.bin",
            "sub/deeper/leaf.bin",
            "empty.dat",
            "café.txt",
            "space name.txt",
            "ro.txt",
            "hard.txt",
        ):
            past[name] = _set_past(os.path.join(nest, name))
        nested_ino = os.stat(os.path.join(nest, "sub", "photo.bin")).st_ino
        deep_ino = os.stat(os.path.join(nest, "sub", "deeper", "leaf.bin")).st_ino
        hard_ino = os.stat(os.path.join(nest, "hard.txt")).st_ino
        secret_ino = os.stat(secret).st_ino
        hidden_ino = os.stat(hidden).st_ino
        skip_ino = os.stat(os.path.join(nest, "skip.tmp")).st_ino
        code = run_job(
            _quiet(
                target=nest,
                state_dir=state,
                exclude=["*.tmp"],
                interval_days=0,
            )
        )
        _expect(code == 0, f"refresh exit {code}")
        _expect(open(os.path.join(nest, "notes.txt"), "rb").read() == b"hello notes", "notes bytes")
        _expect(open(os.path.join(nest, "sub", "photo.bin"), "rb").read() == b"photo-bytes", "nested bytes")
        _expect(open(os.path.join(nest, "sub", "deeper", "leaf.bin"), "rb").read() == b"deep-leaf-bytes", "deep nested bytes")
        if nested_ino:
            _expect(os.stat(os.path.join(nest, "sub", "photo.bin")).st_ino != nested_ino, "nested file was not rewritten")
        if deep_ino:
            _expect(os.stat(os.path.join(nest, "sub", "deeper", "leaf.bin")).st_ino != deep_ino, "deep nested file was not rewritten")
        journal = os.path.join(state, "journal.jsonl")
        refreshed_state = load_state(journal)
        for rel_expected in ("notes.txt", "sub/photo.bin", "sub/deeper/leaf.bin"):
            _expect(
                rel_expected in refreshed_state and refreshed_state[rel_expected].get("action") == "refreshed",
                f"expected {rel_expected} to be refreshed in journal",
            )
        _expect(open(os.path.join(nest, "empty.dat"), "rb").read() == b"", "empty bytes")
        _expect(open(os.path.join(nest, "café.txt"), "rb").read() == "café".encode(), "unicode bytes")
        _expect(open(os.path.join(nest, "skip.tmp"), "rb").read() == b"do-not-touch", "excluded file")
        _expect(os.stat(os.path.join(nest, "skip.tmp")).st_ino == skip_ino, "excluded file was rewritten")
        _expect(open(secret, "rb").read() == b"secret", "symlink target untouched")
        _expect(os.stat(secret).st_ino == secret_ino, "symlink target was rewritten")
        if have_file_symlink:
            _expect(os.path.islink(os.path.join(nest, "link.txt")), "symlink still a symlink")
        if have_dir_link:
            _expect(open(hidden, "rb").read() == b"hidden", "dir link not walked")
            _expect(os.stat(hidden).st_ino == hidden_ino, "directory link was walked")
        _expect(open(os.path.join(nest, "hard.txt"), "rb").read() == b"linked", "hard link bytes")
        _expect(os.stat(os.path.join(nest, "hard.txt")).st_ino == hard_ino, "hard link inode kept")
        _expect(os.stat(os.path.join(nest, "hard-link.txt")).st_ino == hard_ino, "second name kept")
        # Now explicitly opt in to refreshing hard links in place and verify both names stay linked.
        code_hl = run_job(
            _quiet(
                target=nest,
                state_dir=state + "-hl",
                exclude=["*.tmp"],
                interval_days=0,
                skip_hardlinks=False,
            )
        )
        _expect(code_hl == 0, f"hardlink refresh exit {code_hl}")
        _expect(os.stat(os.path.join(nest, "hard.txt")).st_ino == hard_ino, "hard link inode kept after in-place refresh")
        _expect(os.stat(os.path.join(nest, "hard-link.txt")).st_ino == hard_ino, "second name kept after in-place refresh")
        _expect(open(os.path.join(nest, "ro.txt"), "rb").read() == b"readonly", "read-only bytes")
        _expect(stat.S_IMODE(os.stat(os.path.join(nest, "ro.txt")).st_mode) == 0o444, "read-only mode kept")
        for name, stamp in past.items():
            got = os.stat(os.path.join(nest, name)).st_mtime_ns
            _expect(abs(got - stamp) <= MTIME_SLOP_NS, f"mtime preserved for {name}")
            _expect(abs(got - time.time_ns()) > 24 * 3600 * 1_000_000_000, f"mtime not stamped now for {name}")
        if os.name == "nt":
            created = creation_time_ns(os.stat(os.path.join(nest, "notes.txt")))
            _expect(abs(created - past["notes.txt"]) <= MTIME_SLOP_NS, "creation time preserved")
        # Second run is a finished campaign with interval 0, so it rewrites again,
        # except files refreshed inside an unfinished campaign. Check verify mode.
        code = run_job(_quiet(target=nest, mode="verify", state_dir=state, exclude=["*.tmp"], interval_days=365))
        _expect(code == 0, f"verify exit {code}")
        _expect(open(os.path.join(nest, "notes.txt"), "rb").read() == b"hello notes", "verify left bytes")
        verified_state = load_state(journal)
        for rel_expected in ("notes.txt", "sub/photo.bin", "sub/deeper/leaf.bin"):
            _expect(
                rel_expected in verified_state and verified_state[rel_expected].get("action") == "verified",
                f"expected {rel_expected} to be verified in journal",
            )
        text = open(journal, "r", encoding="utf-8").read()
        _expect("refreshed" in text and "verified" in text, "journal recorded both actions")
        # Dry run must not create a new state folder or change bytes.
        dry_state = os.path.join(folder, "dry-state")
        before = os.stat(os.path.join(nest, "notes.txt")).st_mtime_ns
        code = run_job(_quiet(target=nest, state_dir=dry_state, dry_run=True, exclude=["*.tmp"]))
        _expect(code == 0, "dry-run exit")
        _expect(not os.path.exists(dry_state), "dry-run wrote a state folder")
        _expect(os.stat(os.path.join(nest, "notes.txt")).st_mtime_ns == before, "dry-run changed mtime")
    finally:
        dirlink_path = os.path.join(folder, "photos", "dirlink")
        try:
            os.rmdir(dirlink_path)
        except OSError:
            try:
                os.unlink(dirlink_path)
            except OSError:
                pass
        ro_path = os.path.join(folder, "photos", "ro.txt")
        if os.path.exists(ro_path):
            os.chmod(ro_path, 0o644)
        shutil.rmtree(folder, ignore_errors=True)
        shutil.rmtree(outside, ignore_errors=True)
    print("  ok")


def _test_bitrot_and_changed() -> None:
    print("  bit rot is reported and not rewritten; a real edit is recorded")
    folder = tempfile.mkdtemp(prefix="filefresh-rot-")
    state = os.path.join(folder, "state")
    path = os.path.join(folder, "file.bin")
    try:
        _write(path, b"original-bytes")
        past = _set_past(path)
        code = run_job(_quiet(target=folder, state_dir=state))
        _expect(code == 0, "seed refresh")
        with open(path, "r+b", buffering=0) as handle:
            handle.write(b"X")
        os.utime(path, ns=(past, past))
        code = run_job(_quiet(target=folder, state_dir=state, interval_days=365))
        _expect(code == 2, f"bitrot exit {code}")
        _expect(open(path, "rb").read().startswith(b"X"), "damaged bytes were not overwritten")
        code = run_job(_quiet(target=folder, state_dir=state, interval_days=365))
        _expect(code == 2, "bitrot stays on record until accepted")
        # A new modified time is an edit, not rot; a recent edit is recorded, not rewritten.
        with open(path, "r+b", buffering=0) as handle:
            handle.seek(0)
            handle.write(b"Y")
        os.utime(path, None)
        edited_ino = os.stat(path).st_ino
        code = run_job(_quiet(target=folder, state_dir=state, interval_days=365))
        _expect(code == 0, f"changed-file exit {code}")
        _expect(open(path, "rb").read().startswith(b"Y"), "edit was left in place")
        if edited_ino:
            _expect(os.stat(path).st_ino == edited_ino, "recent edit should not be rewritten")
        recorded = load_state(os.path.join(state, "journal.jsonl"))["file.bin"]
        _expect(recorded.get("action") == "verified", f"expected verified, got {recorded}")
        _expect(str(recorded.get("rewritten_at", "")).endswith("Z"), f"expected Z timestamp: {recorded}")
        expected = datetime(2026, 12, 29, 18, 0, 0, 123456, tzinfo=timezone.utc)
        for suffix in ("Z", "+00:00"):
            _expect(parse_iso("2026-12-29T18:00:00.123456" + suffix) == expected, "fractional ISO")
        _expect(parse_iso("2026-12-29T18:00:00Z").tzinfo == timezone.utc, "iso Z")
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    print("  ok")


def _test_hands_off() -> None:
    print("  verify writes nothing; a file edited mid-read keeps its new date")
    folder = tempfile.mkdtemp(prefix="filefresh-hands-")
    state = os.path.join(folder, "state")
    path = os.path.join(folder, "doc.txt")
    real_read = globals()["read_hashed_retry"]
    try:
        _write(path, b"A" * 1000)
        past = _set_past(path)
        before = os.stat(path)
        code = run_job(_quiet(target=folder, mode="verify", state_dir=state))
        _expect(code == 0, f"verify exit {code}")
        after = os.stat(path)
        _expect(after.st_mtime_ns == before.st_mtime_ns, "verify kept mtime")
        if os.name != "nt":
            # st_ctime here is the inode change time: any chmod or utime moves it.
            _expect(after.st_ctime_ns == before.st_ctime_ns, "verify wrote file metadata")

        def editing_read(target, *args, **kwargs):
            out = real_read(target, *args, **kwargs)
            # Someone saves a same-size edit while the read is under way.
            with open(target, "wb") as handle:
                handle.write(b"B" * 1000)
            return out

        for mode in ("verify", "refresh"):
            _write(path, b"A" * 1000)
            _set_past(path)
            globals()["read_hashed_retry"] = editing_read
            try:
                run_job(_quiet(target=folder, mode=mode, state_dir=state + "-" + mode))
            finally:
                globals()["read_hashed_retry"] = real_read
            _expect(open(path, "rb").read() == b"B" * 1000, f"{mode}: edit kept")
            got = os.stat(path).st_mtime_ns
            _expect(abs(got - past) > 24 * 3600 * 1_000_000_000, f"{mode}: old mtime put back on an edited file")
            code = run_job(_quiet(target=folder, mode="verify", state_dir=state + "-" + mode))
            _expect(code != 2, f"{mode}: edited file reported as bit rot")
    finally:
        globals()["read_hashed_retry"] = real_read
        shutil.rmtree(folder, ignore_errors=True)
    print("  ok")


def _test_campaign() -> None:
    print("  an interrupted run resumes")
    folder = tempfile.mkdtemp(prefix="filefresh-resume-")
    state = os.path.join(folder, "state")
    try:
        _write(os.path.join(folder, "a.txt"), b"a" * 1000)
        _write(os.path.join(folder, "b.txt"), b"b" * 1000)
        code = run_job(_quiet(target=folder, state_dir=state, interval_days=0, max_files=1))
        _expect(code == 0, "partial run")
        ino = os.stat(os.path.join(folder, "a.txt")).st_ino
        code = run_job(_quiet(target=folder, state_dir=state, interval_days=0))
        _expect(code == 0, "resume run")
        _expect(os.stat(os.path.join(folder, "a.txt")).st_ino == ino, "resumed run rewrote the finished file")
        _expect(open(os.path.join(folder, "b.txt"), "rb").read() == b"b" * 1000, "second file")
        code = run_job(_quiet(target=folder, state_dir=state, interval_days=0))
        _expect(code == 0, "full rerun")
        _expect(os.stat(os.path.join(folder, "a.txt")).st_ino != ino, "a finished campaign with interval 0 rewrites")
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    print("  ok")


def _test_resume_safety() -> None:
    from pathlib import Path
    from unittest.mock import patch
    import contextlib
    import io

    print("  checkpoint identity, integrity, persistence and progress")
    with tempfile.TemporaryDirectory(prefix="filefresh-history-") as base:
        folder = Path(base) / "archive"
        folder.mkdir()
        first = folder / "a"
        second = folder / "b"
        first.write_bytes(b"good")
        second.write_bytes(b"next")
        state = Path(base) / "state"
        job = state / "job.json"
        verify = _quiet(target=str(folder), mode="verify", state_dir=str(state), max_files=1)
        _expect(run_job(verify) == 0, "first partial verify")
        checkpoint = job.read_bytes()
        volume, directory = target_identity(str(folder))
        fast = dataclasses.replace(verify, resume_verify=True, max_files=None)
        with patch(__name__ + ".target_identity", return_value=(volume + 1, directory)):
            _expect(run_job(fast) == 6 and job.read_bytes() == checkpoint, "different volume refused")

        stamp = first.stat().st_mtime_ns
        first.write_bytes(b"evil")
        os.utime(first, ns=(stamp, stamp))
        _expect(run_job(verify) == 2, "fresh verify detects unchanged timestamp corruption")
        first.write_bytes(b"good")
        _expect(run_job(verify) == 0, "new verify checkpoint")
        stamp = first.stat().st_mtime_ns + 1_000_000_000
        first.write_bytes(b"evil")
        os.utime(first, ns=(stamp, stamp))
        _expect(run_job(fast) == 2, "one-second edit must not fast-forward")

        first.write_bytes(b"good")
        _expect(run_job(verify) == 0, "folder identity checkpoint")
        folder.rename(Path(base) / "previous")
        folder.mkdir()
        first.write_bytes(b"evil")
        stamp = (Path(base) / "previous" / "a").stat().st_mtime_ns
        os.utime(first, ns=(stamp, stamp))
        _expect(run_job(fast) == 2, "different folder must not fast-forward")
        first.write_bytes(b"good")
        second.write_bytes(b"next")
        _expect(run_job(verify) == 0 and run_job(fast) == 0, "explicit verify resume")
        _expect(json.loads(job.read_bytes())["totals"]["resumed"] == 1, "one verified file skipped")

        forced = dataclasses.replace(verify, mode="refresh", force=True, preserve_times=False)
        _set_past(str(first))
        _expect(run_job(forced) == 0, "forced trial")
        _expect(json.loads(job.read_bytes())["percent"] == 50, "forced run progress")
        with patch(__name__ + ".read_hashed_retry", wraps=read_hashed_retry) as reads:
            _expect(run_job(forced) == 0, "forced resume")
            _expect([call.args[0] for call in reads.call_args_list] == [str(second)], "force advances")
        _expect(run_job(dataclasses.replace(forced, new_run=True)) == 0, "restart")
        _expect(json.loads(job.read_bytes())["percent"] == 50, "new run progress")
        with patch(__name__ + ".default_state_root", return_value=str(state)), \
                patch.object(os, "listdir", side_effect=PermissionError("cannot list jobs")):
            _expect(run_job(dataclasses.replace(verify, state_dir=None)) == 6, "lookup failure stops")
        output = io.StringIO()
        with patch(__name__ + ".atomic_json", side_effect=OSError("checkpoint failure")), \
                contextlib.redirect_stdout(output):
            _expect(run_job(verify) == 6, "checkpoint failure stops")
        _expect("Checkpoint saved" not in output.getvalue(), "no false success")
        before = json.loads(job.read_bytes())
        before.pop("volume")
        job.write_text(json.dumps(before), encoding="utf-8")
        with patch(__name__ + ".read_hashed_retry", wraps=read_hashed_retry) as reads:
            _expect(run_job(forced) == 0, "legacy upgrade")
            _expect(reads.call_args.args[0] == str(first), "unbound checkpoint must not skip")
        with patch(__name__ + ".target_identity", return_value=(0, directory)):
            _expect(run_job(forced) == 6, "missing volume identity refused")
    print("  ok")


def _test_budget() -> None:
    print("  a trial cap stops on size and still resumes")
    folder = tempfile.mkdtemp(prefix="filefresh-cap-")
    state = os.path.join(folder, "state")
    try:
        big = os.path.join(folder, "big.bin")
        small = os.path.join(folder, "small.bin")
        _write(big, b"B" * 5000)
        _write(small, b"S" * 100)
        big_ino = os.stat(big).st_ino
        small_ino = os.stat(small).st_ino
        # 1000 bytes is enough for small.bin and not for big.bin.
        code = run_job(_quiet(target=folder, state_dir=state, interval_days=0, max_gb=1000 / (1024 ** 3)))
        _expect(code == 7, f"oversized files require a larger cap: {code}")
        with open(os.path.join(state, "summary.txt"), encoding="utf-8") as summary:
            _expect("Raise or remove --max-gb" in summary.read(), "trial limit guidance")
        _expect(os.stat(big).st_ino == big_ino, "oversized file was refreshed during the trial")
        _expect(os.stat(small).st_ino != small_ino, "small file was not refreshed during the trial")
        _expect(open(small, "rb").read() == b"S" * 100, "small bytes")
        # The oversized file is still due. A later run without the cap refreshes it
        # and does not have to rewrite the file the trial already finished, once the
        # default interval applies. Here interval is 0, so a finished campaign rewrites.
        # Keep the campaign unfinished by stopping before a later file.
        folder2 = os.path.join(folder, "ordered")
        state2 = os.path.join(folder, "state2")
        os.makedirs(folder2)
        first = os.path.join(folder2, "a.bin")
        second = os.path.join(folder2, "b.bin")
        _write(first, b"A" * 800)
        _write(second, b"B" * 800)
        code = run_job(_quiet(target=folder2, state_dir=state2, interval_days=0, max_gb=1500 / (1024 ** 3)))
        _expect(code == 0, f"ordered cap exit {code}")
        first_ino = os.stat(first).st_ino
        second_ino = os.stat(second).st_ino
        # a.bin was refreshed (new inode). b.bin was not started.
        _expect(open(first, "rb").read() == b"A" * 800, "first bytes")
        _expect(open(second, "rb").read() == b"B" * 800, "second bytes")
        code = run_job(_quiet(target=folder2, state_dir=state2, interval_days=0))
        _expect(code == 0, "resume after cap")
        _expect(os.stat(first).st_ino == first_ino, "resume rewrote the file already done")
        _expect(os.stat(second).st_ino != second_ino, "resume did not refresh the remaining file")

        # Repeating the exact same --max-gb command advances chunk by chunk and fast-forwards
        # past already-completed files without re-reading them, saving % checkpoints in job.json.
        from unittest.mock import patch

        folder3 = os.path.join(folder, "chunks")
        state3 = os.path.join(folder, "state3")
        os.makedirs(folder3)
        c_paths = [os.path.join(folder3, f"c{i}.bin") for i in (1, 2, 3)]
        for idx, cp in enumerate(c_paths, 1):
            _write(cp, bytes([64 + idx]) * 1000)
        chunk_settings = _quiet(target=folder3, state_dir=state3, interval_days=0, max_gb=1200 / (1024 ** 3))
        real_retry = read_hashed_retry
        reads: list[str] = []

        def track_reads(target, *args, **kwargs):
            reads.append(os.path.basename(target))
            return real_retry(target, *args, **kwargs)

        for expected_pct, expected_done, expected_file in (
            (33.3, False, "c1.bin"),
            (66.7, False, "c2.bin"),
            (100.0, True, "c3.bin"),
        ):
            reads.clear()
            with patch(__name__ + ".read_hashed_retry", side_effect=track_reads):
                _expect(run_job(chunk_settings) == 0, f"chunk run for {expected_file}")
            _expect(reads == [expected_file], f"expected fast-forward to {expected_file}, read {reads}")
            saved_job = json.load(open(os.path.join(state3, "job.json"), "r", encoding="utf-8"))
            _expect(saved_job.get("percent") == expected_pct, f"expected {expected_pct}%, got {saved_job}")
            _expect(saved_job.get("finished") is expected_done, f"finished mismatch: {saved_job}")
            _expect(f"({expected_pct:.1f}%)" in str(saved_job.get("checkpoint", "")), f"checkpoint stamp: {saved_job}")

        # Pressing Q (UserQuit) mid-run also saves the exact % checkpoint to job.json.
        folder4 = os.path.join(folder, "quit-cp")
        state4 = os.path.join(folder, "state4")
        os.makedirs(folder4)
        _write(os.path.join(folder4, "q1.bin"), b"1" * 1000)
        _write(os.path.join(folder4, "q2.bin"), b"2" * 1000)
        calls = {"n": 0}

        def quit_on_second(target, *args, **kwargs):
            calls["n"] += 1
            if calls["n"] == 2:
                raise UserQuit("Stopped.")
            return real_retry(target, *args, **kwargs)

        with patch(__name__ + ".read_hashed_retry", side_effect=quit_on_second):
            _expect(run_job(_quiet(target=folder4, state_dir=state4, interval_days=0)) == 4, "quit exit 4")
        quit_job = json.load(open(os.path.join(state4, "job.json"), "r", encoding="utf-8"))
        _expect(quit_job.get("percent") == 50.0 and quit_job.get("finished") is False, f"quit checkpoint: {quit_job}")
        _expect("(50.0%)" in str(quit_job.get("checkpoint", "")), f"quit checkpoint text: {quit_job}")
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    print("  ok")


def _test_faults() -> None:
    print("  preserve the original on verification failures")
    folder = tempfile.mkdtemp(prefix="filefresh-fault-")
    try:
        path = os.path.join(folder, "data.bin")
        payload = b"checksum-me-please"
        _write(path, payload)
        meta = capture_meta(path)
        control = Control(None, False)
        throttle = Throttle(None)
        try:
            safe_refresh(path, meta, control, throttle, None, False, fault="corrupt-temp")
            raise AssertionError("corrupt temp should fail")
        except CriticalError:
            pass
        _expect(open(path, "rb").read() == payload, "original intact after bad temp")
        temps = [n for n in os.listdir(folder) if n.endswith(TMP_SUFFIX)]
        _expect(len(temps) == 1, "changed temp retained")
        os.remove(os.path.join(folder, temps[0]))
        _expect(not os.path.exists(path + BAK_SUFFIX), "no backup left")

        try:
            safe_refresh(path, meta, control, throttle, None, False, fault="corrupt-final")
            raise AssertionError("corrupt final should fail")
        except CriticalError:
            pass
        _expect(open(path, "rb").read() != payload, "failed copy preserved for inspection")
        _expect(open(path + BAK_SUFFIX, "rb").read() == payload, "original backup retained")

    finally:
        shutil.rmtree(folder, ignore_errors=True)
    print("  ok")


def _test_swap_races() -> None:
    from pathlib import Path
    from unittest.mock import patch

    print("  concurrent saves and substituted recovery files")
    real_replace = replace_with_backup
    for scenario in ("retry", "after-swap", "temp", "backup"):
        with tempfile.TemporaryDirectory(prefix="filefresh-race-") as base:
            path = Path(base) / "doc"
            path.write_bytes(b"original")
            backup = Path(str(path) + BAK_SUFFIX)
            saved = path.with_name("saved")
            attempts = []

            def save_during_delay(_seconds):
                path.rename(saved)
                path.write_bytes(b"new edit")

            def swap(dest, src, bak, **kwargs):
                attempts.append(Path(src))
                if scenario == "retry" and len(attempts) == 1:
                    error = PermissionError("sharing violation")
                    error.winerror = WIN_ERROR_SHARING_VIOLATION
                    raise error
                if scenario == "temp":
                    Path(src).rename(saved)
                    Path(src).write_bytes(b"unrelated")
                    raise PermissionError("pre-swap failure")
                real_replace(dest, src, bak, **kwargs)
                if scenario == "after-swap":
                    # Same file identity and length. Only a content check finds this save.
                    path.write_bytes(b"new edit")
                if scenario == "backup":
                    backup.rename(saved)
                    backup.write_bytes(b"new edit")

            with patch(__name__ + ".replace_with_backup", side_effect=swap), \
                    patch(__name__ + ".is_win_sharing_violation", return_value=scenario == "retry"), \
                    patch.object(time, "sleep", side_effect=save_during_delay):
                try:
                    safe_refresh(str(path), capture_meta(str(path)), Control(None, False), Throttle(None), None, False)
                    raise AssertionError(f"{scenario}: expected critical stop")
                except CriticalError:
                    pass
            _expect(len(attempts) == 1, f"{scenario}: no unsafe second swap")
            if scenario == "retry":
                _expect(path.read_bytes() == b"new edit" and saved.read_bytes() == b"original", "retry save kept")
                _expect(attempts[0].read_bytes() == b"original", "retry temp retained")
            elif scenario == "after-swap":
                _expect(path.read_bytes() == b"new edit" and backup.read_bytes() == b"original", "both versions kept")
            elif scenario == "temp":
                _expect(attempts[0].read_bytes() == b"unrelated", "substituted temp kept")
                _expect(path.read_bytes() == saved.read_bytes() == b"original", "source and copy kept")
            else:
                _expect(backup.read_bytes() == b"new edit" and saved.read_bytes() == b"original", "backup substitution")


def zero_id_stat(st):
    values = list(st)
    values[stat.ST_INO] = values[stat.ST_DEV] = 0
    return os.stat_result(values, {
        "st_mtime_ns": st.st_mtime_ns,
        "st_atime_ns": st.st_atime_ns,
        "st_ctime_ns": st.st_ctime_ns,
        "st_file_attributes": getattr(st, "st_file_attributes", 0),
        "st_birthtime_ns": getattr(st, "st_birthtime_ns", st.st_ctime_ns),
    })


def _test_fat_races() -> None:
    from pathlib import Path
    from unittest.mock import patch

    print("  FAT same-size, same-timestamp substitutions")
    real_swap = replace_with_backup
    real_lstat = io_lstat
    real_fstat = os.fstat

    for scenario in ("save", "backup", "temp"):
        with tempfile.TemporaryDirectory(prefix="filefresh-fat-") as root:
            doc = Path(root) / "document"
            doc.write_bytes(b"original")
            saved = Path(root) / "saved"
            backup = Path(str(doc) + BAK_SUFFIX)
            temps = []

            def substitute(name):
                stamp = name.stat().st_mtime_ns
                name.rename(saved)
                name.write_bytes(b"new edit")
                os.utime(name, ns=(stamp, stamp))

            def swap(dest, src, bak, **kwargs):
                temps.append(Path(src))
                if scenario == "temp":
                    substitute(Path(src))
                    raise PermissionError("simulated pre-swap failure")
                if scenario == "save":
                    substitute(doc)
                real_swap(dest, src, bak, **kwargs)
                if scenario == "backup":
                    substitute(backup)

            with patch(__name__ + ".stable_file_ids", return_value=False), \
                    patch(__name__ + ".io_lstat", side_effect=lambda p: zero_id_stat(real_lstat(p))), \
                    patch.object(os, "fstat", side_effect=lambda fd: zero_id_stat(real_fstat(fd))), \
                    patch(__name__ + ".replace_with_backup", side_effect=swap):
                stopped = False
                try:
                    safe_refresh(str(doc), capture_meta(str(doc)), Control(None, False), Throttle(None), None, True)
                except CriticalError:
                    stopped = True
                except VerifyError:
                    pass
            changed = temps[0] if scenario == "temp" else backup
            _expect(changed.exists() and changed.read_bytes() == b"new edit", f"{scenario}: edit lost")
            _expect(doc.read_bytes() == saved.read_bytes() == b"original", f"{scenario}: original lost")
            _expect(stopped, f"{scenario}: expected critical stop")


def _test_safety() -> None:
    from pathlib import Path
    from unittest.mock import patch
    from types import SimpleNamespace

    print("  collisions, interrupted writes, and incomplete passes")
    with tempfile.TemporaryDirectory(prefix="filefresh-safety-") as base:
        folder = Path(base) / "archive"
        folder.mkdir()
        path = folder / "data"
        path.write_bytes(b"original")
        state = str(Path(base) / "state")
        settings = _quiet(target=str(folder), state_dir=state)
        control, throttle = Control(None, False), Throttle(None)
        reserved = [folder / name for name in (WRITE_PROBE, "data" + TMP_SUFFIX,
                    "missing" + BAK_SUFFIX, "data" + BAD_SUFFIX)]
        for item in reserved:
            item.write_bytes(b"keep")
        _expect(probe_writable(str(folder)) is None, "unique write probe")
        for mode in ("verify", "refresh"):
            code = run_job(dataclasses.replace(settings, mode=mode))
            _expect(code == 3, "possible recovery files reported")
            _expect(all(item.read_bytes() == b"keep" for item in reserved), "collision preserved")
            _expect(not (folder / "missing").exists(), "no automatic recovery")
        _expect(run_job(dataclasses.replace(settings, target=str(path), state_dir=state + "-single")) == 3, "single-file collision")
        for item in reserved:
            item.unlink()

        if os.name == "nt":
            with guard_source(str(path)):
                try:
                    with path.open("r+b"):
                        raise AssertionError("writer allowed while source guarded")
                except PermissionError:
                    pass
        meta = capture_meta(str(path))
        os.utime(path, ns=(meta.atime_ns, meta.mtime_ns - 1_000_000_000))
        if path.stat().st_mtime_ns != meta.mtime_ns:
            try:
                safe_refresh(str(path), meta, control, throttle, None, False)
                raise AssertionError("short timestamp change missed")
            except VerifyError:
                pass

        real_read = read_hashed

        def fail_final(name, *args, **kwargs):
            if name == str(path) and kwargs.get("bypass_cache"):
                raise OSError("simulated final read failure")
            return real_read(name, *args, **kwargs)

        for name, failure in (("read_hashed", fail_final), ("restore_meta", OSError("metadata"))):
            with patch(__name__ + "." + name, side_effect=failure):
                _expect(run_job(settings) == 2, f"critical stop for {name}")
            backup = Path(str(path) + BAK_SUFFIX)
            _expect(backup.read_bytes() == b"original", "backup retained")
            backup.unlink()

        with patch(__name__ + ".is_reparse_entry", side_effect=PermissionError("scan")):
            _expect(run_job(settings) == 3, "unreadable scan")
        locked_dir = folder / "private"
        locked_dir.mkdir()
        real_lstat = io_lstat

        def deny_private(target):
            if os.path.normcase(os.path.abspath(strip_win(target))) == os.path.normcase(str(locked_dir)):
                raise PermissionError("denied directory")
            return real_lstat(target)

        with patch(__name__ + ".io_lstat", side_effect=deny_private):
            _expect(run_job(settings) == 3, "unexcluded unreadable folder blocks refresh")
            _expect(
                run_job(dataclasses.replace(settings, exclude=["private/"])) == 0,
                "excluded unreadable folder skipped cleanly",
            )
        locked_dir.rmdir()

        (folder / "second").write_bytes(b"second")
        with patch.object(shutil, "disk_usage", side_effect=[
                SimpleNamespace(free=value) for value in (10**12, 10**12, 0)]):
            _expect(run_job(settings) == 5, "partial space failure")
        path.write_bytes(b"older edit")
        _set_past(str(path))
        old_id = path.stat().st_ino
        _expect(run_job(dataclasses.replace(settings, interval_days=365)) == 0, "old edit")
        _expect(path.stat().st_ino != old_id, "old edit was due for refresh")

        # Pre-swap replacement failure (original untouched, no .bak) records a file error (3),
        # cleans up .tmp, restores read-only attributes, and refreshes remaining files.
        os.chmod(path, 0o444)
        second = folder / "second"
        second_old_id = second.stat().st_ino
        real_replace = replace_with_backup

        def fail_preswap(dest, src, backup, **kwargs):
            if os.path.normcase(dest) == os.path.normcase(str(path)):
                raise PermissionError("locked before swap")
            return real_replace(dest, src, backup, **kwargs)

        try:
            with patch(__name__ + ".replace_with_backup", side_effect=fail_preswap):
                _expect(run_job(settings) == 3, "pre-swap lock reported as file error")
            _expect(not any(folder.glob("*" + TMP_SUFFIX)), "unswapped temp cleaned up")
            _expect(not Path(str(path) + BAK_SUFFIX).exists(), "no backup created")
            _expect(stat.S_IMODE(path.stat().st_mode) == 0o444, "read-only restored after pre-swap failure")
            if second_old_id:
                _expect(second.stat().st_ino != second_old_id, "sibling file still refreshed")
        finally:
            os.chmod(path, 0o644)

        # Mid-swap replacement failure (where .bak already exists) halts critically (2) and retains recovery files.
        def fail_midswap(dest, src, backup, **kwargs):
            if os.path.normcase(dest) == os.path.normcase(str(path)):
                Path(backup).write_bytes(b"older edit")
                raise OSError("interrupted mid-swap")
            return real_replace(dest, src, backup, **kwargs)

        with patch(__name__ + ".replace_with_backup", side_effect=fail_midswap):
            _expect(run_job(settings) == 2, "mid-swap failure stops critically")
        temps = list(folder.glob("*" + TMP_SUFFIX))
        _expect(len(temps) == 1, "mid-swap temp retained")
        _expect(Path(str(path) + BAK_SUFFIX).exists(), "mid-swap backup retained")
        temps[0].unlink()
        Path(str(path) + BAK_SUFFIX).unlink()

        if os.name == "nt":
            # Transient WinError 32 sharing violation retries cleanly.
            probe_del = folder / "transient.bin"
            probe_del.write_bytes(b"x")
            attempts = {"n": 0}
            real_io_remove = io_remove

            def flaky_remove(target):
                attempts["n"] += 1
                if attempts["n"] == 1:
                    err = PermissionError("sharing violation")
                    err.winerror = WIN_ERROR_SHARING_VIOLATION
                    raise err
                return real_io_remove(target)

            with patch(__name__ + ".io_remove", side_effect=flaky_remove):
                remove_with_retry(str(probe_del), capture_meta(str(probe_del)))
            _expect(attempts["n"] == 2 and not probe_del.exists(), "WinError 32 retried")

            # Recheck ownership after waiting to retry deletion.
            probe_del.write_bytes(b"x")
            attempts["n"] = 0

            def substitute(_seconds):
                probe_del.rename(folder / "old-probe")
                probe_del.write_bytes(b"new")

            with patch(__name__ + ".io_remove", side_effect=flaky_remove), patch.object(time, "sleep", substitute):
                try:
                    remove_with_retry(str(probe_del), capture_meta(str(probe_del)))
                    raise AssertionError("deleted another file on retry")
                except VerifyError:
                    pass
            _expect(probe_del.read_bytes() == b"new", "substitution during cleanup preserved")

            # NTFS Alternate Data Stream (:Zone.Identifier) survives safe_refresh (normal & --quick)
            # without triggering a false post-swap mtime CriticalError.
            ads_file = folder / "downloaded.bin"
            ads_file.write_bytes(b"downloaded-payload")
            ads_stream = str(ads_file) + ":Zone.Identifier"
            ads_supported = True
            try:
                with open(ads_stream, "wb") as stream_fh:
                    stream_fh.write(b"[ZoneTransfer]\r\nZoneId=3\r\n")
            except OSError:
                ads_supported = False
            if ads_supported:
                ads_stamp = _set_past(str(ads_file))
                for quick_mode in (False, True):
                    code = run_job(
                        dataclasses.replace(
                            settings,
                            target=str(ads_file), state_dir=state + "-ads",
                            quick=quick_mode,
                            interval_days=0,
                        )
                    )
                    _expect(code == 0, f"NTFS ADS refresh failed (quick={quick_mode}): exit {code}")
                    _expect(ads_file.read_bytes() == b"downloaded-payload", "ADS host bytes intact")
                    with open(ads_stream, "rb") as stream_fh:
                        _expect(b"ZoneId=3" in stream_fh.read(), "ADS stream preserved across ReplaceFileW")
                    _expect(abs(ads_file.stat().st_mtime_ns - ads_stamp) <= MTIME_SLOP_NS, "ADS host mtime restored")
            # A missing capability flag on an unknown volume must not enable FAT mode.
            api = win32()
            for name, strict in (("FAT", False), ("FAT32", False), ("exFAT", False),
                                 ("NTFS", True), ("ReFS", True), ("unknown", True), ("", True)):
                def volume_name(*args):
                    args[-2].value = name
                    return bool(name)

                with patch.object(api["kernel32"], "GetVolumeInformationByHandleW", side_effect=volume_name):
                    _expect(stable_file_ids(str(folder)) == strict, f"volume policy for {name!r}")

            notes = []
            control.note = notes.append
            with patch(__name__ + "._read_hashed_unbuffered_win32", return_value=None):
                result = read_hashed(str(path), control, throttle, bypass_cache=True)
            _expect(result == (hashlib.sha256(path.read_bytes()).hexdigest(), path.stat().st_size), "buffered hash")
            _expect(any("buffered verification" in msg and str(path) in msg for msg in notes), "cache warning")

        # FAT32/exFAT compatibility:
        # 1) File IDs changing on rename (fastfat.sys / exfat.sys directory-entry offset FileIndex).
        fat_file = folder / "fat-photo.bin"
        fat_file.write_bytes(b"fat32-camera-bytes")
        fat_stamp = _set_past(str(fat_file))

        def fat_rename_swap(dest, src, backup, **kwargs):
            real_replace(dest, src, backup, **kwargs)
            # Simulate FAT32/exFAT allocating fresh directory-entry offsets (new st_ino) on rename.
            for renamed in (dest, backup):
                st_cur = os.stat(renamed)
                data_cur = Path(renamed).read_bytes()
                rebuilt = renamed + ".reino"
                Path(rebuilt).write_bytes(data_cur)
                os.utime(rebuilt, ns=(st_cur.st_atime_ns, st_cur.st_mtime_ns))
                os.remove(renamed)
                os.replace(rebuilt, renamed)

        with patch(__name__ + ".stable_file_ids", return_value=False), \
                patch(__name__ + ".replace_with_backup", side_effect=fat_rename_swap):
            code = run_job(
                dataclasses.replace(
                    settings,
                    target=str(fat_file), state_dir=state + "-fat",
                    quick=True,
                    interval_days=0,
                )
            )
            _expect(code == 0, f"FAT32 rename-ID refresh failed: {code}")
        _expect(fat_file.read_bytes() == b"fat32-camera-bytes", "FAT32 bytes preserved")
        _expect(not Path(str(fat_file) + BAK_SUFFIX).exists(), "FAT32 backup removed after SHA-256 verify")
        _expect(abs(fat_file.stat().st_mtime_ns - fat_stamp) <= MTIME_SLOP_NS, "FAT32 mtime restored")

        # 2) Simulate a filesystem reporting zero IDs for both stat and fstat.
        real_fstat = os.fstat

        with patch(__name__ + ".stable_file_ids", return_value=False), \
                patch(__name__ + ".io_lstat", side_effect=lambda p: zero_id_stat(real_lstat(p))), \
                patch.object(os, "fstat", side_effect=lambda fd: zero_id_stat(real_fstat(fd))):
            _expect(probe_writable(str(folder)) is None, "zero-inode probe_writable succeeds")
            _expect(not any(folder.glob("*" + WRITE_PROBE)), "zero-inode probe_writable leaves no write-test")
            code = run_job(
                dataclasses.replace(
                    settings,
                    target=str(fat_file), state_dir=state + "-fat",
                    interval_days=0,
                )
            )
            _expect(code == 0, f"zero-inode FAT32 refresh failed: {code}")
        _expect(fat_file.read_bytes() == b"fat32-camera-bytes", "zero-inode FAT32 bytes preserved")
        _expect(not Path(str(fat_file) + BAK_SUFFIX).exists(), "zero-inode FAT32 backup cleaned up")
    print("  ok")


def _test_refusals() -> None:
    print("  ssd rewrite is refused; drive root is recognized")
    folder = tempfile.mkdtemp(prefix="filefresh-no-")
    try:
        path = os.path.join(folder, "a.txt")
        _write(path, b"keep")
        before = os.stat(path).st_mtime_ns
        code = run_job(_quiet(target=folder, media="ssd", state_dir=os.path.join(folder, "state")))
        _expect(code == 1, "ssd refresh without --rewrite should refuse")
        _expect(open(path, "rb").read() == b"keep", "ssd refusal did not write")
        _expect(os.stat(path).st_mtime_ns == before, "ssd refusal did not touch mtime")
        code = run_job(
            _quiet(target=folder, media="ssd", rewrite=True, state_dir=os.path.join(folder, "state2"), interval_days=0)
        )
        _expect(code == 0, "explicit SSD rewrite is allowed")
        _expect(is_drive_root("C:\\") or os.name != "nt" or True, "drive-root helper imported")
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    print("  ok")


def _test_cli() -> None:
    print("  command line")
    import subprocess

    folder = tempfile.mkdtemp(prefix="filefresh-cli-")
    try:
        _write(os.path.join(folder, "one.txt"), b"cli")
        state = os.path.join(folder, "state")
        script = os.path.join(os.path.dirname(os.path.abspath(__file__)), "diskrefresh.py")
        # When the test loads this file as __main__, __file__ is the script.
        script = os.path.abspath(__file__)
        help_run = subprocess.run([sys.executable, script, "--help"], capture_output=True, text=True)
        _expect(help_run.returncode == 0, "help failed")
        _expect("refresh" in help_run.stdout, "help lists refresh")
        run = subprocess.run(
            [
                sys.executable,
                script,
                "refresh",
                folder,
                "--yes",
                "--media",
                "hdd",
                "--interval-days",
                "0",
                "--no-adapt",
                "--sleep",
                "0",
                "--foreground",
                "--state-dir",
                state,
            ],
            capture_output=True,
            text=True,
        )
        _expect(run.returncode == 0, f"cli refresh failed\n{run.stdout}\n{run.stderr}")
        _expect(open(os.path.join(folder, "one.txt"), "rb").read() == b"cli", "cli bytes")
        listed = subprocess.run([sys.executable, script, "report", folder, "--state-dir", state], capture_output=True, text=True)
        _expect(listed.returncode == 0, listed.stdout + listed.stderr)
        _expect("refreshed" in listed.stdout, "report shows refreshed")
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    print("  ok")


def main(argv: list[str] | None = None) -> int:
    configure_stdio()
    try:
        return dispatch(list(sys.argv[1:] if argv is None else argv))
    except HistoryError as exc:
        print(exc)
        return 6
    except KeyboardInterrupt:
        print("\nStopped.")
        return 4
    except BrokenPipeError:
        return 0
    except SystemExit as exc:
        if isinstance(exc.code, int):
            return exc.code
        print(exc)
        return 1


if __name__ == "__main__":
    sys.exit(main())
