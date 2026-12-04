"""Validate official resources and refresh independent, local-only snapshots."""
import argparse
import csv
from datetime import date, datetime, timezone
import hashlib
from http.client import HTTPException
import io
import json
import os
import re
import subprocess
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory
import unicodedata
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, build_opener

from refresh_taichung_public import project as project_social
from source_registry import SOURCES
from tainan_notices import snapshot_lock

MAX_BYTES = 2_000_000
MAX_ROWS = 10_000
SCHEMA = "or-source-ingestion-v1"
MONTHS = tuple(name + "月" for name in "一 二 三 四 五 六 七 八 九 十 十一 十二".split())
PLAN_NOTES = (
    "1.本預定招標時程表並非招標公告，招標內容仍以招標公告為準。",
    "2.因各招標案件可能因政策、預算或其他因素造成本表相關資訊異動，故本表資訊僅供參考。",
)


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def download(url):
    if urlsplit(url).scheme != "https":
        raise ValueError("HTTPS required")
    with build_opener(NoRedirect()).open(url, timeout=20) as response:
        if response.status != 200 or response.geturl() != url:
            raise ValueError("Unexpected source response")
        data = response.read(MAX_BYTES + 1)
    if not 0 < len(data) <= MAX_BYTES:
        raise ValueError("Invalid resource size")
    return data


def plan_rows(data, source, observed):
    reader = csv.DictReader(io.StringIO(data.removeprefix("\ufeff"), newline=""), strict=True)
    required = {"編號", "機關代碼", "縣市別代碼", "採購案名稱", "標的屬性", *MONTHS}
    fields = reader.fieldnames or []
    if len(fields) != len(set(fields)) or not required.issubset(fields):
        raise ValueError("Invalid forecast headers")
    for locator, row in enumerate(reader, 2):
        if row.get("編號") in PLAN_NOTES and all(value == "" for key, value in row.items() if key != "編號"):
            continue
        if None in row or None in row.values() or row["機關代碼"] != source.agency_code or row["縣市別代碼"] != "66000":
            raise ValueError("Invalid forecast row")
        number = row["編號"]
        flags = [unicodedata.normalize("NFKC", row[month]) for month in MONTHS]
        if not number.isascii() or not number.isdecimal() or any(flag not in ("", "V") for flag in flags):
            raise ValueError("Invalid forecast schedule")
        yield locator, {"id": number, "title": row["採購案名稱"], "agency": source.agency,
                     "category": row["標的屬性"], "plannedMonths": [i for i, flag in enumerate(flags, 1) if flag],
                     "url": source.catalog}


def reject_duplicate_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON key")
        result[key] = value
    return result


def roc_date(value):
    year, month, day = map(int, value.split("-"))
    if not 1 <= year <= 999:
        raise ValueError("Invalid ROC year")
    return date(year + 1911, month, day).isoformat()


def lease_rows(data, source, observed):
    batches = json.loads(data, object_pairs_hook=reject_duplicate_keys)
    for key, wrapper in batches.items():
        info = wrapper["bid-info"]
        desc = info["description"]
        lots = info["bid-list"]
        url = urlsplit(desc["notice-url"])
        if (url.scheme, url.netloc, url.path) != ("https", "esvc.fnp.gov.tw", "/download"):
            raise ValueError("Invalid official notice URL")
        if not isinstance(lots, dict) or not lots or len(lots) > MAX_ROWS:
            raise ValueError("Invalid lease lots")
        if any(lot["bid"]["stop"] not in ("0", "1") for lot in lots.values()):
            raise ValueError("Unknown lease lot status")
        yield key, {"id": key, "agency": source.agency,
                    "title": f"{desc['name']} {desc['year']} 年第 {desc['batch-no']} 批 {desc['type']}標租",
                    "postedDate": roc_date(desc["post-date"]), "openingDate": roc_date(desc["bid-date"]),
                    "lots": len(lots), "stoppedLots": sum(lot["bid"]["stop"] == "1" for lot in lots.values()),
                    "url": desc["notice-url"]}


def social_rows(data, source, observed):
    # Reuse the established social bureau validation and keep its site projection separate.
    rows = project_social(data.encode("utf-8"), observed)["rows"]
    for locator, row in enumerate(rows, 1):
        yield locator, {"id": row["number"], "title": row["title"], "agency": source.agency,
                        "category": row["kind"], "plannedMonths": row["months"], "url": source.catalog}


def taisugar_date(value):
    # Preserve calendar date only; midnight in the source is not proof of a deadline time.
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}", value):
        raise ValueError("TAISUGAR_DATE")
    return datetime.fromisoformat(value).date().isoformat()


