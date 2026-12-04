"""Create dated local indexes of official Tainan tender notice links."""
from collections import Counter
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
import hashlib
from http.client import HTTPException
from html import escape
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import re
import tempfile
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
import unicodedata
from tainan_snapshot_history import retain_previous

from probe_tainan import ENDPOINT, FIELDS, MAX_BYTES, METADATA, TENDER_ENDPOINTS, ProbeError, notice_rows, read_page, unique_object, reject_constant

TAIPEI = timezone(timedelta(hours=8))
PAGE_SIZE = 50
MAX_PAGES = 4
NOTICE_URL = re.compile(r'https://www\.tainan\.gov\.tw/News_Content2\.aspx\?n=4960&s=[0-9]{1,16}')
STAMP = re.compile(r'[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}')
CREDIT = '臺南市政府研究發展考核委員會｜臺南市政府工程採購招標公告資料｜政府資料開放授權條款第 1 版'
CATEGORIES = {'engineering': ('工程', '4960'), 'goods': ('財物', '4961'),
              'services': ('勞務', '4962')}
NOTICE_URLS = {category: re.compile(
    r'https://www\.tainan\.gov\.tw/News_Content2\.aspx\?n=' + section + r'&s=[0-9]{1,16}')
    for category, (_, section) in CATEGORIES.items()}


def category_credit(category):
    return CREDIT.replace('工程', CATEGORIES[category][0], 1)


SNAPSHOT_SCHEMA = 1
SNAPSHOT_BYTES = 1024 * 1024


class NoticeText(HTMLParser):
    """Accept the small markup vocabulary observed around official form fields."""

    def __init__(self):
        super().__init__()
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if tag not in ('p', 'br', 'strong', 'b', 'ol', 'li'):
            raise ValueError
        if attrs and not (tag == 'p' and len(attrs) == 1 and attrs[0][0] == 'align'
                          and attrs[0][1] in ('right', 'center', 'left')):
            raise ValueError
        if tag in ('p', 'br', 'ol', 'li'):
            self.parts.append('\n')

    def handle_endtag(self, tag):
        if tag not in ('p', 'br', 'strong', 'b', 'ol', 'li'):
            raise ValueError
        if tag in ('p', 'br', 'ol', 'li'):
            self.parts.append('\n')

    def handle_data(self, data):
        self.parts.append(data)


def stated_deadline(body):
    if not isinstance(body, str) or not 0 < len(body) <= 160_000:
        return None
    parser = NoticeText()
    try:
        parser.feed(body)
        parser.close()
        lines = ''.join(parser.parts).splitlines()
        marked = [line.strip() for line in lines if '[截止投標]' in line]
        if len(marked) != 1:
            return None
        match = re.fullmatch(r'\[截止投標\][ \t]*([0-9]{3})/([0-9]{2})/([0-9]{2})'
                             r'[ \t]+([0-9]{2}):([0-9]{2})', marked[0])
        if not match:
            return None
        year, month, day, hour, minute = map(int, match.groups())
        if year == 0:
            return None
        stamp = datetime(year + 1911, month, day, hour, minute)
        return stamp.isoformat(sep=' ', timespec='minutes')
    except (ValueError, AssertionError):
        return None


