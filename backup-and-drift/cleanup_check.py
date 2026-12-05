"""
FILE RECOVERY & ARCHIVE CLEANUP TOOL (The "Survivor" Strategy)

Purpose:
    To safely separate "Lost/Unique" files from "Redundant/Duplicate" files
    when comparing an Archive/Backup folder against a Live/Main drive.

The Logic ("Survivor Strategy"):
    1. Prompt for the Live, Trash/Archive, and Review directory paths.
    2. Index the Live directory by file size first ("Size-First, Lazy-Hash").
    3. Only calculate MD5 hashes when an Archive file matches a Live file's size.
    4. Leave verified duplicates in the Archive (safe to delete later) and move
       unique "Survivors" into the Review folder, preserving folder structure.
"""

import os
import hashlib
import shutil
import time
from collections import defaultdict

# --- HELPER FUNCTIONS ---

def clean_input_path(prompt):
    """
    Prompts the user for a path and strips quotes/whitespace.
    """
    path = input(prompt).strip().strip('"').strip("'")
    return os.path.normpath(path)

def is_ignored(filename):
    """Checks if a file should be skipped based on exclusion lists."""
    excluded_filenames = {'thumbs.db', '.ds_store'}
    excluded_extensions = {'.lnk'}
    
    if filename.lower() in excluded_filenames: return True
    _, ext = os.path.splitext(filename)
    if ext.lower() in excluded_extensions: return True
    return False

def get_file_hash(filepath, block_size=65536):
    """Calculates MD5 hash efficiently in blocks to save RAM."""
    hasher = hashlib.md5()
    try:
        with open(filepath, 'rb') as f:
            buf = f.read(block_size)
            while len(buf) > 0:
                hasher.update(buf)
                buf = f.read(block_size)
        return hasher.hexdigest()
    except (PermissionError, OSError):
        return None

def scan_sizes(directory):
    """Indexes file sizes to avoid unnecessary hashing."""
    print(f"\n--- Indexing Live Data: {directory} ---")
    size_map = defaultdict(list)
    file_count = 0
    
    for root, dirs, files in os.walk(directory):
        for file in files:
            if is_ignored(file): continue
            path = os.path.join(root, file)
            try:
                size = os.path.getsize(path)
                size_map[size].append(path)
                file_count += 1
            except OSError: continue
            if file_count % 10000 == 0:
                print(f"\rIndexed {file_count} files...", end="")
                
    print(f"\nDone. Indexed {file_count} active files.")
    return size_map

# --- MAIN EXECUTION ---

def main():
    print("=== FILE RECOVERY & ARCHIVE CLEANUP TOOL ===")
    print("This script finds unique files in your Archive and moves them to a Review folder.\n")

    # 1. Interactive Path Selection
    main_dir = clean_input_path("1. Enter path to current LIVE data to compare against: ")
    deleted_dir = clean_input_path("2. Enter path to TRASH data (The folder to check for lost files): ")
    review_dir = clean_input_path("3. Enter path to REVIEW folder (Where unique 'Survivors' will be moved): ")

    if not all([os.path.isdir(main_dir), os.path.isdir(deleted_dir)]):
        print("\n[ERROR] One or more paths are invalid. Please check your folders and try again.")
        input("Press Enter to exit...")
        return

    if not os.path.exists(review_dir):
        os.makedirs(review_dir)

    # 2. Build the Index
    main_size_map = scan_sizes(main_dir)
    main_hash_cache = {}
    
    moved_count = 0
    duplicate_count = 0
    ignored_count = 0
    
    print(f"\n--- Processing Archive: {deleted_dir} ---")

    # 3. The "Survivor" Logic
    for root, dirs, files in os.walk(deleted_dir):
        # Skip the review directory if it's inside the deleted directory
        if os.path.commonpath([root, review_dir]) == review_dir:
            continue

        for file in files:
            if is_ignored(file):
                ignored_count += 1
                continue

            archive_path = os.path.join(root, file)
            try:
                archive_size = os.path.getsize(archive_path)
            except OSError: continue

            is_unique = False
            potential_matches = main_size_map.get(archive_size)

            if not potential_matches:
                is_unique = True
            else:
                archive_hash = get_file_hash(archive_path)
                found_match = False
                for main_path in potential_matches:
                    m_hash = main_hash_cache.get(main_path) or get_file_hash(main_path)
                    main_hash_cache[main_path] = m_hash
                    
                    if archive_hash == m_hash:
                        found_match = True
                        break 
                if not found_match:
                    is_unique = True

            # 4. Move Survivors
            if is_unique:
                rel_path = os.path.relpath(archive_path, deleted_dir)
                destination = os.path.join(review_dir, rel_path)
                
                os.makedirs(os.path.dirname(destination), exist_ok=True)

                if os.path.exists(destination):
                    base, ext = os.path.splitext(destination)
                    destination = f"{base}_{int(time.time())}{ext}"

                try:
                    shutil.move(archive_path, destination)
                    moved_count += 1
                    print(f"[SAVED] {rel_path}")
                except Exception as e:
                    print(f"Error moving {file}: {e}")
            else:
                duplicate_count += 1

    # 5. Summary Report
    print(f"\n" + "="*30)
    print(f"CLEANUP SUMMARY")
    print(f"Ignored/Junk: {ignored_count}")
    print(f"Duplicates:   {duplicate_count} (Safe to delete)")
    print(f"Survivors:    {moved_count} (Moved to Review)")
    print("="*30)
    
    input("\nTask complete. Press Enter to exit...")

if __name__ == "__main__":
    main()
