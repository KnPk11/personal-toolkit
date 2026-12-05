"""
Automated unit and chaos-recovery tests for directory_drift_sync.py.

Replaces the manual sandbox file_scrambler.py helper with self-cleaning
temporary directory tests covering:
  - Folder-level drift advisory matching (advise)
  - Read-only dry-run safety (realign without --apply)
  - Protection against stealing already-aligned duplicate files
  - Tier 2 metadata moves and Tier 3 (>128 KB) partial+full hash rename moves
  - Tail-byte mismatch rejection on >128 KB files
  - Smart empty-directory pruning vs Source empty-directory preservation
  - Full randomised multi-folder chaos scramble & 100% alignment recovery

Run with either unittest or pytest:
    python3 -m unittest discover -s backup-and-drift/tests -v
"""

import importlib.util
import io
import os
import random
import shutil
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

MODULE_PATH = Path(__file__).resolve().parent.parent / "directory_drift_sync.py"
SPEC = importlib.util.spec_from_file_location("directory_drift_sync", MODULE_PATH)
drift_sync = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(drift_sync)


def write_file_with_mtime(path: Path, data: bytes, mtime: int = 1700000000):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    os.utime(path, (mtime, mtime))


class DirectoryDriftSyncTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="drift_sync_test_")
        self.root = Path(self.tmp.name)
        self.src = self.root / "source"
        self.bkp = self.root / "backup"
        self.src.mkdir()
        self.bkp.mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def test_advise_detects_orphaned_folder_and_ignores_aligned(self):
        # Aligned 1.2 MB folder (also duplicated in Source -> Backup copy is NOT orphaned)
        payload_aligned = b"A" * (1200 * 1024)
        write_file_with_mtime(self.src / "Keep_Aligned" / "a.bin", payload_aligned)
        write_file_with_mtime(self.bkp / "Keep_Aligned" / "a.bin", payload_aligned)
        write_file_with_mtime(self.src / "Copied_Aligned" / "a.bin", payload_aligned)

        # Genuinely moved 1.5 MB folder
        payload_moved = b"M" * (1500 * 1024)
        write_file_with_mtime(self.src / "2026" / "Trips" / "vid.mp4", payload_moved)
        write_file_with_mtime(self.bkp / "Old_Trips" / "vid.mp4", payload_moved)

        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = drift_sync.run_advise(str(self.src), str(self.bkp), min_size_mb=1.0)

        out = buf.getvalue()
        self.assertEqual(rc, 0)
        self.assertIn(os.path.join("2026", "Trips"), out)
        self.assertIn("Old_Trips", out)
        self.assertNotIn("Keep_Aligned", out)

    def test_dry_run_leaves_backup_untouched(self):
        write_file_with_mtime(self.src / "NewDir" / "doc.txt", b"hello world", 1700000100)
        old_file = self.bkp / "OldDir" / "doc.txt"
        write_file_with_mtime(old_file, b"hello world", 1700000100)

        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = drift_sync.run_realign(str(self.src), str(self.bkp), dry_run=True)

        self.assertEqual(rc, 0)
        self.assertTrue(old_file.is_file())
        self.assertFalse((self.bkp / "NewDir" / "doc.txt").exists())

    def test_aligned_file_is_never_stolen_by_duplicate_in_source(self):
        cover = b"COVER_BYTES" * 200
        write_file_with_mtime(self.src / "Album1" / "cover.jpg", cover, 1700000200)
        write_file_with_mtime(self.bkp / "Album1" / "cover.jpg", cover, 1700000200)
        # Brand-new duplicate in Source with identical name, size, and mtime
        write_file_with_mtime(self.src / "AAA_First_Walk_Order" / "cover.jpg", cover, 1700000200)

        with redirect_stdout(io.StringIO()):
            rc = drift_sync.run_realign(str(self.src), str(self.bkp), dry_run=False)

        self.assertEqual(rc, 0)
        self.assertTrue((self.bkp / "Album1" / "cover.jpg").is_file())
        self.assertFalse((self.bkp / "AAA_First_Walk_Order" / "cover.jpg").exists())

    def test_tier2_metadata_move_tier3_hash_rename_and_tail_verification(self):
        # Tier 2: Moved (same filename, size, mtime)
        write_file_with_mtime(self.src / "Photos" / "IMG_1.jpg", b"photo-bytes", 1700000300)
        write_file_with_mtime(self.bkp / "Unsorted" / "IMG_1.jpg", b"photo-bytes", 1700000300)

        # Tier 3 (>128 KB): Renamed AND mtime changed, identical full content
        shared_prefix = b"P" * (140 * 1024)
        true_body = shared_prefix + b"_TRUE_ENDING_1234"
        false_body = shared_prefix + b"_DIFF_ENDING_9999"  # Same size & first 128 KB!

        write_file_with_mtime(self.src / "Docs" / "final_spec.pdf", true_body, 1700000999)
        write_file_with_mtime(self.bkp / "Drafts" / "decoy_same_prefix.pdf", false_body, 1690000000)
        write_file_with_mtime(self.bkp / "Drafts" / "old_spec_v1.pdf", true_body, 1690000000)

        # Empty dir present in Source (keep) vs orphaned in Backup (remove)
        (self.src / "Intentional_Empty").mkdir()
        (self.bkp / "Intentional_Empty").mkdir()

        with redirect_stdout(io.StringIO()):
            rc = drift_sync.run_realign(str(self.src), str(self.bkp), dry_run=False)

        self.assertEqual(rc, 0)
        self.assertTrue((self.bkp / "Photos" / "IMG_1.jpg").is_file())
        self.assertFalse((self.bkp / "Unsorted").exists())

        # True match moved & renamed; decoy with different tail left untouched
        moved_spec = self.bkp / "Docs" / "final_spec.pdf"
        self.assertTrue(moved_spec.is_file())
        self.assertEqual(moved_spec.read_bytes(), true_body)
        self.assertTrue((self.bkp / "Drafts" / "decoy_same_prefix.pdf").is_file())
        self.assertTrue((self.bkp / "Intentional_Empty").is_dir())

    def test_chaos_scramble_full_recovery(self):
        """Automated replacement for file_scrambler.py chaos testing."""
        rng = random.Random(42)
        expected_files = {}

        # Populate structured Source tree
        for folder in ("Music/Techno", "Music/House", "Docs/Tax", "Photos/2026"):
            for idx in range(5):
                rel = Path(folder) / f"file_{folder.replace('/', '_')}_{idx}.dat"
                content = f"payload-{rel}-{rng.randint(1, 10**9)}".encode("utf-8") * 50
                mtime = 1700000000 + idx * 60
                write_file_with_mtime(self.src / rel, content, mtime)
                expected_files[rel] = content

        # Clone Source to Backup, then scramble Backup into Chaos_Group_XXX folders
        shutil.copytree(self.src, self.bkp, dirs_exist_ok=True)
        all_bkp_files = [p for p in self.bkp.rglob("*") if p.is_file()]
        chaos_dirs = [self.bkp / f"Chaos_Group_{i}" for i in range(1, 6)]
        for cd in chaos_dirs:
            cd.mkdir()

        for idx, f_path in enumerate(all_bkp_files):
            dest_dir = rng.choice(chaos_dirs)
            # Also rename every 4th file + alter its mtime to exercise Tier 3 hash matching!
            if idx % 4 == 0:
                dest_path = dest_dir / f"scrambled_renamed_{idx}.dat"
                shutil.move(str(f_path), str(dest_path))
                os.utime(dest_path, (1680000000, 1680000000))
            else:
                shutil.move(str(f_path), str(dest_dir / f_path.name))

        with redirect_stdout(io.StringIO()):
            rc = drift_sync.run_realign(str(self.src), str(self.bkp), dry_run=False)

        self.assertEqual(rc, 0)
        # Every single Source file must be restored to its exact relative path & content
        for rel, content in expected_files.items():
            restored = self.bkp / rel
            self.assertTrue(restored.is_file(), f"Missing restored file: {rel}")
            self.assertEqual(restored.read_bytes(), content)

        # All Chaos_Group_XXX folders must have been pruned cleanly
        for cd in chaos_dirs:
            self.assertFalse(cd.exists(), f"Orphaned chaos folder not cleaned: {cd}")


if __name__ == "__main__":
    unittest.main()
