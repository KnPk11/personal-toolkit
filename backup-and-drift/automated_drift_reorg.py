"""
Automated Backup Reorganizer (Pre-Sync Tool)
============================================

Description:
    Designed to be run *before* a standard backup/sync operation. This script 
    aligns the structure of a Backup directory to match a Source directory by 
    moving existing files, rather than re-copying them.

    If you have moved files around in your Source, standard sync tools will 
    usually delete them from the Backup and re-upload them. This script finds 
    those files in the Backup (using metadata matching) and moves them to the 
    correct new location instantly.

Note on Sync Tools (e.g. FreeFileSync):
    While FreeFileSync has a native "Use database file to detect changes" option,
    it only detects moves if you had already synced at least once with that
    tick-box enabled beforehand. This script works retroactively on any existing
    backup folder and remains completely independent of any specific sync tool.

Features:
    - Multi-Tier Matching: Checks for exact path matches, then searches for 
      moved files based on Name + Size + Modified Date.
    - Dry Run Mode: Test logic without moving files.
    - Smart Cleanup: Removes empty directories in Backup only if they no longer 
      exist in Source.
    - Drastically reduces disk I/O and sync time for reorganized libraries.

Usage:
    Set 'SOURCE_DIR' and 'BACKUP_DIR', toggle 'DRY_RUN' as needed, and run.
"""

import os
import hashlib
import shutil

# --- CONFIGURATION ---
SOURCE_DIR = r"K:\My Documents"
BACKUP_DIR = r"Z:\My Documents"
DRY_RUN = False         
REMOVE_EMPTY_DIRS = True 

def get_fast_hash(filepath):
    """Generates a hash only when metadata fails to confirm a match."""
    try:
        size = os.path.getsize(filepath)
        # We use a smaller chunk (128KB) for even more speed
        with open(filepath, 'rb') as f:
            data = f.read(128 * 1024) 
        return hashlib.md5(f"{size}".encode() + data).hexdigest()
    except: return None

def clean_empty_dirs(backup_path, source_path):
    """Removes empty directories only if they don't exist in Source."""
    print(f"\n--- Phase 3: Smart Cleanup ---")
    count = 0
    for root, dirs, _ in os.walk(backup_path, topdown=False):
        for name in dirs:
            dir_path = os.path.join(root, name)
            
            # Check if it's empty
            if not os.listdir(dir_path):
                # Calculate where this folder WOULD be in the source
                rel_path = os.path.relpath(dir_path, backup_path)
                corresponding_source_dir = os.path.join(source_path, rel_path)

                # ONLY delete if it doesn't exist in source
                if not os.path.exists(corresponding_source_dir):
                    print(f"[CLEANUP] Removing orphaned empty folder: {rel_path}")
                    if not DRY_RUN:
                        try:
                            os.rmdir(dir_path)
                            count += 1
                        except Exception as e:
                            print(f"  Error: {e}")
                else:
                    print(f"[KEEP] Folder exists in Source, skipping: {rel_path}")
    print(f"Cleanup finished. Folders removed: {count}")

def pre_sync_reorg():
    # --- Phase 1: Metadata Indexing ---
    print("--- Phase 1: Fast Indexing (Metadata) ---")
    # Key: (name, size, mtime), Value: list of paths
    meta_inventory = {}
    
    for root, _, filenames in os.walk(BACKUP_DIR):
        for f in filenames:
            path = os.path.join(root, f)
            try:
                stat = os.stat(path)
                # (Filename, Size, Last Modified)
                key = (f, stat.st_size, int(stat.st_mtime))
                if key not in meta_inventory:
                    meta_inventory[key] = []
                meta_inventory[key].append(path)
            except: continue

    # --- Phase 2: The Multi-Tier Sync ---
    print("--- Phase 2: Intelligent Reorganization ---")
    moved_count = 0
    
    for root, _, filenames in os.walk(SOURCE_DIR):
        for f in filenames:
            src_path = os.path.join(root, f)
            rel_path = os.path.relpath(src_path, SOURCE_DIR)
            target_backup_path = os.path.join(BACKUP_DIR, rel_path)

            # TIER 1: Already in the right place?
            if os.path.exists(target_backup_path):
                try:
                    s_stat = os.stat(src_path)
                    b_stat = os.stat(target_backup_path)
                    if (s_stat.st_size == b_stat.st_size and 
                        int(s_stat.st_mtime) == int(b_stat.st_mtime)):
                        continue # Perfect match, skip
                except: pass

            # TIER 2: Match by Metadata (Moved but not renamed)
            try:
                s_stat = os.stat(src_path)
                meta_key = (f, s_stat.st_size, int(s_stat.st_mtime))
                
                if meta_key in meta_inventory and meta_inventory[meta_key]:
                    old_path = meta_inventory[meta_key].pop(0) # Take the first match
                    
                    print(f"[METADATA MOVE] {f}")
                    if not DRY_RUN:
                        os.makedirs(os.path.dirname(target_backup_path), exist_ok=True)
                        shutil.move(old_path, target_backup_path)
                    moved_count += 1
                    continue

                # TIER 3: Deep Search (Renamed files)
                # This only happens if we can't find the name+size+date combo
                # [OPTIONAL: Add your Phase 2 Size/Hash logic here if needed]
                
            except Exception as e:
                print(f"Error: {e}")

    print(f"--- Reorg Complete. Files relocated: {moved_count} ---")

    if REMOVE_EMPTY_DIRS:
        clean_empty_dirs(BACKUP_DIR, SOURCE_DIR)

if __name__ == "__main__":
    pre_sync_reorg()
