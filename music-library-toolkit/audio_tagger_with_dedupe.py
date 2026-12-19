#!/usr/bin/env python3
"""Audio Tagger & Playlist-Folder Deduplicator (v1.0).

Purpose
-------
When curating a DJ or personal music collection, it is common to end up with
separate "playlist" or "subgenre" folders (e.g. ``Peak Time/``, ``Warm Up/``,
``Spotlight/``) containing physical duplicate copies of tracks that already
exist in your main Master music library.

This tool migrates that folder-based organisation into proper ID3 tags on your
Master files and cleans up the redundant copies:

  Before:
    D:\\Playlists\\Peak Time\\Bicep - Glue.mp3      (duplicate copy)
    D:\\Playlists\\Warm Up\\Bicep - Glue.mp3        (duplicate copy)
    K:\\Master_Library\\Bicep - Glue.mp3            (master copy to keep)

  After (--append-comment --stars 4 --apply):
    K:\\Master_Library\\Bicep - Glue.mp3            -> Comment: "Peak Time; Warm Up"
                                                       Rating : 4 stars (original mtime kept)
    D:\\Playlists\\...\\Bicep - Glue.mp3            -> duplicate copies deleted
                                                       (tracks NOT in Master are left untouched)

Common Use Cases
----------------
  1. Convert physical playlist folders into tags: Append each subfolder's name
     into the Master track's ``; ``-separated Comment tag (``--append-comment``)
     so ``generate_playlists.py`` can build ``.m3u8`` playlists without duplicate MP3s.
  2. Rate tracks from a "Favourites / Spotlight" folder: Apply a 1-5 star
     Windows Explorer ``POPM`` rating (``--stars 4``) to every Master track
     found in a folder—using ``--fuzzy 85`` to catch slight artist/title
     variations interactively—then delete the duplicate files.
  3. Tag Master tracks from a USB stick without deleting (``--keep-duplicates``):
     Sync folder tags/ratings back onto Master whilst leaving Folder A intact.

Safety
------
  - Runs in **read-only dry-run mode by default** (pass ``--apply`` to execute).
  - Preserves each Master file's original modification timestamp (``mtime``)
    so chronological "date downloaded" sorting is never disrupted.
  - Only deletes a duplicate copy if its match exists in Master and the tag
    write succeeds; unique tracks in Folder A are never deleted.

Dependencies:
    pip install mutagen          # required for reading/writing audio tags
    pip install thefuzz          # optional (falls back to stdlib difflib)
"""

from __future__ import annotations

import argparse
import difflib
import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Mapping, Sequence

__version__ = "1.0.0"

AUDIO_EXTENSIONS = (".mp3", ".flac", ".m4a", ".ogg", ".opus")

# Windows Media Player / Windows Explorer POPM byte values (1-5 stars)
STAR_TO_POPM: dict[int, int] = {
    1: 1,
    2: 64,
    3: 128,
    4: 196,
    5: 255,
}


@dataclass
class FolderMergeStats:
    exact_matches: int = 0
    fuzzy_matches: int = 0
    merged: int = 0
    skipped_user: int = 0
    errors: int = 0


@dataclass
class MergeReport:
    master_indexed: int = 0
    folders: dict[str, FolderMergeStats] = field(default_factory=dict)


def _token_sort_key(text: str) -> str:
    tokens = re.findall(r"\w+", text.lower())
    tokens.sort()
    return " ".join(tokens)


def token_sort_score(sig_a: str, sig_b: str) -> int:
    """Compute 0-100 token-sort similarity (uses thefuzz if installed, else stdlib difflib)."""
    try:
        from thefuzz import fuzz  # type: ignore[import-not-found]

        return int(fuzz.token_sort_ratio(sig_a, sig_b))
    except ImportError:
        norm_a = _token_sort_key(sig_a)
        norm_b = _token_sort_key(sig_b)
        if not norm_a and not norm_b:
            return 100
        if not norm_a or not norm_b:
            return 0
        return int(round(difflib.SequenceMatcher(None, norm_a, norm_b).ratio() * 100))


