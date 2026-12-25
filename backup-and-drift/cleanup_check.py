"""
Auto-Sorting Archive Cleanup & Directory Comparison Tool (v1.5)
===============================================================

Compares a Trash/Archive (or 'before') directory against a Live (or 'after')
directory using a Size-First, Lazy-Hash strategy.

Modes & Flags:
    Default (Active Triage):
        - Verified duplicates (matching content in Live) are moved to
          Archive/_TO_DELETE/ (preserving relative paths). Pass
          --leave-duplicates to keep them in place instead.
        - Unique files (not in Live) are moved to
          Archive/_TO_REVIEW/Unique_Survivors/.
        - Modified files (same filename in Live, different content) are moved to
          Archive/_TO_REVIEW/Updated_Versions/.
        - Ignored junk (Thumbs.db, .DS_Store, desktop.ini, .lnk) is also moved
          into Archive/_TO_DELETE/ (unless --leave-duplicates is passed) so
          everything outside _TO_REVIEW lands cleanly in _TO_DELETE; only
          unreadable/error files stay in place. Empty folders are pruned.
    -f / --fast:
        - Opt-in fast scan: hashes only the first 1 MB + last 1 MB for files
          larger than 2 MB (instead of full-file verification). Default is Full
          Scan (100% hash verification before marking duplicates).
    -n / --dry-run:
        - Read-only analysis mode. No folders are created and no files are moved.
    -2 / --two-way:
        - Also reports files present in Live that have no content match in Archive
          (replacing standalone post-reorganisation comparison scripts).
    --hash {md5,sha256}:
        - Selects the hashing algorithm (default: md5).

Usage:
    CLI:         python backup-and-drift/cleanup_check.py <live_dir> <archive_dir> [--dry-run] [--fast] [--two-way] [--leave-duplicates]
    Interactive: python backup-and-drift/cleanup_check.py
"""

import argparse
import ctypes
import hashlib
import os
import shutil
import stat
import sys
import time
from collections import defaultdict

REVIEW_DIRNAME = "_TO_REVIEW"
DELETE_DIRNAME = "_TO_DELETE"
LEGACY_REVIEW_DIRNAME = "_REVIEW_OUT"
MANAGED_OUTPUT_DIRS = {REVIEW_DIRNAME, DELETE_DIRNAME, LEGACY_REVIEW_DIRNAME}
EXCLUDED_FILENAMES = {"thumbs.db", ".ds_store", "desktop.ini"}
EXCLUDED_EXTENSIONS = {".lnk"}
FAST_SAMPLE_BYTES = 1024 * 1024  # 1 MB head + 1 MB tail for files > 2 MB


# --- HELPER FUNCTIONS ---

def clean_input_path(prompt):
    path = input(prompt).strip().strip('"').strip("'")
    return os.path.normpath(path) if path else ""


def prompt_yes_no(prompt, default=False):
    suffix = "[Y/n]" if default else "[y/N]"
    answer = input(f"{prompt} {suffix}: ").strip().lower()
    if not answer:
        return default
    return answer in {"y", "yes"}


def is_ignored(filename):
    """Checks if a file should be skipped based on exclusion rules."""
    lower = filename.lower()
    if lower in EXCLUDED_FILENAMES or filename in MANAGED_OUTPUT_DIRS:
        return True
    _, ext = os.path.splitext(lower)
    return ext in EXCLUDED_EXTENSIONS


def get_file_hash(filepath, algo="md5", block_size=65536):
    hasher = hashlib.new(algo)
    try:
        with open(filepath, "rb") as f:
            for chunk in iter(lambda: f.read(block_size), b""):
                hasher.update(chunk)
        return hasher.hexdigest()
    except (PermissionError, OSError) as e:
        print(f"[ERROR] Could not read '{filepath}': {e}")
        return None


