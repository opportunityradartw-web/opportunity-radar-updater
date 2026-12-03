"""Read-only projection of verified local procurement plans and early notice snapshots.

Reads one bounded XML file and its probe receipt from outside the repository.
No network, writes, catalog import, or Django database access occurs here.
"""
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import re
import tempfile

from official_source_adapter import adapt_dataset
from probe_official_sources import SOURCES, validate_url

NOTICE_SOURCES = {
    source["dataset_id"]: source for source in SOURCES if source["dataset_id"] in ("6574", "7260", "7261")
}
PROVIDER = "行政院公共工程委員會"
LICENSE_URL = "https://data.gov.tw/license"
MAX_SOURCE_BYTES = 20 * 1024 * 1024
MAX_RECEIPT_BYTES = 1024 * 1024
MONTH_RE = re.compile(r"[0-9]{4}-(?:0[1-9]|1[0-2])")
SHA_RE = re.compile(r"[0-9a-f]{64}")
TAIPEI = timezone(timedelta(hours=8))


class PublicNoticeUnavailable(ValueError):
    """A missing or untrusted local snapshot; never expose source details."""


@dataclass(frozen=True)
class PublicNoticeSnapshot:
    status: str
    summary: dict
    source: dict
    cases: tuple


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


def _reject_constant(_value):
    raise ValueError("non-JSON numeric constant")


def _safe_text(value, *, limit=2000):
    if type(value) is not str or not value or len(value.encode("utf-16-le")) // 2 > limit:
        raise ValueError("invalid display text")
    if any(ord(char) < 32 or 127 <= ord(char) < 160 for char in value):
        raise ValueError("control character in display text")
    return value


def _date(value):
    if type(value) is not str or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        raise ValueError("invalid normalized date")
    if date.fromisoformat(value).isoformat() != value:
        raise ValueError("invalid normalized date")
    return value


def _taipei_timestamp(value):
    if type(value) is not str:
        raise ValueError("missing receipt timestamp")
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("receipt timestamp must include timezone")
    local = parsed.astimezone(TAIPEI)
    return local, local.strftime("%Y-%m-%d %H:%M:%S")


def _receipt_item(receipt, dataset_id, source):
    if type(receipt) is not dict or receipt.get("schema") != "or-official-source-probe-v1":
        raise ValueError("invalid source receipt")
    results = receipt.get("results")
    if type(results) is not list:
        raise ValueError("invalid source receipt")
    matches = [item for item in results
               if type(item) is dict and item.get("dataset_id") == dataset_id]
    if len(matches) != 1:
        raise ValueError("receipt must contain one result for the requested dataset")
    item = matches[0]
    if (item.get("retrieval") != "PASS"
            or item.get("raw_file") != f"dataset-{dataset_id}.xml"
            or type(item.get("record_count")) is not int
            or item["record_count"] < 1
            or type(item.get("bytes")) is not int
            or not 1 <= item["bytes"] <= MAX_SOURCE_BYTES
            or type(item.get("sha256")) is not str
            or SHA_RE.fullmatch(item["sha256"]) is None
            or item.get("metadata_url") != source["metadata_url"]
            or item.get("resource_url") != source["resource_url"]
            or item.get("http_status") != 200):
        raise ValueError("incomplete notice receipt")
    validate_url(item.get("final_url", ""))
    return item


def _source_positions(variants):
    if type(variants) is not list or not variants:
        raise ValueError("missing source variants")
    positions = []
    duplicate_count = 0
    for variant in variants:
        if type(variant) is not dict or type(variant.get("source_rows")) is not list:
            raise ValueError("invalid source variant")
        rows = variant["source_rows"]
        if (not rows or any(type(position) is not int or position < 1 for position in rows)
                or len(set(rows)) != len(rows)):
            raise ValueError("invalid source row positions")
        positions.extend(rows)
        duplicate_count += len(rows) - 1
    if len(set(positions)) != len(positions):
        raise ValueError("source row position collision")
    return sorted(positions), duplicate_count


