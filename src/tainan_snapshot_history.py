"""Keep at most one validated prior projection in the atomic snapshot envelope."""
import json

_REPORT_FIELDS = ('dataset', 'category', 'credit', 'start', 'end', 'metadata_url',
                  'page_limit_reached', 'excluded', 'notice_count', 'stated_deadlines',
                  'attachment_only_count', 'status', 'generated_at')
_PAGE_FIELDS = ('resource_url', 'observed_at', 'rows', 'bytes', 'sha256')
_ROW_FIELDS = ('link', 'title', 'issuer', 'day', 'deadline', 'attachment_only', 'page', 'row')


def retain_previous(snapshot, previous, limit):
    """Do not retain older history or unknown fields; never crowd out current data."""
    if previous is None:
        return snapshot
    report = previous['report']
    prior_report = {key: report[key] for key in _REPORT_FIELDS if key in report}
    prior_report['pages'] = [{key: page[key] for key in _PAGE_FIELDS} for page in report['pages']]
    prior = dict(schema=previous['schema'], started_at=previous['started_at'],
                 report=prior_report,
                 notices=[{key: row[key] for key in _ROW_FIELDS} for row in previous['notices']])
    candidate = dict(snapshot, previous=prior)
    if len(json.dumps(candidate, ensure_ascii=False).encode('utf-8')) > limit:
        return snapshot
    return candidate