def taisugar_rows(data, source, observed):
    items = json.loads(data, object_pairs_hook=reject_duplicate_keys)
    if not isinstance(items, list) or not items or len(items) > MAX_ROWS:
        raise ValueError("TAISUGAR_ROWS")
    for locator, row in enumerate(items, 1):
        if not isinstance(row, dict):
            raise ValueError("TAISUGAR_ROW")
        link = row["標案網址"]
        if not isinstance(link, str):
            raise ValueError("TAISUGAR_LINK")
        if link.startswith("www.taisugar.com.tw/"):
            link = "https://" + link
        match = re.fullmatch(r"https://www\.taisugar\.com\.tw/chinese/tender_detail\.aspx\?sn=([0-9]{1,16})&k=3&n=10104", link)
        case_id, round_no = row["編號"], row["標次"]
        if (not match or not isinstance(case_id, str) or not case_id.strip()
                or len(case_id) > 80 or any(unicodedata.category(c).startswith("C") for c in case_id)
                or type(round_no) is not int or not 1 <= round_no <= 1000
                or row["土地標租方式名稱"] != "喬木"):
            raise ValueError("TAISUGAR_IDENTITY")
        posted, deadline = taisugar_date(row["公告日期"]), taisugar_date(row["投標截止日"])
        if deadline < posted:
            raise ValueError("TAISUGAR_DATE_ORDER")
        # Notice URL identifies the publication, not the case number alone (different rounds).
        # Do not project contacts, telephone, lot/address details, price or raw source rows.
        yield locator, {"id": match[1], "caseId": case_id.strip(), "round": round_no,
                        "title": row["標案名稱"], "agency": source.agency,
                        "postedDate": posted, "deadlineDate": deadline, "url": link}


def twport_date(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}", value):
        raise ValueError("TWPORT_DATE")
    return datetime.fromisoformat(value).date().isoformat()


def twport_rows(data, source, observed):
    # Catalogue advertises title/link/description, observed API has News* fields.
    # Require the tested array shape rather than guess unknown wrappers.
    items = json.loads(data, object_pairs_hook=reject_duplicate_keys)
    if not isinstance(items, list) or not 0 < len(items) <= MAX_ROWS:
        raise ValueError("TWPORT_ROWS")
    for locator, item in enumerate(items, 1):
        if not isinstance(item, dict):
            raise ValueError("TWPORT_ROW")
        ident, title = item["NewsId"], item["NewsTitle"]
        if (type(ident) is not int or not 1 <= ident <= 999999999
                or not isinstance(title, str) or not title.strip()
                or any(c in title for c in "<>")
                or item["PublishUnit"] != "總公司"):
            raise ValueError("TWPORT_IDENTITY")
        start, end = twport_date(item["StartDate"]), twport_date(item["EndDate"])
        posted = twport_date(item["PublishDate"])
        if end < start:
            raise ValueError("TWPORT_PERIOD")
        # API dates describe the website listing, not necessarily a bid deadline.
        # Never project NewsContent, Images, Files, contact information or attachments.
        yield locator, {"id": str(ident), "title": title, "agency": source.agency,
                        "postedDate": posted, "noticeStartDate": start, "noticeEndDate": end,
                        "url": f"https://www.twport.com.tw/zh-tw/news/Announcement?a=104&id={ident}"}


ADAPTERS = {"plan_csv": plan_rows, "lease_json": lease_rows, "social_json": social_rows,
            "taisugar_json": taisugar_rows, "twport_json": twport_rows}


def deduplicate(records):
    """Collapse identical projections and preserve every contributing source locator."""
    seen = {}
    for identity, row, evidence in records:
        previous = seen.get(identity)
        if previous is None:
            seen[identity] = {"record": row, "evidence": [evidence]}
        elif previous["record"] != row:
            raise ValueError("Conflicting records for one identity")
        elif evidence not in previous["evidence"]:
            previous["evidence"].append(evidence)
    return list(seen.values())


def normalize(source_id, source, payload, observed):
    digest = hashlib.sha256(payload).hexdigest()
    records = []
    for locator, row in ADAPTERS[source.adapter](payload.decode("utf-8-sig"), source, observed):
        for key in ("id", "title", "agency"):
            value = row[key]
            if (not isinstance(value, str) or not value.strip() or len(value) > 500
                    or any(unicodedata.category(char).startswith("C") for char in value)):
                raise ValueError("Invalid normalized field")
            row[key] = value.strip()
        row["kind"] = source.kind
        # No global identifier is available for these feeds. Keep source-local identities separate.
        identity = (source.kind, source_id, row["id"])
        records.append((identity, row, {"source": source_id, "locator": locator,
                                        "observedAt": observed.isoformat(), "sha256": digest}))
        if len(records) > MAX_ROWS:
            raise ValueError("Too many records")
    if not records:
        raise ValueError("Empty source")
    return {"schema": SCHEMA, "source": source_id, "dataset": source.catalog, "license": source.license,
            "observedAt": observed.isoformat(), "sha256": digest, "rows": deduplicate(records)}