def get_fast_signature(filepath, size=None, algo="md5", sample_bytes=FAST_SAMPLE_BYTES):
    """Hashes the first and last sample_bytes (or full file when <= 2 * sample_bytes)."""
    hasher = hashlib.new(algo)
    try:
        if size is None:
            size = os.path.getsize(filepath)
        hasher.update(f"{size}:".encode("ascii"))
        with open(filepath, "rb") as f:
            if size <= sample_bytes * 2:
                for chunk in iter(lambda: f.read(65536), b""):
                    hasher.update(chunk)
            else:
                hasher.update(f.read(sample_bytes))
                f.seek(size - sample_bytes)
                hasher.update(f.read(sample_bytes))
        return hasher.hexdigest()
    except (PermissionError, OSError) as e:
        print(f"[ERROR] Could not read '{filepath}': {e}")
        return None


def move_preserve_relpath(src_path, rel_path, target_root):
    """Moves src_path into target_root/rel_path with collision-safe timestamp suffixing."""
    destination = os.path.join(target_root, rel_path)
    os.makedirs(os.path.dirname(destination), exist_ok=True)

    if os.path.exists(destination):
        base, ext = os.path.splitext(destination)
        stamp = int(time.time())
        candidate = f"{base}_{stamp}{ext}"
        counter = 1
        while os.path.exists(candidate):
            candidate = f"{base}_{stamp}_{counter}{ext}"
            counter += 1
        destination = candidate

    try:
        shutil.move(src_path, destination)
    except PermissionError:
        os.chmod(src_path, stat.S_IWRITE)
        shutil.move(src_path, destination)
    return destination


def scan_live_data(directory):
    print(f"\n--- Indexing Live Data: {directory} ---")
    size_map = defaultdict(list)
    name_map = defaultdict(list)
    file_count = 0

    for root, _, files in os.walk(directory):
        for file in files:
            if is_ignored(file):
                continue
            path = os.path.join(root, file)
            try:
                size = os.path.getsize(path)
                size_map[size].append(path)
                name_map[file.lower()].append(path)
                file_count += 1
            except OSError:
                continue
            if file_count % 5000 == 0:
                print(f"\rIndexed {file_count} files...", end="")

    print(f"\nDone. Indexed {file_count} active files.")
    return size_map, name_map


def _clear_dir_attrs(dir_path):
    """Clears ReadOnly/System/Hidden attributes so Windows allows removing empty folders."""
    try:
        os.chmod(dir_path, stat.S_IWRITE)
    except OSError:
        pass
    if os.name == "nt":
        try:
            ctypes.windll.kernel32.SetFileAttributesW(dir_path, 0x80)  # FILE_ATTRIBUTE_NORMAL
        except Exception:
            pass


def cleanup_empty_dirs(path):
    """Recursively removes empty subdirectories beneath path (never removing path itself)."""
    if not os.path.isdir(path):
        return 0

    removed_count = 0
    for root, dirs, _ in os.walk(path, topdown=False):
        for name in dirs:
            dir_path = os.path.join(root, name)
            if os.path.islink(dir_path) or (hasattr(os.path, "isjunction") and os.path.isjunction(dir_path)):
                continue
            try:
                if os.listdir(dir_path):
                    continue
            except OSError as err:
                print(f"[WARN] Could not inspect folder '{os.path.relpath(dir_path, path)}': {err}")
                continue

            removed = False
            last_err = None
            for attempt in range(2):
                try:
                    os.rmdir(dir_path)
                    removed = True
                    removed_count += 1
                    break
                except OSError as err:
                    last_err = err
                    _clear_dir_attrs(dir_path)
                    if attempt == 0:
                        time.sleep(0.05)

            if not removed and last_err is not None:
                print(f"[WARN] Could not remove empty folder '{os.path.relpath(dir_path, path)}': {last_err}")

    return removed_count


