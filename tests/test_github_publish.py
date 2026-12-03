from datetime import datetime, timedelta, timezone
import json
import unittest
from unittest.mock import Mock

from publish_github_snapshot import publish, TAIPEI, DATASETS


def snapshot(age=0):
    now = datetime.now(timezone.utc) - timedelta(minutes=age)
    observed = now.astimezone(TAIPEI).strftime("%Y-%m-%d %H:%M:%S")
    return json.dumps({"schema": 1, "generatedAt": now.isoformat(),
                       "observations": {k: {"observedAt": observed, "sha256": "a" * 64} for k in DATASETS},
                       "rows": [{"dataset": k, "title": "合成", "agency": "測試", "caseId": "S-1", "period": "測試"} for k in sorted(DATASETS)]}).encode()


class PublishTests(unittest.TestCase):
    def test_write_and_anonymous_readback(self):
        client = Mock()
        client.existing.return_value = ("old-sha", snapshot(2))
        client.put.return_value = "a" * 40
        candidate = snapshot()
        reader = Mock()
        self.assertEqual(publish(client, candidate, reader, Mock()), "a" * 40)
        client.put.assert_called_once_with(candidate, "old-sha")
        self.assertEqual([c.args[0] for c in reader.call_args_list], ["a" * 40, "data"])

    def test_bad_candidate_never_writes(self):
        client = Mock()
        with self.assertRaises(ValueError):
            publish(client, b"{}", Mock())
        client.existing.assert_not_called()
        client.put.assert_not_called()

    def test_older_candidate_never_writes(self):
        client = Mock()
        client.existing.return_value = ("old-sha", snapshot())
        with self.assertRaises(ValueError):
            publish(client, snapshot(2), Mock())
        client.put.assert_not_called()

    def test_conflict_never_retries_write(self):
        client = Mock()
        client.existing.return_value = None
        client.put.side_effect = OSError("synthetic conflict")
        with self.assertRaises(OSError):
            publish(client, snapshot(), Mock())
        client.put.assert_called_once()

    def test_readback_failure_does_not_rewrite(self):
        client = Mock()
        client.existing.return_value = None
        client.put.return_value = "a" * 40
        reader = Mock(side_effect=ValueError("synthetic mismatch"))
        with self.assertRaises(ValueError):
            publish(client, snapshot(), reader, Mock())
        client.put.assert_called_once()
