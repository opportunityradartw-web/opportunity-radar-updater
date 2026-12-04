import json
import unittest
from datetime import datetime, timezone
from publish_github_snapshot import DATASETS, TAIPEI, validate


def fixture():
    now = datetime.now(timezone.utc)
    observed = now.astimezone(TAIPEI).strftime("%Y-%m-%d %H:%M:%S")
    return {"schema": 1, "generatedAt": now.isoformat(),
            "observations": {k: {"observedAt": observed, "sha256": "a" * 64} for k in DATASETS},
            "rows": [{"dataset": k, "title": "合成😀", "agency": "測試", "caseId": "S-1", "period": "測試"} for k in sorted(DATASETS)]}


def encode(obj):
    return json.dumps(obj, ensure_ascii=False).encode("utf-8")


class BrowserContractTests(unittest.TestCase):
    def test_valid_utf8_and_bom(self):
        raw = encode(fixture())
        self.assertEqual(validate(raw, fresh=True)[2], 3)
        self.assertEqual(validate(b"\xef\xbb\xbf" + raw, fresh=True)[2], 3)

    def test_reject_non_utf8(self):
        for encoding in ("utf-16", "utf-32"):
            with self.subTest(encoding=encoding), self.assertRaises(ValueError):
                validate(json.dumps(fixture()).encode(encoding))

    def test_generation_format(self):
        for edit in (lambda s: s.replace("T", " "), lambda s: s.replace("+00:00", "+0000"),
                     lambda s: s.replace("+00:00", "+00:00:00"), lambda s: s.replace(".", ","),
                     lambda s: s.replace("+00:00", "+00:60")):
            obj = fixture()
            obj["generatedAt"] = edit(obj["generatedAt"])
            with self.subTest(timestamp=obj["generatedAt"]), self.assertRaises(ValueError):
                validate(encode(obj))

    def test_observation_format(self):
        for value in ("2026-1-01 00:00:00", "2026-01-01 0:00:00", "0999-01-01 00:00:00"):
            obj = fixture()
            obj["observations"]["6574"]["observedAt"] = value
            with self.subTest(timestamp=value), self.assertRaises(ValueError):
                validate(encode(obj))

    def test_blank_display(self):
        for value in (" ", "\u3000", "\ufeff", "\u00a0\ufeff"):
            obj = fixture()
            obj["rows"][0]["title"] = value
            with self.subTest(value=value), self.assertRaises(ValueError):
                validate(encode(obj))
