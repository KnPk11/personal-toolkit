#!/usr/bin/env python3
"""Interactive Fuzzy Playlist Rater & Duplicate Merger (v1.0).

Indexes a Master audio library by ``artist - title`` signature, scans immediate
subfolders of a playlist parent folder for matching duplicate files (using exact
matching first, then ``thefuzz`` ``token_sort_ratio`` fuzzy matching above
``FUZZY_THRESHOLD``), prompts interactively for confirmation, sets a 4-star
Windows Explorer ``POPM`` rating (``196``) on the Master track, and deletes the
redundant duplicate copy.

Dependencies:
    pip install mutagen music-tag thefuzz

Note:
    Configure ``FOLDER_A_PARENT``, ``FOLDER_B_MASTER``, ``FUZZY_THRESHOLD``,
    and ``DRY_RUN`` below before running.
"""

import os
import sys
import music_tag
from mutagen.id3 import ID3, POPM, ID3NoHeaderError
from mutagen.mp3 import MP3

# Try to import fuzzy matching library
try:
    from thefuzz import process, fuzz
except ImportError:
    print("Library 'thefuzz' not found. Please run: pip install thefuzz")
    sys.exit(1)

# --- CONFIGURATION ---
FOLDER_A_PARENT = r'D:\Music\Playlist_Subfolders'
FOLDER_B_MASTER = r'D:\Music\Master_Library'

# 100 = Exact match only. 85 is a good baseline for fuzzy matching.
FUZZY_THRESHOLD = 60

DRY_RUN = False
# ---------------------

def get_track_signature(filepath):
    """Creates a unique ID 'artist - title' for comparison."""
    try:
        f = music_tag.load_file(filepath)
        artist = str(f['artist']).strip().lower()
        title = str(f['title']).strip().lower()

        if not artist or not title or artist == 'None' or title == 'None':
            return None
        return f"{artist} - {title}"
    except Exception:
        return None

def user_confirm(filename_a, signature_a, signature_b, score):
    """Prompts the user to confirm the match and action."""
    print(f"\n  [?] Match Found (Score: {score}%)")
    print(f"      File A (Duplicate): {filename_a}")
    print(f"      Sig  A            : {signature_a}")
    print(f"      Sig  B (Master)   : {signature_b}")
    print(f"      Action            : Set 4-Star Rating on Master & Delete File A")

    while True:
        choice = input("      Proceed? [y/n]: ").strip().lower()
        if choice == 'y':
            return True
        elif choice == 'n':
            return False

def set_rating_tag(filepath, rating_value=196):
    """
    Sets the POPULARIMETER (POPM) tag.
    196 = 4 Stars in Windows Explorer.
    """
    try:
        audio = MP3(filepath, ID3=ID3)
        if audio.tags is None: audio.add_tags()

        # We use 'Windows Media Player 9 Series' as the email string
        # because it ensures maximum compatibility with Windows Explorer,
        # though an empty string often works too.
        audio.tags.add(POPM(email='Windows Media Player 9 Series', rating=rating_value, count=0))

        audio.save(v2_version=3)
        return True

    except ID3NoHeaderError:
        try:
            audio = ID3()
            audio.add(POPM(email='Windows Media Player 9 Series', rating=rating_value, count=0))
            audio.save(filepath, v2_version=3)
            return True
        except:
            return False
    except Exception as e:
        print(f"    ! Tag Error: {e}")
        return False

def process_folders():
    print(f"--- Recursive Playlist Rater (Fuzzy Mode) ---\n")

    # 1. Map Master Library
    print(f"Indexing Master Library: {FOLDER_B_MASTER} ...")
    master_index = {}

    for root, dirs, files in os.walk(FOLDER_B_MASTER):
        for filename in files:
            if not filename.lower().endswith(('.mp3', '.flac', '.m4a')): continue
            path = os.path.join(root, filename)
            sig = get_track_signature(path)
            if sig:
                master_index[sig] = path

    master_keys = list(master_index.keys())
    print(f"-> Indexed {len(master_index)} tracks in Master.\n")

    # 2. Iterate Subfolders in A
    try:
        subfolders = [f for f in os.scandir(FOLDER_A_PARENT) if f.is_dir()]
    except FileNotFoundError:
        print(f"Error: Folder A '{FOLDER_A_PARENT}' not found.")
        return

    stats = {}

    print(f"Scanning subfolders in: {FOLDER_A_PARENT}\n")

    for folder in subfolders:
        folder_name = folder.name
        folder_path = folder.path

        print(f"--- Processing: [{folder_name}] ---")

        match_count = 0

        for root, dirs, files in os.walk(folder_path):
            for filename in files:
                if not filename.lower().endswith(('.mp3', '.flac', '.m4a')): continue

                file_path_a = os.path.join(root, filename)
                sig_a = get_track_signature(file_path_a)

                if not sig_a:
                    continue

                # --- MATCHING LOGIC ---
                match_found = False
                matched_sig_b = None
                match_score = 0

                if sig_a in master_index:
                    matched_sig_b = sig_a
                    match_score = 100
                    match_found = True
                else:
                    best_match, score = process.extractOne(sig_a, master_keys, scorer=fuzz.token_sort_ratio)
                    if score >= FUZZY_THRESHOLD:
                        matched_sig_b = best_match
                        match_score = score
                        match_found = True

                # --- ACTION LOGIC ---
                if match_found:
                    path_b = master_index[matched_sig_b]

                    if user_confirm(filename, sig_a, matched_sig_b, match_score):
                        if DRY_RUN:
                            print(f"    [DRY RUN] Operation skipped.")
                        else:
                            # 1. Set Rating
                            if set_rating_tag(path_b, rating_value=196):
                                # 2. Delete
                                try:
                                    os.remove(file_path_a)
                                    print(f"    [SUCCESS] Rated 4 Stars & Deleted.")
                                    match_count += 1
                                except Exception as e:
                                    print(f"    [ERROR] Could not delete file: {e}")
                            else:
                                print(f"    [FAIL] Could not write tags to master file.")
                    else:
                        print(f"    [SKIPPED] User cancelled.")

        stats[folder_name] = match_count
        print("")

    # 3. Final Report
    print("-" * 40)
    print("SUMMARY REPORT")
    print("-" * 40)
    total_matches = 0
    for name, count in stats.items():
        print(f"{name:<30} : {count} merged")
        total_matches += count
    print("-" * 40)
    print(f"TOTAL TRACKS PROCESSED: {total_matches}")

if __name__ == "__main__":
    process_folders()
