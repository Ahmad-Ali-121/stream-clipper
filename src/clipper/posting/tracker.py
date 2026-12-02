"""A record of what was posted where, and what came of it: views, payout, rejections.

Nothing here posts anything. You post by hand, then log the link; the tracker keeps the numbers
together, warns before the same clip goes to the same campaign twice (campaigns reject duplicates),
and adds up views and money per campaign. Everything is in <data_dir>/tracker.json.
"""

from __future__ import annotations

import csv
import io
import logging
import time
import uuid
from pathlib import Path

from ..core.work import write_json

log = logging.getLogger(__name__)
_lock = __import__("threading").RLock()  # one change to the file at a time: the page's requests run side by side

PLATFORMS = ("YouTube Shorts", "TikTok", "Instagram Reels", "Facebook Reels", "Other")
STATUSES = ("posted", "submitted", "accepted", "rejected", "paid")
FIELDS = ("clip", "channel", "title", "version", "campaign", "platform", "url", "posted_at", "status", "views", "payout", "reason", "notes")
EDITABLE = {"campaign", "platform", "url", "posted_at", "status", "views", "payout", "reason", "notes", "version", "title"}


def _path(data_dir: Path) -> Path:
    return data_dir / "tracker.json"


BACKUP = "tracker.backup.json"  # the record as it was before the latest change: what a damaged record is put back from
problem = ""  # the last thing that went wrong with the record, in plain words, for the Posted and earnings page ("" = nothing)


def _read_rows(path: Path) -> list[dict] | None:
    """The rows in ``path``; None when there is no such file. A file that is there but cannot be read as a list of rows
    raises ValueError: that is NOT the same as an empty record, and must never be written over as if it were."""
    import json
    import time

    if not path.exists():
        return None
    for attempt in range(6):
        try:
            text = path.read_text(encoding="utf-8")
            break
        except PermissionError:  # being replaced this instant by another change (Windows)
            if attempt == 5:
                raise
            time.sleep(0.05)
    data = json.loads(text) if text.strip() else []
    if not isinstance(data, list) or not all(isinstance(r, dict) for r in data):
        raise ValueError("it does not hold a list of posts")
    return data


def load(data_dir: Path) -> list[dict]:
    """Every post on record. A damaged record is never treated as empty: the damaged file is kept aside under another name,
    the copy from before the latest change is put back, and the page is told (``problem``)."""
    global problem
    import os
    import time

    path = _path(data_dir)
    with _lock:
        try:
            return _read_rows(path) or []
        except ValueError as e:
            aside = path.with_name(f"tracker.damaged-{time.strftime('%Y%m%d-%H%M%S')}.json")
            os.replace(path, aside)  # kept, never deleted: a person can look at it. If even this fails the error is shown and nothing is changed
            try:
                rows = _read_rows(path.with_name(BACKUP)) or []
            except (OSError, ValueError):
                rows = []
            if rows:
                write_json(path, rows)
            problem = (f"The record of what you posted (tracker.json) was damaged and could not be read ({str(e)[:120]}). The damaged file was kept as {aside.name} in {data_dir}. "
                       + (f"The copy from before the latest change was put back: {len(rows)} post(s). Check that the newest one is there."
                          if rows else "No earlier copy could be read, so the list starts empty. Nothing was deleted: the damaged file still holds the old rows."))
            log.error("THE RECORD OF WHAT WAS POSTED IS DAMAGED. %s", problem)
            return rows


def _save(data_dir: Path, rows: list[dict]) -> None:
    """Write the record, keeping the one it replaces as the backup. Only ever called with rows that came from ``load``."""
    import shutil

    path = _path(data_dir)
    if path.exists():
        try:
            if _read_rows(path) is not None:  # a file that reads well: worth keeping as the way back
                shutil.copyfile(path, path.with_name(BACKUP))
        except (OSError, ValueError) as e:
            log.warning("the backup of the posted record could not be made (%s); the record itself is saved all the same", e)
    write_json(path, rows)


def _clean(field: str, value):
    if field in ("views",):
        if value in ("", None):
            return None
        n = float(value)
        if n != n or n in (float("inf"), float("-inf")):
            raise ValueError("views must be an ordinary number")
        n = int(n)
        if n < 0:
            raise ValueError("views cannot be negative")
        return n
    if field == "payout":
        if value in ("", None):
            return None
        n = float(value)
        if n != n or n in (float("inf"), float("-inf")):
            raise ValueError("a payout must be an ordinary number")
        n = round(n, 2)
        if n < 0:
            raise ValueError("a payout cannot be negative")
        return n
    if field == "platform" and value not in PLATFORMS:
        raise ValueError(f"the platform must be one of: {', '.join(PLATFORMS)}")
    if field == "status" and value not in STATUSES:
        raise ValueError(f"the status must be one of: {', '.join(STATUSES)}")
    if field == "url":
        value = str(value or "").strip()
        if value and not value.lower().startswith(("http://", "https://")):
            raise ValueError("the link must start with http:// or https://")
        return value
    return str(value or "").strip()


