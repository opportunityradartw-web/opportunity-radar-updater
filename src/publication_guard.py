"""Fail-closed routine publication policy; thresholds require explicit approval."""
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


class _RoutineClient:
    def __init__(self, client, candidate, policy):
        self._client = client
        self._candidate = candidate
        self._policy = policy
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
        print(json.dumps({"status": "SOURCE_COUNT_REVIEW", "sources": review}, sort_keys=True), flush=True)
        if any(item["review_required"] for item in review.values()):
            raise GuardRejected("SOURCE_COUNT_REVIEW_REQUIRED")
        self._sha = sha
        return sha, old

    def put(self, payload, sha):
        if self._attempted or self._sha is None or sha != self._sha or payload != self._candidate:
            raise GuardRejected("UNVERIFIED_WRITE")
        self._attempted = True
        return self._client.put(payload, sha)


def publish_guarded(client, payload, *, policy, reader, sleep):
    """Require existing verified baseline and explicit per-source review policy.

    Delegate time monotonicity, conditional write and readback to baseline publisher.
    No initialization or review bypass. Policy requires separate owner calibration.
    """
    limits = checked_policy(policy)
    source_counts(payload, fresh=True)
    return publish(_RoutineClient(client, payload, limits), payload, reader, sleep)
