#!/usr/bin/env python3
"""
Media Integrity & Catalogue Tool (v1.0)
=======================================

Description:
    Creates and maintains a 'manifest.json' database containing MD5 hashes of
    media files to detect silent file corruption ("bit-rot"), moved or renamed
    files, and accidental deletions over time on drives lacking native
    filesystem checksums (such as NTFS or exFAT external backups).

Modes:
    - index:  Scans folder, calculates hashes, and creates/overwrites manifest.
    - check:  Compares current files against the saved manifest to report
              Corruptions, Drifts (Moves/Renames), Missing files, and New files.
    - repair: Runs a check, then updates the manifest to reflect the current state.

Features:
    - Filters specifically for media extensions (mp4, mkv, jpg, png, etc.).
    - Distinguishes between file corruption (hash mismatch at same path) and file movement.
    - Human-readable size formatting.

Usage:
    python manifest_integrity.py [index|check|repair] [folder_path]
"""

import os
import hashlib
import json
import sys

# Define your allowed extensions here
# Note: If you change the hash algorithm to 'sha256', you will need to re-index your entire library,
# as existing md5 hashes in manifest.json will not match.
HASH_ALGO = 'md5'
TARGET_EXTENSIONS = ('.mp4', '.mkv', '.avi', '.mov', '.m4v', '.wmv', '.flv', '.jpg', '.jpeg', '.png')

def format_size(size_bytes):
    """Converts bytes to a human-readable string (MB, GB, etc.)."""
    for unit in ['B', 'KB', 'MB', 'GB', 'TB']:
        if size_bytes < 1024.0:
            return f"{size_bytes:3.2f} {unit}"
        size_bytes /= 1024.0
    return f"{size_bytes:3.2f} PB"

def get_file_hash(filepath):
    hasher = hashlib.new(HASH_ALGO)
    try:
        with open(filepath, 'rb') as f:
            for chunk in iter(lambda: f.read(1024*1024), b""):
                hasher.update(chunk)
        return hasher.hexdigest()
    except Exception as e:
        return f"Error: {str(e)}"

def run_task(root_path, mode):
    root_path = os.path.abspath(root_path)
    manifest_path = os.path.join(root_path, "manifest.json")

    # Pre-load manifest
    old_manifest = {}
    if mode in ["check", "repair"]:
        if os.path.exists(manifest_path):
            with open(manifest_path, 'r', encoding='utf-8') as f:
                old_manifest = json.load(f)
        else:
            print(f"Error: manifest.json not found. Run 'index' first.")
            return

    # Statistics counters
    stats = {"total": 0, "size": 0, "ok": 0, "corrupt": 0, "drift": 0, "missing": 0, "new": 0}
    current_state = {}

    print(f"--- Starting {mode.upper()} ---")

    # 1. Scanning and Hashing
    for root, _, files in os.walk(root_path):
        for name in files:
            # Skip the manifest file itself
            if name == "manifest.json":
                continue

            # --- NEW EXTENSION FILTER ---
            # Checks if the file ends with any string in the TARGET_EXTENSIONS tuple
            if not name.lower().endswith(TARGET_EXTENSIONS):
                continue

            full_path = os.path.join(root, name)
            rel_path = os.path.relpath(full_path, root_path)

            f_hash = get_file_hash(full_path)
            f_size = os.path.getsize(full_path)
            current_state[rel_path] = {"hash": f_hash, "size": f_size}

            stats["total"] += 1
            stats["size"] += f_size

            # Simple progress ticker for Indexing
            if mode == "index" and stats["total"] % 10 == 0:
                print(f"  Processed {stats['total']} files...", end='\r')

    # 2. Logic for Results
    if mode == "index":
        with open(manifest_path, 'w', encoding='utf-8') as f:
            json.dump(current_state, f, indent=4, ensure_ascii=False)
        print(f"\n[SUCCESS] Indexed {stats['total']} files ({format_size(stats['size'])}).")

    elif mode in ["check", "repair"]:
        current_hashes = {v['hash']: k for k, v in current_state.items() if "Error" not in v['hash']}

        for path, data in old_manifest.items():
            if path in current_state:
                if current_state[path]['hash'] == data['hash']:
                    stats["ok"] += 1
                else:
                    print(f"[CORRUPTED] {path}")
                    stats["corrupt"] += 1
            else:
                if data['hash'] in current_hashes:
                    new_name = current_hashes[data['hash']]
                    print(f"[DRIFT] {path} -> {new_name}")
                    stats["drift"] += 1
                else:
                    print(f"[MISSING] {path}")
                    stats["missing"] += 1

        old_hashes = {v['hash'] for v in old_manifest.values()}
        for path, data in current_state.items():
            if path not in old_manifest and data['hash'] not in old_hashes:
                print(f"[NEW] {path}")
                stats["new"] += 1

        # Final Summary Table
        print("\n" + "="*30)
        print(f"{'INTEGRITY SUMMARY':^30}")
        print("="*30)
        print(f" Total Files Scanned: {stats['total']}")
        print(f" Total Library Size:  {format_size(stats['size'])}")
        print("-" * 30)
        print(f" Healthy (OK):        {stats['ok']}")
        print(f" Corrupted:           {stats['corrupt']}")
        print(f" Moved/Renamed:       {stats['drift']}")
        print(f" Missing:             {stats['missing']}")
        print(f" New:                 {stats['new']}")
        print("="*30)

        if mode == "repair":
            with open(manifest_path, 'w', encoding='utf-8') as f:
                json.dump(current_state, f, indent=4, ensure_ascii=False)
            print("\n[SUCCESS] Manifest updated.")

if __name__ == "__main__":
    if len(sys.argv) < 3:
        print("Usage: python manifest_integrity.py [index|check|repair] [folder_path]")
    else:
        run_task(sys.argv[2], sys.argv[1])