def duplicate(rows: list[dict], clip: str, campaign: str, skip_id: str = "") -> dict | None:
    """An earlier post of the same clip to the same campaign, if any (A and B versions are the same clip)."""
    if not clip or not campaign:
        return None
    return next((r for r in rows if r["id"] != skip_id and r.get("clip") == clip and (r.get("campaign") or "").lower() == campaign.lower()), None)


def add(data_dir: Path, entry: dict, allow_duplicate: bool = False) -> dict:
    with _lock:
        return _add(data_dir, entry, allow_duplicate)


def _add(data_dir: Path, entry: dict, allow_duplicate: bool = False) -> dict:
    rows = load(data_dir)
    row = {"id": uuid.uuid4().hex[:10], "clip": str(entry.get("clip") or ""), "channel": str(entry.get("channel") or ""), "version": "A",
           "campaign": "", "platform": "YouTube Shorts", "url": "", "posted_at": time.strftime("%Y-%m-%d %H:%M"), "status": "posted",
           "views": None, "payout": None, "reason": "", "notes": "", "title": ""}
    for k in EDITABLE:
        if k in entry:
            row[k] = _clean(k, entry[k])
    before = duplicate(rows, row["clip"], row["campaign"])
    if before and not allow_duplicate:
        raise ValueError(f"this clip is already logged for the campaign '{row['campaign']}' ({before['platform']}, {before['posted_at']}). "
                         "Campaigns reject the same clip twice, and versions A and B count as the same clip.")
    row["updated_at"] = time.strftime("%Y-%m-%d %H:%M")
    rows.append(row)
    _save(data_dir, rows)
    return row


def update(data_dir: Path, row_id: str, changes: dict) -> dict:
    with _lock:
        return _update(data_dir, row_id, changes)


def _update(data_dir: Path, row_id: str, changes: dict) -> dict:
    rows = load(data_dir)
    row = next((r for r in rows if r["id"] == row_id), None)
    if row is None:
        raise KeyError(f"no such tracker entry: {row_id}")
    unknown = set(changes) - EDITABLE
    if unknown:
        raise ValueError(f"these cannot be changed: {', '.join(sorted(unknown))}")
    for k, v in changes.items():
        row[k] = _clean(k, v)
    row["updated_at"] = time.strftime("%Y-%m-%d %H:%M")
    _save(data_dir, rows)
    return row


def delete(data_dir: Path, row_id: str) -> int:
    with _lock:
        rows = load(data_dir)
        kept = [r for r in rows if r["id"] != row_id]
        _save(data_dir, kept)
        return len(rows) - len(kept)


def totals(rows: list[dict]) -> dict:
    """Views and money overall and per campaign, and how many posts were rejected."""
    def block(items: list[dict]) -> dict:
        return {"posts": len(items), "views": sum(int(r.get("views") or 0) for r in items),
                "payout": round(sum(float(r.get("payout") or 0) for r in items), 2),
                "rejected": sum(1 for r in items if r.get("status") == "rejected"),
                "paid": sum(1 for r in items if r.get("status") == "paid")}

    by: dict[str, list[dict]] = {}
    for r in rows:
        by.setdefault(r.get("campaign") or "(no campaign)", []).append(r)
    out = block(rows)
    out["campaigns"] = {name: block(items) for name, items in sorted(by.items())}
    return out


def to_csv(rows: list[dict]) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(FIELDS)
    for r in rows:
        w.writerow(["" if r.get(f) is None else r.get(f) for f in FIELDS])
    return buf.getvalue()


def refresh_views(data_dir: Path, cfg) -> dict:
    """Read the public view count of every logged link that yt-dlp understands. Returns how many were updated and why others were not."""
    from ..streams.fetch import _ytdlp
    from ..core.tools import ToolError, run

    updated, problems = 0, []
    for r in load(data_dir):
        if not r.get("url"):
            continue
        try:
            proc = run(_ytdlp(cfg) + ["--skip-download", "--print", "%(view_count)s", r["url"]], timeout_s=90, retries=0, what="reading a view count")
            value = (proc.stdout.strip().splitlines() or [""])[-1]
            if not value.isdigit():
                raise ToolError(f"the page gave no view count ({value or 'empty'})")
            # Reading takes up to a minute and a half a link. Each count is written onto the list as it is on disk at
            # that moment, so a post logged or a payout typed while this runs is not overwritten by an old copy.
            with _lock:
                rows = load(data_dir)
                row = next((x for x in rows if x.get("id") == r.get("id") and x.get("url") == r["url"]), None)
                if row is not None:
                    row["views"], row["updated_at"] = int(value), time.strftime("%Y-%m-%d %H:%M")
                    _save(data_dir, rows)
                    updated += 1
        except ToolError as e:
            problems.append(f"{r.get('platform')} {r['url']}: {str(e)[:160]}")
            log.warning("tracker: views not read for %s (%s)", r["url"], e)
    return {"updated": updated, "problems": problems}
