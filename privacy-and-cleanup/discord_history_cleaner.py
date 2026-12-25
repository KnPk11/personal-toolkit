#!/usr/bin/env python3
"""Discord Channel/DM Message History Cleaner (v1.0).

Targeted, resumable Discord message history cleaner for a single channel or DM
using ``httpx`` and a ``DISCORD_TOKEN`` environment variable (never hardcoded):

  - Dry-run by default : Fetches matching messages and writes UTF-8 JSON
                         previews to ``candidates.json`` without deleting.
  - Explicit confirm   : Passing ``--execute`` requires typing the exact target
                         channel ID before sending any ``DELETE`` requests.
  - Resumable log      : Records every ``deleted``, ``missing``, and
                         ``skipped_system`` message ID to ``deleted_log.jsonl``
                         so interrupted runs pick up cleanly.
  - Ordering & ranges  : Supports ``--oldest-first`` / ``--earliest-first``,
                         ``--after`` / ``--before`` date or ISO-8601 bounds,
                         and cursor-based pagination (``--limit`` / ``--all``)
                         to avoid Discord search's 9,975 offset ceiling.

Requires ``httpx`` (e.g. ``pip install httpx``) and ``DISCORD_TOKEN`` in the
environment. Note that automating a regular user account may violate Discord's
Terms of Service; use at your own discretion.
"""

from __future__ import annotations

import argparse
import json
import os
import random
import re
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
import httpx

__version__ = "1.0.0"

API_BASE = "https://discord.com/api/v9"
DISCORD_EPOCH_MS = 1420070400000
DATE_ONLY_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def headers(token: str) -> dict[str, str]:
    return {
        "Authorization": token,
        "User-Agent": "Mozilla/5.0",
    }


def parse_date_bound(value: str, *, end_of_day: bool) -> datetime:
    raw = value.strip()
    local_tz = datetime.now().astimezone().tzinfo
    if DATE_ONLY_RE.match(raw):
        dt = datetime.fromisoformat(raw).replace(tzinfo=local_tz)
        if end_of_day:
            dt = dt.replace(hour=23, minute=59, second=59, microsecond=999000)
        return dt.astimezone(timezone.utc)

    try:
        dt = datetime.fromisoformat(raw)
    except ValueError as exc:
        raise SystemExit(
            f"Invalid date/timestamp {value!r}. Use YYYY-MM-DD or ISO-8601 (e.g. 2024-06-15T14:30:00)."
        ) from exc

    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=local_tz)
    return dt.astimezone(timezone.utc)


def datetime_to_snowflake(dt: datetime) -> int:
    ms = int(dt.astimezone(timezone.utc).timestamp() * 1000)
    delta = max(0, ms - DISCORD_EPOCH_MS)
    return delta << 22


def parse_message_timestamp(ts: str | None) -> datetime | None:
    if not ts:
        return None
    try:
        dt = datetime.fromisoformat(ts)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def search_with_backoff(client: httpx.Client, url: str, params: dict[str, str | int]) -> dict:
    while True:
        resp = client.get(url, params=params)
        if resp.status_code in (202, 429):
            try:
                retry_after = float(resp.json().get("retry_after", 2.0))
            except Exception:
                retry_after = 2.0
            time.sleep(retry_after + random.uniform(0.2, 0.8))
            continue
        resp.raise_for_status()
        return resp.json()


