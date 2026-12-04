"""Build an isolated, read-only public Tainan candidate from validated local snapshots.

No network, publication credentials, existing-file replacement or PCC schema changes.
"""
import argparse
from datetime import datetime, timedelta
import hashlib
import json
import os
from pathlib import Path
import tempfile

from formal_tender_observations import observation_summary
from tainan_notices import CATEGORIES, METADATA, TAIPEI, read_snapshot, snapshot_path

SCHEMA = "or-tainan-public-v1"
MAX_AGE = timedelta(hours=48)
MAX_BYTES = 900_000
REPO_ROOT = Path(__file__).resolve().parent.parent
ROW_FIELDS = ("title", "issuer", "day", "deadline", "attachment_only", "link", "page", "row")
PAGE_FIELDS = ("resource_url", "observed_at", "rows", "sha256")


def build_candidate(paths, *, now):
    if now.utcoffset() is None or set(paths) != set(CATEGORIES):
        raise ValueError("CATEGORY_OR_CLOCK")
    now = now.astimezone(TAIPEI)
    groups, windows, rows = {}, set(), []
    for category in CATEGORIES:
        snapshot = read_snapshot(Path(paths[category]), category=category)
        if snapshot is None:
            raise ValueError("INVALID_LOCAL_SNAPSHOT")
        report = snapshot["report"]
        evidence = observation_summary(snapshot, now)
        if evidence is None:
            raise ValueError("FUTURE_OBSERVATION")
        first = datetime.fromisoformat(evidence["observed_from"])
        if now - first >= MAX_AGE:
            raise ValueError("STALE_OBSERVATION")
        windows.add((report["start"], report["end"]))
        groups[category] = {
            "label": CATEGORIES[category][0],
            "credit": report["credit"],
            "observed_from": evidence["observed_from"],
            "observed_at": evidence["observed_at"],
            "start": report["start"], "end": report["end"],
            "count": report["notice_count"],
            "pages": [{key: page[key] for key in PAGE_FIELDS} for page in report["pages"]],
        }
        rows.extend(dict(category=category, **{key: row[key] for key in ROW_FIELDS})
                    for row in snapshot["notices"])
    if len(windows) != 1:
        raise ValueError("MIXED_DATE_WINDOWS")
    if len({row["link"] for row in rows}) != len(rows):
        raise ValueError("DUPLICATE_OFFICIAL_LINK")
    rows.sort(key=lambda row: (row["day"], row["category"], row["link"]), reverse=True)
    return {
        "schema": SCHEMA, "source": "tainan", "dataset": "178031",
        "kind": "formal_tender_local_sample", "metadata_url": METADATA,
        "generated_at": now.isoformat(), "categories": groups, "rows": rows,
    }


def export_candidate(paths, output, *, now):
    """Create a NEW file outside the repository; never overwrite or publish data."""
    output = Path(output)
    parent = output.parent.resolve(strict=True)
    if parent == REPO_ROOT or REPO_ROOT in parent.parents or not parent.is_dir():
        raise ValueError("OUTPUT_MUST_BE_OUTSIDE_REPO")
    target = parent / output.name
    if os.path.lexists(target):
        raise FileExistsError("OUTPUT_EXISTS")
    candidate = build_candidate(paths, now=now)
    payload = json.dumps(candidate, ensure_ascii=False, allow_nan=False,
                         separators=(",", ":")).encode("utf-8")
    if len(payload) > MAX_BYTES:
        raise ValueError("OUTPUT_TOO_LARGE")
    temp = None
    try:
        with tempfile.NamedTemporaryFile(dir=parent, prefix=".tainan-candidate-",
                                         delete=False) as stream:
            temp = Path(stream.name)
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        if temp.read_bytes() != payload:
            raise OSError("OUTPUT_READBACK_MISMATCH")
        # Atomic creation, including concurrent attempts. No overwrite fallback.
        os.link(temp, target)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)
    return {"status": "CANDIDATE_CREATED", "rows": len(candidate["rows"]),
            "counts": {key: item["count"] for key, item in candidate["categories"].items()},
            "sha256": hashlib.sha256(payload).hexdigest()}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path,
                        help="New file in an existing external directory supporting hard links")
    args = parser.parse_args(argv)
    try:
        receipt = export_candidate({key: snapshot_path(key) for key in CATEGORIES},
                                   args.output, now=datetime.now(TAIPEI))
    except (OSError, ValueError, KeyError, TypeError, RuntimeError) as exc:
        print(json.dumps({"status": "CANDIDATE_REJECTED", "error_type": type(exc).__name__}))
        return 1
    print(json.dumps(receipt, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