def parse_args():
    parser = argparse.ArgumentParser(
        description=(
            "Compare an Archive/Trash directory against a Live directory using "
            "size-first lazy hashing, moving survivors to _TO_REVIEW and "
            "verified duplicates to _TO_DELETE."
        )
    )
    parser.add_argument(
        "live_dir",
        nargs="?",
        help="Path to the current LIVE (or 'after') directory.",
    )
    parser.add_argument(
        "archive_dir",
        nargs="?",
        help="Path to the TRASH/ARCHIVE (or 'before') directory.",
    )
    parser.add_argument(
        "-n",
        "--dry-run",
        action="store_true",
        help="Read-only analysis mode: report findings without creating folders or moving files.",
    )
    parser.add_argument(
        "-f",
        "--fast",
        action="store_true",
        dest="fast_scan",
        help=(
            "Fast scan mode: hash only the first 1 MB + last 1 MB for files > 2 MB "
            "instead of full-file hashing."
        ),
    )
    parser.add_argument(
        "-2",
        "--two-way",
        action="store_true",
        help="Also report files in LIVE that have no content match in ARCHIVE.",
    )
    parser.add_argument(
        "--leave-duplicates",
        action="store_true",
        help="Leave verified duplicate files in their original locations instead of moving them to _TO_DELETE.",
    )
    parser.add_argument(
        "--hash",
        dest="hash_algo",
        choices=("md5", "sha256"),
        default="md5",
        help="Hash algorithm for content verification (default: md5).",
    )
    return parser.parse_args()


# --- MAIN EXECUTION ---

