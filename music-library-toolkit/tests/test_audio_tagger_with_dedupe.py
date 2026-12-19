#!/usr/bin/env python3
"""Unit tests for music-library-toolkit/audio_tagger_with_dedupe.py."""

from __future__ import annotations

import io
import os
import sys
import tempfile
import types
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

SCRIPT_DIR = Path(__file__).resolve().parent.parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import audio_tagger_with_dedupe as mpf  # noqa: E402


class TestMergePlaylistFolders(unittest.TestCase):
    def test_combine_comment_tags_deduplicates_semicolon_list(self) -> None:
        self.assertEqual(mpf.combine_comment_tags(None, "Peak Time"), ("Peak Time", True))
        self.assertEqual(mpf.combine_comment_tags("House", "Peak Time"), ("House; Peak Time", True))
        # Case-insensitive duplicate prevention
        self.assertEqual(mpf.combine_comment_tags("House; Peak Time", "peak time"), ("House; Peak Time", False))

    def test_fuzzy_token_sort_matching(self) -> None:
        # Word reordering scores 100
        self.assertEqual(mpf.token_sort_score("bicep - glue", "glue - bicep"), 100)
        best, score = mpf.find_best_fuzzy_match(
            "aphex twin - xtal (remaster)",
            ["boards of canada - roygbiv", "aphex twin - xtal"],
        )
        self.assertEqual(best, "aphex twin - xtal")
        self.assertGreaterEqual(score, 75)

    def test_dry_run_leaves_duplicates_untouched(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            master = root / "master"
            playlists = root / "playlists"
            (master / "track1.mp3").parent.mkdir(parents=True)
            (playlists / "Techno").mkdir(parents=True)

            m_file = master / "track1.mp3"
            d_file = playlists / "Techno" / "dup1.mp3"
            m_file.write_bytes(b"master")
            d_file.write_bytes(b"dup")

            sigs = {m_file.resolve(): "surgeon - badger bite", d_file.resolve(): "surgeon - badger bite"}
            updater_calls: list[Path] = []

            buf = io.StringIO()
            with redirect_stdout(buf):
                report = mpf.merge_playlist_folders(
                    playlists,
                    master,
                    apply_changes=False,
                    signature_reader=lambda p: sigs.get(p.resolve()),
                    tag_updater=lambda p, **kw: (updater_calls.append(p), True)[1],
                )

            self.assertEqual(report.folders["Techno"].exact_matches, 1)
            self.assertEqual(report.folders["Techno"].merged, 1)
            self.assertEqual(updater_calls, [])
            self.assertTrue(d_file.exists())

    def test_apply_exact_and_fuzzy_confirmation_and_skip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            master = root / "master"
            playlists = root / "playlists"
            master.mkdir()
            (playlists / "Warm Up").mkdir(parents=True)

            m1 = master / "m1.mp3"
            m2 = master / "m2.mp3"
            d_exact = playlists / "Warm Up" / "01_exact.mp3"
            d_fuzzy_yes = playlists / "Warm Up" / "02_fuzzy_yes.mp3"
            d_fuzzy_no = playlists / "Warm Up" / "03_fuzzy_no.mp3"
            for f in (m1, m2, d_exact, d_fuzzy_yes, d_fuzzy_no):
                f.write_bytes(b"audio")

            sigs = {
                m1.resolve(): "floating points - silhouettes",
                m2.resolve(): "four tet - two thousand and seventeen",
                d_exact.resolve(): "floating points - silhouettes",
                d_fuzzy_yes.resolve(): "four tet - two thousand & seventeen (edit)",
                d_fuzzy_no.resolve(): "floating points - silhouettes live",
            }

            tag_updates: list[tuple[Path, str | None, int | None]] = []

            def fake_updater(path: Path, *, comment_to_append=None, stars=None, preserve_mtime=True) -> bool:
                tag_updates.append((path.resolve(), comment_to_append, stars))
                return True

            decisions = iter(["y", "n"])

            buf = io.StringIO()
            with redirect_stdout(buf):
                report = mpf.merge_playlist_folders(
                    playlists,
                    master,
                    append_comment=True,
                    stars=4,
                    fuzzy_threshold=70,
                    apply_changes=True,
                    signature_reader=lambda p: sigs.get(p.resolve()),
                    tag_updater=fake_updater,
                    confirm_fn=lambda *args: next(decisions),
                )

            st = report.folders["Warm Up"]
            self.assertEqual(st.exact_matches, 1)
            self.assertEqual(st.fuzzy_matches, 2)
            self.assertEqual(st.merged, 2)
            self.assertEqual(st.skipped_user, 1)

            # Exact + confirmed fuzzy deleted; declined fuzzy preserved
            self.assertFalse(d_exact.exists())
            self.assertFalse(d_fuzzy_yes.exists())
            self.assertTrue(d_fuzzy_no.exists())

            self.assertEqual(
                tag_updates,
                [
                    (m1.resolve(), "Warm Up", 4),
                    (m2.resolve(), "Warm Up", 4),
                ],
            )

    def test_update_master_tags_preserves_mtime_and_writes_comm_and_popm(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            mp3_path = Path(tmp) / "track.mp3"
            mp3_path.write_bytes(b"fake mp3")
            old_ts = 1_700_000_000
            os.utime(mp3_path, (old_ts, old_ts))

            added_frames: list[object] = []

            class FakeCOMM:
                def __init__(self, encoding: int, lang: str, desc: str, text: list[str]) -> None:
                    self.encoding = encoding
                    self.lang = lang
                    self.desc = desc
                    self.text = text

            class FakePOPM:
                def __init__(self, email: str, rating: int, count: int) -> None:
                    self.email = email
                    self.rating = rating
                    self.count = count

            class FakeTags:
                def getall(self, key: str) -> list[FakeCOMM]:
                    return [FakeCOMM(3, "XXX", "", ["House"])] if key == "COMM" else []

                def add(self, frame: object) -> None:
                    added_frames.append(frame)

            class FakeMP3:
                def __init__(self, filename: str, ID3=None) -> None:
                    self.filename = filename
                    self.tags = FakeTags()

                def save(self, v2_version: int = 3) -> None:
                    # Simulate file rewrite bumping mtime to "now"
                    Path(self.filename).write_bytes(b"rewritten mp3")

            fake_mutagen = types.ModuleType("mutagen")
            fake_id3 = types.ModuleType("mutagen.id3")
            fake_id3.COMM = FakeCOMM  # type: ignore[attr-defined]
            fake_id3.POPM = FakePOPM  # type: ignore[attr-defined]
            fake_id3.ID3 = object  # type: ignore[attr-defined]
            fake_id3.ID3NoHeaderError = type("ID3NoHeaderError", (Exception,), {})  # type: ignore[attr-defined]
            fake_mp3 = types.ModuleType("mutagen.mp3")
            fake_mp3.MP3 = FakeMP3  # type: ignore[attr-defined]

            with mock.patch.dict(
                sys.modules,
                {"mutagen": fake_mutagen, "mutagen.id3": fake_id3, "mutagen.mp3": fake_mp3},
            ):
                ok = mpf.update_master_tags(
                    mp3_path,
                    comment_to_append="Peak Time",
                    stars=4,
                    preserve_mtime=True,
                )

            self.assertTrue(ok)
            self.assertEqual(len(added_frames), 2)
            comm, popm = added_frames
            self.assertIsInstance(comm, FakeCOMM)
            self.assertEqual(comm.lang, "XXX")  # Preserved Mp3tag's original frame lang
            self.assertEqual(comm.text, ["House; Peak Time"])
            self.assertIsInstance(popm, FakePOPM)
            self.assertEqual(popm.rating, 196)
            # Original mtime restored despite save() rewriting the file
            self.assertEqual(int(os.stat(mp3_path).st_mtime), old_ts)


if __name__ == "__main__":
    unittest.main()
