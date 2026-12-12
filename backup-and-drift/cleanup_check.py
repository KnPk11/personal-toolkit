"""
Auto-Sorting Archive Cleanup & Directory Comparison Tool (v1.4)
===============================================================

Compares a Trash/Archive (or 'before') directory against a Live (or 'after')
directory using a fast Size-First, Lazy-Hash strategy.

Modes & Flags:
    Default (Active Triage):
        - Duplicates (matching content in Live) are left in place in Archive.
        - Unique files (not in Live) are moved to Archive/_REVIEW_OUT/Unique_Survivors.
        - Modified files (same filename in Live, different content) are moved to
          Archive/_REVIEW_OUT/Updated_Versions.
    --dry-run / -n:
        - Read-only analysis mode. No folders are created and no files are moved.
    --two-way / -2:
        - Also reports files present in Live that have no content match in Archive
          (replacing standalone post-reorganisation comparison scripts).
    --hash {md5,sha256}:
        - Selects the hashing algorithm (default: md5).

Usage:
    CLI:         python backup-and-drift/cleanup_check.py <live_dir> <archive_dir> [--dry-run] [--two-way]
    Interactive: python backup-and-drift/cleanup_check.py
"""

import argparse
import hashlib
import os
import shutil
import sys
import time
from collections import defaultdict

REVIEW_DIRNAME = "_REVIEW_OUT"
EXCLUDED_FILENAMES = {"thumbs.db", ".ds_store", "desktop.ini"}
EXCLUDED_EXTENSIONS = {".lnk"}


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
    if lower in EXCLUDED_FILENAMES or filename == REVIEW_DIRNAME:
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


def cleanup_empty_dirs(path):
    if not os.path.isdir(path):
        return
    for root, dirs, _ in os.walk(path, topdown=False):
        for name in dirs:
            dir_path = os.path.join(root, name)
            try:
                if not os.listdir(dir_path):
                    os.rmdir(dir_path)
            except OSError:
                pass