PUBLIC_MAX_BYTES = 900_000
PUBLIC_FAILURE_CODES = frozenset({
    "PUBLIC_SIZE", "PUBLIC_READER_UNAVAILABLE", "PUBLIC_READER_REJECTED",
    "STALE_CANDIDATE", "OUT_OF_ORDER", "COUNT_DROP", "BATCH_LOT_DROP",
    "OUTPUT_MUST_BE_OUTSIDE_REPO", "INVALID_OUTPUT_TARGET", "STAGED_READBACK_MISMATCH",
})
REPO_ROOT = Path(__file__).resolve().parent.parent
VERIFIER = REPO_ROOT / "public-site" / "candidates" / "verify-source-publication.mjs"


def verify_projection(source_id, candidate, previous=None):
    """Use the actual browser reader; fail closed without Node or valid receipt."""
    args = ["node", str(VERIFIER), source_id, str(candidate)]
    if previous is not None:
        args.append(str(previous))
    try:
        run = subprocess.run(args, capture_output=True, check=False, timeout=30)
        receipt = json.loads(run.stdout)
    except (OSError, subprocess.SubprocessError, ValueError) as error:
        raise ValueError("PUBLIC_READER_UNAVAILABLE") from error
    if run.returncode != 0 or not isinstance(receipt, dict) or receipt.get("status") != "VERIFIED" or receipt.get("source") != source_id:
        allowed = {"STALE_CANDIDATE", "OUT_OF_ORDER", "COUNT_DROP", "BATCH_LOT_DROP"}
        reason = receipt.get("reason") if isinstance(receipt, dict) else None
        raise ValueError(reason if isinstance(reason, str) and reason in allowed else "PUBLIC_READER_REJECTED")


def publish_local(target, snapshot):
    """Validate staged bytes and prior projection before atomic local replacement."""
    target = Path(target)
    parent = target.parent.resolve(strict=True)
    if parent == REPO_ROOT or REPO_ROOT in parent.parents:
        raise ValueError("OUTPUT_MUST_BE_OUTSIDE_REPO")
    target = parent / target.name
    payload = json.dumps(snapshot, ensure_ascii=False, allow_nan=False,
                         separators=(",", ":")).encode("utf-8")
    if not 0 < len(payload) <= PUBLIC_MAX_BYTES:
        raise ValueError("PUBLIC_SIZE")
    with snapshot_lock(target):
        if target.is_symlink() or (target.exists() and not target.is_file()):
            raise ValueError("INVALID_OUTPUT_TARGET")
        previous = target if target.exists() else None
        temporary = None
        try:
            with NamedTemporaryFile(dir=parent, delete=False) as stream:
                temporary = Path(stream.name)
                stream.write(payload)
                stream.flush()
                os.fsync(stream.fileno())
            if temporary.read_bytes() != payload:
                raise ValueError("STAGED_READBACK_MISMATCH")
            verify_projection(snapshot["source"], temporary, previous)
            temporary.replace(target)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)

def refresh(source_ids, output, *, fetch=download):
    results = []
    for source_id in dict.fromkeys(source_ids):
        source = SOURCES[source_id]
        if not source.adapter:
            results.append({"source": source_id, "status": source.status})
            continue
        observed = datetime.now(timezone.utc)
        try:
            snapshot = normalize(source_id, source, fetch(source.url), observed)
            if output is not None:
                publish_local(output / f"{source_id}.json", snapshot)
            else:
                # Read-only mode also exercises the public reader, but retains no file.
                with TemporaryDirectory() as directory:
                    publish_local(Path(directory) / f"{source_id}.json", snapshot)
        except (OSError, ValueError, KeyError, TypeError, AttributeError, HTTPException, csv.Error, RecursionError) as error:
            failure = {"source": source_id, "status": "failed", "attemptedAt": observed.isoformat(),
                       "error": type(error).__name__}
            # Publish only fixed diagnostic codes; never raw upstream error messages.
            if type(error) is ValueError and str(error) in PUBLIC_FAILURE_CODES:
                failure["reason"] = str(error)
            results.append(failure)
            continue
        results.append({"source": source_id, "status": "verified", "attemptedAt": observed.isoformat(),
                        "rows": len(snapshot["rows"]),
                        "observedAt": snapshot["observedAt"], "sha256": snapshot["sha256"]})
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sources", nargs="*", metavar="SOURCE")
    parser.add_argument("--output", type=Path, help="Existing directory for separate local snapshots")
    args = parser.parse_args()
    if unknown := set(args.sources) - SOURCES.keys():
        parser.error("Unknown sources: " + ", ".join(sorted(unknown)))
    if args.output is not None and not args.output.is_dir():
        parser.error("--output must be an existing directory")
    selected = args.sources or [key for key, source in SOURCES.items() if source.adapter]
    results = refresh(selected, args.output)
    print(json.dumps(results, ensure_ascii=False))
    return int(any(result["status"] != "verified" for result in results))


if __name__ == "__main__":
    raise SystemExit(main())
