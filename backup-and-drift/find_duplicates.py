#!/usr/bin/env python3
"""
Smart Duplicate File Finder (v1.0)
==================================

Description:
    Identifies duplicate files within a directory tree using a three-tier
    strategy to minimise disk I/O:
      1. Group files by exact byte size.
      2. Hash only the first 1 MB (partial hash) of same-size candidates.
      3. Compute a full MD5 hash only when partial hashes match.

Features:
    - Exclusion list for common Windows/system files (.lnk, .dll, .cab, .strings).
    - Reports exact file paths of each duplicate set.
    - Calculates total wasted disk space.
    - Skips 'manifest.json' files automatically.

Usage:
    python find_duplicates.py [folder_path]
"""

import os
import hashlib
import collections
import sys

# Define the extensions to exclude
EXCLUDED_EXTENSIONS = ('.lnk', '.dll', '.cab', '.strings')

def get_hash(filepath, partial=False):
    hasher = hashlib.md5()
    try:
        with open(filepath, 'rb') as f:
            if partial:
                # Quickly check the first 1MB for candidate matching
                hasher.update(f.read(1024 * 1024))
            else:
                # Full hash for final verification
                for chunk in iter(lambda: f.read(1024 * 1024), b""):
                    hasher.update(chunk)
        return hasher.hexdigest()
    except Exception:
        return None

def find_duplicates(root_path):
    root_path = os.path.abspath(root_path)
    files_by_size = collections.defaultdict(list)
    stats = {"scanned": 0, "skipped": 0, "dupes": 0, "waste": 0}

    print(f"--- Scanning Media in: {root_path} ---")

    for root, _, files in os.walk(root_path):
        for name in files:
            # Skip manifest files and check extension blacklist
            if name == "manifest.json": continue

            if name.lower().endswith(EXCLUDED_EXTENSIONS):
                stats["skipped"] += 1
                continue

            path = os.path.join(root, name)
            try:
                size = os.path.getsize(path)
                files_by_size[size].append(path)
                stats["scanned"] += 1
            except OSError:
                continue

    # Step 1: Filter by exact size matches
    potential_dupes = {s: paths for s, paths in files_by_size.items() if len(paths) > 1}

    # Step 2: Hashing logic (Partial -> Full)
    for size, paths in potential_dupes.items():
        partial_hashes = collections.defaultdict(list)
        for p in paths:
            h = get_hash(p, partial=True)
            if h: partial_hashes[h].append(p)

        for p_paths in partial_hashes.values():
            if len(p_paths) > 1:
                full_hashes = collections.defaultdict(list)
                for p in p_paths:
                    fh = get_hash(p, partial=False)
                    if fh: full_hashes[fh].append(p)

                for f_paths in full_hashes.values():
                    if len(f_paths) > 1:
                        stats["dupes"] += (len(f_paths) - 1)
                        stats["waste"] += (len(f_paths) - 1) * size
                        print(f"\n[MATCH] {os.path.basename(f_paths[0])} ({size / 1024**2:.2f} MB)")
                        for i, dup in enumerate(f_paths):
                            print(f"  {'->' if i == 0 else 'DUPE:'} {dup}")

    print("\n" + "="*40)
    print(f"{'DEDUPLICATION RESULTS':^40}")
    print("="*40)
    print(f" Main Files Scanned:  {stats['scanned']}")
    print(f" Other Files Skipped: {stats['skipped']}")
    print(f" Duplicates Found:    {stats['dupes']}")
    print(f" Wasted Space:        {stats['waste'] / 1024**3:.2f} GB")
    print("="*40)

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python find_duplicates.py [folder_path]")
    else:
        find_duplicates(sys.argv[1])