def find_best_fuzzy_match(
    sig_a: str,
    master_keys: Sequence[str],
    scorer: Callable[[str, str], int] = token_sort_score,
) -> tuple[str | None, int]:
    """Return (best_matching_signature, score) across master_keys."""
    if not master_keys:
        return None, 0
    try:
        from thefuzz import fuzz, process  # type: ignore[import-not-found]

        if scorer is token_sort_score:
            match = process.extractOne(sig_a, master_keys, scorer=fuzz.token_sort_ratio)
            if match:
                return str(match[0]), int(match[1])
            return None, 0
    except ImportError:
        pass

    best_key: str | None = None
    best_score = -1
    for candidate in master_keys:
        score = scorer(sig_a, candidate)
        if score > best_score:
            best_score = score
            best_key = candidate
    return best_key, max(0, best_score)


def combine_comment_tags(existing_text: str | None, tag_to_append: str) -> tuple[str, bool]:
    """Append tag_to_append to a '; '-delimited comment string if not already present.

    Returns ``(updated_text, changed)``.
    """
    clean_new = tag_to_append.strip()
    if not existing_text or not existing_text.strip():
        return clean_new, bool(clean_new)

    current_tags = [part.strip() for part in existing_text.split(";") if part.strip()]
    if any(part.lower() == clean_new.lower() for part in current_tags):
        return "; ".join(current_tags), False

    current_tags.append(clean_new)
    return "; ".join(current_tags), True


def read_track_signature(filepath: Path) -> str | None:
    """Read normalised 'artist - title' signature via mutagen."""
    try:
        import mutagen  # type: ignore[import-not-found]
    except ImportError as exc:
        raise RuntimeError("Missing dependency 'mutagen'. Install with: pip install mutagen") from exc

    try:
        audio = mutagen.File(str(filepath), easy=True)
        if audio is None or not audio.tags:
            return None
        artist_vals = audio.tags.get("artist") or []
        title_vals = audio.tags.get("title") or []
        artist = str(artist_vals[0]).strip().lower() if artist_vals else ""
        title = str(title_vals[0]).strip().lower() if title_vals else ""
        if not artist or not title or artist == "none" or title == "none":
            return None
        return f"{artist} - {title}"
    except Exception:
        return None


def update_master_tags(
    filepath: Path,
    *,
    comment_to_append: str | None = None,
    stars: int | None = None,
    preserve_mtime: bool = True,
) -> bool:
    """Write ID3 COMM and/or POPM star rating to a Master track via mutagen."""
    try:
        import mutagen  # type: ignore[import-not-found]
        from mutagen.id3 import COMM, ID3, ID3NoHeaderError, POPM  # type: ignore[import-not-found]
        from mutagen.mp3 import MP3  # type: ignore[import-not-found]
    except ImportError as exc:
        raise RuntimeError("Missing dependency 'mutagen'. Install with: pip install mutagen") from exc

    orig_stat = os.stat(filepath) if preserve_mtime else None

    try:
        if filepath.suffix.lower() == ".mp3":
            try:
                audio = MP3(str(filepath), ID3=ID3)
                if audio.tags is None:
                    audio.add_tags()
                tags = audio.tags
            except ID3NoHeaderError:
                tags = ID3()
                audio = None

            assert tags is not None

            if comment_to_append:
                comm_frames = tags.getall("COMM")
                existing = str(comm_frames[0].text[0]) if (comm_frames and comm_frames[0].text) else ""
                lang = comm_frames[0].lang if comm_frames else "eng"
                desc = comm_frames[0].desc if comm_frames else ""
                merged_text, changed = combine_comment_tags(existing, comment_to_append)
                if changed or not comm_frames:
                    tags.add(COMM(encoding=3, lang=lang, desc=desc, text=[merged_text]))

            if stars is not None:
                rating_byte = STAR_TO_POPM[stars]
                tags.add(POPM(email="Windows Media Player 9 Series", rating=rating_byte, count=0))

            if audio is not None:
                audio.save(v2_version=3)
            else:
                tags.save(str(filepath), v2_version=3)
        else:
            # Non-MP3 fallback (.flac, .m4a, .ogg, .opus) for comment tagging
            easy_audio = mutagen.File(str(filepath), easy=True)
            if easy_audio is None:
                return False
            if easy_audio.tags is None:
                easy_audio.add_tags()
            if comment_to_append:
                existing_list = easy_audio.tags.get("comment") or []
                existing = str(existing_list[0]) if existing_list else ""
                merged_text, changed = combine_comment_tags(existing, comment_to_append)
                if changed:
                    easy_audio.tags["comment"] = [merged_text]
            if stars is not None and filepath.suffix.lower() != ".mp3":
                # POPM is ID3/MP3-specific; store portable RATING=1..5 tag on Vorbis/FLAC when applicable
                try:
                    easy_audio.tags["rating"] = [str(stars)]
                except Exception:
                    pass
            easy_audio.save()

        if orig_stat is not None:
            os.utime(filepath, (orig_stat.st_atime, orig_stat.st_mtime))
        return True
    except Exception as exc:
        print(f"    ! Tag Error on {filepath.name}: {exc}")
        return False