def run_cleanup(
    main_dir,
    deleted_dir,
    dry_run=False,
    two_way=False,
    hash_algo="md5",
    fast_scan=False,
    leave_duplicates=False,
):
    main_dir = os.path.abspath(main_dir)
    deleted_dir = os.path.abspath(deleted_dir)

    if not all([os.path.isdir(main_dir), os.path.isdir(deleted_dir)]):
        print("\n[ERROR] Invalid paths. Please check and try again.")
        return 1

    if os.path.normcase(main_dir) == os.path.normcase(deleted_dir):
        print("\n[ERROR] LIVE and ARCHIVE directories cannot be the same path.")
        return 1

    mode_tags = [hash_algo.upper(), "FAST SCAN" if fast_scan else "FULL SCAN"]
    if dry_run:
        mode_tags.append("DRY-RUN / READ-ONLY")
    if two_way:
        mode_tags.append("TWO-WAY")
    if leave_duplicates:
        mode_tags.append("LEAVE DUPLICATES")
    print(f"=== AUTO-SORTING CLEANUP TOOL v1.5 ({', '.join(mode_tags)}) ===")

    review_base = os.path.join(deleted_dir, REVIEW_DIRNAME)
    unique_out = os.path.join(review_base, "Unique_Survivors")
    updated_out = os.path.join(review_base, "Updated_Versions")
    delete_base = os.path.join(deleted_dir, DELETE_DIRNAME)

    # 1. Build the index of the Live directory
    main_size_map, main_name_map = scan_live_data(main_dir)
    main_hash_cache = {}
    main_fast_cache = {}
    # Records archive hashes/signatures per size when a size collision with Live exists,
    # enabling exact, lazy two-way checks without re-scanning Archive.
    archive_hashes_by_size = defaultdict(set)

    def get_cached_live_hash(path):
        if path not in main_hash_cache:
            main_hash_cache[path] = get_file_hash(path, algo=hash_algo)
        return main_hash_cache[path]

    def get_cached_live_fast(path, size):
        if path not in main_fast_cache:
            main_fast_cache[path] = get_fast_signature(path, size=size, algo=hash_algo)
        return main_fast_cache[path]

    stats = {
        "new": 0,
        "updated": 0,
        "dupes": 0,
        "ignored": 0,
        "errors": 0,
        "live_only": 0,
    }

    print(f"\n--- Processing Archive: {deleted_dir} ---")
    managed_roots_norm = {
        os.path.normcase(os.path.abspath(os.path.join(deleted_dir, d)))
        for d in MANAGED_OUTPUT_DIRS
    }

    for root, dirs, files in os.walk(deleted_dir):
        # Prune managed output folders so the script never descends into its own outputs
        dirs[:] = [
            d
            for d in dirs
            if os.path.normcase(os.path.abspath(os.path.join(root, d))) not in managed_roots_norm
        ]

        for file in files:
            if file in MANAGED_OUTPUT_DIRS:
                continue

            archive_path = os.path.join(root, file)
            rel_path = os.path.relpath(archive_path, deleted_dir)
            if is_ignored(file):
                if dry_run or leave_duplicates:
                    stats["ignored"] += 1
                else:
                    try:
                        move_preserve_relpath(archive_path, rel_path, delete_base)
                        stats["ignored"] += 1
                    except Exception as e:
                        print(f"[ERROR] Could not move ignored file '{file}': {e}")
                        stats["errors"] += 1
                continue

            try:
                archive_size = os.path.getsize(archive_path)
            except OSError as e:
                print(f"[ERROR] Could not stat '{archive_path}': {e}")
                stats["errors"] += 1
                continue

            is_unique = True
            potential_matches = main_size_map.get(archive_size, [])

            if potential_matches:
                if fast_scan:
                    archive_sig = get_fast_signature(archive_path, size=archive_size, algo=hash_algo)
                    if archive_sig is None:
                        stats["errors"] += 1
                        continue

                    if two_way:
                        archive_hashes_by_size[archive_size].add(archive_sig)

                    for main_path in potential_matches:
                        m_sig = get_cached_live_fast(main_path, archive_size)
                        if m_sig is not None and archive_sig == m_sig:
                            is_unique = False
                            break
                else:
                    # Full Scan (default): optional 1 MB head+tail pre-filter for >2 MB files
                    # when two-way isn't requested; every candidate match is still verified
                    # with a 100% full-file hash before marking anything as a duplicate.
                    if not two_way and archive_size > FAST_SAMPLE_BYTES * 2:
                        archive_fast = get_fast_signature(archive_path, size=archive_size, algo=hash_algo)
                        if archive_fast is None:
                            stats["errors"] += 1
                            continue
                        candidate_paths = [
                            mp for mp in potential_matches
                            if get_cached_live_fast(mp, archive_size) == archive_fast
                        ]
                    else:
                        candidate_paths = potential_matches

                    if candidate_paths or two_way:
                        archive_hash = get_file_hash(archive_path, algo=hash_algo)
                        if archive_hash is None:
                            # Do not misclassify an unreadable file as either unique or duplicate
                            stats["errors"] += 1
                            continue

                        if two_way:
                            archive_hashes_by_size[archive_size].add(archive_hash)

                        for main_path in candidate_paths:
                            m_hash = get_cached_live_hash(main_path)
                            if m_hash is not None and archive_hash == m_hash:
                                is_unique = False
                                break

            rel_path = os.path.relpath(archive_path, deleted_dir)

            if is_unique:
                is_modified = file.lower() in main_name_map
                label = "[UPDATED]" if is_modified else "[NEW]    "

                if dry_run:
                    if is_modified:
                        stats["updated"] += 1
                    else:
                        stats["new"] += 1
                    print(f"[DRY-RUN] {label} {rel_path}")
                else:
                    target_root = updated_out if is_modified else unique_out
                    try:
                        move_preserve_relpath(archive_path, rel_path, target_root)
                        if is_modified:
                            stats["updated"] += 1
                        else:
                            stats["new"] += 1
                        print(f"{label} {rel_path}")
                    except Exception as e:
                        print(f"[ERROR] Could not move '{file}': {e}")
                        stats["errors"] += 1
            else:
                if dry_run or leave_duplicates:
                    stats["dupes"] += 1
                else:
                    try:
                        move_preserve_relpath(archive_path, rel_path, delete_base)
                        stats["dupes"] += 1
                    except Exception as e:
                        print(f"[ERROR] Could not move duplicate '{file}': {e}")
                        stats["errors"] += 1

    # 2. Optional Two-Way Check: files in Live that have no content match in Archive
    live_only_files = []
    if two_way:
        print("\n--- Two-Way Check: Files in Live Missing from Archive ---")
        for size, live_paths in main_size_map.items():
            matched_archive_hashes = archive_hashes_by_size.get(size)
            if not matched_archive_hashes:
                # No archive file even shares this byte size -> guaranteed Live-only
                for live_path in live_paths:
                    rel_live = os.path.relpath(live_path, main_dir)
                    live_only_files.append(rel_live)
            else:
                for live_path in live_paths:
                    m_val = (
                        get_cached_live_fast(live_path, size)
                        if fast_scan
                        else get_cached_live_hash(live_path)
                    )
                    if m_val is None:
                        stats["errors"] += 1
                        continue

                    if m_val not in matched_archive_hashes:
                        rel_live = os.path.relpath(live_path, main_dir)
                        live_only_files.append(rel_live)

        live_only_files.sort()
        stats["live_only"] = len(live_only_files)
        if live_only_files:
            for rel_live in live_only_files:
                print(f"[LIVE ONLY] {rel_live}")
        else:
            print("No extra or unexpected files found in Live.")

    # 3. Final polish (active mode only): remove empty folders left behind
    pruned_dirs = 0
    if not dry_run:
        pruned_dirs = cleanup_empty_dirs(deleted_dir)

    print("\n" + "=" * 54)
    print("CLEANUP SUMMARY" + (" (DRY RUN)" if dry_run else ""))
    print("=" * 54)
    if not dry_run:
        print(f"Review Folder:   {review_base}")
        if not leave_duplicates:
            print(f"Delete Folder:   {delete_base}")
    if dry_run:
        dupe_dest = "(Left in place)" if leave_duplicates else f"(Would move -> /{DELETE_DIRNAME})"
        new_dest = f"(Would move -> /{REVIEW_DIRNAME}/Unique_Survivors)"
        upd_dest = f"(Would move -> /{REVIEW_DIRNAME}/Updated_Versions)"
    else:
        dupe_dest = "(Left in place)" if leave_duplicates else f"-> /{DELETE_DIRNAME}"
        new_dest = f"-> /{REVIEW_DIRNAME}/Unique_Survivors"
        upd_dest = f"-> /{REVIEW_DIRNAME}/Updated_Versions"
    print(f"Duplicates:      {stats['dupes']} {dupe_dest}")
    print(f"New Files:       {stats['new']} {new_dest}")
    print(f"Updated Files:   {stats['updated']} {upd_dest}")
    if two_way:
        print(f"Live-Only Files: {stats['live_only']} (In Live, not in Archive)")
    print(f"Ignored Junk:    {stats['ignored']} {dupe_dest}")
    if not dry_run:
        print(f"Pruned Folders:  {pruned_dirs} (Empty dirs removed)")
    if stats["errors"]:
        print(f"Read/Move Errors:{stats['errors']} (Left in place — do NOT delete blindly)")
    print("=" * 54)
    return 0


