"""Synthetic pipeline coverage; raw record values never appear in diagnostics."""
from contextlib import redirect_stdout, redirect_stderr
import hashlib
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from official_source_adapter import DATASETS
from probe_official_sources import inspect_xml
import test_refresh
from test_refresh import fake_probe


def replace_xml(source, directory, change):
    item = fake_probe(source, directory)
    raw = directory / item['raw_file']
    payload = change(raw.read_bytes())
    raw.write_bytes(payload)
    return {**item, **inspect_xml(payload), 'bytes': len(payload),
            'sha256': hashlib.sha256(payload).hexdigest()}


class SourceDiagnosticsTests(unittest.TestCase):
    def test_counts_include_held_and_duplicate_rows_without_exposing_values(self):
        def probe(source, directory):
            if source['dataset_id'] != '6574':
                return fake_probe(source, directory)
            spec = DATASETS['6574']
            def change(payload):
                text = payload.decode()
                row = text.removeprefix(f"<{spec['root']}>").removesuffix(f"</{spec['root']}>")
                conflict = row.replace('合成測試', 'PRIVATE-SYNTHETIC-CONFLICT')
                independent = row.replace('SYNTHETIC-1', 'SYNTHETIC-2')
                return (f"<{spec['root']}>" + row + row + conflict + independent + f"</{spec['root']}>").encode()
            return replace_xml(source, directory, change)
        with TemporaryDirectory() as tmp:
            target = Path(tmp) / 'notices.json'
            out = StringIO()
            with redirect_stdout(out):
                code = test_refresh.RefreshTests.run_refresh(self, target, probe)
            self.assertEqual(code, 0)
            report = json.loads(out.getvalue())
            self.assertEqual(report['source_diagnostics']['6574'], {
                'raw_records': 4, 'cases': 2, 'events': 2, 'duplicates_collapsed': 1,
                'conflicting_event_groups': 1, 'quarantined_cases': 1,
                'held_events': 1, 'held_raw_records': 3, 'projected_rows': 1,
            })
            self.assertNotIn('PRIVATE-SYNTHETIC-CONFLICT', out.getvalue())
            self.assertNotIn('PRIVATE-SYNTHETIC-CONFLICT', target.read_text(encoding='utf-8'))
            self.assertEqual(set(json.loads(target.read_bytes())), {'schema', 'generatedAt', 'observations', 'rows'})

    def test_empty_record_in_real_pipeline_never_replaces_old_snapshot(self):
        def probe(source, directory):
            if source['dataset_id'] != '6574':
                return fake_probe(source, directory)
            spec = DATASETS['6574']
            def change(payload):
                text = payload.decode().removesuffix(f"</{spec['root']}>")
                return (text + f"<{spec['record']}/></{spec['root']}>").encode()
            return replace_xml(source, directory, change)
        with TemporaryDirectory() as tmp:
            target = Path(tmp) / 'notices.json'
            target.write_bytes(b'old verified snapshot')
            with redirect_stderr(StringIO()):
                code = test_refresh.RefreshTests.run_refresh(self, target, probe)
            self.assertEqual(code, 1)
            self.assertEqual(target.read_bytes(), b'old verified snapshot')
