"""Bounded, read-only metadata probe; never persists raw notice content."""
import argparse
import hashlib
import json
from datetime import datetime, timezone
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener
from urllib.parse import urlencode

ENDPOINT = 'https://soa.tainan.gov.tw/Api/Service/Get/84c8d48c-ebe9-45aa-bc17-a47b41cdaa93'
TENDER_ENDPOINTS = {
    'engineering': ENDPOINT,
    'goods': 'https://soa.tainan.gov.tw/Api/Service/Get/39b5f06f-f8c2-405c-9b19-0edafdf4b987',
    'services': 'https://soa.tainan.gov.tw/Api/Service/Get/5146cb03-3886-4db9-8c4d-8acefd659cca',
}
METADATA = 'https://data.gov.tw/dataset/178031'
FIELDS = frozenset(('連結網址', '刊登日期', '標題', '發布單位', '內容', '相關檔案', '相關連結', '相關圖片', '相關影音'))
MAX_BYTES = 2 * 1024 * 1024
TAKE = 10


class ProbeError(ValueError):
    def __init__(self, code):
        self.code = code
        super().__init__(code)


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ProbeError('REDIRECT_REFUSED')


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ProbeError('DUPLICATE_JSON_KEY')
        result[key] = value
    return result


def reject_constant(value):
    raise ProbeError('NONSTANDARD_JSON_NUMBER')


def decode_payload(payload):
    if type(payload) is not bytes or not 0 < len(payload) <= MAX_BYTES:
        raise ProbeError('INVALID_PAYLOAD_SIZE')
    try:
        data = json.loads(payload.decode('utf-8-sig'), object_pairs_hook=unique_object,
                          parse_constant=reject_constant)
    except ProbeError:
        raise
    except (UnicodeError, ValueError, RecursionError):
        raise ProbeError('INVALID_JSON') from None
    return data


def notice_rows(payload, limit):
    envelope = decode_payload(payload)
    if type(envelope) is not dict or 'success' not in envelope:
        raise ProbeError('UNEXPECTED_JSON_ROOT')
    if (envelope['success'] is not True or type(envelope.get('errorCode')) is not int
            or envelope['errorCode'] != 0):
        raise ProbeError('API_SUCCESS_UNCONFIRMED')
    data = envelope.get('data')
    if type(data) is not list:
        raise ProbeError('UNEXPECTED_DATA_TYPE')
    if len(data) > limit:
        raise ProbeError('PAGE_LIMIT_EXCEEDED')
    return data


def inspect_payload(payload):
    data = notice_rows(payload, TAKE)
    present = set()
    unknown = False
    schema_matches = 0
    for row in data:
        if type(row) is not dict:
            raise ProbeError('UNEXPECTED_ROW_TYPE')
        present.update(set(row) & FIELDS)
        unknown |= bool(set(row) - FIELDS)
        schema_matches += set(row) == FIELDS
    return {'record_count': len(data), 'known_fields_present': sorted(present),
            'unrecognized_fields_present': unknown, 'matching_schema_rows': schema_matches,
            'schema_status': ('EMPTY' if not data else 'MATCH' if schema_matches == len(data) else 'REVIEW'),
            'bytes': len(payload), 'sha256': hashlib.sha256(payload).hexdigest()}


def read_page(params, opener=None, *, category='engineering'):
    if category not in TENDER_ENDPOINTS:
        raise ProbeError('UNAPPROVED_CATEGORY')
    url = TENDER_ENDPOINTS[category] + '?' + urlencode(params)
    request = Request(url, headers={'Accept': 'application/json', 'User-Agent': 'OpportunityRadar-SourceProbe/1.0'}, method='GET')
    opener = opener or build_opener(NoRedirect())
    with opener.open(request, timeout=25) as response:
        if response.getcode() != 200:
            raise ProbeError('UNEXPECTED_HTTP_STATUS')
        if response.geturl() != url:
            raise ProbeError('UNEXPECTED_RESPONSE_URL')
        media = response.headers.get('Content-Type', '').split(';', 1)[0].strip().lower()
        if media not in ('application/json', 'text/json'):
            raise ProbeError('UNEXPECTED_MEDIA_TYPE')
        payload = response.read(MAX_BYTES + 1)
    if not 0 < len(payload) <= MAX_BYTES:
        raise ProbeError('INVALID_PAYLOAD_SIZE')
    return url, payload


