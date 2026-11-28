"""
FILE RECOVERY & ARCHIVE CLEANUP TOOL (The "Survivor" Strategy)

Purpose: 
    To safely separate "Lost/Unique" files from "Redundant/Duplicate" files 
    when comparing an Archive/Backup folder against a Live/Main drive.

The Logic ("Survivor Strategy"):
    1. We treat the DELETED_DIR as a pool of candidates.
    2. We scan the MAIN_DIR (Live Data) to see what we already possess.
    3. If a file in the Archive ALSO exists in the Main Drive (matching Size + Hash),
       it is redundant. We leave it alone (it is safe to delete later).
    4. If a file in the Archive does NOT exist in the Main Drive, it is a "Survivor."
       It is potentially a file you accidentally deleted. We MOVE it to REVIEW_DIR.

Performance Note:
    This script uses a "Size-First, Lazy-Hash" optimization. 
    It does not calculate hashes for the entire drive. It indexes file sizes first, 
    and only calculates an MD5 hash if a file in the Archive matches the 
    exact size of a file in the Main Drive. This makes it viable for Terabyte-scale drives.
"""

import os
import hashlib
import shutil
import time
from collections import defaultdict

# --- CONFIGURATION ---
# UPDATE THESE PATHS BEFORE RUNNING
MAIN_DIR = r"" # e.g. r"D:\Documents"
DELETED_DIR = r"" # e.g. r"E:\Backup_Trash\2026-01-15"
REVIEW_DIR = r"" # e.g. r"E:\Backup_Trash\2026-01-15\REVIEW"

# --- EXCLUSIONS ---
# Files to completely ignore (Case Insensitive).
# These will be left in the DELETED_DIR and treated as junk.
EXCLUDED_FILENAMES = {'thumbs.db', '.ds_store'}

# Extensions to ignore (Must include the dot).
EXCLUDED_EXTENSIONS = {'.lnk'}

# --- HELPER FUNCTIONS ---

def is_ignored(filename):
    """
    Checks if a file should be skipped based on the exclusion lists.
    
    Args:
        filename (str): The name of the file to check.
    
    Returns:
        bool: True if the file matches the excluded names or extensions.
    """
    if filename.lower() in EXCLUDED_FILENAMES: return True
    _, ext = os.path.splitext(filename)
    if ext.lower() in EXCLUDED_EXTENSIONS: return True
    return False

def get_file_hash(filepath, block_size=65536):
    """
    Calculates the MD5 hash of a file efficiently.
    
    Reads the file in blocks (default 64KB) to avoid loading large files 
    entirely into RAM.
    
    Args:
        filepath (str): Full path to the file.
        block_size (int): Size of chunks to read.
        
    Returns:
        str: Hexadecimal hash string, or None if file is unreadable.
    """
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
    """
    Scans a directory tree and creates a map of File Sizes to File Paths.
    
    This is the primary optimization. By mapping sizes first, we avoid 
    reading file contents for the vast majority of non-matching files.
    
    Args:
        directory (str): The root directory to index.
        
    Returns:
        defaultdict: { size_in_bytes: [list_of_file_paths] }
    """
    print(f"--- Indexing metadata for: {directory} ---")
    size_map = defaultdict(list)
    file_count = 0
    
    for root, dirs, files in os.walk(directory):
        for file in files:
            # We check exclusions here to speed up the index
            if is_ignored(file): continue
            
            path = os.path.join(root, file)
            try:
                size = os.path.getsize(path)
                size_map[size].append(path)
                file_count += 1
            except OSError: continue
            
            if file_count % 10000 == 0:
                print(f"\rIndexed {file_count} files...", end="")
                
    print(f"\nMetadata Scan Complete. Indexed {file_count} active files.\n")
    return size_map

def remove_junk_files(directory):
    """
    Scans for and deletes ANY file matching is_ignored().
    This handles Thumbs.db, .lnk, .tmp, etc.
    """
    print(f"--- Removing junk files in: {directory} ---")
    removed_count = 0
    for root, dirs, files in os.walk(directory):
        for file in files:
            # RE-USE LOGIC: If it's ignored, it's junk. Delete it.
            if is_ignored(file):
                path = os.path.join(root, file)
                try:
                    os.remove(path)
                    removed_count += 1
                except OSError:
                    print(f"Warning: Could not delete locked file {file}")
    
    print(f"Removed {removed_count} junk files.")

