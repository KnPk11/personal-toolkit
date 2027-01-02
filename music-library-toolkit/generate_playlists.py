#!/usr/bin/env python3
"""Rule-Based Smart M3U8 Playlist Generator (v1.0).

Generates ``.m3u8`` playlists on the fly (for example, when hosting guests or
parties) from a JSON tag manifest produced by the library tag indexer. Groups
subgenres into fuzzy keyword buckets (Techno, House, Chillout/Lounge, Bass)
and evaluates filter recipes combining genre groups, star ratings, virtual
playlist tags, and release years.

Note:
    Configure ``INPUT_JSON``, ``PLAYLIST_OUTPUT_DIR``, ``GENRE_GROUPS``, and
    ``RECIPES`` below before running.
"""

import json
import os
import re

# CONFIGURATION
INPUT_JSON = r"full_library_backup.json"
PLAYLIST_OUTPUT_DIR = r"Generated_Playlists"

# Include "mood" here if it also contains genre labels.
STYLE_FIELDS = ("genre",)

# --- 1. GENRE GROUPINGS (The "Fuzzy" Logic) ---
# Define your "Meta-Genres" here.
# The script checks if ANY of these keywords appear in the configured style fields.
GENRE_GROUPS = {
    "Techno_All": [
        "techno", "minimal", "detroit", "dub", "acid", "peak time", "raw", "hypnotic"
    ],
    "House_All": [
        "house", "deep", "tech house", "disco", "funky", "soulful", "lo-fi", "garage"
    ],
    "Chillout_Lounge": [
        "ambient", "downtempo", "chill", "chillout", "chillwave", "chillstep", "lounge", "trip hop", "balearic"
    ],
    "Bass_Music": [
        "drum & bass", "drum and bass", "dnb", "dubstep", "jungle", "breakbeat", "breaks"
    ]
}

# --- 2. HELPER FUNCTIONS ---
def normalize_string(text):
    """Compare whole words, including styles written with punctuation."""
    return " ".join(re.findall(r"[^\W_]+", str(text or "").casefold()))


def labels(value):
    if isinstance(value, (list, tuple)):
        for item in value:
            yield from labels(item)
    elif value:
        for item in re.split(r"[;,/]", str(value)):
            if item.strip():
                yield normalize_string(item)


def has_style(track, *keywords):
    styles = [f" {style} " for key in STYLE_FIELDS
              for style in labels(track.get(key))]
    return any(f" {normalize_string(word)} " in style
               for word in keywords for style in styles)


def match_genre(track, group_name):
    if group_name not in GENRE_GROUPS:
        print(f"Warning: Group '{group_name}' not defined in GENRE_GROUPS")
        return False
    return has_style(track, *GENRE_GROUPS[group_name])


def has_context(track, name):
    """Preserve explicit set labels in older exports without requiring comments."""
    return has_style(track, name) or any(
        normalize_string(name) in labels(track.get(key))
        for key in ("virtual_playlists", "comment")
    )


# --- 3. RECIPES ---
RECIPES = [
    {
        "name": "01_Techno_PeakTime_4Stars.m3u8",
        "filter": lambda f: (
            match_genre(f, "Techno_All")
            and f.get('rating_stars', 0) >= 4
            and has_context(f, "Peak Time")
        )
    },
    {
        "name": "02_All_House_Variations.m3u8",
        "filter": lambda f: match_genre(f, "House_All")
    },
    {
        "name": "03_Warmup_Set_Mixed_Genres.m3u8",
        "filter": lambda f: (
            (match_genre(f, "House_All") or match_genre(f, "Chillout_Lounge"))
            and has_context(f, "Warm Up")
        )
    },
    {
        "name": "04_Potential_Gems_(Unrated).m3u8",
        "filter": lambda f: (
            match_genre(f, "Techno_All")
            and f.get('rating_stars', 0) == 0
            # Matches years 2024 or 2025
            and ("2024" in str(f.get('year', '')) or "2025" in str(f.get('year', '')))
        )
    }
]

def generate_playlists():
    if not os.path.exists(INPUT_JSON):
        print("Error: JSON database not found.")
        return

    if not os.path.exists(PLAYLIST_OUTPUT_DIR):
        os.makedirs(PLAYLIST_OUTPUT_DIR)

    print("Loading library data...")
    with open(INPUT_JSON, 'r', encoding='utf-8') as f:
        data = json.load(f)

    files = data['files']
    print(f"Loaded {len(files)} tracks.")

    for recipe in RECIPES:
        playlist_name = recipe['name']
        filter_func = recipe['filter']

        matches = []
        for track in files:
            try:
                if filter_func(track):
                    full_path = os.path.join(track['folder'], track['filename'])
                    matches.append(full_path)
            except Exception:
                pass

        output_path = os.path.join(PLAYLIST_OUTPUT_DIR, playlist_name)
        with open(output_path, 'w', encoding='utf-8') as f:
            f.write("#EXTM3U\n")
            for path in matches:
                f.write(path + "\n")

        print(f" -> {playlist_name}: {len(matches)} tracks")

if __name__ == "__main__":
    generate_playlists()
