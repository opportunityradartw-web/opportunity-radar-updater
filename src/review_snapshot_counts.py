"""Read-only comparison of a candidate and the last public snapshot.

No credentials, writes, row values, or automatic policy changes.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import re
from pathlib import Path
import sys
from urllib.request import Request, build_opener

from publication_guard import auto_confirm_count_drop, count_review, review_receipt, rows_by_source
from publish_github_snapshot import API, BRANCH, DATASETS, FILE, MAX_BYTES, RAW, NoRedirect, validate


def read_local(path):
    with path.open("rb") as stream:
        return stream.read(MAX_BYTES + 1)


def read_public_baseline():
    opener = build_opener(NoRedirect())
    head_request = Request(API + "/branches/" + BRANCH, headers={
        "Accept": "application/vnd.github+json",
        "Cache-Control": "no-cache",
        "User-Agent": "OpportunityRadarCountReview/1",
    })
    with opener.open(head_request, timeout=20) as response:
        commit = json.loads(response.read(65_536))["commit"]["sha"]
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise ValueError("BASELINE_COMMIT")
    request = Request(RAW + "/" + commit + "/" + FILE,
                      headers={"Accept": "application/json", "Cache-Control": "no-cache",
                               "User-Agent": "OpportunityRadarCountReview/1"})
    with opener.open(request, timeout=20) as response:
        if response.status != 200:
            raise ValueError("BASELINE_HTTP")
        return commit, response.read(MAX_BYTES + 1)


def compare(candidate, previous, *, baseline_commit=None, confirm=None):
    new_times = validate(candidate, fresh=True)
    old_times = validate(previous)
    new, old = json.loads(candidate), json.loads(previous)
    review = count_review(candidate, previous, policy=dict.fromkeys(DATASETS, 0))
    old_rows, new_rows = rows_by_source(old), rows_by_source(new)
    for dataset in sorted(DATASETS):
        before, after = old_rows[dataset], new_rows[dataset]
        removed, added = sum((before - after).values()), sum((after - before).values())
        same_hash = old["observations"][dataset]["sha256"] == new["observations"][dataset]["sha256"]
        review[dataset].update({
            "added_exact_rows": added, "removed_exact_rows": removed,
            "same_source_hash": same_hash,
            "same_hash_projection_changed": same_hash and bool(added or removed),
            "previous_observed_at": old["observations"][dataset]["observedAt"],
            "candidate_observed_at": new["observations"][dataset]["observedAt"],
            "previous_source_sha256": old["observations"][dataset]["sha256"],
            "candidate_source_sha256": new["observations"][dataset]["sha256"],
        })
    time_order_valid = new_times[0] > old_times[0] and all(
        new_times[1][key] >= old_times[1][key] for key in DATASETS)
    reasons = []
    if not time_order_valid:
        reasons.append("TIME_ORDER_INVALID")
    if any(item["same_hash_projection_changed"] for item in review.values()):
        reasons.append("SAME_HASH_PROJECTION_CHANGED")
    confirmed = None if reasons else auto_confirm_count_drop(candidate, previous, review, confirm)
    if confirmed is not None:
        review[confirmed]["review_required"] = False
        review[confirmed]["automatic_confirmation"] = True
    if any(item["review_required"] for item in review.values()):
        reasons.append("SOURCE_COUNT_DROP")
    needs_review = bool(reasons)
    hard_block = any(reason != "SOURCE_COUNT_DROP" for reason in reasons)
    oldest = min(old_times[1].values())
    age = max(0, int((datetime.now(timezone.utc) - oldest).total_seconds()))
    stale = age >= 48 * 3600
    readiness = "BLOCKED" if hard_block else "REVIEW_REQUIRED" if needs_review else "CANDIDATE_VALID"
    return {"status": "REVIEW_REQUIRED" if needs_review else
            "COUNT_DROP_CONFIRMED" if confirmed is not None else "NO_COUNT_DROP_OBSERVED",
            "diagnostic_only": True, "time_order_valid": time_order_valid,
            "candidate_readiness": readiness, "reasons": reasons,
            "public_snapshot_age_seconds": age, "public_snapshot_stale": stale,
            "publication_authorized": False,
            "previous_snapshot_sha256": hashlib.sha256(previous).hexdigest(),
            "candidate_snapshot_sha256": hashlib.sha256(candidate).hexdigest(),
            **review_receipt(candidate, previous, baseline_commit),
            "sources": review}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("--baseline", type=Path,
                        help="Optional local baseline; default is anonymous public data branch")
    parser.add_argument("--require-healthy", action="store_true",
                        help="Return nonzero for review, blocked candidate or stale public snapshot")
    args = parser.parse_args()
    try:
        if args.baseline is None:
            commit, previous = read_public_baseline()
        else:
            commit, previous = None, read_local(args.baseline)
        from refresh_notices import confirm_source
        result = compare(read_local(args.candidate), previous, baseline_commit=commit,
                         confirm=confirm_source if args.baseline is None else None)
    except Exception as exc:
        print(json.dumps({"status": "COUNT_DIAGNOSTIC_UNAVAILABLE",
                          "error_type": type(exc).__name__}), file=sys.stderr)
        return 1
    print(json.dumps(result, sort_keys=True), flush=True)
    # Candidate CI can pass while operational data health is degraded.
    # The strict scheduled main check exposes degradation as a nonzero job status.
    if args.require_healthy:
        if result["candidate_readiness"] == "BLOCKED":
            return 5
        if result["candidate_readiness"] == "REVIEW_REQUIRED":
            return 3
        if result["public_snapshot_stale"]:
            return 4
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
