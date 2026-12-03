"""Build the public site snapshot from all three verified PCC early-notice sources."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys
from probe_official_sources import probe_one
from public_notices import NOTICE_SOURCES, load_notice_snapshot
from tempfile import NamedTemporaryFile, TemporaryDirectory


def build_snapshot(snapshots):
    rows, observations = [], {}
    for dataset, snapshot in snapshots:
        observations[dataset] = {
            'observedAt': snapshot.source['observed_at_display'],
            'sha256': snapshot.source['sha256'],
        }
        for case in snapshot.cases:
            if not case['displayable']:
                continue
            for event in case['events']:
                start, end = event.get('period_start'), event.get('period_end')
                month = event.get('planned_month')
                period = f'{start} 至 {end}' if start and end else f'預定招標月份 {month}' if month else ''
                rows.append(dict(dataset=dataset, title=event['title'], agency=event['agency'],
                                 caseId=event['case_id'], period=period))
    if {row['dataset'] for row in rows} != set(observations) or len(observations) != 3:
        raise ValueError('All three sources must contain displayable early notices')
    return dict(schema=1, generatedAt=datetime.now(timezone.utc).isoformat(),
                observations=observations, rows=rows)


def replace_snapshot(target, snapshot):
    pending = None
    try:
        with NamedTemporaryFile(dir=target.parent, prefix='.notices-', delete=False,
                                mode='w', encoding='utf-8') as stream:
            pending = Path(stream.name)
            json.dump(snapshot, stream, ensure_ascii=False)
            stream.flush()
            os.fsync(stream.fileno())
        pending.replace(target)
    finally:
        if pending is not None:
            pending.unlink(missing_ok=True)


def download_verified(root, dataset):
    directory = root / dataset
    item = probe_one(NOTICE_SOURCES[dataset], directory)
    if item.get('retrieval') != 'PASS' or item.get('dataset_id') != dataset:
        raise ValueError('Source download incomplete')
    receipt = {'schema': 'or-official-source-probe-v1',
               'generated_at': datetime.now(timezone.utc).isoformat(),
               'mode': 'read-only-single-source', 'results': [item],
               'no_catalog_import': True, 'no_database_write': True}
    (directory / 'source-probe-report.json').write_text(
        json.dumps(receipt, ensure_ascii=False), encoding='utf-8')
    return load_notice_snapshot(dataset, directory)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    target = args.output
    try:
        with TemporaryDirectory(prefix='or-site-refresh-') as temporary:
            root = Path(temporary)
            snapshots = [(dataset, download_verified(root, dataset))
                         for dataset in NOTICE_SOURCES]
            snapshot = build_snapshot(snapshots)
        replace_snapshot(target, snapshot)
    except Exception as exc:
        print(f'REFRESH_FAILED {type(exc).__name__}: previous snapshot preserved', file=sys.stderr)
        return 1
    print(json.dumps({'status': 'VERIFIED', 'rows': len(snapshot['rows']),
                      'observations': snapshot['observations']}, ensure_ascii=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