def remove_empty_dirs(directory):
    """
    Walks the directory tree bottom-up and removes empty folders.
    
    This cleans up the artifact folders left behind after files are moved out.
    Uses 'topdown=False' to ensure child directories are removed before parents.
    
    Args:
        directory (str): The root directory to clean.
    """
    print(f"--- Cleaning up empty directories in: {directory} ---")
    removed_count = 0
    
    for root, dirs, files in os.walk(directory, topdown=False):
        for name in dirs:
            dir_path = os.path.join(root, name)
            try:
                # os.rmdir only works if the directory is empty
                os.rmdir(dir_path) 
                removed_count += 1
            except OSError:
                # Directory is not empty (likely contains excluded files like Thumbs.db)
                pass
    print(f"Removed {removed_count} empty directories.")

# --- MAIN EXECUTION ---

def main():
    # 1. Setup Review Directory
    if not os.path.exists(REVIEW_DIR):
        os.makedirs(REVIEW_DIR)

    # 2. Build the Index of the Main Drive
    main_size_map = scan_sizes(MAIN_DIR)
    
    # Cache for hashes to avoid re-reading Main drive files multiple times
    main_hash_cache = {}
    
    moved_count = 0
    duplicate_count = 0
    ignored_count = 0
    
    print(f"--- Processing Archive: {DELETED_DIR} ---")

    # 3. Walk through the Archive
    for root, dirs, files in os.walk(DELETED_DIR):
        for file in files:
            if is_ignored(file):
                ignored_count += 1
                continue

            archive_path = os.path.join(root, file)
            
            try:
                archive_size = os.path.getsize(archive_path)
            except OSError:
                continue

            is_unique = False
            
            # CHECK A: Size Comparison (Fast)
            potential_matches = main_size_map.get(archive_size)

            if not potential_matches:
                is_unique = True
            else:
                # CHECK B: Hash Comparison (Slow/Lazy)
                archive_hash = get_file_hash(archive_path)
                found_match = False
                
                for main_path in potential_matches:
                    # Check our cache first
                    if main_path in main_hash_cache:
                        main_hash = main_hash_cache[main_path]
                    else:
                        main_hash = get_file_hash(main_path)
                        main_hash_cache[main_path] = main_hash
                    
                    if archive_hash == main_hash:
                        found_match = True
                        break 
                
                if not found_match:
                    is_unique = True

            # 4. Action: Move Unique Files
            if is_unique:
                # Calculate relative path to preserve folder structure
                # e.g., "Photos/2023/img.jpg"
                rel_path = os.path.relpath(archive_path, DELETED_DIR)
                
                destination = os.path.join(REVIEW_DIR, rel_path)
                
                # Ensure the destination folder exists
                dest_folder = os.path.dirname(destination)
                if not os.path.exists(dest_folder):
                    os.makedirs(dest_folder)

                # Handle filename collisions (Review folder vs Archive folder)
                if os.path.exists(destination):
                    base, ext = os.path.splitext(destination)
                    destination = f"{base}_{int(time.time())}{ext}"

                try:
                    shutil.move(archive_path, destination)
                    moved_count += 1
                    print(f"[MOVED] {rel_path}")
                except Exception as e:
                    print(f"Error moving {file}: {e}")
            else:
                duplicate_count += 1

    # 5. Final Cleanup of empty folders
    remove_junk_files(DELETED_DIR)
    remove_empty_dirs(DELETED_DIR)

    # 6. Final Report
    print(f"\n" + "="*30)
    print(f"SUMMARY")
    print(f"="*30)
    print(f"Ignored Files: {ignored_count}")
    print(f"Duplicates (Safe in Archive): {duplicate_count}")
    print(f"UNIQUE FILES (Moved to Review): {moved_count}")
    print(f"="*30)
    
    if moved_count > 0:
        print(f"\nAction Item: Check '{REVIEW_DIR}'. Folder structure has been preserved.")
    else:
        print("\nClean sweep! No unique files found.")
    
    # Prevent window from closing immediately
    input("\nPress Enter to exit...")

if __name__ == "__main__":
    main()
