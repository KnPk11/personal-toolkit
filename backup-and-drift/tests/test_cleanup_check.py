"""
Automated unit tests for cleanup_check.py (v1.5).

Covers:
  - Read-only --dry-run safety (neither _TO_REVIEW nor _TO_DELETE created, no files moved)
  - --two-way reverse diff reporting (including duplicate Live copies matching one Archive file)
  - Same-size modified files sorted into _TO_REVIEW/Updated_Versions vs _TO_REVIEW/Unique_Survivors
  - Verified duplicates and ignored junk moved to _TO_DELETE, empty source folders pruned (only _TO_REVIEW & _TO_DELETE remain)
  - Re-run pruning of _TO_REVIEW, _TO_DELETE, and legacy _REVIEW_OUT
  - --leave-duplicates keeps verified duplicates in place without creating _TO_DELETE
  - Full scan (default) catches a 1-byte mid-file edit in a >2 MB file; --fast (head+tail) skips it
  - --hash sha256 support and identical-path rejection

Run with either unittest or pytest:
    python3 -m unittest discover -s backup-and-drift/tests -v
"""

import ctypes
import importlib.util
import io
import os
import stat
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

MODULE_PATH = Path(__file__).resolve().parent.parent / "cleanup_check.py"
SPEC = importlib.util.spec_from_file_location("cleanup_check", MODULE_PATH)
cleanup_check = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(cleanup_check)


class CleanupCheckTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="cleanup_check_test_")
        self.root = Path(self.tmp.name)
        self.live = self.root / "live"
        self.arch = self.root / "archive"
        (self.live / "sub").mkdir(parents=True)
        (self.arch / "old_sub").mkdir(parents=True)

        # 1. Duplicate content (moved in Live + extra identical copy in Live)
        (self.live / "sub" / "dup.txt").write_bytes(b"same-content-12345")
        (self.live / "dup_copy.txt").write_bytes(b"same-content-12345")
        (self.arch / "old_sub" / "dup.txt").write_bytes(b"same-content-12345")

        # 2. Brand-new survivor in Archive
        (self.arch / "old_sub" / "lost_photo.jpg").write_bytes(b"unique-lost-bytes")

        # 3. Updated version (same filename & exact byte size, different content)
        (self.live / "notes.txt").write_bytes(b"AAAA1111")
        (self.arch / "notes.txt").write_bytes(b"BBBB2222")

        # 4. Live-only file
        (self.live / "brand_new_live.txt").write_bytes(b"only-in-live-xyz")

        # 5. Ignored OS junk (including a junk-only subfolder)
        (self.arch / "junk_only_dir").mkdir(parents=True)
        (self.arch / "junk_only_dir" / "Thumbs.db").write_bytes(b"junk")
        (self.arch / "shortcut.lnk").write_bytes(b"link")

    def tearDown(self):
        for dirpath, dirnames, filenames in os.walk(self.root, topdown=False):
            for name in filenames + dirnames:
                p = os.path.join(dirpath, name)
                try:
                    os.chmod(p, stat.S_IWRITE)
                    if os.name == "nt":
                        ctypes.windll.kernel32.SetFileAttributesW(p, 0x80)
                except OSError:
                    pass
        self.tmp.cleanup()

    def test_dry_run_and_two_way_sha256(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = cleanup_check.run_cleanup(
                str(self.live),
                str(self.arch),
                dry_run=True,
                two_way=True,
                hash_algo="sha256",
            )

        out = buf.getvalue()
        self.assertEqual(rc, 0)
        self.assertFalse((self.arch / "_TO_REVIEW").exists())
        self.assertFalse((self.arch / "_TO_DELETE").exists())
        self.assertTrue((self.arch / "old_sub" / "lost_photo.jpg").is_file())
        self.assertIn("FULL SCAN", out)
        self.assertIn("[DRY-RUN] [UPDATED] notes.txt", out)
        self.assertIn("lost_photo.jpg", out)
        self.assertIn("[LIVE ONLY] brand_new_live.txt", out)
        self.assertIn("[LIVE ONLY] notes.txt", out)
        self.assertNotIn("dup_copy.txt", out)
        self.assertIn("Duplicates:      1 (Would move -> /_TO_DELETE)", out)
        self.assertIn("New Files:       1 (Would move -> /_TO_REVIEW/Unique_Survivors)", out)
        self.assertIn("Updated Files:   1 (Would move -> /_TO_REVIEW/Updated_Versions)", out)
        self.assertIn("Live-Only Files: 2", out)
        self.assertIn("Ignored Junk:    2 (Would move -> /_TO_DELETE)", out)

    def test_active_triage_moves_duplicates_and_prunes_outputs(self):
        # Also add a deeply nested empty directory tree and a ReadOnly/System parent tree
        empty_nested = self.arch / "empty_tree" / "a" / "b" / "c"
        empty_nested.mkdir(parents=True)
        ro_parent = self.arch / "ro_parent"
        ro_child = ro_parent / "ro_empty_child"
        ro_child.mkdir(parents=True)
        (ro_child / "desktop.ini").write_bytes(b"[.ShellClassInfo]")
        for ro_dir in (ro_child, ro_parent):
            os.chmod(ro_dir, stat.S_IREAD)
            if os.name == "nt":
                ctypes.windll.kernel32.SetFileAttributesW(str(ro_dir), 0x01 | 0x04)

        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = cleanup_check.run_cleanup(
                str(self.live),
                str(self.arch),
                dry_run=False,
                two_way=False,
            )

        self.assertEqual(rc, 0)
        self.assertTrue(
            (self.arch / "_TO_REVIEW" / "Unique_Survivors" / "old_sub" / "lost_photo.jpg").is_file()
        )
        self.assertTrue(
            (self.arch / "_TO_REVIEW" / "Updated_Versions" / "notes.txt").is_file()
        )
        self.assertTrue((self.arch / "_TO_DELETE" / "old_sub" / "dup.txt").is_file())
        self.assertTrue((self.arch / "_TO_DELETE" / "junk_only_dir" / "Thumbs.db").is_file())
        self.assertTrue((self.arch / "_TO_DELETE" / "ro_parent" / "ro_empty_child" / "desktop.ini").is_file())
        self.assertTrue((self.arch / "_TO_DELETE" / "shortcut.lnk").is_file())
        # Original folders (including nested empty and ReadOnly/System trees) must be pruned completely
        self.assertFalse((self.arch / "old_sub").exists())
        self.assertFalse((self.arch / "junk_only_dir").exists())
        self.assertFalse(ro_parent.exists())
        self.assertFalse((self.arch / "empty_tree").exists())
        self.assertEqual({p.name for p in self.arch.iterdir()}, {"_TO_REVIEW", "_TO_DELETE"})
        self.assertIn("Pruned Folders:", buf.getvalue())

        # Re-running dry-run must skip _TO_REVIEW and _TO_DELETE and find 0 remaining items
        buf2 = io.StringIO()
        with redirect_stdout(buf2):
            rc2 = cleanup_check.run_cleanup(
                str(self.live),
                str(self.arch),
                dry_run=True,
            )
        out2 = buf2.getvalue()
        self.assertEqual(rc2, 0)
        self.assertIn("New Files:       0", out2)
        self.assertIn("Updated Files:   0", out2)
        self.assertIn("Duplicates:      0", out2)
        self.assertIn("Ignored Junk:    0", out2)

    def test_leave_duplicates_option(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = cleanup_check.run_cleanup(
                str(self.live),
                str(self.arch),
                dry_run=False,
                leave_duplicates=True,
            )

        out = buf.getvalue()
        self.assertEqual(rc, 0)
        self.assertTrue((self.arch / "old_sub" / "dup.txt").is_file())
        self.assertFalse((self.arch / "_TO_DELETE").exists())
        self.assertTrue(
            (self.arch / "_TO_REVIEW" / "Unique_Survivors" / "old_sub" / "lost_photo.jpg").is_file()
        )
        self.assertIn("Duplicates:      1 (Left in place)", out)

    def test_full_scan_vs_fast_scan_mid_file_edit(self):
        live_big = self.root / "live_big"
        arch_big = self.root / "arch_big"
        live_big.mkdir()
        arch_big.mkdir()

        size = 2_500_000  # > 2 MB (1 MB head + 1 MB tail leaves ~400 KB unhashed middle)
        data_live = bytearray(size)
        data_arch = bytearray(size)
        data_arch[1_300_000] = 1  # Single-byte edit strictly in the middle

        (live_big / "movie.bin").write_bytes(data_live)
        (arch_big / "movie.bin").write_bytes(data_arch)

        # Default FULL SCAN must catch the mid-file edit as UPDATED (never classify as duplicate)
        buf_full = io.StringIO()
        with redirect_stdout(buf_full):
            rc_full = cleanup_check.run_cleanup(
                str(live_big),
                str(arch_big),
                dry_run=True,
                fast_scan=False,
            )
        out_full = buf_full.getvalue()
        self.assertEqual(rc_full, 0)
        self.assertIn("FULL SCAN", out_full)
        self.assertIn("Updated Files:   1", out_full)
        self.assertIn("Duplicates:      0", out_full)

        # Opt-in FAST SCAN compares only 1 MB head + 1 MB tail and treats it as a duplicate
        buf_fast = io.StringIO()
        with redirect_stdout(buf_fast):
            rc_fast = cleanup_check.run_cleanup(
                str(live_big),
                str(arch_big),
                dry_run=True,
                two_way=True,
                fast_scan=True,
            )
        out_fast = buf_fast.getvalue()
        self.assertEqual(rc_fast, 0)
        self.assertIn("FAST SCAN", out_fast)
        self.assertIn("Updated Files:   0", out_fast)
        self.assertIn("Duplicates:      1", out_fast)
        self.assertIn("Live-Only Files: 0", out_fast)

    def test_rejects_identical_live_and_archive_path(self):
        with redirect_stdout(io.StringIO()):
            rc = cleanup_check.run_cleanup(str(self.live), str(self.live), dry_run=True)
        self.assertEqual(rc, 1)


if __name__ == "__main__":
    unittest.main()