def parse_args():
    parser = argparse.ArgumentParser(
        description=(
            "Compare an Archive/Trash directory against a Live directory using "
            "size-first lazy hashing, with optional dry-run and two-way reporting."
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
        "-2",
        "--two-way",
        action="store_true",
        help="Also report files in LIVE that have no content match in ARCHIVE.",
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

def run_cleanup(main_dir, deleted_dir, dry_run=False, two_way=False, hash_algo="md5"):
    main_dir = os.path.abspath(main_dir)
    deleted_dir = os.path.abspath(deleted_dir)

    if not all([os.path.isdir(main_dir), os.path.isdir(deleted_dir)]):
        print("\n[ERROR] Invalid paths. Please check and try again.")
        return 1

    if os.path.normcase(main_dir) == os.path.normcase(deleted_dir):
        print("\n[ERROR] LIVE and ARCHIVE directories cannot be the same path.")
        return 1

    mode_tags = [hash_algo.upper()]
    if dry_run:
        mode_tags.append("DRY-RUN / READ-ONLY")
    if two_way:
        mode_tags.append("TWO-WAY")
    print(f"=== AUTO-SORTING CLEANUP TOOL v1.4 ({', '.join(mode_tags)}) ===")

    review_base = os.path.join(deleted_dir, REVIEW_DIRNAME)
    unique_out = os.path.join(review_base, "Unique_Survivors")
    updated_out = os.path.join(review_base, "Updated_Versions")

    if not dry_run:
        for p in (unique_out, updated_out):
            os.makedirs(p, exist_ok=True)

    # 1. Build the index of the Live directory
    main_size_map, main_name_map = scan_live_data(main_dir)
    main_hash_cache = {}
    # Records archive hashes per size when a size collision with Live exists,
    # enabling exact, lazy two-way checks without re-scanning Archive.
    archive_hashes_by_size = defaultdict(set)

    stats = {
        "new": 0,
        "updated": 0,
        "dupes": 0,
        "ignored": 0,
        "errors": 0,
        "live_only": 0,
    }

    print(f"\n--- Processing Archive: {deleted_dir} ---")
    review_base_norm = os.path.normcase(os.path.abspath(review_base))

    for root, dirs, files in os.walk(deleted_dir):
        # Prune _REVIEW_OUT so the script never descends into its own output folder
        dirs[:] = [
            d
            for d in dirs
            if os.path.normcase(os.path.abspath(os.path.join(root, d))) != review_base_norm
        ]

        for file in files:
            if is_ignored(file):
                stats["ignored"] += 1
                continue

            archive_path = os.path.join(root, file)
            try:
                archive_size = os.path.getsize(archive_path)
            except OSError as e:
                print(f"[ERROR] Could not stat '{archive_path}': {e}")
                stats["errors"] += 1
                continue

            is_unique = True
            potential_matches = main_size_map.get(archive_size, [])

            if potential_matches:
                archive_hash = get_file_hash(archive_path, algo=hash_algo)
                if archive_hash is None:
                    # Do not misclassify an unreadable file as either unique or duplicate
                    stats["errors"] += 1
                    continue

                if two_way:
                    archive_hashes_by_size[archive_size].add(archive_hash)

                for main_path in potential_matches:
                    if main_path in main_hash_cache:
                        m_hash = main_hash_cache[main_path]
                    else:
                        m_hash = get_file_hash(main_path, algo=hash_algo)
                        main_hash_cache[main_path] = m_hash

                    if m_hash is not None and archive_hash == m_hash:
                        is_unique = False
                        break

            if is_unique:
                is_modified = file.lower() in main_name_map
                rel_path = os.path.relpath(archive_path, deleted_dir)
                label = "[UPDATED]" if is_modified else "[NEW]    "

                if dry_run:
                    if is_modified:
                        stats["updated"] += 1
                    else:
                        stats["new"] += 1
                    print(f"[DRY-RUN] {label} {rel_path}")
                else:
                    target_root = updated_out if is_modified else unique_out
                    destination = os.path.join(target_root, rel_path)
                    os.makedirs(os.path.dirname(destination), exist_ok=True)

                    if os.path.exists(destination):
                        base, ext = os.path.splitext(destination)
                        destination = f"{base}_{int(time.time())}{ext}"

                    try:
                        shutil.move(archive_path, destination)
                        if is_modified:
                            stats["updated"] += 1
                        else:
                            stats["new"] += 1
                        print(f"{label} {rel_path}")
                    except Exception as e:
                        print(f"[ERROR] Could not move '{file}': {e}")
                        stats["errors"] += 1
            else:
                stats["dupes"] += 1

    # 2. Optional Two-Way Check: files in Live that have no content match in Archive
    live_only_files = []
    if two_way:
        print(f"\n--- Two-Way Check: Files in Live Missing from Archive ---")
        for size, live_paths in main_size_map.items():
            matched_archive_hashes = archive_hashes_by_size.get(size)
            if not matched_archive_hashes:
                # No archive file even shares this byte size -> guaranteed Live-only
                for live_path in live_paths:
                    rel_live = os.path.relpath(live_path, main_dir)
                    live_only_files.append(rel_live)
            else:
                for live_path in live_paths:
                    if live_path in main_hash_cache:
                        m_hash = main_hash_cache[live_path]
                    else:
                        m_hash = get_file_hash(live_path, algo=hash_algo)
                        main_hash_cache[live_path] = m_hash

                    if m_hash is None:
                        stats["errors"] += 1
                        continue

                    if m_hash not in matched_archive_hashes:
                        rel_live = os.path.relpath(live_path, main_dir)
                        live_only_files.append(rel_live)

        live_only_files.sort()
        stats["live_only"] = len(live_only_files)
        if live_only_files:
            for rel_live in live_only_files:
                print(f"[LIVE ONLY] {rel_live}")
        else:
            print("No extra or unexpected files found in Live.")

    # 3. Final polish (active mode only)
    if not dry_run:
        cleanup_empty_dirs(review_base)
        try:
            if os.path.isdir(review_base) and not os.listdir(review_base):
                os.rmdir(review_base)
        except OSError:
            pass

    print("\n" + "=" * 46)
    print("CLEANUP SUMMARY" + (" (DRY RUN)" if dry_run else ""))
    print("=" * 46)
    if not dry_run:
        print(f"Review Folder:   {review_base}")
    print(f"Duplicates:      {stats['dupes']} (Left in place)")
    if dry_run:
        print(f"New Files:       {stats['new']} (Would move -> /Unique_Survivors)")
        print(f"Updated Files:   {stats['updated']} (Would move -> /Updated_Versions)")
    else:
        print(f"New Files:       {stats['new']} -> /Unique_Survivors")
        print(f"Updated Files:   {stats['updated']} -> /Updated_Versions")
    if two_way:
        print(f"Live-Only Files: {stats['live_only']} (In Live, not in Archive)")
    print(f"Ignored Junk:    {stats['ignored']}")
    if stats["errors"]:
        print(f"Read/Move Errors:{stats['errors']}")
    print("=" * 46)
    return 0


def main():
    args = parse_args()
    interactive = not (args.live_dir and args.archive_dir)

    if interactive:
        print("=== AUTO-SORTING CLEANUP TOOL v1.4 ===")
        main_dir = args.live_dir or clean_input_path("1. Enter path to current LIVE data: ")
        deleted_dir = args.archive_dir or clean_input_path("2. Enter path to TRASH/ARCHIVE data: ")
        dry_run = args.dry_run or prompt_yes_no("3. Dry-run (read-only analysis, move nothing)?", default=False)
        two_way = args.two_way or prompt_yes_no("4. Two-way check (also list files in LIVE missing from ARCHIVE)?", default=False)
    else:
        main_dir = args.live_dir
        deleted_dir = args.archive_dir
        dry_run = args.dry_run
        two_way = args.two_way

    exit_code = run_cleanup(
        main_dir=main_dir,
        deleted_dir=deleted_dir,
        dry_run=dry_run,
        two_way=two_way,
        hash_algo=args.hash_algo,
    )

    if interactive:
        input("\nTask complete. Press Enter to exit...")
    sys.exit(exit_code)


if __name__ == "__main__":
    main()
