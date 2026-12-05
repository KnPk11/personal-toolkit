"""
Directory Drift Analyser & Pre-Sync Backup Realigner (v1.0)
===========================================================

Unifies folder-level drift analysis and automated file-level backup realignment
into a single pre-sync CLI tool. Run *before* a mirror sync (FreeFileSync,
rsync, rclone, robocopy) to relocate moved or renamed data on your Backup drive
in place rather than deleting and re-copying gigabytes of unchanged files.

Commands:
    advise   Read-only structural report. Fingerprints folders by
             (total_size, file_count) above --min-size-mb and suggests where
             orphaned Backup folders match reorganised Source folders.

    realign  File-level pre-sync realigner (DRY-RUN by default; pass --apply
             to execute moves on disk):
               1. Locks Backup files already aligned at their Source relative
                  path so duplicates elsewhere can never steal them.
               2. Relocates moved files matching (Filename, Size, Modified Time).
               3. Relocates moved-and-renamed files using a fast 128 KB partial
                  hash followed by full MD5 content verification.
               4. Removes empty Backup folders only if absent from Source.

Why Use Alongside Sync Tools (e.g. FreeFileSync / rsync):
    While FreeFileSync includes a native "Use database file to detect changes"
    (sync.ffs_db) tick-box, it only detects moves if that database was already
    created during a prior sync *before* reorganising, and locks move detection
    to FreeFileSync. This tool works retroactively on any existing mirror
    backup and remains completely tool-independent.

Usage:
    python directory_drift_sync.py advise  <source_dir> <backup_dir> [--min-size-mb 100]
    python directory_drift_sync.py realign <source_dir> <backup_dir>            # safe dry-run
    python directory_drift_sync.py realign <source_dir> <backup_dir> --apply    # execute moves
    python directory_drift_sync.py                                              # interactive mode
"""

import argparse
import hashlib
import os
import shutil
import sys
from collections import defaultdict

DEFAULT_MIN_DIR_SIZE_MB = 100.0
FAST_HASH_BYTES = 128 * 1024
IGNORED_FILES = {"thumbs.db", ".ds_store", "desktop.ini", "sync.ffs_db"}


# --- HELPERS ---

def clean_input_path(prompt):
    path = input(prompt).strip().strip('"').strip("'")
    return os.path.normpath(path) if path else ""


def prompt_yes_no(prompt, default=False):
    suffix = "[Y/n]" if default else "[y/N]"
    answer = input(f"{prompt} {suffix}: ").strip().lower()
    if not answer:
        return default
    return answer in {"y", "yes"}


def validate_pair(source_dir, backup_dir):
    source_abs = os.path.abspath(source_dir)
    backup_abs = os.path.abspath(backup_dir)

    if not all([os.path.isdir(source_abs), os.path.isdir(backup_abs)]):
        print("[ERROR] Both Source and Backup paths must be existing directories.")
        return None, None

    if os.path.normcase(source_abs) == os.path.normcase(backup_abs):
        print("[ERROR] Source and Backup directories cannot be the same path.")
        return None, None

    return source_abs, backup_abs


def get_fast_hash(filepath, size):
    """Computes a fast candidate hash from file size + first 128 KB."""
    try:
        with open(filepath, "rb") as f:
            data = f.read(FAST_HASH_BYTES)
        hasher = hashlib.md5()
        hasher.update(f"{size}:".encode("ascii"))
        hasher.update(data)
        return hasher.hexdigest()
    except OSError:
        return None


def get_full_hash(filepath, block_size=65536):
    """Computes full MD5 hash to verify renamed candidates before moving."""
    hasher = hashlib.md5()
    try:
        with open(filepath, "rb") as f:
            for chunk in iter(lambda: f.read(block_size), b""):
                hasher.update(chunk)
        return hasher.hexdigest()
    except OSError:
        return None


# --- COMMAND 1: ADVISE (FOLDER-LEVEL DRIFT REPORT) ---

def get_dir_stats(root_path, min_bytes):
    """Maps (total_size, file_count) -> list of directory metadata dicts."""
    stats_map = defaultdict(list)
    print(f"Scanning: {root_path}...")

    for root, _, files in os.walk(root_path):
        total_size = 0
        file_count = 0
        for f in files:
            if f.lower() in IGNORED_FILES:
                continue
            fp = os.path.join(root, f)
            try:
                total_size += os.path.getsize(fp)
                file_count += 1
            except OSError:
                continue

        if file_count > 0 and total_size >= min_bytes:
            rel_path = os.path.relpath(root, root_path)
            if rel_path == ".":
                continue
            stats_map[(total_size, file_count)].append(
                {
                    "rel_path": rel_path,
                    "full_path": root,
                    "size_gb": total_size / (1024**3),
                    "size_mb": total_size / (1024**2),
                    "file_count": file_count,
                }
            )
    return stats_map