def fetch_my_messages(
    client: httpx.Client,
    channel_id: str,
    author_id: str,
    limit: int | None = 50,
    *,
    oldest_first: bool = False,
    after: datetime | None = None,
    before: datetime | None = None,
    logged_ids: set[str] | None = None,
    page_delay: tuple[float, float] = (0.5, 1.0),
) -> list[dict]:
    # Uses Discord's search endpoint scoped to one channel and one author,
    # paginating with min_id / max_id cursors to avoid the 9,975 offset ceiling.
    url = f"{API_BASE}/channels/{channel_id}/messages/search"
    sort_order = "asc" if oldest_first else "desc"
    skip_ids = logged_ids or set()

    cursor_min: int | None = None
    if after is not None:
        min_sf = datetime_to_snowflake(after)
        if min_sf > 0:
            cursor_min = min_sf - 1

    cursor_max: int | None = None
    if before is not None:
        cursor_max = datetime_to_snowflake(before + timedelta(milliseconds=1))

    found: list[dict] = []
    seen_ids: set[str] = set()
    page = 0

    while limit is None or len(found) < limit:
        if cursor_min is not None and cursor_max is not None and cursor_min >= cursor_max:
            break

        params: dict[str, str | int] = {
            "author_id": author_id,
            "sort_by": "timestamp",
            "sort_order": sort_order,
            "limit": 25,
        }
        if cursor_min is not None:
            params["min_id"] = str(cursor_min)
        if cursor_max is not None:
            params["max_id"] = str(cursor_max)

        if page > 0 and page_delay[1] > 0:
            time.sleep(random.uniform(*page_delay))

        data = search_with_backoff(client, url, params)
        page += 1
        groups = data.get("messages", [])
        if not groups:
            break

        page_hit_ids: list[int] = []
        for group in groups:
            has_hit_flag = any("hit" in m for m in group)
            for msg in group:
                if has_hit_flag and not msg.get("hit"):
                    continue
                msg_id_str = str(msg.get("id", ""))
                if not msg_id_str.isdigit():
                    continue
                page_hit_ids.append(int(msg_id_str))

                if msg_id_str in seen_ids or msg_id_str in skip_ids:
                    continue
                if str(msg.get("channel_id")) != channel_id:
                    continue
                if str(msg.get("author", {}).get("id")) != author_id:
                    continue

                if after is not None or before is not None:
                    msg_dt = parse_message_timestamp(msg.get("timestamp"))
                    if msg_dt is None:
                        continue
                    if after is not None and msg_dt < after:
                        continue
                    if before is not None and msg_dt > before:
                        continue

                seen_ids.add(msg_id_str)
                found.append(msg)
                if limit is not None and len(found) >= limit:
                    break
            if limit is not None and len(found) >= limit:
                break

        if not page_hit_ids:
            break

        if oldest_first:
            next_min = max(page_hit_ids)
            if cursor_min is not None and next_min <= cursor_min:
                break
            cursor_min = next_min
        else:
            next_max = min(page_hit_ids)
            if cursor_max is not None and next_max >= cursor_max:
                break
            cursor_max = next_max

        if page > 1 and (limit is None or len(found) < limit):
            print(f"Fetched page {page} ({len(found)} candidates so far)...")

    return found[:limit] if limit is not None else found


