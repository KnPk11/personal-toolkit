#!/usr/bin/env python3
"""Unit tests for web-and-media-archival/file_sampler.py (v2.0)."""

from __future__ import annotations

import io
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent.parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import file_sampler  # noqa: E402


class TestFileSamplerHarvester(unittest.TestCase):
    def _write_sized(self, path: Path, size_kb: int, seed_byte: bytes) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(seed_byte * (size_kb * 1024))

    def test_harvest_prunes_system_dirs_filters_tiny_and_resolves_collisions(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "old_drive"
            dst = root / "extracted"

            # Real photos (>= 25 KB), including uppercase .JPG collisions
            self._write_sized(src / "DCIM_2020" / "IMG_0001.JPG", 30, b"A")
            # Exact byte-identical backup copy -> should be skipped, NOT renamed to _1
            self._write_sized(src / "Backup" / "DCIM" / "IMG_0001.JPG", 30, b"A")
            # Different photo sharing the same filename -> should be renamed to IMG_0001_1.JPG
            self._write_sized(src / "Phone2" / "IMG_0001.JPG", 32, b"B")

            # Tiny 4 KB app icon -> should be filtered out in harvest mode
            self._write_sized(src / "Projects" / "icon.png", 4, b"I")

            # Large image inside AppData / node_modules -> should be pruned automatically
            self._write_sized(src / "Users" / "Alice" / "AppData" / "cache_bg.jpg", 60, b"X")
            self._write_sized(src / "dev" / "app" / "node_modules" / "banner.png", 60, b"Y")

            result = file_sampler.run_harvester(src, dst, mode="harvest")
            img_stats = result.categories["images"]

            self.assertEqual(img_stats.filtered_tiny, 1)
            self.assertEqual(img_stats.found, 3)
            self.assertEqual(img_stats.copied, 2)
            self.assertEqual(img_stats.duplicates_skipped, 1)
            self.assertEqual(img_stats.collisions_renamed, 1)

            copied_names = sorted(p.name for p in (dst / "images").iterdir())
            self.assertEqual(copied_names, ["IMG_0001.JPG", "IMG_0001_1.JPG"])

    def test_cross_filename_dedupe_and_nested_destination(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "drive"
            # Destination placed inside source tree to verify self-exclusion
            dst = src / "_HARVESTED"

            self._write_sized(src / "Album1" / "track.mp3", 60, b"M")
            self._write_sized(src / "Album2" / "track_copy.mp3", 60, b"M")
            self._write_sized(src / "Album2" / "unique.flac", 60, b"N")

            result = file_sampler.run_harvester(
                src,
                dst,
                mode="harvest",
                categories=("audio",),
                dedupe_content=True,
            )
            aud_stats = result.categories["audio"]
            self.assertEqual(aud_stats.found, 3)
            self.assertEqual(aud_stats.copied, 2)
            self.assertEqual(aud_stats.duplicates_skipped, 1)

    def test_sample_mode_respects_quota_seed_and_dry_run(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "library"
            dst = root / "sample_out"

            for idx in range(6):
                self._write_sized(src / f"sub_{idx}" / f"clip_{idx}.mp4", 4, bytes([65 + idx]))

            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = file_sampler.main([
                    str(src),
                    str(dst),
                    "--mode", "sample",
                    "--categories", "video",
                    "--count", "3",
                    "--seed", "42",
                    "--dry-run",
                ])

            self.assertEqual(rc, 0)
            self.assertFalse(dst.exists())
            self.assertIn("Would copy:    3", buf.getvalue())


if __name__ == "__main__":
    unittest.main()
