"""Offline mapping and reconciliation of the three official PCC early notice feeds."""
from collections import defaultdict
import hashlib
import json
import re
import unicodedata

from inspect_official_xml import _parse_rows
from source_mapping import map_feed_fields


class SourceAdapterError(ValueError):
    """Generic fail-closed source adaptation error."""


DATASETS = {
    "6574": {
        "root": "採購預告資料",
        "record": "採購預告",
        "fields": ("標案案號", "標案名稱", "機關名稱", "預定招標方式", "預定招標年月"),
    },
    "7260": {
        "root": "公開閱覽公告",
        "record": "公開閱覽",
        "fields": ("機關名稱", "標案案號", "標案名稱", "公告次數", "公開閱覽日期"),
    },
    "7261": {
        "root": "公開徵求公告",
        "record": "公開徵求",
        "fields": ("機關名稱", "標案案號", "標案名稱", "公告次數", "公開徵求日期"),
    },
}

FEED_EVENT_FIELDS = (
    "stage", "revision", "date", "early_notice_round", "period_start",
    "period_end", "planned_month", "planned_tender_method",
)



def _digest(value):
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True,
                         separators=(",", ":"), allow_nan=False).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _identity(value):
    normalized = unicodedata.normalize("NFKC", value).casefold().strip()
    return " ".join(normalized.split())


def _record_values(record, expected_fields):
    if type(record) is not dict or set(record) != set(expected_fields):
        raise SourceAdapterError("source record fields do not match the reviewed schema")
    result = {}
    for name in expected_fields:
        values = record[name]
        if type(values) is not list or len(values) != 1 or type(values[0]) is not str:
            raise SourceAdapterError("source record contains a missing or repeated field")
        result[name] = values[0]
    return result


def _case_identity(row):
    return _identity(row["agency"]), _identity(row["case_id"])


def _case_sort_key(case):
    return (_identity(case["agency"]), _identity(case["case_id"]))


def _variant(row, source_row):
    return {"row": row, "source_rows": [source_row]}


def _finish_variants(variants):
    result = []
    for item in variants.values():
        result.append({
            "row": item["row"],
            "source_rows": sorted(item["source_rows"]),
        })
    return sorted(result, key=lambda item: item["source_rows"][0])


def _adapt_feed(dataset_id, mapped):
    grouped = {}
    for source_row, row in mapped:
        identity = _case_identity(row)
        event_identity = tuple(row.get(name) for name in FEED_EVENT_FIELDS)
        events = grouped.setdefault(identity, {
            "dataset_id": dataset_id,
            "agency": row["agency"],
            "case_id": row["case_id"],
            "_events": {},
        })["_events"]
        variants = events.setdefault(event_identity, {})
        fingerprint = _digest(row)
        variant = variants.get(fingerprint)
        if variant is None:
            variants[fingerprint] = _variant(row, source_row)
        else:
            variant["source_rows"].append(source_row)

    cases = []
    event_count = 0
    duplicate_rows_collapsed = 0
    conflicting_event_groups = 0
    cases_with_multiple_events = 0
    quarantined_cases = 0
    conflict_groups = []
    field_mismatch_counts = defaultdict(int)
    for identity in sorted(grouped):
        item = grouped[identity]
        events = []
        case_conflict = False
        for event_identity, variants in item.pop("_events").items():
            event_count += 1
            values = _finish_variants(variants)
            duplicate_rows_collapsed += sum(len(value["source_rows"]) - 1 for value in values)
            conflict = len(values) > 1
            if conflict:
                conflicting_event_groups += 1
                case_conflict = True
                differing_fields = sorted(
                    name for name in values[0]["row"]
                    if len({_digest(value["row"].get(name)) for value in values}) > 1
                )
                for name in differing_fields:
                    field_mismatch_counts[name] += 1
                conflict_groups.append({
                    "group_index": len(conflict_groups) + 1,
                    "source_rows": sorted(
                        source_row for value in values
                        for source_row in value["source_rows"]
                    ),
                    "variant_count": len(values),
                    "differing_fields": differing_fields,
                })
            events.append({
                "status": "HOLD" if conflict else "REVIEW_REQUIRED",
                "event_identity": dict(zip(FEED_EVENT_FIELDS, event_identity)),
                "variants": values,
            })
        events.sort(key=lambda event: min(
            value["source_rows"][0] for value in event["variants"]
        ))
        if len(events) > 1:
            cases_with_multiple_events += 1
        if case_conflict:
            quarantined_cases += 1
        cases.append({
            **item,
            "status": "HOLD" if case_conflict else "REVIEW_REQUIRED",
            "events": events,
        })

    return {
        "schema": "or-official-source-adapter-preview-v1",
        "dataset_id": dataset_id,
        "status": "HOLD" if quarantined_cases else "REVIEW_REQUIRED",
        "authority": {
            "network_access": False,
            "catalog_import": False,
            "rights_approved": False,
            "database_write": False,
        },
        "summary": {
            "record_count": len(mapped),
            "case_count": len(cases),
            "event_count": event_count,
            "duplicate_rows_collapsed": duplicate_rows_collapsed,
            "conflicting_event_groups": conflicting_event_groups,
            "quarantined_cases": quarantined_cases,
            "cases_with_multiple_events": cases_with_multiple_events,
        },
        "conflict_diagnostics": {
            "groups": conflict_groups,
            "field_mismatch_counts": dict(sorted(field_mismatch_counts.items())),
        },
        "cases": cases,
    }



def adapt_dataset(dataset_id, payload, expected_sha256):
    """Verify the receipt and preserve source positions; quarantine conflicting events."""
    if type(dataset_id) is not str or dataset_id not in DATASETS:
        raise SourceAdapterError("unsupported official dataset")
    if type(payload) is not bytes or not payload:
        raise SourceAdapterError("invalid source payload")
    if type(expected_sha256) is not str or not re.fullmatch(r"[0-9a-f]{64}", expected_sha256):
        raise SourceAdapterError("invalid source SHA-256 receipt")
    actual_sha256 = hashlib.sha256(payload).hexdigest()
    if actual_sha256 != expected_sha256:
        raise SourceAdapterError("source SHA-256 does not match the probe receipt")

    try:
        root, record_name, records, field_order = _parse_rows(payload)
        spec = DATASETS[dataset_id]
        if root != spec["root"] or record_name != spec["record"]:
            raise SourceAdapterError("XML root or record element changed")
        if tuple(field_order) != spec["fields"]:
            raise SourceAdapterError("XML field order/schema changed; review required")
        if not records:
            raise SourceAdapterError("official source contains no records")
        mapped = []
        for source_row, record in enumerate(records, 1):
            raw = _record_values(record, spec["fields"])
            row = map_feed_fields(dataset_id, raw)
            mapped.append((source_row, row))
    except SourceAdapterError:
        raise
    except (ValueError, TypeError, KeyError, AttributeError, OverflowError, RecursionError):
        raise SourceAdapterError("official source mapping failed closed") from None

    result = _adapt_feed(dataset_id, mapped)
    result["source_file_sha256"] = actual_sha256
    return result
