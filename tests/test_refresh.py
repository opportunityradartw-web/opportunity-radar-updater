import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import refresh_notices
from official_source_adapter import DATASETS
from probe_official_sources import inspect_xml

def fake_probe(source, directory):
    ds = source['dataset_id']
    spec = DATASETS[ds]
    values = {'機關名稱': '測試機關', '標案案號': 'SYNTHETIC-1', '標案名稱': '合成測試',
              '預定招標方式': '公開招標', '預定招標年月': '11512',
              '公告次數': '01', '公開閱覽日期': '1151201-1151209',
              '公開徵求日期': '1151201-1151209'}
    fields = ''.join(f'<{field}>{values[field]}</{field}>' for field in spec['fields'])
    payload = f"<{spec['root']}><{spec['record']}>{fields}</{spec['record']}></{spec['root']}>".encode()
    directory.mkdir()
    raw = f'dataset-{ds}.xml'
    (directory / raw).write_bytes(payload)
    return {**source, **inspect_xml(payload), 'final_url': source['resource_url'],
            'http_status': 200, 'bytes': len(payload), 'sha256': hashlib.sha256(payload).hexdigest(),
            'raw_file': raw, 'retrieval': 'PASS'}

class RefreshTests(unittest.TestCase):
    def run_refresh(self, target, probe):
        with patch.object(sys, 'argv', ['refresh_notices.py', '--output', str(target)]), \
             patch.object(refresh_notices, 'probe_one', side_effect=probe):
            return refresh_notices.main()

    def test_all_sources_success(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / 'notices.json'
            self.assertEqual(self.run_refresh(target, fake_probe), 0)
            result = json.loads(target.read_bytes())
            self.assertEqual(set(result['observations']), {'6574', '7260', '7261'})
            self.assertEqual(len(result['rows']), 3)

    def test_third_source_failure_retains_old_snapshot(self):
        def fail_third(source, directory):
            if source['dataset_id'] == '7261':
                raise OSError('synthetic download failure')
            return fake_probe(source, directory)
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / 'notices.json'
            target.write_bytes(b'old verified snapshot')
            self.assertEqual(self.run_refresh(target, fail_third), 1)
            self.assertEqual(target.read_bytes(), b'old verified snapshot')

    def test_hash_mismatch_retains_old_snapshot(self):
        def invalid_hash(source, directory):
            item = fake_probe(source, directory)
            item['sha256'] = '0' * 64
            return item
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / 'notices.json'
            target.write_bytes(b'old verified snapshot')
            self.assertEqual(self.run_refresh(target, invalid_hash), 1)
            self.assertEqual(target.read_bytes(), b'old verified snapshot')
