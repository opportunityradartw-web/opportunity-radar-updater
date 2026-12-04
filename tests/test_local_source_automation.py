import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
import refresh_local_sources as local
from publish_github_snapshot import GitHub

class LocalSources(TestCase):
    def test_seed_hashes(self):
        for name in local.NAMES:
            data=(local.ROOT/"seeds"/(name+".json")).read_bytes()
            self.assertEqual(hashlib.sha256(data).hexdigest(),local.SEED_SHA[name])
    def test_independent_source_failure_preserves_other_candidates(self):
        with TemporaryDirectory() as tmp, patch.object(local,"refresh_one",side_effect=[None,b"1",None,b"2",None,b"3"]):
            self.assertEqual(local.collect("a"*40,Path(tmp)),{
                "data/taichung-plan.json":b"1","data/fnp-lease.json":b"2","data/twport-hq.json":b"3"})
    def test_publication_path_allowlist_and_one_attempt(self):
        client=GitHub("fake")
        client.baseline_commit="a"*40
        with self.assertRaisesRegex(ValueError,"INVALID_PUBLIC_FILES"):
            client.commit_files({"README.md":b"bad"})
        client._write_attempted=True
        with self.assertRaisesRegex(ValueError,"UNVERIFIED_ATOMIC_WRITE"):
            client.commit_files({"data/tainan.json":b"data"})
    def test_verify_rejects_credentials(self):
        with patch.dict(local.os.environ,{"RADAR_GITHUB_TOKEN":"fake"}),patch("sys.argv",["verify"]):
            with self.assertRaisesRegex(ValueError,"VERIFY_MUST_BE_CREDENTIAL_FREE"):
                local.main()

    def test_tainan_category_staging_does_not_need_local_html(self):
        import tainan_notices as notices
        with TemporaryDirectory() as tmp:
            target=Path(tmp)/"engineering.json"
            with patch.object(notices,"read_snapshot",side_effect=[None,{"report":{},"notices":[]}]):
                from datetime import datetime, timezone
                notices.publish_snapshot(target,{},[],datetime.now(timezone.utc))
            self.assertTrue(target.is_file())