def collect(today, opener=None, *, category='engineering'):
    pattern = NOTICE_URLS[category]
    start = today - timedelta(days=6)
    pages, candidates = [], []
    urls = Counter()
    excluded = Counter()
    for page in range(MAX_PAGES):
        params = {'take': PAGE_SIZE, 'skip': page * PAGE_SIZE,
                  'sdate': start.isoformat(), 'edate': today.isoformat()}
        url, payload = read_page(params, opener, category=category)
        rows = notice_rows(payload, PAGE_SIZE)
        observed = datetime.now(TAIPEI).isoformat(timespec='seconds')
        pages.append(dict(resource_url=url, observed_at=observed, rows=len(rows),
                          bytes=len(payload), sha256=hashlib.sha256(payload).hexdigest()))
        for position, row in enumerate(rows, 1):
            if type(row) is not dict or set(row) != FIELDS:
                raise ProbeError('NOTICE_SCHEMA_CHANGED')
            link = row['連結網址']
            if not isinstance(link, str) or not pattern.fullmatch(link):
                excluded['unverified_link'] += 1
                continue
            urls[link] += 1
            stamp = row['刊登日期']
            try:
                if not isinstance(stamp, str) or not STAMP.fullmatch(stamp):
                    raise ValueError
                day = datetime.fromisoformat(stamp).date()
            except ValueError:
                excluded['unknown_date'] += 1
                continue
            if not start <= day <= today:
                excluded['outside_window'] += 1
                continue
            title, issuer = row['標題'], row['發布單位']
            if not label_ok(title, 500) or not label_ok(issuer, 160):
                excluded['invalid_label'] += 1
                continue
            body, files = row['內容'], row['相關檔案']
            attachment_only = (isinstance(body, str) and not body.strip()
                               and isinstance(files, list) and bool(files))
            deadline = stated_deadline(body)
            if deadline is not None and datetime.fromisoformat(deadline).date() < day:
                # A contradictory deadline is not an actionable date.
                deadline = None
            candidates.append(dict(link=link, title=title.strip(), issuer=issuer.strip(),
                                   day=day.isoformat(), deadline=deadline,
                                   attachment_only=attachment_only,
                                   page=page + 1, row=position))
        if len(rows) < PAGE_SIZE:
            break
    notices = [r for r in candidates if urls[r['link']] == 1]
    excluded['repeated_link'] = len(candidates) - len(notices)
    notices.sort(key=lambda r: r['day'], reverse=True)
    capped = len(pages) == MAX_PAGES and pages[-1]['rows'] == PAGE_SIZE
    return dict(dataset='178031', category=category, credit=category_credit(category),
                start=start.isoformat(), end=today.isoformat(),
                metadata_url=METADATA, pages=pages, page_limit_reached=capped,
                excluded=dict(excluded), notice_count=len(notices),
                stated_deadlines=sum(r['deadline'] is not None for r in notices),
                attachment_only_count=sum(r['attachment_only'] for r in notices),
                status='PARTIAL' if capped or any(excluded.values()) else 'OK'), notices


def label_ok(value, limit):
    return (isinstance(value, str) and bool(value.strip()) and len(value) <= limit
            and all(not unicodedata.category(c).startswith('C') and c not in '\u2028\u2029'
                    for c in value))


def snapshot_path(category='engineering'):
    CATEGORIES[category]
    root = Path(os.environ['LOCALAPPDATA']) if os.name == 'nt' else Path.home() / '.local' / 'share'
    filename = 'last-success.json' if category == 'engineering' else f'last-success-{category}.json'
    return root / 'OpportunityRadarDevTainan' / filename


def read_snapshot(path, *, category='engineering'):
    """Read the current projection and, if valid, one earlier projection."""
    try:
        if path.is_symlink() or not path.is_file():
            return None
        with path.open('rb') as stream:
            payload = stream.read(SNAPSHOT_BYTES + 1)
        if len(payload) > SNAPSHOT_BYTES:
            return None
        snapshot = json.loads(payload, object_pairs_hook=unique_object,
                              parse_constant=reject_constant)
        if _validate_snapshot(snapshot, category=category) is None:
            return None
        if 'previous' in snapshot:
            previous = _validate_snapshot(snapshot['previous'], category=category)
            if (previous is None or 'previous' in previous
                    or datetime.fromisoformat(previous['started_at']) >= datetime.fromisoformat(snapshot['started_at'])):
                snapshot.pop('previous')
        return snapshot
    except (OSError, ValueError, KeyError, TypeError, RecursionError, OverflowError, AttributeError):
        return None