def main():
    args = parse_args()
    interactive = not (args.live_dir and args.archive_dir)

    if interactive:
        print("=== AUTO-SORTING CLEANUP TOOL v1.5 ===")
        main_dir = args.live_dir or clean_input_path("1. Enter path to current LIVE data: ")
        deleted_dir = args.archive_dir or clean_input_path("2. Enter path to TRASH/ARCHIVE data: ")
        dry_run = args.dry_run or prompt_yes_no("3. Dry-run (read-only analysis, move nothing)?", default=False)
        fast_scan = args.fast_scan or prompt_yes_no(
            "4. Fast scan (1 MB head+tail partial hash for files > 2 MB instead of full hash)?",
            default=False,
        )
        two_way = args.two_way or prompt_yes_no(
            "5. Two-way check (also list files in LIVE missing from ARCHIVE)?",
            default=False,
        )
    else:
        main_dir = args.live_dir
        deleted_dir = args.archive_dir
        dry_run = args.dry_run
        fast_scan = args.fast_scan
        two_way = args.two_way

    exit_code = run_cleanup(
        main_dir=main_dir,
        deleted_dir=deleted_dir,
        dry_run=dry_run,
        two_way=two_way,
        hash_algo=args.hash_algo,
        fast_scan=fast_scan,
        leave_duplicates=args.leave_duplicates,
    )

    if interactive:
        input("\nTask complete. Press Enter to exit...")
    sys.exit(exit_code)


if __name__ == "__main__":
    main()