def run_advise(source_root, backup_root, min_size_mb=DEFAULT_MIN_DIR_SIZE_MB):
    source_root, backup_root = validate_pair(source_root, backup_root)
    if not source_root:
        return 1

    min_bytes = int(min_size_mb * (1024**2))
    source_inventory = get_dir_stats(source_root, min_bytes)
    backup_inventory = get_dir_stats(backup_root, min_bytes)

    advice_list = []

    for fingerprint, src_dirs in source_inventory.items():
        for src_dir in src_dirs:
            rel = src_dir["rel_path"]
            if os.path.exists(os.path.join(backup_root, rel)):
                continue

            # Only suggest Backup folders that are themselves orphaned from Source
            for match in backup_inventory.get(fingerprint, []):
                if os.path.exists(os.path.join(source_root, match["rel_path"])):
                    continue
                advice_list.append(
                    {
                        "size_gb": src_dir["size_gb"],
                        "size_mb": src_dir["size_mb"],
                        "files": src_dir["file_count"],
                        "src_rel": rel,
                        "backup_rel": match["rel_path"],
                    }
                )

    advice_list.sort(key=lambda x: x["size_gb"], reverse=True)

    print("\n" + "=" * 64)
    print(" REORGANISATION ADVISORY REPORT (Descending by Size)")
    print("=" * 64)

    if not advice_list:
        print(f"No structural folder drift (>= {min_size_mb:g} MB) detected.")
    else:
        for item in advice_list:
            size_label = (
                f"{item['size_gb']:.2f} GB"
                if item["size_gb"] >= 1.0
                else f"{item['size_mb']:.1f} MB"
            )
            print(f"\n[!] HIGH CONFIDENCE MATCH ({size_label}, {item['files']} files)")
            print(f"    Source path:            {item['src_rel']}")
            print(f"    Orphaned Backup match:  {item['backup_rel']}")
            print("    Suggested Action:       Move/Rename Backup folder to match Source.")

    print("=" * 64)
    return 0


# --- COMMAND 2: REALIGN (FILE-LEVEL PRE-SYNC REORGANISER) ---

def clean_empty_dirs(backup_path, source_path, dry_run=True):
    """Removes empty directories in Backup only if they do not exist in Source."""
    print("\n--- Phase 3: Smart Empty-Folder Cleanup ---")
    count = 0
    for root, dirs, _ in os.walk(backup_path, topdown=False):
        for name in dirs:
            dir_path = os.path.join(root, name)
            try:
                if not os.listdir(dir_path):
                    rel_path = os.path.relpath(dir_path, backup_path)
                    corresponding_source_dir = os.path.join(source_path, rel_path)

                    if not os.path.exists(corresponding_source_dir):
                        prefix = "[DRY-RUN] " if dry_run else ""
                        print(f"{prefix}[CLEANUP] Removing orphaned empty folder: {rel_path}")
                        if not dry_run:
                            os.rmdir(dir_path)
                        count += 1
                    else:
                        print(f"[KEEP] Empty folder also exists in Source: {rel_path}")
            except OSError as e:
                print(f"  [ERROR] Could not clean '{dir_path}': {e}")
    action_word = "Would remove" if dry_run else "Removed"
    print(f"Cleanup finished. {action_word} {count} orphaned empty folders.")
    return count