def delete_with_backoff(client: httpx.Client, channel_id: str, message_id: str) -> str:
    url = f"{API_BASE}/channels/{channel_id}/messages/{message_id}"
    while True:
        resp = client.delete(url)
        if resp.status_code in (200, 204):
            return "deleted"
        if resp.status_code == 404:
            return "missing"
        if resp.status_code == 403:
            try:
                err_code = resp.json().get("code")
            except Exception:
                err_code = None
            if err_code == 50021:
                return "skipped_system"
        if resp.status_code == 429:
            retry_after = float(resp.json().get("retry_after", 2.0))
            time.sleep(retry_after + random.uniform(0.2, 0.8))
            continue
        resp.raise_for_status()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--channel-id", required=True)
    parser.add_argument("--author-id", required=True)
    parser.add_argument(
        "--limit",
        type=int,
        default=20,
        help="Max messages to fetch/delete (default: 20; use 0 or --all for no limit)",
    )
    parser.add_argument(
        "--all",
        action="store_true",
        help="Fetch/delete all matching messages (overrides --limit)",
    )
    parser.add_argument(
        "--oldest-first",
        "--earliest-first",
        dest="oldest_first",
        action="store_true",
        help="Start from the earliest message instead of the newest",
    )
    parser.add_argument(
        "--after",
        help="Only messages on/after this date or ISO timestamp (YYYY-MM-DD or ISO-8601, local time if no tz)",
    )
    parser.add_argument(
        "--before",
        help="Only messages on/before this date or ISO timestamp (YYYY-MM-DD is inclusive of the whole day)",
    )
    parser.add_argument("--execute", action="store_true", help="Actually send DELETE requests")
    parser.add_argument("--manifest", default="candidates.json")
    parser.add_argument("--log", default="deleted_log.jsonl")
    args = parser.parse_args()

    token = os.environ.get("DISCORD_TOKEN", "").strip()
    if not token:
        raise SystemExit("Set DISCORD_TOKEN in your environment.")

    after_dt = parse_date_bound(args.after, end_of_day=False) if args.after else None
    before_dt = parse_date_bound(args.before, end_of_day=True) if args.before else None
    if after_dt and before_dt and after_dt > before_dt:
        raise SystemExit("--after must be earlier than or equal to --before.")

    effective_limit: int | None = None if (args.all or args.limit <= 0) else args.limit
    channel_id = str(args.channel_id)
    author_id = str(args.author_id)

    logged_ids = set()
    log_path = Path(args.log)
    if log_path.exists():
        for line in log_path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                rec = json.loads(line)
                if rec.get("status") in ("deleted", "missing", "skipped_system"):
                    logged_ids.add(str(rec["id"]))

    order_label = "oldest-first" if args.oldest_first else "newest-first"
    range_parts = []
    if after_dt:
        range_parts.append(f"after {after_dt.isoformat()}")
    if before_dt:
        range_parts.append(f"before {before_dt.isoformat()}")
    range_label = ", ".join(range_parts) if range_parts else "all dates"
    limit_label = "all" if effective_limit is None else str(effective_limit)
    print(f"Searching channel {channel_id} ({order_label}, {range_label}, limit={limit_label})...")

    with httpx.Client(headers=headers(token), timeout=20.0) as client:
        messages = fetch_my_messages(
            client,
            channel_id,
            author_id,
            limit=effective_limit,
            oldest_first=args.oldest_first,
            after=after_dt,
            before=before_dt,
            logged_ids=logged_ids,
        )
        candidates = [
            {
                "id": str(m["id"]),
                "channel_id": str(m["channel_id"]),
                "timestamp": m.get("timestamp"),
                "content": (m.get("content") or "")[:120],
            }
            for m in messages
        ]

        Path(args.manifest).write_text(json.dumps(candidates, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"Wrote {len(candidates)} candidates for channel {channel_id} to {args.manifest}.")
        if candidates:
            print(f"Date span: {candidates[0]['timestamp']} -> {candidates[-1]['timestamp']}")
        for c in candidates[:5]:
            print(f"  [{c['timestamp']}] {c['id']}: {c['content']!r}")

        if not args.execute:
            print("Dry-run only. Re-run with --execute to delete.")
            return

        if not candidates:
            print("Nothing to delete.")
            return

        confirm = input(f"Type the channel ID ({channel_id}) to confirm deletion of {len(candidates)} messages: ").strip()
        if confirm != channel_id:
            raise SystemExit("Confirmation mismatch; aborted.")

        with log_path.open("a", encoding="utf-8") as log_f:
            for idx, c in enumerate(candidates, start=1):
                if c["channel_id"] != channel_id:
                    raise RuntimeError(f"Channel mismatch on {c['id']}; aborting.")
                status = delete_with_backoff(client, channel_id, c["id"])
                log_f.write(json.dumps({"id": c["id"], "channel_id": channel_id, "status": status}, ensure_ascii=False) + "\n")
                log_f.flush()
                print(f"[{idx}/{len(candidates)}] {status}: {c['id']} ({c['timestamp']})")
                if idx < len(candidates):
                    time.sleep(random.uniform(1.2, 2.5))


if __name__ == "__main__":
    main()
