"""Exercise the real GitHub publisher request against a synthetic atomic server."""
import base64
from contextlib import redirect_stdout
from io import BytesIO, StringIO
import json
import unittest
from unittest.mock import Mock

from publication_guard import blob_sha, publish_guarded, review_receipt
from publish_github_snapshot import GitHub, API, BRANCH, FILE, REPO
from test_publication_guard import sample


class AtomicServer:
    def __init__(self, previous):
        self.head = "a" * 40
        self.previous = previous
        self.requests = []
        self.writes = 0
        self.before_mutation = None
        self.bad_receipt = False

    def open(self, request, timeout):
        self.requests.append((request.full_url, request.get_method()))
        if request.full_url == API + "/branches/" + BRANCH:
            result = {"commit": {"sha": self.head}}
        elif request.full_url == API + "/contents/" + FILE + "?ref=" + self.head:
            result = {"type": "file", "encoding": "base64", "sha": blob_sha(self.previous),
                      "content": base64.b64encode(self.previous).decode("ascii")}
        elif request.full_url == "https://api.github.com/graphql":
            body = json.loads(request.data)
            assert request.get_method() == "POST"
            assert "createCommitOnBranch" in body["query"]
            data = body["variables"]["input"]
            assert data["branch"] == {"repositoryNameWithOwner": REPO, "refName": "refs/heads/data"}
            assert len(data["fileChanges"]["additions"]) == 1
            addition = data["fileChanges"]["additions"][0]
            assert addition["path"] == FILE
            if self.before_mutation:
                self.before_mutation()
            if data["expectedHeadOid"] != self.head:
                result = {"errors": [{"type": "STALE_DATA", "message": "synthetic conflict"}]}
            else:
                self.previous = base64.b64decode(addition["contents"], validate=True)
                self.head = "b" * 40
                self.writes += 1
                result = {"data": {"createCommitOnBranch": {"commit": {"oid": self.head if not self.bad_receipt else "invalid"}}}}
        else:
            raise AssertionError("unexpected endpoint")
        return BytesIO(json.dumps(result).encode())


class AtomicPublishTests(unittest.TestCase):
    def setUp(self):
        self.old = sample({"6574": 10, "7260": 10, "7261": 10}, 2)
        self.new = sample({"6574": 9, "7260": 11, "7261": 10})
        self.policy = {"6574": 0, "7260": 0, "7261": 0}
        self.server = AtomicServer(self.old)
        self.client = GitHub("synthetic-not-a-token")
        self.client.opener = self.server
        self.reader = Mock()
        self.approval = review_receipt(self.new, self.old, self.server.head)["count_review_receipt"]

    def publish(self, client=None):
        with redirect_stdout(StringIO()):
            return publish_guarded(client or self.client, self.new, policy=self.policy,
                                   reader=self.reader, sleep=Mock(), approval=self.approval)

    def mutation_count(self):
        return sum(method == "POST" for _, method in self.server.requests)

    def test_exact_head_single_mutation(self):
        self.assertEqual(self.publish(), "b" * 40)
        self.assertEqual(self.server.previous, self.new)
        self.assertEqual(self.server.writes, 1)
        self.assertEqual(self.mutation_count(), 1)
        self.assertEqual([c.args[0] for c in self.reader.call_args_list], ["b" * 40, "data"])

    def test_concurrent_head_change_rejected(self):
        def concurrent():
            self.server.head = "c" * 40
            self.server.previous = sample({"6574": 10, "7260": 12, "7261": 10}, 1)
        self.server.before_mutation = concurrent
        with self.assertRaisesRegex(ValueError, "ATOMIC_COMMIT_REJECTED"):
            self.publish()
        self.assertEqual(self.server.writes, 0)
        self.assertEqual(self.mutation_count(), 1)
        self.reader.assert_not_called()

    def test_same_blob_rollback_between_review_and_write_rejected(self):
        self.server.before_mutation = lambda: setattr(self.server, "head", "d" * 40)
        with self.assertRaisesRegex(ValueError, "ATOMIC_COMMIT_REJECTED"):
            self.publish()
        self.assertEqual(self.server.previous, self.old)
        self.assertEqual(self.server.writes, 0)
        self.assertEqual(self.mutation_count(), 1)
        self.reader.assert_not_called()

    def test_missing_baseline_no_mutation(self):
        with self.assertRaisesRegex(ValueError, "UNVERIFIED_ATOMIC_WRITE"):
            self.client.put(self.new, blob_sha(self.old))
        self.assertEqual(self.mutation_count(), 0)

    def test_invalid_receipt_after_commit_no_retry(self):
        self.server.bad_receipt = True
        with self.assertRaisesRegex(ValueError, "INVALID_ATOMIC_COMMIT_RECEIPT"):
            self.publish()
        self.assertEqual(self.server.writes, 1)
        self.assertEqual(self.mutation_count(), 1)
        self.reader.assert_not_called()

    def test_wrong_blob_no_mutation(self):
        self.client.existing()
        with self.assertRaisesRegex(ValueError, "UNVERIFIED_ATOMIC_WRITE"):
            self.client.put(self.new, "e" * 40)
        self.assertEqual(self.mutation_count(), 0)

    def test_client_cannot_attempt_second_mutation(self):
        self.publish()
        with self.assertRaisesRegex(ValueError, "UNVERIFIED_ATOMIC_WRITE"):
            self.client.put(self.new, blob_sha(self.old))
        self.assertEqual(self.mutation_count(), 1)