def run_realign(
    source_dir,
    backup_dir,
    dry_run=True,
    remove_empty_dirs=True,
    enable_hash_rename=True,
):
    source_dir, backup_dir = validate_pair(source_dir, backup_dir)
    if not source_dir:
        return 1

    mode_str = "DRY-RUN (no changes will be written)" if dry_run else "ACTIVE APPLY MODE"
    print(f"=== PRE-SYNC BACKUP REALIGNER ({mode_str}) ===")

    # Phase 1: Index only unaligned Backup files so already-aligned files can
    # never be stolen to satisfy duplicate copies elsewhere in Source.
    print("\n--- Phase 1: Indexing Unaligned Backup Files ---")
    meta_inventory = defaultdict(list)  # (name_lower, size, int_mtime) -> [backup_paths]
    size_inventory = defaultdict(list)  # size -> [backup_paths] (for Tier 3 rename matching)
    aligned_count = 0
    unaligned_count = 0

    for root, _, filenames in os.walk(backup_dir):
        for f in filenames:
            if f.lower() in IGNORED_FILES:
                continue
            b_path = os.path.join(root, f)
            rel_path = os.path.relpath(b_path, backup_dir)
            s_counterpart = os.path.join(source_dir, rel_path)

            try:
                b_stat = os.stat(b_path)
            except OSError:
                continue

            if os.path.isfile(s_counterpart):
                try:
                    s_stat = os.stat(s_counterpart)
                    if (
                        b_stat.st_size == s_stat.st_size
                        and int(b_stat.st_mtime) == int(s_stat.st_mtime)
                    ):
                        aligned_count += 1
                        continue
                except OSError:
                    pass

            meta_key = (f.lower(), b_stat.st_size, int(b_stat.st_mtime))
            meta_inventory[meta_key].append(b_path)
            if b_stat.st_size > 0:
                size_inventory[b_stat.st_size].append(b_path)
            unaligned_count += 1

    print(
        f"Indexed Backup: {aligned_count} already aligned, "
        f"{unaligned_count} movable candidates."
    )

    consumed_backup_paths = set()
    fast_hash_cache = {}
    full_hash_cache = {}

    # Phase 2: Multi-Tier Realignment
    print("\n--- Phase 2: Realigning Backup to Source ---")
    stats = {"meta_moved": 0, "hash_moved": 0, "skipped_conflict": 0, "errors": 0}
    unmatched_source_for_tier3 = []

    for root, _, filenames in os.walk(source_dir):
        for f in filenames:
            if f.lower() in IGNORED_FILES:
                continue
            src_path = os.path.join(root, f)
            rel_path = os.path.relpath(src_path, source_dir)
            target_backup_path = os.path.join(backup_dir, rel_path)

            try:
                s_stat = os.stat(src_path)
            except OSError:
                continue

            # Tier 1: Already aligned in place (or conflicting existing file)
            if os.path.exists(target_backup_path):
                try:
                    b_stat = os.stat(target_backup_path)
                    if (
                        s_stat.st_size == b_stat.st_size
                        and int(s_stat.st_mtime) == int(b_stat.st_mtime)
                    ):
                        continue
                    stats["skipped_conflict"] += 1
                    continue
                except OSError:
                    continue

            # Tier 2: Metadata match (moved, same filename + size + mtime)
            meta_key = (f.lower(), s_stat.st_size, int(s_stat.st_mtime))
            candidates = meta_inventory.get(meta_key, [])
            chosen_old_path = None
            while candidates:
                cand = candidates.pop(0)
                if cand not in consumed_backup_paths:
                    chosen_old_path = cand
                    break

            if chosen_old_path:
                consumed_backup_paths.add(chosen_old_path)
                old_rel = os.path.relpath(chosen_old_path, backup_dir)
                prefix = "[DRY-RUN] " if dry_run else ""
                print(f"{prefix}[METADATA MOVE] {old_rel} -> {rel_path}")
                if not dry_run:
                    try:
                        os.makedirs(os.path.dirname(target_backup_path), exist_ok=True)
                        shutil.move(chosen_old_path, target_backup_path)
                        stats["meta_moved"] += 1
                    except Exception as e:
                        print(f"  [ERROR] Failed moving '{old_rel}': {e}")
                        stats["errors"] += 1
                else:
                    stats["meta_moved"] += 1
                continue

            if enable_hash_rename and s_stat.st_size > 0:
                unmatched_source_for_tier3.append(
                    (src_path, rel_path, target_backup_path, s_stat.st_size)
                )

    # Tier 3: Deep Search (Moved & Renamed files, after all Tier 2 exact-name moves)
    if enable_hash_rename and unmatched_source_for_tier3:
        for src_path, rel_path, target_backup_path, f_size in unmatched_source_for_tier3:
            remaining_candidates = [
                p for p in size_inventory.get(f_size, []) if p not in consumed_backup_paths
            ]
            if not remaining_candidates:
                continue

            src_fast = get_fast_hash(src_path, f_size)
            if src_fast is None:
                continue

            src_full = None
            matched_cand = None

            for cand in remaining_candidates:
                cand_fast = fast_hash_cache.get(cand)
                if cand_fast is None:
                    cand_fast = get_fast_hash(cand, f_size)
                    fast_hash_cache[cand] = cand_fast

                if cand_fast != src_fast:
                    continue

                if f_size <= FAST_HASH_BYTES:
                    matched_cand = cand
                    break

                if src_full is None:
                    src_full = get_full_hash(src_path)
                    if src_full is None:
                        break

                cand_full = full_hash_cache.get(cand)
                if cand_full is None:
                    cand_full = get_full_hash(cand)
                    full_hash_cache[cand] = cand_full

                if cand_full is not None and cand_full == src_full:
                    matched_cand = cand
                    break

            if matched_cand:
                consumed_backup_paths.add(matched_cand)
                old_rel = os.path.relpath(matched_cand, backup_dir)
                prefix = "[DRY-RUN] " if dry_run else ""
                print(f"{prefix}[HASH RENAME]   {old_rel} -> {rel_path}")
                if not dry_run:
                    try:
                        os.makedirs(os.path.dirname(target_backup_path), exist_ok=True)
                        shutil.move(matched_cand, target_backup_path)
                        stats["hash_moved"] += 1
                    except Exception as e:
                        print(f"  [ERROR] Failed moving '{old_rel}': {e}")
                        stats["errors"] += 1
                else:
                    stats["hash_moved"] += 1

    # Phase 3: Smart Empty Directory Cleanup
    removed_dirs = 0
    if remove_empty_dirs:
        removed_dirs = clean_empty_dirs(backup_dir, source_dir, dry_run=dry_run)

    print("\n" + "=" * 50)
    print("PRE-SYNC REALIGNMENT SUMMARY" + (" (DRY RUN)" if dry_run else ""))
    print("=" * 50)
    print(f"Already Aligned:       {aligned_count}")
    print(f"Moved (Metadata):      {stats['meta_moved']}")
    if enable_hash_rename:
        print(f"Moved/Renamed (Hash):  {stats['hash_moved']}")
    print(f"Empty Dirs Cleaned:    {removed_dirs}")
    if stats["skipped_conflict"]:
        print(f"Skipped (Dest Exists): {stats['skipped_conflict']}")
    if stats["errors"]:
        print(f"Errors:                {stats['errors']}")
    print("=" * 50)
    return 0