def _default_confirm_prompt(
    filename_a: str,
    sig_a: str,
    sig_b: str,
    score: int,
    action_desc: str,
) -> str:
    """Interactive prompt returning 'y' (yes), 'n' (no), 'a' (yes to all), or 'q' (quit)."""
    print(f"\n  [?] Match Found (Score: {score}%)")
    print(f"      Duplicate (Folder A): {filename_a}")
    print(f"      Signature A         : {sig_a}")
    print(f"      Master    (Folder B): {sig_b}")
    print(f"      Planned Action      : {action_desc}")
    while True:
        ans = input("      Proceed? [y = yes / n = skip / a = yes to all / q = quit]: ").strip().lower()
        if ans in ("y", "n", "a", "q"):
            return ans


def merge_playlist_folders(
    playlists_parent: Path,
    master_dir: Path,
    *,
    append_comment: bool = True,
    stars: int | None = None,
    fuzzy_threshold: int | None = None,
    confirm_all: bool = False,
    apply_changes: bool = False,
    keep_duplicates: bool = False,
    preserve_mtime: bool = True,
    signature_reader: Callable[[Path], str | None] = read_track_signature,
    tag_updater: Callable[..., bool] = update_master_tags,
    confirm_fn: Callable[[str, str, str, int, str], str] = _default_confirm_prompt,
) -> MergeReport:
    """Index master_dir and merge metadata from immediate subfolders of playlists_parent."""
    master_root = master_dir.resolve()
    playlists_root = playlists_parent.resolve()

    if not master_root.is_dir():
        raise FileNotFoundError(f"Master directory not found: {master_root}")
    if not playlists_root.is_dir():
        raise FileNotFoundError(f"Playlists parent directory not found: {playlists_root}")

    mode_banner = "APPLY (LIVE)" if apply_changes else "DRY-RUN (preview only; pass --apply to execute)"
    print(f"--- Playlist Folder Merger [{mode_banner}] ---")
    print(f"Indexing Master Library: {master_root} ...")

    master_index: dict[str, Path] = {}
    for root, dirnames, filenames in os.walk(master_root):
        dirnames.sort()
        for fname in sorted(filenames):
            if not fname.lower().endswith(AUDIO_EXTENSIONS):
                continue
            fpath = Path(root) / fname
            sig = signature_reader(fpath)
            if sig:
                master_index[sig] = fpath

    master_keys = list(master_index.keys())
    report = MergeReport(master_indexed=len(master_index))
    print(f"-> Indexed {len(master_index)} track(s) in Master.\n")

    subfolders = sorted(
        (entry for entry in os.scandir(playlists_root) if entry.is_dir()),
        key=lambda e: e.name.lower(),
    )

    auto_accept_remaining = False
    quit_requested = False

    for folder in subfolders:
        if quit_requested:
            break
        folder_name = folder.name
        stats = FolderMergeStats()
        report.folders[folder_name] = stats
        print(f"--- Processing: [{folder_name}] ---")

        for root, dirnames, filenames in os.walk(folder.path):
            if quit_requested:
                break
            dirnames.sort()
            for fname in sorted(filenames):
                if not fname.lower().endswith(AUDIO_EXTENSIONS):
                    continue

                dup_path = (Path(root) / fname).resolve()
                sig_a = signature_reader(dup_path)
                if not sig_a:
                    continue

                matched_sig: str | None = None
                score = 0
                is_fuzzy = False

                if sig_a in master_index:
                    matched_sig = sig_a
                    score = 100
                elif fuzzy_threshold is not None:
                    best_key, best_score = find_best_fuzzy_match(sig_a, master_keys)
                    if best_key is not None and best_score >= fuzzy_threshold:
                        matched_sig = best_key
                        score = best_score
                        is_fuzzy = True

                if matched_sig is None:
                    continue

                master_track = master_index[matched_sig]
                if dup_path == master_track.resolve():
                    # Never treat the Master file itself as a duplicate to delete
                    continue

                if is_fuzzy:
                    stats.fuzzy_matches += 1
                else:
                    stats.exact_matches += 1

                actions: list[str] = []
                if append_comment:
                    actions.append(f"append comment '{folder_name}'")
                if stars is not None:
                    actions.append(f"rate {stars}* (POPM={STAR_TO_POPM[stars]})")
                if not keep_duplicates:
                    actions.append("delete duplicate")
                action_desc = " + ".join(actions)

                needs_prompt = (is_fuzzy or confirm_all) and not auto_accept_remaining
                if needs_prompt:
                    decision = confirm_fn(fname, sig_a, matched_sig, score, action_desc)
                    if decision == "q":
                        print("    [QUIT] Stopping early at user request.")
                        quit_requested = True
                        break
                    if decision == "n":
                        print("    [SKIPPED] User skipped match.")
                        stats.skipped_user += 1
                        continue
                    if decision == "a":
                        auto_accept_remaining = True

                if not apply_changes:
                    kind_tag = f"FUZZY {score}%" if is_fuzzy else "EXACT"
                    print(f"  [DRY-RUN {kind_tag}] {fname} -> {master_track.name} ({action_desc})")
                    stats.merged += 1
                    continue

                ok = tag_updater(
                    master_track,
                    comment_to_append=folder_name if append_comment else None,
                    stars=stars,
                    preserve_mtime=preserve_mtime,
                )
                if not ok:
                    print(f"  [FAIL] Could not update tags on Master track: {master_track.name}")
                    stats.errors += 1
                    continue

                if not keep_duplicates:
                    try:
                        dup_path.unlink()
                        print(f"  [MERGED] {fname} -> {master_track.name} ({action_desc})")
                    except OSError as exc:
                        print(f"  [ERROR] Tagged Master, but could not delete {fname}: {exc}")
                        stats.errors += 1
                        continue
                else:
                    print(f"  [TAGGED] {fname} -> {master_track.name} ({action_desc})")

                stats.merged += 1

        if stats.exact_matches + stats.fuzzy_matches == 0:
            print("  (No matches found in this folder)")
        print("")

    print("-" * 50)
    print("SUMMARY REPORT")
    print("-" * 50)
    total_merged = 0
    for name, st in report.folders.items():
        label = "would merge" if not apply_changes else "merged"
        print(
            f"{name:<28} : {st.merged:3d} {label} "
            f"(exact: {st.exact_matches}, fuzzy: {st.fuzzy_matches}, skipped: {st.skipped_user}, errors: {st.errors})"
        )
        total_merged += st.merged
    print("-" * 50)
    print(f"TOTAL TRACKS {'MATCHED (DRY-RUN)' if not apply_changes else 'PROCESSED'}: {total_merged}")
    if not apply_changes:
        print("\nDry-run complete. Re-run with --apply to write tags and remove duplicates.")

    return report


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Merge duplicate playlist subfolders into Master library ID3 tags (safe dry-run by default).",
    )
    parser.add_argument("playlists_parent", nargs="?", help="Parent folder containing playlist/subgenre subfolders.")
    parser.add_argument("master_dir", nargs="?", help="Master music library directory to keep and tag.")
    parser.add_argument(
        "--append-comment",
        action="store_true",
        help="Append each playlist subfolder name to the Master track's '; '-separated Comment tag.",
    )
    parser.add_argument(
        "--stars",
        type=int,
        choices=(1, 2, 3, 4, 5),
        help="Set a 1-5 star Windows Explorer POPM rating on matched Master tracks (e.g. --stars 4).",
    )
    parser.add_argument(
        "--fuzzy",
        nargs="?",
        const=85,
        type=int,
        metavar="THRESHOLD",
        help="Enable interactive fuzzy matching for non-exact tracks (default threshold if omitted: 85).",
    )
    parser.add_argument(
        "--confirm-all",
        action="store_true",
        help="Prompt for confirmation on exact 100%% matches as well as fuzzy matches.",
    )
    parser.add_argument(
        "--keep-duplicates",
        action="store_true",
        help="Update Master tags without deleting matched duplicate files from playlist subfolders.",
    )
    parser.add_argument(
        "--no-preserve-mtime",
        action="store_true",
        help="Allow tag writes to update Master file modification timestamps instead of preserving original mtime.",
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Execute tag writes and duplicate deletions (default is a read-only dry-run).",
    )
    return parser


