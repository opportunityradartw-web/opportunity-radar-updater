"""Read-only comparison of a candidate and the last public snapshot.

No credentials, writes, row values, or automatic policy changes.
"""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import sys
from urllib.request import Request, build_opener

from publication_guard import count_review, review_receipt
from publish_github_snapshot import BRANCH, DATASETS, FILE, MAX_BYTES, RAW, NoRedirect, validate


def read_local(path):
    with path.open("rb") as stream:
        return stream.read(MAX_BYTES + 1)


def read_public_baseline():
    request = Request(RAW + "/" + BRANCH + "/" + FILE,
                      headers={"Accept": "application/json", "Cache-Control": "no-cache",
                               "User-Agent": "OpportunityRadarCountReview/1"})
    with build_opener(NoRedirect()).open(request, timeout=20) as response:
        if response.status != 200:
            raise ValueError("BASELINE_HTTP")
        return response.read(MAX_BYTES + 1)


def compare(candidate, previous):
    new_times = validate(candidate, fresh=True)
    old_times = validate(previous)
    new, old = json.loads(candidate), json.loads(previous)
    review = count_review(candidate, previous, policy=dict.fromkeys(DATASETS, 0))
    for dataset in sorted(DATASETS):
        def rows(obj):
            return Counter(tuple(row[field] for field in ("agency", "caseId", "title", "period"))
                           for row in obj["rows"] if row["dataset"] == dataset)
        before, after = rows(old), rows(new)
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
    needs_review = not time_order_valid or any(
        item["review_required"] or item["same_hash_projection_changed"] for item in review.values())
    return {"status": "REVIEW_REQUIRED" if needs_review else "NO_COUNT_DROP_OBSERVED",
            "diagnostic_only": True, "time_order_valid": time_order_valid,
            "previous_snapshot_sha256": hashlib.sha256(previous).hexdigest(),
            "candidate_snapshot_sha256": hashlib.sha256(candidate).hexdigest(),
            **review_receipt(candidate, previous),
            "sources": review}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("--baseline", type=Path,
                        help="Optional local baseline; default is anonymous public data branch")
    args = parser.parse_args()
    try:
        previous = read_local(args.baseline) if args.baseline is not None else read_public_baseline()
        result = compare(read_local(args.candidate), previous)
    except Exception as exc:
        print(json.dumps({"status": "COUNT_DIAGNOSTIC_UNAVAILABLE",
                          "error_type": type(exc).__name__}), file=sys.stderr)
        return 1
    print(json.dumps(result, sort_keys=True), flush=True)
    # Review is an observation, not a write authorization. Keep collecting evidence.
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