def _validate_snapshot(snapshot, *, category):
    pattern = NOTICE_URLS[category]
    try:
        report, rows = snapshot['report'], snapshot['notices']
        started = datetime.fromisoformat(snapshot['started_at'])
        start = datetime.strptime(report['start'], '%Y-%m-%d').date()
        end = datetime.strptime(report['end'], '%Y-%m-%d').date()
        pages = report['pages']
        if (type(snapshot['schema']) is not int or snapshot['schema'] != SNAPSHOT_SCHEMA
                or report['dataset'] != '178031'
                or report.get('category', 'engineering') != category
                or report['credit'] != category_credit(category) or report['metadata_url'] != METADATA
                or report['status'] != 'OK' or report['page_limit_reached'] is not False
                or report['excluded'] != {'repeated_link': 0}
                or type(report['excluded']['repeated_link']) is not int
                or any(type(report[key]) is not int for key in
                       ('notice_count', 'stated_deadlines', 'attachment_only_count'))
                or started.utcoffset() != timedelta(hours=8) or started.date() != end
                or report['start'] != start.isoformat() or report['end'] != end.isoformat()
                or start != end - timedelta(days=6)
                or not isinstance(pages, list) or not 1 <= len(pages) <= MAX_PAGES
                or not isinstance(rows, list) or len(rows) > MAX_PAGES * PAGE_SIZE):
            return None
        # Legacy receipts use second precision; do not reject the same second.
        last_observed = started.replace(microsecond=0)
        for index, page in enumerate(pages):
            observed = datetime.fromisoformat(page['observed_at'])
            query = urlencode(dict(take=PAGE_SIZE, skip=index * PAGE_SIZE,
                                   sdate=report['start'], edate=report['end']))
            if (page['resource_url'] != TENDER_ENDPOINTS[category] + '?' + query
                    or not re.fullmatch('[0-9a-f]{64}', page['sha256'])
                    or type(page['rows']) is not int or not 0 <= page['rows'] <= PAGE_SIZE
                    or type(page['bytes']) is not int or not 0 < page['bytes'] <= MAX_BYTES
                    or observed.utcoffset() != timedelta(hours=8)
                    or observed < last_observed):
                return None
            last_observed = observed
        if 'generated_at' in report:
            generated = datetime.fromisoformat(report['generated_at'])
            if generated.utcoffset() != timedelta(hours=8) or generated < last_observed:
                return None
        if any(page['rows'] != PAGE_SIZE for page in pages[:-1]) or pages[-1]['rows'] >= PAGE_SIZE:
            return None
        if len(rows) != sum(page['rows'] for page in pages) or len(rows) != report['notice_count']:
            return None
        links, positions = set(), set()
        for row in rows:
            link, day, deadline = row['link'], row['day'], row['deadline']
            page_number, position = row['page'], row['row']
            if (not pattern.fullmatch(link) or link in links
                    or not re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}', day)
                    or not start <= date.fromisoformat(day) <= end
                    or not label_ok(row['title'], 500) or not label_ok(row['issuer'], 160)
                    or type(row['attachment_only']) is not bool
                    or type(page_number) is not int or not 1 <= page_number <= len(pages)
                    or type(position) is not int or not 1 <= position <= pages[page_number - 1]['rows']
                    or (page_number, position) in positions):
                return None
            if deadline is not None:
                stamp = datetime.strptime(deadline, '%Y-%m-%d %H:%M')
                if (stamp.isoformat(sep=' ', timespec='minutes') != deadline or row['attachment_only']
                        or stamp.date() < date.fromisoformat(day)):
                    return None
            links.add(link)
            positions.add((page_number, position))
        if (report['stated_deadlines'] != sum(row['deadline'] is not None for row in rows)
                or report['attachment_only_count'] != sum(row['attachment_only'] for row in rows)):
            return None
        return snapshot
    except (OSError, ValueError, KeyError, TypeError, RecursionError, OverflowError, AttributeError):
        return None


@contextmanager
def snapshot_lock(path):
    """Use an OS lock so an interrupted run cannot leave the cache locked."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.with_suffix('.lock').open('a+b') as stream:
        if os.name == 'nt':
            import msvcrt
            stream.seek(0)
            msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def publish_snapshot(path, report, notices, started, *, category='engineering'):
    with snapshot_lock(path):
        previous = read_snapshot(path, category=category)
        if previous and datetime.fromisoformat(previous['started_at']) >= started:
            raise OSError('A newer collection has already completed')
        snapshot = dict(schema=SNAPSHOT_SCHEMA, started_at=started.isoformat(),
                        report=report, notices=notices)
        snapshot = retain_previous(snapshot, previous, SNAPSHOT_BYTES)
        temp = None
        try:
            with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent,
                                             suffix='.tmp', delete=False) as stream:
                temp = Path(stream.name)
                json.dump(snapshot, stream, ensure_ascii=False)
                stream.flush()
                os.fsync(stream.fileno())
            checked = read_snapshot(temp, category=category)
            if checked is None:
                raise OSError('Candidate snapshot rejected by local reader')
            # Intermediate category file only; refresh_tainan_public validates
            # the complete public projection with the actual browser reader.
            os.replace(temp, path)
        finally:
            if temp is not None:
                temp.unlink(missing_ok=True)
        return previous

