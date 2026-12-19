#!/usr/bin/env python3
"""Recursive Playlist Folder-to-Comment ID3 Tagger & Deduplicator (v1.0).

Indexes a Master audio library by ``artist - title`` signature, scans immediate
subfolders of a playlist/subgenre parent folder for matching duplicate files,
appends each subfolder's name to the Master track's ID3 ``COMM`` (Comment) tag
using a ``; `` separator (avoiding duplicate entries), and removes the redundant
duplicate copy once tagged.

Dependencies:
    pip install mutagen music-tag

Note:
    Configure ``FOLDER_A_PARENT``, ``FOLDER_B_MASTER``, and ``DRY_RUN`` below
    before running (set ``DRY_RUN = True`` first to preview matches safely).
"""

import os
import music_tag
from mutagen.id3 import ID3, COMM, ID3NoHeaderError
from mutagen.mp3 import MP3

# --- CONFIGURATION ---
# Point this to the PARENT folder containing your playlist folders
# Example: If you have ".../By subgenre/House" and ".../By subgenre/Techno",
# point this to ".../By subgenre"
FOLDER_A_PARENT = r'D:\Music\Playlist_Subfolders'

# The "Master" folder containing the files you want to keep/tag
FOLDER_B_MASTER = r'D:\Music\Master_Library'

DRY_RUN = False  # Set to False to actually modify/delete
# ---------------------

def get_track_signature(filepath):
    """Creates a unique ID 'artist - title' to find duplicates."""
    try:
        f = music_tag.load_file(filepath)
        artist = str(f['artist']).strip().lower()
        title = str(f['title']).strip().lower()

        # Filter out bad tags or "None" strings
        if not artist or not title or artist == 'None' or title == 'None':
            return None
        return f"{artist} - {title}"
    except Exception:
        return None

def append_comment_tag(filepath, text_to_append):
    """Appends text to the comment tag using a semicolon separator."""
    try:
        audio = MP3(filepath, ID3=ID3)
        if audio.tags is None: audio.add_tags()

        # 1. Get existing comment
        existing_text = ""
        comm_frames = audio.tags.getall("COMM")
        if comm_frames:
            existing_text = str(comm_frames[0].text[0])

        # 2. Avoid duplicate tags
        # Check if the exact tag is already inside (e.g. prevent "House; House")
        # We split by semicolon to check exact matches
        current_tags = [t.strip() for t in existing_text.split(';')] if existing_text else []

        if text_to_append in current_tags:
            return True # Tag exists, proceed as success

        # 3. Combine
        if existing_text:
            final_text = f"{existing_text}; {text_to_append}"
        else:
            final_text = text_to_append

        # 4. Write
        audio.tags.add(COMM(encoding=3, lang='eng', desc='', text=[final_text]))
        audio.save(v2_version=3)
        return True

    except ID3NoHeaderError:
        try:
            audio = ID3()
            audio.add(COMM(encoding=3, lang='eng', desc='', text=[text_to_append]))
            audio.save(filepath, v2_version=3)
            return True
        except:
            return False
    except Exception as e:
        print(f"    ! Tag Error: {e}")
        return False

def process_folders():
    print(f"--- Recursive Playlist Tagger (Dry Run: {DRY_RUN}) ---\n")

    # 1. Map Master Library (Folder B)
    print(f"Indexing Master Library: {FOLDER_B_MASTER} ...")
    master_index = {} # format: { 'artist - title': 'full/path/to/file.mp3' }

    for root, dirs, files in os.walk(FOLDER_B_MASTER):
        for filename in files:
            if not filename.lower().endswith(('.mp3', '.flac', '.m4a')): continue
            path = os.path.join(root, filename)
            sig = get_track_signature(path)
            if sig: master_index[sig] = path

    print(f"-> Indexed {len(master_index)} tracks in Master.\n")

    # 2. Iterate Subfolders in A
    # Get list of immediate subdirectories in the Parent Folder
    try:
        subfolders = [f for f in os.scandir(FOLDER_A_PARENT) if f.is_dir()]
    except FileNotFoundError:
        print(f"Error: Folder A '{FOLDER_A_PARENT}' not found.")
        return

    stats = {} # To track matches per folder

    print(f"Scanning subfolders in: {FOLDER_A_PARENT}\n")

    for folder in subfolders:
        folder_name = folder.name
        folder_path = folder.path
        tag_text = folder_name # Use the folder name as the tag

        print(f"--- Processing: [{folder_name}] ---")

        match_count = 0

        # Walk through the subfolder (in case it has its own sub-folders)
        for root, dirs, files in os.walk(folder_path):
            for filename in files:
                if not filename.lower().endswith(('.mp3', '.flac', '.m4a')): continue

                file_path_a = os.path.join(root, filename)
                sig_a = get_track_signature(file_path_a)

                if sig_a and sig_a in master_index:
                    path_b = master_index[sig_a]
                    match_count += 1

                    if DRY_RUN:
                        print(f"  [MATCH] {filename} -> Tag Master with '{tag_text}' & Delete Duplicate")
                    else:
                        # 1. Update Tag on Master File
                        if append_comment_tag(path_b, tag_text):
                            # 2. Delete Duplicate if tag success
                            try:
                                os.remove(file_path_a)
                                print(f"  [MERGED] {filename}")
                            except Exception as e:
                                print(f"  [ERROR] Could not delete {filename}: {e}")
                        else:
                            print(f"  [FAIL] Could not update tag for {filename}")

        stats[folder_name] = match_count
        if match_count == 0:
            print("  (No matches found in this folder)")
        print("")

    # 3. Final Report
    print("-" * 40)
    print("SUMMARY REPORT")
    print("-" * 40)
    total_matches = 0
    for name, count in stats.items():
        print(f"{name:<30} : {count} matches")
        total_matches += count
    print("-" * 40)
    print(f"TOTAL TRACKS PROCESSED: {total_matches}")
    if DRY_RUN:
        print("\nThis was a DRY RUN. Set DRY_RUN = False to apply changes.")

if __name__ == "__main__":
    process_folders()
