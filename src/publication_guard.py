"""Fail-closed publication; a narrow independently confirmed drop can be automatic."""
from collections import Counter
import hashlib
import json
import re

from publish_github_snapshot import DATASETS, publish, unique_object, validate


class GuardRejected(ValueError):
    """Fixed diagnostic code; never contains source records or secrets."""


def checked_policy(policy):
    if type(policy) is not dict or set(policy) != DATASETS:
        raise GuardRejected("COUNT_POLICY_REQUIRED")
    if any(type(n) is not int or not 0 <= n < 100 for n in policy.values()):
        raise GuardRejected("COUNT_POLICY_INVALID")
    return dict(policy)


def parse_policy(raw):
    if type(raw) is not str or not raw or len(raw) > 256:
        raise GuardRejected("COUNT_POLICY_REQUIRED")
    try:
        value = json.loads(raw, object_pairs_hook=unique_object)
    except ValueError:
        raise GuardRejected("COUNT_POLICY_INVALID") from None
    return checked_policy(value)


def source_counts(payload, *, fresh=False):
    if type(payload) is not bytes:
        raise GuardRejected("PAYLOAD_TYPE")
    validate(payload, fresh=fresh)
    counts = Counter(row["dataset"] for row in json.loads(payload)["rows"])
    return {key: counts[key] for key in sorted(DATASETS)}


def count_review(candidate, previous, *, policy):
    limits = checked_policy(policy)
    new, old = source_counts(candidate), source_counts(previous)
    return {key: {"previous": old[key], "candidate": new[key],
                  "max_drop_percent": limits[key],
                  "review_required": (old[key] - new[key]) * 100 > old[key] * limits[key]}
            for key in sorted(DATASETS)}


def blob_sha(payload):
    # Git SHA-1 object identity, not a signature or the source SHA-256.
    return hashlib.sha1(b"blob " + str(len(payload)).encode("ascii") + b"\0" + payload).hexdigest()


def rows_by_source(snapshot):
    rows = {dataset: Counter() for dataset in DATASETS}
    for row in snapshot["rows"]:
        rows[row["dataset"]][tuple(row[field] for field in ("agency", "caseId", "title", "period"))] += 1
    return rows


def auto_confirm_count_drop(candidate, baseline, review, confirm):
    """Confirm only the observed one-row loss pattern, not a statistical tolerance.

    One source, one exact removed row, no replacement, baseline at least 100.
    All other declines, mismatches and failed fetches stay fail-closed.
    """
    if confirm is None:
        return None
    dropped = [k for k in sorted(DATASETS) if review[k]["candidate"] < review[k]["previous"]]
    if len(dropped) != 1:
        return None
    dataset = dropped[0]
    item = review[dataset]
    if (not item["review_required"] or item["previous"] < 100
            or item["previous"] - item["candidate"] != 1):
        return None
    new, old = json.loads(candidate), json.loads(baseline)
    new_rows, old_rows = rows_by_source(new)[dataset], rows_by_source(old)[dataset]
    if (sum((old_rows - new_rows).values()) != 1 or new_rows - old_rows
            or new["observations"][dataset]["sha256"] == old["observations"][dataset]["sha256"]):
        return None
    try:
        if confirm(candidate, dataset) is True:
            return dataset
    except Exception:
        # Do not leak source data or exception details, and never authorize on error.
        return None
    return None


def review_receipt(candidate, baseline, baseline_commit):
    snapshot = json.loads(candidate)
    # A fresh refetch may change timestamps. Bind all source bytes and projected rows.
    content = json.dumps({
        "schema": snapshot["schema"],
        "source_sha256": {key: value["sha256"] for key, value in snapshot["observations"].items()},
        "rows": snapshot["rows"],
    }, sort_keys=True, separators=(",", ":")).encode("ascii")
    baseline_hash = hashlib.sha256(baseline).hexdigest()
    candidate_hash = hashlib.sha256(content).hexdigest()
    result = {"baseline_sha256": baseline_hash, "candidate_content_sha256": candidate_hash}
    if baseline_commit is not None:
        if not re.fullmatch(r"[0-9a-f]{40}", baseline_commit):
            raise GuardRejected("BASELINE_COMMIT_INVALID")
        approval = hashlib.sha256(
            f"radar-count-review-v2:{baseline_commit}:{baseline_hash}:{candidate_hash}".encode("ascii")
        ).hexdigest()
        result.update(baseline_commit=baseline_commit, count_review_receipt=approval)
    return result


