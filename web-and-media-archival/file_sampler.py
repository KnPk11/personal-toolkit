#!/usr/bin/env python3
"""Media Harvester & Stratified File Sampler (v2.0).

Extracts or randomly samples media files (video, images, audio) from deeply
nested directories or old hard drives into a clean destination folder:

  - ``sample`` mode  : Randomly samples up to N files per media category.
  - ``harvest`` mode : Extracts all matching media files while pruning OS/app
                       junk folders (AppData, Windows, Program Files,
                       node_modules, etc.) and filtering out tiny app icons or
                       UI sound effects below minimum size thresholds.

When flattening folders, filename collisions (e.g. multiple ``IMG_0001.jpg``
files across subfolders) are resolved with lazy SHA-256 hashing: byte-identical
copies are skipped, whereas genuinely different files are suffixed ``_1``, ``_2``.
Supports ``--dedupe`` (cross-filename duplicate skipping), ``--dry-run``, and
an interactive fallback when launched without CLI arguments.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import random
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Mapping, Sequence

__version__ = "2.0.0"

PARTIAL_HASH_BYTES = 65536

MEDIA_CONFIG: dict[str, dict[str, object]] = {
    "video": {
        "extensions": (".mp4", ".flv", ".mkv", ".avi", ".mov", ".wmv", ".webm", ".m4v"),
        "sample_count": 35,
        "harvest_min_kb": 100,
    },
    "images": {
        "extensions": (".jpg", ".jpeg", ".png", ".bmp", ".webp", ".gif", ".heic", ".tif", ".tiff"),
        "sample_count": 100,
        "harvest_min_kb": 25,
    },
    "audio": {
        "extensions": (".mp3", ".opus", ".wav", ".flac", ".m4a", ".ogg", ".aac", ".wma"),
        "sample_count": 50,
        "harvest_min_kb": 50,
    },
}

EXCLUDED_SYSTEM_DIRS: frozenset[str] = frozenset(
    name.lower()
    for name in (
        "windows",
        "program files",
        "program files (x86)",
        "programdata",
        "appdata",
        "$recycle.bin",
        "system volume information",
        "node_modules",
        ".git",
        "__pycache__",
        ".obsidian",
        ".junk_quarantine",
        ".spotlight-v100",
        ".trashes",
        "__macosx",
    )
)


@dataclass
class CategoryStats:
    found: int = 0
    filtered_tiny: int = 0
    selected: int = 0
    copied: int = 0
    duplicates_skipped: int = 0
    collisions_renamed: int = 0
    bytes_copied: int = 0


@dataclass
class RunResult:
    categories: dict[str, CategoryStats] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)


def _sha256_file(path: Path, max_bytes: int | None = None) -> str:
    """Compute full or partial SHA-256 hex digest of a file."""
    digest = hashlib.sha256()
    remaining = max_bytes
    with path.open("rb") as handle:
        while True:
            chunk_size = 65536 if remaining is None else min(65536, remaining)
            if chunk_size <= 0:
                break
            chunk = handle.read(chunk_size)
            if not chunk:
                break
            digest.update(chunk)
            if remaining is not None:
                remaining -= len(chunk)
    return digest.hexdigest()


class _HashCache:
    """Lazy file size + partial/full SHA-256 cache so files are hashed only on collision."""

    def __init__(self) -> None:
        self._sizes: dict[Path, int] = {}
        self._partial: dict[Path, str] = {}
        self._full: dict[Path, str] = {}

    def size(self, path: Path) -> int:
        if path not in self._sizes:
            self._sizes[path] = path.stat().st_size
        return self._sizes[path]

    def partial_hash(self, path: Path) -> str:
        if path not in self._partial:
            self._partial[path] = _sha256_file(path, PARTIAL_HASH_BYTES)
        return self._partial[path]

    def full_hash(self, path: Path) -> str:
        if path not in self._full:
            self._full[path] = _sha256_file(path)
        return self._full[path]

    def files_identical(self, path_a: Path, path_b: Path) -> bool:
        if self.size(path_a) != self.size(path_b):
            return False
        if self.partial_hash(path_a) != self.partial_hash(path_b):
            return False
        return self.full_hash(path_a) == self.full_hash(path_b)


def scan_media_files(
    source_dir: Path,
    *,
    dest_dir: Path | None = None,
    categories: Sequence[str] = ("video", "images", "audio"),
    min_size_kb_map: Mapping[str, int] | None = None,
    exclude_system_dirs: bool = True,
) -> tuple[dict[str, list[Path]], dict[str, int]]:
    """Single-pass case-insensitive scan returning matched paths and tiny-filtered counts."""
    ext_to_cat: dict[str, str] = {}
    for cat in categories:
        for ext in MEDIA_CONFIG[cat]["extensions"]:  # type: ignore[index]
            ext_to_cat[str(ext).lower()] = cat

    matched: dict[str, list[Path]] = {cat: [] for cat in categories}
    filtered_tiny: dict[str, int] = {cat: 0 for cat in categories}

    resolved_dest = dest_dir.resolve() if dest_dir is not None else None

    for root, dirnames, filenames in os.walk(source_dir):
        root_path = Path(root)

        # Prune destination directory (if nested inside source) and OS/app junk directories
        kept_dirs: list[str] = []
        for dname in dirnames:
            candidate = root_path / dname
            if resolved_dest is not None and candidate.resolve() == resolved_dest:
                continue
            if exclude_system_dirs and dname.lower() in EXCLUDED_SYSTEM_DIRS:
                continue
            kept_dirs.append(dname)
        dirnames[:] = sorted(kept_dirs)

        for fname in sorted(filenames):
            ext = Path(fname).suffix.lower()
            cat = ext_to_cat.get(ext)
            if cat is None:
                continue

            fpath = root_path / fname
            if not fpath.is_file():
                continue

            min_kb = (min_size_kb_map or {}).get(cat, 0)
            if min_kb > 0 and fpath.stat().st_size < min_kb * 1024:
                filtered_tiny[cat] += 1
                continue

            matched[cat].append(fpath)

    return matched, filtered_tiny


def run_harvester(
    source_dir: Path,
    dest_dir: Path,
    *,
    mode: str = "sample",
    categories: Sequence[str] = ("video", "images", "audio"),
    sample_count_override: int | None = None,
    min_size_kb_override: int | None = None,
    flatten: bool = True,
    group_by_category: bool = True,
    dedupe_content: bool = False,
    exclude_system_dirs: bool = True,
    seed: int | None = None,
    dry_run: bool = False,
) -> RunResult:
    """Scan, sample or harvest media files, and copy with hash-aware collision resolution."""
    source_path = source_dir.resolve()
    dest_path = dest_dir.resolve()

    if source_path == dest_path:
        raise ValueError("Source and destination directories must be different.")

    min_kb_map: dict[str, int] = {}
    for cat in categories:
        if min_size_kb_override is not None:
            min_kb_map[cat] = max(0, min_size_kb_override)
        elif mode == "harvest":
            min_kb_map[cat] = int(MEDIA_CONFIG[cat]["harvest_min_kb"])  # type: ignore[arg-type]
        else:
            min_kb_map[cat] = 0

    matched, filtered_tiny = scan_media_files(
        source_path,
        dest_dir=dest_path,
        categories=categories,
        min_size_kb_map=min_kb_map,
        exclude_system_dirs=exclude_system_dirs,
    )

    rng = random.Random(seed)
    cache = _HashCache()
    result = RunResult()

    # Virtual destination registry maps resolved target_path -> source_path (supports --dry-run too)
    planned_targets: dict[Path, Path] = {}
    # Optional global content deduplication index: file_size -> list of already-accepted Paths
    seen_by_size: dict[int, list[Path]] = {}

    for cat in categories:
        stats = CategoryStats(
            found=len(matched[cat]),
            filtered_tiny=filtered_tiny[cat],
        )
        result.categories[cat] = stats
        candidates = matched[cat]

        if mode == "sample":
            quota = sample_count_override if sample_count_override is not None else int(MEDIA_CONFIG[cat]["sample_count"])  # type: ignore[arg-type]
            chosen = rng.sample(candidates, min(len(candidates), max(0, quota))) if candidates else []
        else:
            chosen = candidates

        stats.selected = len(chosen)
        cat_dest_root = (dest_path / cat) if group_by_category else dest_path

        for src_file in chosen:
            try:
                fsize = cache.size(src_file)

                # Optional cross-filename content deduplication across the whole drive
                if dedupe_content:
                    prior_same_size = seen_by_size.get(fsize, [])
                    if any(cache.files_identical(src_file, prev) for prev in prior_same_size):
                        stats.duplicates_skipped += 1
                        continue

                if flatten:
                    candidate_target = cat_dest_root / src_file.name
                    stem = src_file.stem
                    suffix = src_file.suffix
                    counter = 1
                    is_duplicate = False
                    renamed_collision = False

                    while True:
                        occupant = planned_targets.get(candidate_target)
                        if occupant is None and candidate_target.exists():
                            occupant = candidate_target

                        if occupant is None:
                            break

                        if cache.files_identical(src_file, occupant):
                            is_duplicate = True
                            break

                        renamed_collision = True
                        candidate_target = cat_dest_root / f"{stem}_{counter}{suffix}"
                        counter += 1

                    if is_duplicate:
                        stats.duplicates_skipped += 1
                        continue
                    if renamed_collision:
                        stats.collisions_renamed += 1
                    target_path = candidate_target
                else:
                    rel_path = src_file.relative_to(source_path)
                    target_path = cat_dest_root / rel_path
                    occupant = planned_targets.get(target_path) or (target_path if target_path.exists() else None)
                    if occupant is not None and cache.files_identical(src_file, occupant):
                        stats.duplicates_skipped += 1
                        continue

                planned_targets[target_path] = src_file
                if dedupe_content:
                    seen_by_size.setdefault(fsize, []).append(src_file)

                if not dry_run:
                    target_path.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(src_file, target_path)

                stats.copied += 1
                stats.bytes_copied += fsize
            except OSError as exc:
                result.errors.append(f"{src_file}: {exc}")

    return result


def _prompt_path(prompt_text: str, *, must_exist: bool) -> Path:
    while True:
        raw = input(prompt_text).strip().strip('"').strip("'")
        if not raw:
            continue
        path_obj = Path(raw).expanduser()
        if must_exist and not path_obj.is_dir():
            print(f"Error: Directory '{path_obj}' does not exist. Please try again.")
            continue
        return path_obj


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Harvest all media from nested drives or randomly sample media batches.",
    )
    parser.add_argument("source", nargs="?", help="Source directory to scan.")
    parser.add_argument("destination", nargs="?", help="Destination directory for extracted/sampled files.")
    parser.add_argument(
        "-m",
        "--mode",
        choices=("sample", "harvest"),
        default="sample",
        help="'sample' copies a random quota per category; 'harvest' extracts all matching media (default: sample).",
    )
    parser.add_argument(
        "--all",
        action="store_true",
        help="Shorthand for '--mode harvest' (extract all media files).",
    )
    parser.add_argument(
        "-c",
        "--categories",
        nargs="+",
        choices=tuple(MEDIA_CONFIG.keys()),
        default=list(MEDIA_CONFIG.keys()),
        help="Media categories to include (default: video images audio).",
    )
    parser.add_argument(
        "--count",
        type=int,
        help="Override per-category sample count in sample mode.",
    )
    parser.add_argument(
        "--min-size-kb",
        type=int,
        help="Minimum file size in KB (defaults in harvest mode: video=100, audio=50, images=25; pass 0 to keep all).",
    )
    parser.add_argument(
        "--preserve-tree",
        action="store_true",
        help="Preserve relative source subfolder structure instead of flattening.",
    )
    parser.add_argument(
        "--no-group",
        action="store_true",
        help="Copy directly into destination root instead of video/images/audio subfolders.",
    )
    parser.add_argument(
        "--dedupe",
        action="store_true",
        help="Skip byte-identical duplicate files across the entire drive even when filenames differ.",
    )
    parser.add_argument(
        "--include-system-dirs",
        action="store_true",
        help="Do not skip OS/application folders (AppData, Windows, Program Files, node_modules, etc.).",
    )
    parser.add_argument(
        "--seed",
        type=int,
        help="Random seed for reproducible sampling.",
    )
    parser.add_argument(
        "-n",
        "--dry-run",
        action="store_true",
        help="Scan and report counts/collisions without copying any files.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    mode = "harvest" if args.all else args.mode

    if not args.source or not args.destination:
        print("--- Media Harvester & File Sampler ---")
        src_path = Path(args.source).expanduser() if args.source else _prompt_path("Enter SOURCE directory: ", must_exist=True)
        dst_path = Path(args.destination).expanduser() if args.destination else _prompt_path("Enter DESTINATION directory: ", must_exist=False)
        if not args.all and "--mode" not in (argv or os.sys.argv[1:]) and "-m" not in (argv or os.sys.argv[1:]):
            choice = input("Choose mode [1 = Random sample batch (default), 2 = Harvest all media]: ").strip()
            if choice == "2":
                mode = "harvest"
    else:
        src_path = Path(args.source).expanduser()
        dst_path = Path(args.destination).expanduser()

    if not src_path.is_dir():
        print(f"Error: Source directory not found: {src_path}")
        return 1

    prefix = "[DRY-RUN] " if args.dry_run else ""
    print(f"\n{prefix}Mode        : {mode}")
    print(f"{prefix}Source      : {src_path.resolve()}")
    print(f"{prefix}Destination : {dst_path.resolve()}\n")

    result = run_harvester(
        src_path,
        dst_path,
        mode=mode,
        categories=args.categories,
        sample_count_override=args.count,
        min_size_kb_override=args.min_size_kb,
        flatten=not args.preserve_tree,
        group_by_category=not args.no_group,
        dedupe_content=args.dedupe,
        exclude_system_dirs=not args.include_system_dirs,
        seed=args.seed,
        dry_run=args.dry_run,
    )

    verb = "Would copy" if args.dry_run else "Copied"
    total_copied = 0
    total_bytes = 0
    for cat, stats in result.categories.items():
        total_copied += stats.copied
        total_bytes += stats.bytes_copied
        mb = stats.bytes_copied / (1024 * 1024)
        print(
            f"  [{cat:6s}] Found: {stats.found:4d} | Tiny-skipped: {stats.filtered_tiny:3d} | "
            f"{verb}: {stats.copied:4d} ({mb:6.2f} MB) | "
            f"Dupes skipped: {stats.duplicates_skipped:3d} | Renamed collisions: {stats.collisions_renamed:3d}"
        )

    total_mb = total_bytes / (1024 * 1024)
    print(f"\n{prefix}Complete: {verb.lower()} {total_copied} file(s) ({total_mb:.2f} MB).")
    if result.errors:
        print(f"Encountered {len(result.errors)} error(s):")
        for err in result.errors[:10]:
            print(f"  - {err}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
