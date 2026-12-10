"""
AUTO-SORTING ARCHIVE CLEANUP TOOL (v1.3 — The "Survivor" Strategy)

Purpose:
    To safely separate unique and modified files from redundant duplicates
    when comparing a Trash/Archive folder against a Live/Main drive.

The Logic ("Survivor Strategy"):
    1. Prompt for the Live and Trash/Archive directory paths.
    2. Index the Live directory by file size and filename ("Size-First, Lazy-Hash").
    3. Only calculate MD5 hashes when an Archive file matches a Live file's size.
    4. Leave verified duplicates in place (safe to delete later), and auto-sort
       remaining files into <Archive>/_REVIEW_OUT/:
         - Unique_Survivors/  (brand-new files not present in Live)
         - Updated_Versions/  (same filename as a Live file, different content)
"""

import os
import hashlib
import shutil
import time
from collections import defaultdict

# --- HELPER FUNCTIONS ---

def clean_input_path(prompt):
    path = input(prompt).strip().strip('"').strip("'")
    return os.path.normpath(path)

def is_ignored(filename, review_dirname):
    """Checks if a file or the review folder itself should be skipped."""
    excluded_filenames = {'thumbs.db', '.ds_store', 'desktop.ini', review_dirname}
    excluded_extensions = {'.lnk'}
    
    if filename.lower() in excluded_filenames: return True
    _, ext = os.path.splitext(filename)
    return ext.lower() in excluded_extensions

def get_file_hash(filepath, block_size=65536):
    hasher = hashlib.md5()
    try:
        with open(filepath, 'rb') as f:
            for chunk in iter(lambda: f.read(block_size), b""):
                hasher.update(chunk)
        return hasher.hexdigest()
    except (PermissionError, OSError):
        return None

def scan_live_data(directory):
    print(f"\n--- Indexing Live Data: {directory} ---")
    size_map = defaultdict(list)
    name_map = defaultdict(list)
    file_count = 0
    
    for root, _, files in os.walk(directory):
        for file in files:
            if is_ignored(file, "_REVIEW_OUT"): continue
            path = os.path.join(root, file)
            try:
                size = os.path.getsize(path)
                size_map[size].append(path)
                name_map[file.lower()].append(path)
                file_count += 1
            except OSError: continue
            if file_count % 5000 == 0:
                print(f"\rIndexed {file_count} files...", end="")
                
    print(f"\nDone. Indexed {file_count} active files.")
    return size_map, name_map

def cleanup_empty_dirs(path):
    for root, dirs, files in os.walk(path, topdown=False):
        for name in dirs:
            dir_path = os.path.join(root, name)
            if not os.listdir(dir_path):
                os.rmdir(dir_path)

# --- MAIN EXECUTION ---

def main():
    print("=== AUTO-SORTING CLEANUP TOOL v1.3 ===")
    
    main_dir = clean_input_path("1. Enter path to current LIVE data: ")
    deleted_dir = clean_input_path("2. Enter path to TRASH/ARCHIVE data: ")

    if not all([os.path.isdir(main_dir), os.path.isdir(deleted_dir)]):
        print("\n[ERROR] Invalid paths. Please check and try again.")
        return

    # Setup internal output structure
    review_base = os.path.join(deleted_dir, "_REVIEW_OUT")
    unique_out = os.path.join(review_base, "Unique_Survivors")
    updated_out = os.path.join(review_base, "Updated_Versions")

    for p in [unique_out, updated_out]:
        os.makedirs(p, exist_ok=True)

    # 2. Build the Index
    main_size_map, main_name_map = scan_live_data(main_dir)
    main_hash_cache = {}
    
    stats = {"moved": 0, "updated": 0, "dupes": 0, "ignored": 0}
    
    print(f"\n--- Processing Archive: {deleted_dir} ---")

    for root, dirs, files in os.walk(deleted_dir):
        # Prevent the script from scanning its own output folder
        if "_REVIEW_OUT" in root:
            continue

        for file in files:
            if is_ignored(file, "_REVIEW_OUT"):
                stats["ignored"] += 1
                continue

            archive_path = os.path.join(root, file)
            try:
                archive_size = os.path.getsize(archive_path)
            except OSError: continue

            is_unique = True
            potential_matches = main_size_map.get(archive_size, [])
            
            if potential_matches:
                archive_hash = get_file_hash(archive_path)
                for main_path in potential_matches:
                    m_hash = main_hash_cache.get(main_path) or get_file_hash(main_path)
                    main_hash_cache[main_path] = m_hash
                    if archive_hash == m_hash:
                        is_unique = False
                        break

            if is_unique:
                # Check if it's a "Suspected Update" (Filename match, hash mismatch)
                is_modified = file.lower() in main_name_map
                target_root = updated_out if is_modified else unique_out
                
                rel_path = os.path.relpath(archive_path, deleted_dir)
                destination = os.path.join(target_root, rel_path)
                os.makedirs(os.path.dirname(destination), exist_ok=True)

                if os.path.exists(destination):
                    base, ext = os.path.splitext(destination)
                    destination = f"{base}_{int(time.time())}{ext}"

                try:
                    shutil.move(archive_path, destination)
                    if is_modified:
                        stats["updated"] += 1
                        print(f"[UPDATED] {rel_path}")
                    else:
                        stats["moved"] += 1
                        print(f"[NEW]     {rel_path}")
                except Exception as e:
                    print(f"Error moving {file}: {e}")
            else:
                stats["dupes"] += 1

    # Final Polish
    cleanup_empty_dirs(review_base)

    print(f"\n" + "="*40)
    print(f"CLEANUP SUMMARY")
    print(f"Location:      {review_base}")
    print(f"Duplicates:    {stats['dupes']} (Left in place)")
    print(f"New Files:     {stats['moved']} -> /Unique_Survivors")
    print(f"Updated Files: {stats['updated']} -> /Updated_Versions")
    print(f"Ignored Junk:  {stats['ignored']}")
    print("="*40)
    input("\nTask complete. Press Enter to exit...")

if __name__ == "__main__":
    main()
