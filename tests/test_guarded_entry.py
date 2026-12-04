"""Offline tests for the actual publication CLI; all remote operations mocked."""
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timedelta, timezone
from io import StringIO
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

import publish_github_snapshot as publisher
from publication_guard import blob_sha, review_receipt


def snapshot(counts, age=0):
    now = datetime.now(timezone.utc) - timedelta(minutes=age)
    observed = now.astimezone(publisher.TAIPEI).strftime("%Y-%m-%d %H:%M:%S")
    return json.dumps({"schema": 1, "generatedAt": now.isoformat(),
                       "observations": {k: {"observedAt": observed, "sha256": f"{counts[k]:064x}"} for k in publisher.DATASETS},
                       "rows": [{"dataset": k, "title": "synthetic", "agency": "synthetic", "caseId": str(i), "period": "synthetic"}
                                for k in sorted(publisher.DATASETS) for i in range(counts[k])]}).encode()


class GuardedEntryTests(unittest.TestCase):
    def setUp(self):
        self.counts = dict.fromkeys(publisher.DATASETS, 10)
        self.old = snapshot(self.counts, 2)
        self.client = Mock()
        self.client.baseline_commit = "c" * 40
        self.client.existing.return_value = (blob_sha(self.old), self.old)
        self.client.put.return_value = "a" * 40
        self.env = {"CIRCLECI": "true", "CIRCLE_JOB": "publish-candidate",
                    "SCHEDULED_PUBLICATION": "false", "RADAR_PUBLISH_TRIGGER": "api",
                    "CIRCLE_BRANCH": "main", "CIRCLE_PROJECT_REPONAME": "opportunity-radar-updater",
                    "CIRCLE_PROJECT_USERNAME": "opportunityradartw-web", "RADAR_GITHUB_TOKEN": "synthetic-not-a-token",
                    "RADAR_COUNT_POLICY": json.dumps(dict.fromkeys(publisher.DATASETS, 20))}
        self.candidate = snapshot(self.counts)

    def invoke(self, *, candidate=None, env=None, approval=""):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "candidate.json"
            path.write_bytes(self.candidate if candidate is None else candidate)
            out, err = StringIO(), StringIO()
            with patch.dict(os.environ, self.env if env is None else env, clear=True), \
                 patch.object(sys, "argv", ["publish_github_snapshot.py", str(path),
                                            "--count-review-receipt=" + approval]), \
                 patch.object(publisher, "GitHub", return_value=self.client) as factory, \
                 patch.object(publisher, "read_public") as reader, \
                 patch.object(publisher.time, "sleep"), redirect_stdout(out), redirect_stderr(err):
                code = publisher.main()
            return code, out.getvalue(), err.getvalue(), factory, reader

    def test_missing_policy_never_creates_client(self):
        env = {k: v for k, v in self.env.items() if k != "RADAR_COUNT_POLICY"}
        code, _, err, factory, _ = self.invoke(env=env)
        self.assertEqual(code, 1)
        self.assertIn("COUNT_POLICY_REQUIRED", err)
        factory.assert_not_called()

    def test_invalid_or_duplicate_policy_never_creates_client(self):
        for policy in ("{}", "not json", '{"6574":20,"6574":99,"7260":20,"7261":20}',
                       '{"6574":true,"7260":20,"7261":20}', '{"6574":100,"7260":20,"7261":20}'):
            with self.subTest(policy=policy):
                code, _, err, factory, _ = self.invoke(env={**self.env, "RADAR_COUNT_POLICY": policy})
                self.assertEqual(code, 1)
                self.assertIn("GUARD_REJECTED", err)
                factory.assert_not_called()

    def test_valid_policy_uses_guarded_path(self):
        code, out, _, _, reader = self.invoke()
        self.assertEqual(code, 0)
        self.assertIn("SOURCE_COUNT_REVIEW", out)
        self.assertIn("GITHUB_READBACK_VERIFIED", out)
        self.client.put.assert_called_once_with(self.candidate, blob_sha(self.old))
        self.assertEqual([c.args[0] for c in reader.call_args_list], ["a" * 40, "data"])

    def test_large_drop_does_not_write_even_if_total_increases(self):
        code, out, err, _, reader = self.invoke(candidate=snapshot({"6574": 7, "7260": 50, "7261": 10}))
        self.assertEqual(code, 1)
        self.assertIn("SOURCE_COUNT_REVIEW_REQUIRED", err)
        review = json.loads(out.splitlines()[0])["sources"]
        self.assertTrue(review["6574"]["review_required"])
        self.client.put.assert_not_called()
        reader.assert_not_called()

    def test_missing_baseline_does_not_initialize(self):
        self.client.existing.return_value = None
        code, _, err, _, _ = self.invoke()
        self.assertEqual(code, 1)
        self.assertIn("BASELINE_MISSING", err)
        self.client.put.assert_not_called()

    def test_reviewed_drop_allows_fresh_refetch_with_identical_content(self):
        counts = {**self.counts, "6574": 7}
        approval = review_receipt(snapshot(counts, 1), self.old, self.client.baseline_commit)["count_review_receipt"]
        candidate = snapshot(counts)
        code, out, _, _, reader = self.invoke(candidate=candidate, approval=approval)
        self.assertEqual(code, 0)
        self.assertIn("COUNT_REVIEW_APPROVED", out)
        self.client.put.assert_called_once_with(candidate, blob_sha(self.old))
        self.assertEqual([c.args[0] for c in reader.call_args_list], ["a" * 40, "data"])

    def test_review_rejects_changed_baseline_rows_or_source_hash(self):
        counts = {**self.counts, "6574": 7}
        candidate = snapshot(counts)
        approval = review_receipt(candidate, self.old, self.client.baseline_commit)["count_review_receipt"]
        other = snapshot(self.counts, 1)
        for baseline, payload in (
            (other, candidate),
            (self.old, candidate.replace(b'"title": "synthetic"', b'"title": "changed"', 1)),
            (self.old, candidate.replace(f"{counts['6574']:064x}".encode(), b"b" * 64, 1)),
            (self.old, self.candidate),
        ):
            with self.subTest(baseline_changed=baseline != self.old, payload=payload == candidate):
                self.client.existing.return_value = (blob_sha(baseline), baseline)
                code, _, err, _, _ = self.invoke(candidate=payload, approval=approval)
                self.assertEqual(code, 1)
                self.assertIn("COUNT_REVIEW_RECEIPT_MISMATCH", err)
        self.client.put.assert_not_called()

    def test_review_cannot_override_freshness_or_source_time_order(self):
        counts = {**self.counts, "6574": 7}
        for age in (3, 16):
            candidate = snapshot(counts, age)
            approval = review_receipt(candidate, self.old, self.client.baseline_commit)["count_review_receipt"]
            code, _, err, _, _ = self.invoke(candidate=candidate, approval=approval)
            self.assertEqual(code, 1)
            self.assertIn("PUBLISH_OR_READBACK_FAILED ValueError", err)
        self.client.put.assert_not_called()

    def test_same_hash_projection_change_rejects_even_reviewed_drop(self):
        counts = {**self.counts, "6574": 7}
        candidate = snapshot(counts).replace(
            f"{counts['6574']:064x}".encode(), f"{self.counts['6574']:064x}".encode()
        )
        approval = review_receipt(candidate, self.old, self.client.baseline_commit)["count_review_receipt"]
        for supplied in ("", approval):
            code, _, err, _, _ = self.invoke(candidate=candidate, approval=supplied)
            self.assertEqual(code, 1)
            self.assertIn("SAME_HASH_PROJECTION_CHANGED", err)
        self.client.put.assert_not_called()

    def test_receipt_replay_against_published_candidate_does_not_write_again(self):
        counts = {**self.counts, "6574": 7}
        candidate = snapshot(counts)
        approval = review_receipt(candidate, self.old, self.client.baseline_commit)["count_review_receipt"]
        self.assertEqual(self.invoke(candidate=candidate, approval=approval)[0], 0)
        self.client.existing.return_value = (blob_sha(candidate), candidate)
        code, _, err, _, _ = self.invoke(candidate=snapshot(counts), approval=approval)
        self.assertEqual(code, 1)
        self.assertIn("COUNT_REVIEW_RECEIPT_MISMATCH", err)
        self.client.put.assert_called_once()

    def test_receipt_replay_after_restoring_identical_baseline_bytes(self):
        candidate = snapshot({**self.counts, "6574": 7})
        approval = review_receipt(candidate, self.old, self.client.baseline_commit)["count_review_receipt"]
        self.client.baseline_commit = "d" * 40
        code, _, err, _, _ = self.invoke(candidate=candidate, approval=approval)
        self.assertEqual(code, 1)
        self.assertIn("COUNT_REVIEW_RECEIPT_MISMATCH", err)
        self.client.put.assert_not_called()

    def test_wrong_blob_does_not_write(self):
        self.client.existing.return_value = ("b" * 40, self.old)
        code, _, err, _, _ = self.invoke()
        self.assertEqual(code, 1)
        self.assertIn("BASELINE_BLOB_MISMATCH", err)
        self.client.put.assert_not_called()

    def test_wrong_project_rejected(self):
        with self.assertRaisesRegex(ValueError, "unexpected publishing project"):
            self.invoke(env={**self.env, "CIRCLE_PROJECT_REPONAME": "other"})
        self.client.existing.assert_not_called()
        self.client.put.assert_not_called()

    def test_write_failure_not_retried(self):
        self.client.put.side_effect = OSError("synthetic failure")
        code, _, err, _, reader = self.invoke()
        self.assertEqual(code, 1)
        self.assertIn("PUBLISH_OR_READBACK_FAILED", err)
        self.client.put.assert_called_once()
        reader.assert_not_called()

    def test_wrong_job_never_creates_publisher(self):
        for overrides in ({"CIRCLE_JOB": "verify-only"}, {"CIRCLECI": "false"},
                          {"RADAR_PUBLISH_TRIGGER": "webhook"}, {"SCHEDULED_PUBLICATION": "invalid"}):
            with self.subTest(overrides=overrides):
                code, _, err, factory, reader = self.invoke(env={**self.env, **overrides})
                self.assertEqual(code, 1)
                self.assertIn("PUBLISH_OR_READBACK_FAILED ValueError", err)
                factory.assert_not_called()
                reader.assert_not_called()

    def test_mixed_credentials_never_create_publisher(self):
        code, _, err, factory, _ = self.invoke(env={**self.env, "RADAR_SCHEDULED_GITHUB_TOKEN": "synthetic-other"})
        self.assertEqual(code, 1)
        factory.assert_not_called()
        self.assertNotIn("synthetic-other", err)

    def test_scheduled_uses_only_scheduled_token(self):
        env = {k: v for k, v in self.env.items() if k != "RADAR_GITHUB_TOKEN"}
        env.update(SCHEDULED_PUBLICATION="true", RADAR_PUBLISH_TRIGGER="schedule",
                   RADAR_SCHEDULED_GITHUB_TOKEN="synthetic-scheduled")
        code, _, _, factory, _ = self.invoke(env=env)
        self.assertEqual(code, 0)
        factory.assert_called_once_with("synthetic-scheduled")

    def test_scheduled_rejects_manual_approval_and_missing_token(self):
        env = {k: v for k, v in self.env.items() if k != "RADAR_GITHUB_TOKEN"}
        env.update(SCHEDULED_PUBLICATION="true", RADAR_PUBLISH_TRIGGER="schedule")
        for supplied, approval in ((env, ""), ({**env, "RADAR_SCHEDULED_GITHUB_TOKEN": "synthetic-scheduled"}, "f" * 64)):
            code, _, _, factory, _ = self.invoke(env=supplied, approval=approval)
            self.assertEqual(code, 1)
            factory.assert_not_called()
