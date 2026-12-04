"""Offline regression of narrow automatic count-loss confirmation."""
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from publication_guard import GuardRejected, blob_sha, publish_guarded
import review_snapshot_counts as diagnostic
import refresh_notices
from test_publication_guard import sample
from test_refresh import fake_probe
import test_guarded_entry


class AutoConfirmationTests(unittest.TestCase):
    def setUp(self):
        self.counts = {"6574": 577, "7260": 187, "7261": 654}
        self.old = sample(self.counts, 2)
        self.new = sample({"6574": 576, "7260": 188, "7261": 654})
        self.policy = dict.fromkeys(self.counts, 0)
        self.client = Mock(baseline_commit="c" * 40)
        self.client.existing.return_value = (blob_sha(self.old), self.old)
        self.client.put.return_value = "a" * 40
        self.confirm = Mock(return_value=True)

    def publish(self, candidate=None):
        with redirect_stdout(StringIO()):
            return publish_guarded(self.client, self.new if candidate is None else candidate,
                                   policy=self.policy, reader=Mock(), sleep=Mock(),
                                   confirm=self.confirm)

    def test_observed_single_loss_can_publish_after_confirmation(self):
        self.assertEqual(self.publish(), "a" * 40)
        self.confirm.assert_called_once_with(self.new, "6574")
        self.client.put.assert_called_once_with(self.new, blob_sha(self.old))
        result = diagnostic.compare(self.new, self.old, confirm=self.confirm)
        self.assertEqual(result["status"], "COUNT_DROP_CONFIRMED")
        self.assertEqual(result["candidate_readiness"], "CANDIDATE_VALID")
        self.assertFalse(result["publication_authorized"])

    def test_mismatch_or_fetch_failure_retains_baseline(self):
        for response in (False, None):
            self.confirm.return_value = response
            with self.assertRaisesRegex(GuardRejected, "SOURCE_COUNT_REVIEW_REQUIRED"):
                self.publish()
        self.confirm.side_effect = OSError("synthetic")
        with self.assertRaisesRegex(GuardRejected, "SOURCE_COUNT_REVIEW_REQUIRED"):
            self.publish()
        self.client.put.assert_not_called()

    def test_large_or_multi_source_drop_never_confirmed(self):
        for counts in ({"6574": 575, "7260": 188, "7261": 654},
                       {"6574": 576, "7260": 186, "7261": 654}):
            with self.assertRaisesRegex(GuardRejected, "SOURCE_COUNT_REVIEW_REQUIRED"):
                self.publish(sample(counts))
        self.confirm.assert_not_called()
        self.client.put.assert_not_called()

    def test_small_baseline_not_automatic(self):
        self.old = sample({"6574": 10, "7260": 187, "7261": 654}, 2)
        self.client.existing.return_value = (blob_sha(self.old), self.old)
        with self.assertRaisesRegex(GuardRejected, "SOURCE_COUNT_REVIEW_REQUIRED"):
            self.publish(sample({"6574": 9, "7260": 188, "7261": 654}))
        self.confirm.assert_not_called()
        self.client.put.assert_not_called()

    def test_replacement_plus_loss_not_automatic(self):
        obj = json.loads(self.new)
        obj["rows"][0]["title"] = "changed"
        with self.assertRaisesRegex(GuardRejected, "SOURCE_COUNT_REVIEW_REQUIRED"):
            self.publish(json.dumps(obj).encode())
        self.confirm.assert_not_called()
        self.client.put.assert_not_called()

    def test_same_hash_projection_change_not_automatic(self):
        obj = json.loads(self.new)
        obj["observations"]["6574"]["sha256"] = json.loads(self.old)["observations"]["6574"]["sha256"]
        with self.assertRaisesRegex(GuardRejected, "SAME_HASH_PROJECTION_CHANGED"):
            self.publish(json.dumps(obj).encode())
        self.confirm.assert_not_called()
        self.client.put.assert_not_called()

    def test_no_extra_fetch_on_non_decreasing_data(self):
        self.publish(sample(self.counts))
        self.confirm.assert_not_called()

    def test_refetch_checks_actual_parser_hash_and_rows(self):
        with TemporaryDirectory() as directory, patch.object(refresh_notices, "probe_one", side_effect=fake_probe):
            sources = [(k, refresh_notices.download_verified(Path(directory), k)) for k in sorted(self.counts)]
            obj = refresh_notices.build_snapshot(sources)
            self.assertTrue(refresh_notices.confirm_source(json.dumps(obj).encode(), "6574"))
            obj["rows"][0]["title"] = "changed"
            self.assertFalse(refresh_notices.confirm_source(json.dumps(obj).encode(), "6574"))
            obj["observations"]["6574"]["sha256"] = "0" * 64
            self.assertFalse(refresh_notices.confirm_source(json.dumps(obj).encode(), "6574"))

    def test_scheduled_cli_wires_confirmation_not_manual(self):
        entry = test_guarded_entry.GuardedEntryTests()
        entry.setUp()
        entry.old = self.old
        entry.client.existing.return_value = (blob_sha(self.old), self.old)
        env = {k: v for k, v in entry.env.items() if k != "RADAR_GITHUB_TOKEN"}
        env.update(SCHEDULED_PUBLICATION="true", RADAR_PUBLISH_TRIGGER="schedule",
                   RADAR_SCHEDULED_GITHUB_TOKEN="synthetic-scheduled",
                   RADAR_COUNT_POLICY=json.dumps(self.policy))
        with patch.object(refresh_notices, "confirm_source", return_value=True) as confirm:
            code, _, _, _, _ = entry.invoke(candidate=self.new, env=env)
        self.assertEqual(code, 0)
        confirm.assert_called_once_with(self.new, "6574")
        entry.client.put.assert_called_once_with(self.new, blob_sha(self.old))
