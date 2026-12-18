#!/usr/bin/env python3
"""
File Sampler Script (v1.0)
==========================

Description:
    Randomly samples files from a specified source directory and copies them
    to a destination directory. Filters files based on defined media groups
    (Video, Images, Audio) and configurable extensions.

Features:
    - Random sampling of files up to a specific count per category.
    - Options to flatten the directory structure or maintain the source tree.
    - Options to group output into subfolders by category.
    - Handles filename collisions by auto-renaming duplicates in the destination.

Usage:
    Run the script and follow the prompts to enter your Source and Destination paths.
"""

import os
import random
import shutil
from pathlib import Path

# --- Configuration ---

# True = Move files out of their subfolders (all in one place or category folder).
# False = Maintain the original folder structure relative to the source.
FLATTEN_FILES = True

# True = Create subfolders for "video", "images", "audio" in the destination.
# False = Mix everything together in the root destination.
GROUP_BY_CATEGORY = True

MEDIA_CONFIG = {
    "video": {
        "extensions": [".mp4", ".flv", ".mkv", ".avi", ".mov", ".wmv"],
        "count": 35
    },
    "images": {
        "extensions": [".jpg", ".jpeg", ".png", ".bmp", ".webp"],
        "count": 100
    },
    "audio": {
        "extensions": [".mp3", ".opus", ".wav", ".flac", ".m4a"],
        "count": 50
    }
}

def get_unique_path(directory, filename):
    """
    Generates a unique path in the destination directory to prevent overwrites.
    If 'file.txt' exists, it returns 'file_1.txt', 'file_2.txt', etc.
    """
    dest_path = Path(directory)
    file_path = dest_path / filename

    if not file_path.exists():
        return file_path

    stem = file_path.stem
    suffix = file_path.suffix
    counter = 1

    while file_path.exists():
        new_name = f"{stem}_{counter}{suffix}"
        file_path = dest_path / new_name
        counter += 1

    return file_path

def get_user_path(prompt_text, must_exist=True):
    """
    Prompts the user for a path, strips quotes (common in Windows copy-paste),
    and validates existence if required.
    """
    while True:
        user_input = input(prompt_text).strip()

        # Remove surrounding quotes if the user pasted as "C:\Path"
        if len(user_input) >= 2 and user_input.startswith('"') and user_input.endswith('"'):
            user_input = user_input[1:-1]

        path_obj = Path(user_input)

        if must_exist and not path_obj.exists():
            print(f"Error: The path '{path_obj}' does not exist. Please try again.")
            continue

        return path_obj

def sample_by_group(source_dir, dest_dir, media_groups, flatten=False, group_by_category=False):
    """
    Main logic to find, sample, and copy files.
    """
    source_path = Path(source_dir)
    dest_path = Path(dest_dir)

    print(f"\nScanning source: {source_path}")
    print(f"Destination: {dest_path}\n")

    for category, config in media_groups.items():
        extensions = config['extensions']
        count = config['count']

        # 1. Collect all files for this category
        all_category_files = []
        # Case insensitive search using string manipulation on suffix if needed,
        # but rglob is generally efficient.
        for ext in extensions:
            # Note: rglob is case-sensitive on Linux, usually case-insensitive on Windows.
            found = [f for f in source_path.rglob(f'*{ext}') if f.is_file()]
            all_category_files.extend(found)

        # 2. Determine sample
        total_found = len(all_category_files)
        actual_count = min(total_found, count)

        if total_found > 0:
            sampled_files = random.sample(all_category_files, actual_count)
        else:
            sampled_files = []

        print(f"--- Processing Group '{category}': Found {total_found}, Copying {actual_count} ---")

        # Determine the base folder for this specific category
        if group_by_category:
            current_dest_root = dest_path / category
        else:
            current_dest_root = dest_path

        # 3. Copy files
        for file_path in sampled_files:
            try:
                if flatten:
                    # Flatten: Put files directly into the category folder (or root)
                    current_dest_root.mkdir(parents=True, exist_ok=True)
                    target_path = get_unique_path(current_dest_root, file_path.name)
                else:
                    # Structure: Maintain relative path (inside the category folder or root)
                    relative_path = file_path.relative_to(source_path)
                    target_path = current_dest_root / relative_path
                    target_path.parent.mkdir(parents=True, exist_ok=True)

                shutil.copy2(file_path, target_path)
            except Exception as e:
                print(f"Failed to copy {file_path.name}: {e}")

if __name__ == "__main__":
    print("--- File Sampler Tool ---")

    # Prompt for Source (Must exist)
    src_input = get_user_path("Enter the SOURCE directory path: ", must_exist=True)

    # Prompt for Destination (Does not need to exist yet, script creates it)
    dest_input = get_user_path("Enter the DESTINATION directory path: ", must_exist=False)

    sample_by_group(src_input, dest_input, MEDIA_CONFIG,
                    flatten=FLATTEN_FILES,
                    group_by_category=GROUP_BY_CATEGORY)

    print("\nJob Complete!")