class _RoutineClient:
    def __init__(self, client, candidate, policy, approval, confirm):
        self._client = client
        self._candidate = candidate
        self._policy = policy
        self._approval = approval
        self._confirm = confirm
        self._sha = None
        self._attempted = False

    def existing(self):
        previous = self._client.existing()
        if previous is None:
            raise GuardRejected("BASELINE_MISSING")
        if type(previous) is not tuple or len(previous) != 2:
            raise GuardRejected("BASELINE_RECEIPT_INVALID")
        sha, old = previous
        if type(sha) is not str or not re.fullmatch(r"[0-9a-f]{40}", sha):
            raise GuardRejected("BASELINE_RECEIPT_INVALID")
        source_counts(old)
        if blob_sha(old) != sha:
            raise GuardRejected("BASELINE_BLOB_MISMATCH")
        review = count_review(self._candidate, old, policy=self._policy)
        baseline_commit = getattr(self._client, "baseline_commit", None)
        if type(baseline_commit) is not str or not re.fullmatch(r"[0-9a-f]{40}", baseline_commit):
            raise GuardRejected("BASELINE_COMMIT_INVALID")
        receipt = review_receipt(self._candidate, old, baseline_commit)
        candidate, baseline = json.loads(self._candidate), json.loads(old)
        candidate_rows, baseline_rows = rows_by_source(candidate), rows_by_source(baseline)
        for dataset in sorted(DATASETS):
            same_hash = candidate["observations"][dataset]["sha256"] == baseline["observations"][dataset]["sha256"]
            if same_hash and candidate_rows[dataset] != baseline_rows[dataset]:
                raise GuardRejected("SAME_HASH_PROJECTION_CHANGED")
        # Reject stale input before doing any extra network work.
        from publish_github_snapshot import require_newer
        require_newer(validate(self._candidate, fresh=True), validate(old))
        confirmed = None if self._approval else auto_confirm_count_drop(
            self._candidate, old, review, self._confirm)
        if confirmed is not None:
            review[confirmed]["review_required"] = False
            review[confirmed]["automatic_confirmation"] = True
        print(json.dumps({"status": "SOURCE_COUNT_REVIEW", "sources": review, **receipt},
                         sort_keys=True), flush=True)
        needs_review = any(item["review_required"] for item in review.values())
        if self._approval and (not needs_review or self._approval != receipt["count_review_receipt"]):
            raise GuardRejected("COUNT_REVIEW_RECEIPT_MISMATCH")
        if needs_review and not self._approval:
            raise GuardRejected("SOURCE_COUNT_REVIEW_REQUIRED")
        self._sha = sha
        return sha, old

    def put(self, payload, sha):
        if self._attempted or self._sha is None or sha != self._sha or payload != self._candidate:
            raise GuardRejected("UNVERIFIED_WRITE")
        self._attempted = True
        if self._approval:
            print(json.dumps({"status": "COUNT_REVIEW_APPROVED",
                              "count_review_receipt": self._approval}), flush=True)
        return self._client.put(payload, sha)


def publish_guarded(client, payload, *, policy, reader, sleep, approval="", confirm=None):
    """Require existing verified baseline and explicit per-source review policy.

    Delegate time monotonicity, conditional write and readback to baseline publisher.
    An approval is scoped to one reviewed baseline and candidate content pair.
    """
    limits = checked_policy(policy)
    source_counts(payload, fresh=True)
    return publish(_RoutineClient(client, payload, limits, approval, confirm), payload, reader, sleep)