# --- CLI & INTERACTIVE ENTRYPOINT ---

def build_parser():
    parser = argparse.ArgumentParser(
        description=(
            "Unified pre-sync directory drift analyser and backup realigner."
        )
    )
    subparsers = parser.add_subparsers(dest="command")

    p_advise = subparsers.add_parser(
        "advise",
        help="Read-only folder-level drift advisory report.",
    )
    p_advise.add_argument("source_dir", help="Path to the reorganised Source directory.")
    p_advise.add_argument("backup_dir", help="Path to the Backup directory to inspect.")
    p_advise.add_argument(
        "--min-size-mb",
        type=float,
        default=DEFAULT_MIN_DIR_SIZE_MB,
        help=f"Minimum folder size in MB to report (default: {DEFAULT_MIN_DIR_SIZE_MB:g}).",
    )

    p_realign = subparsers.add_parser(
        "realign",
        help="Relocate moved/renamed Backup files in place (dry-run unless --apply is set).",
    )
    p_realign.add_argument("source_dir", help="Path to the reorganised Source directory.")
    p_realign.add_argument("backup_dir", help="Path to the Backup directory to realign.")
    p_realign.add_argument(
        "--apply",
        action="store_true",
        help="Execute file moves and folder cleanup (default is safe read-only dry-run).",
    )
    p_realign.add_argument(
        "--no-hash-rename",
        action="store_true",
        help="Disable Tier 3 partial+full MD5 matching for renamed files.",
    )
    p_realign.add_argument(
        "--keep-empty-dirs",
        action="store_true",
        help="Skip removing orphaned empty directories in Backup.",
    )

    return parser


def run_interactive():
    print("=== DIRECTORY DRIFT SYNC TOOL v1.0 ===")
    mode = input("Select mode (1 = Advise [folder report], 2 = Realign [file-level]): ").strip()
    if mode not in {"1", "2", "advise", "realign"}:
        print(f"[ERROR] Invalid mode: '{mode}'")
        return 1

    source_dir = clean_input_path("1. Enter SOURCE directory path: ")
    backup_dir = clean_input_path("2. Enter BACKUP directory path: ")

    if mode in {"1", "advise"}:
        raw_min = input(
            f"3. Minimum folder size in MB [{DEFAULT_MIN_DIR_SIZE_MB:g}]: "
        ).strip()
        min_mb = float(raw_min) if raw_min else DEFAULT_MIN_DIR_SIZE_MB
        return run_advise(source_dir, backup_dir, min_size_mb=min_mb)

    apply_changes = prompt_yes_no(
        "3. Apply moves on Backup now? (No = safe dry-run)", default=False
    )
    return run_realign(source_dir, backup_dir, dry_run=not apply_changes)


def main():
    if len(sys.argv) == 1:
        exit_code = run_interactive()
        input("\nTask complete. Press Enter to exit...")
        sys.exit(exit_code)

    parser = build_parser()
    args = parser.parse_args()

    if args.command == "advise":
        sys.exit(run_advise(args.source_dir, args.backup_dir, min_size_mb=args.min_size_mb))
    elif args.command == "realign":
        sys.exit(
            run_realign(
                source_dir=args.source_dir,
                backup_dir=args.backup_dir,
                dry_run=not args.apply,
                remove_empty_dirs=not args.keep_empty_dirs,
                enable_hash_rename=not args.no_hash_rename,
            )
        )
    else:
        parser.print_help()
        sys.exit(1)


if __name__ == "__main__":
    main()
