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
Omit --baseline to resolve the public data branch head and read its immutable URL anonymously. Local baseline comparisons do not emit a publication receipt. The candidate
must pass the existing fresh snapshot validator. Do not upload source rows
or raw files to build artifacts. Retain aggregate log receipts across successive
existing scheduled runs; compare normal changes and investigate conflicts before
approving per-source limits. No threshold is inferred from a single observation.
## One-time manual count review

The existing schedule currently runs verification only. Keep the zero-drop policy. When a per-source drop
persists, check the raw, duplicate and quarantine counts, exact-row deltas,
source hashes and observation times. If the observed change is acceptable,
record the decision and the verify-only job link in the review record.

Trigger the existing manual publication workflow on main with
`publish_candidate: true` and the exact `count_review_receipt` from that
diagnostic. The existing CircleCI approval job and manual publisher context
still apply. The receipt includes the baseline branch commit and full bytes¡¦ SHA-256, plus a
canonical candidate digest of schema, all three XML hashes and all projected
rows. Fetch timestamps are excluded from the digest because the approved job
fetches all feeds again and independently enforces freshness and time order.
The diagnostic logs the full original candidate hash separately for audit.

A changed baseline, changed source bytes or changed rows requires fresh review.
A valid receipt can authorize only a candidate that currently fails the count
policy. A successful write replaces the approved baseline, preventing reuse.
The receipt is a public content fingerprint. The CircleCI approval job and
restricted manual Context are the authorization boundary. Verify the allowed
approvers, project and main-only restriction before using the job. Scheduled
pipelines run verification only, even if given manual publication parameters.
Matching source hashes with changed projected rows are rejected, including
when a receipt is supplied. Restoring old bytes creates a new commit, so it
requires a new receipt and approval. Keep writers serialized while preparing
a rollback. GitHub¡¦s conditional PUT compares the current file blob. Normal candidates publish
through the existing path with an empty receipt. After a write or readback
failure, check the remote branch and immutable commit before any further write.

Tests: python -B -m unittest discover -s tests with PYTHONPATH=src.
Candidate changes require complete regression and real verify-only log review.

## Scheduled publication acceptance

The scheduled ID parameter only routes workflows. Before enabling writes, verify
the existing schedule ID and Scheduling System actor using CircleCI records.
Restrict the scheduled Context to this project, main, the approved checkout
revision, the verified schedule ID and schedule trigger type, with SSH disabled.
The scheduled Context supplies RADAR_SCHEDULED_GITHUB_TOKEN. The manual Context
supplies RADAR_GITHUB_TOKEN. Verify the restrictions with an empty Context and
test API triggers, other schedules, unapproved revisions and unauthorized reruns.

Use an isolated target to verify concurrent writers, replay, HTTP 503 after a
write, credential revocation, conditional rollback and anonymous readback. For
an ambiguous write outcome, inspect the remote commit and bytes before retrying.
A rollback must preserve a newer concurrent commit. Verify receipt of failure,
stale-snapshot and quota notifications before production cutover.