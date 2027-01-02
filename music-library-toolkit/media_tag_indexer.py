#!/usr/bin/env python3
"""
MP3 Metadata Indexer & Backup Tool (v1.0)
=========================================

Description:
    Recursively scans a specified directory for MP3 files and extracts
    comprehensive ID3 metadata—including standard tags (Artist, Title, Album,
    Genre, Year) as well as Windows Explorer Star Ratings (POPM), Mood
    (standard ID3v2.4 TMOO and Mp3tag TXXX:Mood), and Comments. Results are
    saved to a human-readable JSON file serving both as a lightweight metadata
    backup and as the fast query index for generate_playlists.py.

Features:
    - Unicode/Cyrillic-safe console printing and UTF-8 JSON export.
    - Robust extraction of 'Mood' tags from both standard and user-defined frames.
    - Decodes raw POPM byte values into 1-5 Star ratings.
    - Exports a 'full_library_backup.json' manifest.

Dependencies:
    - mutagen (pip install mutagen)

Usage:
    Configure the 'DIRECTORY' variable within the script, then run.
"""

import os
import json
import sys
from datetime import datetime
from mutagen.id3 import ID3, POPM, COMM, TXXX

# CONFIGURATION
DIRECTORY = r"D:\Music\Master_Library"
OUTPUT_FILE = 'full_library_backup.json'

# --- FIX FOR UNICODE/CYRILLIC ERRORS ---
try:
    sys.stdout.reconfigure(encoding='utf-8')
except AttributeError:
    pass

def safe_print(text):
    try:
        print(text)
    except UnicodeEncodeError:
        print(text.encode('ascii', 'replace').decode('ascii'))

def get_tag_text(audio, frame_id):
    """Helper to safely extract text from a specific standard ID3 frame."""
    if frame_id in audio:
        text_list = [str(x) for x in audio[frame_id].text]
        return "; ".join(audio[frame_id].genres) if frame_id == "TCON" else ", ".join(text_list)
    return None

def get_mood(audio):
    """
    Tries to find Mood in two places:
    1. The standard ID3v2.4 'TMOO' frame.
    2. The 'TXXX' (User Defined) frame with description 'Mood' (Used by Mp3tag).
    """
    # 1. Check Standard TMOO
    if 'TMOO' in audio:
        return "; ".join(str(x) for x in audio['TMOO'].text)

    # 2. Check TXXX frames (User Defined Text)
    # We loop through all tags to find a TXXX frame where desc is 'mood'
    for frame in audio.values():
        # Check if it is a TXXX frame and the description matches 'mood' (case-insensitive)
        if isinstance(frame, TXXX) and frame.desc.lower() == 'mood':
            return "; ".join(str(x) for x in frame.text)

    return None

def get_comment_text(audio):
    comm_frames = [f for f in audio.values() if isinstance(f, COMM)]
    if comm_frames:
        return str(comm_frames[0].text[0])
    return None

def get_star_rating(audio):
    popm_frames = [f for f in audio.values() if isinstance(f, POPM)]
    if not popm_frames:
        return 0, 0

    preferred = next((f for f in popm_frames
                      if f.email == "Windows Media Player 9 Series"), popm_frames[0])
    rating_value = preferred.rating

    if rating_value >= 248: return 5, rating_value
    if rating_value >= 192:  # Accept both 192 and 196 for four stars.
        return 4, rating_value
    if rating_value >= 128: return 3, rating_value
    if rating_value >= 64:  return 2, rating_value
    if rating_value >= 1:   return 1, rating_value
    return 0, rating_value

def create_full_manifest(directory):
    manifest = {
        "scan_date": str(datetime.now()),
        "root_directory": directory,
        "files": []
    }

    safe_print(f"Scanning tags recursively in {directory}...")

    for root, dirs, files in os.walk(directory):
        for filename in files:
            if filename.lower().endswith(".mp3"):
                full_path = os.path.join(root, filename)

                try:
                    audio = ID3(full_path)
                    stars, raw_rating = get_star_rating(audio)

                    file_data = {
                        "filename": filename,
                        "folder": root,
                        "rating_stars": stars,
                        "rating_raw": raw_rating,
                        "title": get_tag_text(audio, 'TIT2'),
                        "artist": get_tag_text(audio, 'TPE1'),
                        "album": get_tag_text(audio, 'TALB'),
                        "genre": get_tag_text(audio, 'TCON'),
                        "year": get_tag_text(audio, 'TDRC'),
                        "mood": get_mood(audio),            # [UPDATED] Uses robust lookup
                        "comment": get_comment_text(audio)
                    }

                    manifest["files"].append(file_data)

                except Exception as e:
                    safe_print(f"Could not read tags for {filename}: {e}")
                    manifest["files"].append({
                        "filename": filename,
                        "folder": root,
                        "error": str(e)
                    })

    return manifest

if __name__ == "__main__":
    if os.path.exists(DIRECTORY):
        data = create_full_manifest(DIRECTORY)

        with open(OUTPUT_FILE, 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=4, ensure_ascii=False)

        safe_print(f"Backup complete! {len(data['files'])} files indexed to {OUTPUT_FILE}")
    else:
        safe_print("Directory not found.")