def _schedule_fields(dataset_id, row):
    if dataset_id == "6574":
        month = row.get("planned_month")
        if not isinstance(month, str) or not MONTH_RE.fullmatch(month):
            raise ValueError("invalid planned month")
        return {"planned_month": month, "planned_method": _safe_text(row.get("planned_tender_method"), limit=100)}
    start = _date(row.get("period_start"))
    end = _date(row.get("period_end"))
    if start > end:
        raise ValueError("reversed public reading period")
    round_value = row.get("early_notice_round")
    if type(round_value) is not str or not re.fullmatch(r"\d{2}", round_value):
        raise ValueError("invalid announcement round")
    return {"period_start": start, "period_end": end, "announcement_round": round_value}


def _build_cases(preview, source_sha256, expected_record_count):
    dataset_id = preview["dataset_id"]
    summary = preview.get("summary")
    raw_cases = preview.get("cases")
    fields = ("record_count", "case_count", "event_count", "duplicate_rows_collapsed",
              "conflicting_event_groups", "quarantined_cases", "cases_with_multiple_events")
    if type(summary) is not dict or any(
        type(summary.get(field)) is not int or summary[field] < 0 for field in fields
    ):
        raise ValueError("invalid adapter summary")
    if type(raw_cases) is not list or len(raw_cases) != summary["case_count"]:
        raise ValueError("adapter case count mismatch")
    if summary["record_count"] != expected_record_count:
        raise ValueError("source record count mismatch")

    cases = []
    all_positions = []
    event_count = duplicate_count = conflict_count = quarantined_count = 0
    for raw_case in raw_cases:
        if type(raw_case) is not dict or raw_case.get("status") not in ("REVIEW_REQUIRED", "HOLD"):
            raise ValueError("invalid adapter case")
        raw_events = raw_case.get("events")
        if type(raw_events) is not list or not raw_events:
            raise ValueError("missing adapter events")
        case_is_hold = raw_case["status"] == "HOLD"
        quarantined_count += int(case_is_hold)
        events = []
        case_positions = []
        for event_number, raw_event in enumerate(raw_events, 1):
            if type(raw_event) is not dict or raw_event.get("status") not in ("REVIEW_REQUIRED", "HOLD"):
                raise ValueError("invalid adapter event")
            variants = raw_event.get("variants")
            positions, collapsed = _source_positions(variants)
            case_positions.extend(positions)
            all_positions.extend(positions)
            duplicate_count += collapsed
            event_count += 1
            is_conflict = raw_event["status"] == "HOLD" or len(variants) != 1
            conflict_count += int(is_conflict)
            if case_is_hold or is_conflict:
                events.append({
                    "number": event_number, "status": "HOLD",
                    "source_rows": tuple(positions), "duplicate_count": collapsed,
                    "reason": "此案件或公告事件存在來源內容差異，暫不展示爭議欄位。",
                })
                continue

            variant = variants[0]
            row = variant.get("row") if type(variant) is dict else None
            if type(row) is not dict:
                raise ValueError("invalid mapped event row")
            agency = _safe_text(row.get("agency"))
            case_id = _safe_text(row.get("case_id"))
            title = _safe_text(row.get("title"))
            if (agency != raw_case.get("agency") or case_id != raw_case.get("case_id")
                    or row.get("stage") != "early"):
                raise ValueError("mapped event identity mismatch")
            events.append({
                "number": event_number, "status": "REVIEW_REQUIRED",
                "agency": agency, "case_id": case_id, "title": title,
                **_schedule_fields(dataset_id, row),
                "source_rows": tuple(positions), "duplicate_count": collapsed,
            })

        if len(set(case_positions)) != len(case_positions):
            raise ValueError("case source row collision")
        key_material = source_sha256 + ":" + ",".join(str(x) for x in sorted(case_positions))
        case_key = dataset_id + "-" + hashlib.sha256(key_material.encode("ascii")).hexdigest()
        displayable = not case_is_hold and all(event["status"] == "REVIEW_REQUIRED" for event in events)
        first = next((event for event in events if event["status"] == "REVIEW_REQUIRED"), None)
        cases.append({
            "key": case_key,
            "status": "REVIEW_REQUIRED" if displayable else "HOLD",
            "displayable": displayable,
            "title": first["title"] if displayable and first else None,
            "agency": first["agency"] if displayable and first else None,
            "case_id": first["case_id"] if displayable and first else None,
            "events": tuple(events),
            "source_rows": tuple(sorted(case_positions)),
        })

    if (sorted(all_positions) != list(range(1, expected_record_count + 1))
            or len(all_positions) != expected_record_count
            or event_count != summary["event_count"]
            or duplicate_count != summary["duplicate_rows_collapsed"]
            or conflict_count != summary["conflicting_event_groups"]
            or quarantined_count != summary["quarantined_cases"]):
        raise ValueError("adapter/source reconciliation mismatch")
    if preview.get("status") != ("HOLD" if quarantined_count else "REVIEW_REQUIRED"):
        raise ValueError("adapter review state mismatch")
    return tuple(cases), dict(summary)


