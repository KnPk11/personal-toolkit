#!/usr/bin/env python3
"""Unit tests for privacy-and-cleanup/discord_history_cleaner.py (v1.0)."""

from __future__ import annotations

import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
import httpx

SCRIPT_DIR = Path(__file__).resolve().parent.parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import discord_history_cleaner as cleaner  # noqa: E402

CHANNEL_ID = "111111111111111111"
AUTHOR_ID = "222222222222222222"


def _make_msg(
    dt: datetime,
    content: str,
    *,
    author_id: str = AUTHOR_ID,
    hit: bool = True,
    offset_seq: int = 0,
) -> dict:
    sf = cleaner.datetime_to_snowflake(dt) + offset_seq
    return {
        "id": str(sf),
        "channel_id": CHANNEL_ID,
        "author": {"id": author_id},
        "timestamp": dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z"),
        "content": content,
        "hit": hit,
    }


class TestDiscordHistoryCleaner(unittest.TestCase):
    def setUp(self) -> None:
        base = datetime(2024, 1, 1, 12, 0, 0, tzinfo=timezone.utc)
        self.all_msgs = [_make_msg(base + timedelta(days=i), f"msg-{i:02d}") for i in range(60)]
        self.context_msg = _make_msg(base - timedelta(days=5), "context-outside", hit=False)
        self.requests_seen: list[dict] = []
        self.returned_202 = False

    def _mock_client(self) -> httpx.Client:
        def handler(request: httpx.Request) -> httpx.Response:
            if request.method == "GET" and request.url.path.endswith("/messages/search"):
                params = dict(request.url.params)
                self.requests_seen.append(params)
                if not self.returned_202:
                    self.returned_202 = True
                    return httpx.Response(202, json={"retry_after": 0.01})

                min_id = int(params["min_id"]) if "min_id" in params else None
                max_id = int(params["max_id"]) if "max_id" in params else None
                sort_order = params.get("sort_order", "desc")
                limit = int(params.get("limit", 25))

                filtered = []
                for m in self.all_msgs:
                    mid = int(m["id"])
                    if min_id is not None and mid <= min_id:
                        continue
                    if max_id is not None and mid >= max_id:
                        continue
                    filtered.append(m)

                filtered.sort(key=lambda m: int(m["id"]), reverse=(sort_order == "desc"))
                page = filtered[:limit]
                groups = [[self.context_msg, m] for m in page]
                return httpx.Response(200, json={"total_results": len(filtered), "messages": groups})

            if request.method == "DELETE":
                if request.url.path.endswith("/999"):
                    return httpx.Response(
                        403,
                        json={"code": 50021, "message": "Cannot execute action on a system message"},
                    )
                if request.url.path.endswith("/404"):
                    return httpx.Response(404, json={"message": "Unknown Message"})
                return httpx.Response(204)

            return httpx.Response(400)

        return httpx.Client(transport=httpx.MockTransport(handler))

    def test_oldest_first_multipage_pagination(self) -> None:
        with self._mock_client() as client:
            msgs = cleaner.fetch_my_messages(
                client, CHANNEL_ID, AUTHOR_ID, limit=None, oldest_first=True, page_delay=(0, 0)
            )
        self.assertEqual(len(msgs), 60)
        self.assertEqual([m["content"] for m in msgs[:3]], ["msg-00", "msg-01", "msg-02"])
        self.assertEqual([m["content"] for m in msgs[-2:]], ["msg-58", "msg-59"])
        self.assertTrue(all(p["sort_order"] == "asc" for p in self.requests_seen))

    def test_newest_first_limit_across_pages(self) -> None:
        with self._mock_client() as client:
            msgs = cleaner.fetch_my_messages(
                client, CHANNEL_ID, AUTHOR_ID, limit=30, oldest_first=False, page_delay=(0, 0)
            )
        self.assertEqual(len(msgs), 30)
        self.assertEqual([m["content"] for m in msgs[:3]], ["msg-59", "msg-58", "msg-57"])
        self.assertEqual(msgs[-1]["content"], "msg-30")
        self.assertTrue(all(p["sort_order"] == "desc" for p in self.requests_seen))

    def test_date_range_filtering_oldest_first(self) -> None:
        after_dt = cleaner.parse_date_bound("2024-01-11T00:00:00Z", end_of_day=False)
        before_dt = cleaner.parse_date_bound("2024-01-20T23:59:59Z", end_of_day=True)
        with self._mock_client() as client:
            msgs = cleaner.fetch_my_messages(
                client,
                CHANNEL_ID,
                AUTHOR_ID,
                limit=None,
                oldest_first=True,
                after=after_dt,
                before=before_dt,
                page_delay=(0, 0),
            )
        self.assertEqual([m["content"] for m in msgs], [f"msg-{i:02d}" for i in range(10, 20)])

    def test_skips_logged_ids_and_honors_limit(self) -> None:
        skip = {self.all_msgs[0]["id"], self.all_msgs[1]["id"]}
        with self._mock_client() as client:
            msgs = cleaner.fetch_my_messages(
                client, CHANNEL_ID, AUTHOR_ID, limit=3, oldest_first=True, logged_ids=skip, page_delay=(0, 0)
            )
        self.assertEqual([m["content"] for m in msgs], ["msg-02", "msg-03", "msg-04"])

    def test_date_only_bound_spans_full_day(self) -> None:
        d_start = cleaner.parse_date_bound("2024-06-15", end_of_day=False)
        d_end = cleaner.parse_date_bound("2024-06-15", end_of_day=True)
        self.assertGreater(d_end, d_start)
        self.assertGreater((d_end - d_start).total_seconds(), 86399)

    def test_invalid_date_bound_exits(self) -> None:
        with self.assertRaises(SystemExit):
            cleaner.parse_date_bound("not-a-date", end_of_day=False)

    def test_delete_status_handling(self) -> None:
        with self._mock_client() as client:
            self.assertEqual(cleaner.delete_with_backoff(client, CHANNEL_ID, "123"), "deleted")
            self.assertEqual(cleaner.delete_with_backoff(client, CHANNEL_ID, "404"), "missing")
            self.assertEqual(cleaner.delete_with_backoff(client, CHANNEL_ID, "999"), "skipped_system")


if __name__ == "__main__":
    unittest.main()