def probe(opener=None, *, inspector=inspect_payload, category='engineering'):
    url, payload = read_page({'take': TAKE, 'skip': 0}, opener, category=category)
    return {'dataset_id': '178031', 'metadata_url': METADATA, 'resource_url': url,
            'observed_at': datetime.now(timezone.utc).isoformat(), 'retrieval': 'PASS',
            'scope': 'first page only; Tainan only; not completeness or freshness verification', **inspector(payload)}


ERROR_CODES = frozenset(('UNAPPROVED_CATEGORY', 'REDIRECT_REFUSED', 'DUPLICATE_JSON_KEY', 'NONSTANDARD_JSON_NUMBER',
                         'INVALID_PAYLOAD_SIZE', 'INVALID_JSON', 'UNEXPECTED_JSON_ROOT',
                         'PAGE_LIMIT_EXCEEDED', 'UNEXPECTED_ROW_TYPE', 'UNEXPECTED_HTTP_STATUS',
                         'UNEXPECTED_RESPONSE_URL', 'UNEXPECTED_MEDIA_TYPE', 'API_SUCCESS_UNCONFIRMED',
                         'UNEXPECTED_DATA_TYPE'))


def diagnostic(opener=None, *, category='engineering'):
    """Return a fixed failure code, never exception messages, body or redirect targets."""
    try:
        return probe(opener, category=category)
    except Exception as exc:
        report = {'dataset_id': '178031', 'retrieval': 'FAIL', 'error_type': type(exc).__name__}
        if isinstance(exc, ProbeError):
            report['reason'] = exc.code if exc.code in ERROR_CODES else 'PROBE_REJECTED'
        elif isinstance(exc, HTTPError):
            report['reason'] = 'HTTP_ERROR'
            if type(exc.code) is int and 100 <= exc.code <= 599:
                report['http_status'] = exc.code
            exc.close()
        elif isinstance(exc, URLError):
            report['reason'] = 'NETWORK_ERROR'
        elif isinstance(exc, TimeoutError):
            report['reason'] = 'TIMEOUT'
        else:
            report['reason'] = 'UNEXPECTED_ERROR'
        return report


def collect_tender_categories(*, opener=None):
    """One bounded first-page request per official tender category, no persistence."""
    sources = {category: diagnostic(opener, category=category)
               for category in TENDER_ENDPOINTS}
    matched = sum(item['retrieval'] == 'PASS' and item.get('schema_status') == 'MATCH'
                  for item in sources.values())
    return {
        'schema': 'or-tainan-tender-category-diagnostic-v1',
        'dataset_id': '178031',
        'metadata_url': METADATA,
        'scope': 'Tainan only; first page per category; not coverage or tender availability',
        'generated_at': datetime.now(timezone.utc).isoformat(),
        'matched_categories': matched,
        'status': ('ALL_SCHEMA_MATCH' if matched == len(TENDER_ENDPOINTS)
                   else 'PARTIAL_SCHEMA_MATCH' if matched else 'NO_SCHEMA_MATCH'),
        'sources': sources,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--all-tenders', action='store_true',
                        help='Probe engineering, goods and services separately')
    args = parser.parse_args(argv)
    if args.all_tenders:
        report = collect_tender_categories()
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return int(report['status'] != 'ALL_SCHEMA_MATCH')
    report = diagnostic()
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return int(report['retrieval'] != 'PASS' or report.get('schema_status') == 'REVIEW')


if __name__ == '__main__':
    raise SystemExit(main())