def load_notice_snapshot(dataset_id, input_dir=None, *, repository_root=None):
    """Load one supported public notice XML snapshot from a private local directory."""
    supplied = Path(input_dir) if input_dir is not None else (
        Path(tempfile.gettempdir()) / "OpportunityRadarSourceProbe"
    )
    root = Path(repository_root).resolve() if repository_root is not None else Path(__file__).resolve().parents[1]
    try:
        spec = NOTICE_SOURCES[dataset_id]
        if supplied.is_symlink():
            raise ValueError("symlinked source directory")
        directory = supplied.resolve(strict=True)
        if not directory.is_dir():
            raise ValueError("source directory missing")
        try:
            directory.relative_to(root)
        except ValueError:
            pass
        else:
            raise ValueError("source directory must be outside repository")

        receipt_path = directory / "source-probe-report.json"
        if receipt_path.is_symlink() or not receipt_path.is_file():
            raise ValueError("source receipt missing or unsafe")
        if receipt_path.stat().st_size > MAX_RECEIPT_BYTES:
            raise ValueError("source receipt too large")
        receipt = json.loads(
            receipt_path.read_text(encoding="utf-8"),
            object_pairs_hook=_unique_object, parse_constant=_reject_constant,
        )
        source_receipt = _receipt_item(receipt, dataset_id, spec)
        observed_at, observed_at_display = _taipei_timestamp(receipt.get("generated_at"))

        source_path = directory / f"dataset-{dataset_id}.xml"
        if source_path.is_symlink() or not source_path.is_file():
            raise ValueError("source XML missing or unsafe")
        source_stat = source_path.stat()
        if not 1 <= source_stat.st_size <= MAX_SOURCE_BYTES:
            raise ValueError("source XML size outside bounds")
        payload = source_path.read_bytes()
        if (len(payload) != source_receipt["bytes"]
                or hashlib.sha256(payload).hexdigest() != source_receipt["sha256"]):
            raise ValueError("source XML receipt mismatch")

        preview = adapt_dataset(dataset_id, payload, source_receipt["sha256"])
        if (preview.get("schema") != "or-official-source-adapter-preview-v1"
                or preview.get("dataset_id") != dataset_id
                or preview.get("authority") != {
                    "network_access": False, "catalog_import": False,
                    "rights_approved": False, "database_write": False,
                }):
            raise ValueError("unexpected adapter authority")
        cases, summary = _build_cases(
            preview, source_receipt["sha256"], source_receipt["record_count"]
        )
        source = {
            "provider": PROVIDER, "dataset_id": dataset_id,
            "metadata_url": spec["metadata_url"], "resource_url": source_receipt["resource_url"],
            "final_url": source_receipt["final_url"], "license_url": LICENSE_URL,
            "license": "政府資料開放授權條款第 1 版（OGDL 1.0）",
            "sha256": source_receipt["sha256"],
            "observed_at": observed_at.isoformat(),
            "observed_at_display": observed_at_display,
            "observed_year": observed_at.strftime("%Y"),
        }
        return PublicNoticeSnapshot(
            status=preview["status"], summary=summary, source=source, cases=cases
        )
    except PublicNoticeUnavailable:
        raise
    except Exception:
        raise PublicNoticeUnavailable("verified local notice snapshot unavailable") from None