def _prompt_interactive() -> list[str]:
    print("--- Playlist Folder Merger (Interactive Setup) ---")
    playlists = input("Enter PLAYLIST SUBFOLDERS parent path: ").strip().strip('"')
    master = input("Enter MASTER library path: ").strip().strip('"')
    print("\nSelect tag action on matched Master tracks:")
    print("  1) Append subfolder name to Comment tag (default)")
    print("  2) Set Star Rating (1-5 stars)")
    print("  3) Both (append subfolder Comment + set Star Rating)")
    act = input("Choice [1-3, default 1]: ").strip() or "1"

    argv = [playlists, master]
    if act in ("1", "3"):
        argv.append("--append-comment")
    if act in ("2", "3"):
        stars = input("Star rating to apply [1-5, default 4]: ").strip() or "4"
        argv.extend(["--stars", stars])

    fuzzy_ans = input("Enable fuzzy matching fallback? [y/N]: ").strip().lower()
    if fuzzy_ans.startswith("y"):
        thresh = input("Fuzzy score threshold (0-100) [default 85]: ").strip() or "85"
        argv.extend(["--fuzzy", thresh])

    apply_ans = input("Run mode: [1 = Dry-run preview (default), 2 = Apply changes live]: ").strip()
    if apply_ans == "2":
        argv.append("--apply")
    return argv


def main(argv: Sequence[str] | None = None) -> int:
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    if not raw_argv:
        raw_argv = _prompt_interactive()

    parser = build_parser()
    args = parser.parse_args(raw_argv)

    if not args.playlists_parent or not args.master_dir:
        parser.error("Both playlists_parent and master_dir are required (or run with no arguments for interactive mode).")

    # Default to --append-comment if neither --append-comment nor --stars was specified
    append_comment = args.append_comment or (args.stars is None)

    try:
        merge_playlist_folders(
            Path(args.playlists_parent).expanduser(),
            Path(args.master_dir).expanduser(),
            append_comment=append_comment,
            stars=args.stars,
            fuzzy_threshold=args.fuzzy,
            confirm_all=args.confirm_all,
            apply_changes=args.apply,
            keep_duplicates=args.keep_duplicates,
            preserve_mtime=not args.no_preserve_mtime,
        )
    except (FileNotFoundError, RuntimeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
