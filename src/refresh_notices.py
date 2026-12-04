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


def project_source_rows(dataset, snapshot):
    rows = []
    for case in snapshot.cases:
        if not case['displayable']:
            continue
        for event in case['events']:
            start, end = event.get('period_start'), event.get('period_end')
            month = event.get('planned_month')
            period = f'{start} 至 {end}' if start and end else f'預定招標月份 {month}' if month else ''
            rows.append(dict(dataset=dataset, title=event['title'], agency=event['agency'],
                             caseId=event['case_id'], period=period))
    return rows


def build_snapshot(snapshots):
    rows, observations = [], {}
    for dataset, snapshot in snapshots:
        observations[dataset] = {
            'observedAt': snapshot.source['observed_at_display'],
            'sha256': snapshot.source['sha256'],
        }
        rows.extend(project_source_rows(dataset, snapshot))
    if {row['dataset'] for row in rows} != set(observations) or len(observations) != 3:
        raise ValueError('All three sources must contain displayable early notices')
    return dict(schema=1, generatedAt=datetime.now(timezone.utc).isoformat(),
                observations=observations, rows=rows)


def source_diagnostics(snapshots, snapshot):
    """Report aggregate source coverage, without changing public schema or exposing rows."""
    diagnostics = {}
    for dataset, source in snapshots:
        summary = source.summary
        projected = sum(row['dataset'] == dataset for row in snapshot['rows'])
        held_events = sum(len(case['events']) for case in source.cases if not case['displayable'])
        held_rows = sum(len(case['source_rows']) for case in source.cases if not case['displayable'])
        if projected + held_events != summary['event_count']:
            raise ValueError('source projection count mismatch')
        diagnostics[dataset] = {
            'raw_records': summary['record_count'],
            'cases': summary['case_count'],
            'events': summary['event_count'],
            'duplicates_collapsed': summary['duplicate_rows_collapsed'],
            'conflicting_event_groups': summary['conflicting_event_groups'],
            'quarantined_cases': summary['quarantined_cases'],
            'held_events': held_events,
            'held_raw_records': held_rows,
            'projected_rows': projected,
        }
    return diagnostics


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


def confirm_source(candidate, dataset):
    """A fresh official fetch must reproduce the source bytes and public rows.

    Never authorize a decline when the fresh adapter quarantines any case.
    Only aggregate decisions leave this function; no raw data is logged.
    """
    from collections import Counter
    obj = json.loads(candidate)
    with TemporaryDirectory(prefix='or-confirm-source-') as temporary:
        source = download_verified(Path(temporary), dataset)
        if (source.source['sha256'] != obj['observations'][dataset]['sha256']
                or source.summary['quarantined_cases'] != 0
                or source.summary['conflicting_event_groups'] != 0
                or any(not case['displayable'] for case in source.cases)):
            return False
        rows = project_source_rows(dataset, source)
        if len(rows) != source.summary['event_count']:
            return False
        def key(row):
            return tuple(row[field] for field in ('agency', 'caseId', 'title', 'period'))
        return Counter(map(key, rows)) == Counter(key(row) for row in obj['rows']
                                                  if row['dataset'] == dataset)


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
            diagnostics = source_diagnostics(snapshots, snapshot)
        replace_snapshot(target, snapshot)
    except Exception as exc:
        print(f'REFRESH_FAILED {type(exc).__name__}: previous snapshot preserved', file=sys.stderr)
        return 1
    print(json.dumps({'status': 'VERIFIED', 'rows': len(snapshot['rows']),
                      'observations': snapshot['observations'],
                      'source_diagnostics': diagnostics}, ensure_ascii=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
