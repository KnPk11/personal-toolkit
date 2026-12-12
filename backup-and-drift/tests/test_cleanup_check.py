"""
Automated unit tests for cleanup_check.py (v1.4).

Covers:
  - Read-only --dry-run safety (no _REVIEW_OUT created, no files moved)
  - --two-way reverse diff reporting (including duplicate Live copies matching one Archive file)
  - Same-size modified files sorted into Updated_Versions vs Unique_Survivors
  - Active triage + re-run pruning of _REVIEW_OUT
  - --hash sha256 support and identical-path rejection

Run with either unittest or pytest:
    python3 -m unittest discover -s backup-and-drift/tests -v
"""

import importlib.util
import io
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

        # 5. Ignored OS junk
        (self.arch / "Thumbs.db").write_bytes(b"junk")
        (self.arch / "shortcut.lnk").write_bytes(b"link")

    def tearDown(self):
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
        self.assertFalse((self.arch / "_REVIEW_OUT").exists())
        self.assertTrue((self.arch / "old_sub" / "lost_photo.jpg").is_file())
        self.assertIn("[DRY-RUN] [UPDATED] notes.txt", out)
        self.assertIn("lost_photo.jpg", out)
        self.assertIn("[LIVE ONLY] brand_new_live.txt", out)
        self.assertIn("[LIVE ONLY] notes.txt", out)
        self.assertNotIn("dup_copy.txt", out)
        self.assertIn("Duplicates:      1", out)
        self.assertIn("New Files:       1", out)
        self.assertIn("Updated Files:   1", out)
        self.assertIn("Live-Only Files: 2", out)
        self.assertIn("Ignored Junk:    2", out)

    def test_active_triage_and_rerun_prunes_review_out(self):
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
            (self.arch / "_REVIEW_OUT" / "Unique_Survivors" / "old_sub" / "lost_photo.jpg").is_file()
        )
        self.assertTrue(
            (self.arch / "_REVIEW_OUT" / "Updated_Versions" / "notes.txt").is_file()
        )
        self.assertTrue((self.arch / "old_sub" / "dup.txt").is_file())

        # Re-running dry-run must skip _REVIEW_OUT and find 0 remaining survivors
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
        self.assertIn("Duplicates:      1", out2)

    def test_rejects_identical_live_and_archive_path(self):
        with redirect_stdout(io.StringIO()):
            rc = cleanup_check.run_cleanup(str(self.live), str(self.live), dry_run=True)
        self.assertEqual(rc, 1)


if __name__ == "__main__":
    unittest.main()
