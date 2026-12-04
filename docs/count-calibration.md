# Read-only count calibration

The existing zero-drop publication policy remains unchanged. The verify-only
workflow now compares its freshly fetched candidate against the anonymous public
data snapshot, emitting aggregate per-source count differences, exact-row
multiset additions/removals, observation timestamps and SHA-256 receipts.
No publisher context or token is used. An unavailable or invalid baseline is
a failed diagnostic; a count drop is logged as REVIEW_REQUIRED without
authorizing any write. Identical source hashes with changed projected rows
are also flagged; this can arise from a projection change and requires review.
Exact-row differences do not establish official cancellations or corrections.

Local replay with a freshly generated candidate:
```sh
python -B src/review_snapshot_counts.py /path/to/candidate.json --baseline /path/to/previous.json
```
Omit --baseline to read the fixed public data URL anonymously. The candidate
must pass the existing fresh snapshot validator. Do not upload source rows
or raw files to build artifacts. Retain aggregate log receipts across successive
existing scheduled runs; compare normal changes and investigate conflicts before
approving per-source limits. No threshold is inferred from a single observation.
The publication policy and scheduling parameters, credentials, production branch
and public data are not changed by this diagnostic.

Tests: python -B -m unittest discover -s tests with PYTHONPATH=src.
Candidate changes require complete regression and real verify-only log review.
