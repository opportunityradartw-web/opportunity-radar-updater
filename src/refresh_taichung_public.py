"""Refresh the independent Taichung Social Affairs Bureau procurement forecast."""
import argparse
from datetime import datetime
import hashlib
from http.client import HTTPException
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.request import urlopen
import unicodedata

from source_registry import SOURCES
from tainan_notices import TAIPEI, snapshot_lock

SOURCE = SOURCES["taichung-social"].url
MONTHS = tuple(f"{name}月" for name in ("一", "二", "三", "四", "五", "六", "七", "八", "九", "十", "十一", "十二"))
KINDS = {"工程類", "財物類", "勞務類"}
MAX_BYTES = 900_000


def project(payload, observed):
    items = json.loads(payload)
    if not isinstance(items, list) or not 0 < len(items) <= 1000:
        raise ValueError("ROW_COUNT")
    rows = []
    ids = set()
    for item in items:
        number, title, kind = item["編號"], item["採購案名稱"], item["標的屬性"]
        flags = [item[month] for month in MONTHS]
        if (not isinstance(number, str) or not number.isascii() or not number.isdecimal()
                or len(number) > 12 or number in ids or item["機關代碼"] != "387120000J"
                or item["縣市別代碼"] != "66000" or kind not in KINDS
                or not isinstance(title, str) or not title.strip() or len(title) > 500
                or any(unicodedata.category(char).startswith("C") for char in title)
                or any(flag not in ("", "V") for flag in flags)):
            raise ValueError("INVALID_ROW")
        ids.add(number)
        rows.append(dict(number=number, title=title, kind=kind,
                         months=[index for index, flag in enumerate(flags, 1) if flag == "V"]))
    return dict(schema="or-taichung-plan-v1", observedAt=observed.isoformat(),
                sha256=hashlib.sha256(payload).hexdigest(), rows=rows)


def refresh(output):
    started = datetime.now(TAIPEI)
    with urlopen(SOURCE, timeout=20) as response:
        if response.geturl() != SOURCE or response.status != 200:
            raise ValueError("SOURCE_RESPONSE")
        payload = response.read(MAX_BYTES + 1)
    if len(payload) > MAX_BYTES:
        raise ValueError("SOURCE_TOO_LARGE")
    snapshot = project(payload, started)
    target = Path(output).resolve()
    if not target.parent.is_dir():
        raise ValueError("OUTPUT_DIRECTORY_MISSING")
    temp = None
    with snapshot_lock(target):
        if target.exists():
            with target.open("rb") as existing:
                previous = json.loads(existing.read(MAX_BYTES + 1))
            if (previous.get("schema") != snapshot["schema"]
                    or datetime.fromisoformat(previous["observedAt"]) >= started):
                raise ValueError("INVALID_PREVIOUS_OR_ROLLBACK")
            previous_rows = previous.get("rows")
            if not isinstance(previous_rows, list) or not previous_rows:
                raise ValueError("INVALID_PREVIOUS_ROWS")
            if len(snapshot["rows"]) < len(previous_rows):
                raise ValueError("SOURCE_SHRINK")
        try:
            with NamedTemporaryFile(dir=target.parent, delete=False, mode="w", encoding="utf-8") as stream:
                temp = Path(stream.name)
                json.dump(snapshot, stream, ensure_ascii=False, separators=(",", ":"))
                stream.flush()
                os.fsync(stream.fileno())
            if temp.stat().st_size > MAX_BYTES:
                raise ValueError("OUTPUT_TOO_LARGE")
            temp.replace(target)
        finally:
            if temp is not None:
                temp.unlink(missing_ok=True)
    return {"status": "TAICHUNG_PUBLISHED_LOCALLY", "rows": len(snapshot["rows"]),
            "source_sha256": snapshot["sha256"]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    try:
        print(json.dumps(refresh(parser.parse_args().output)))
    except (OSError, ValueError, KeyError, TypeError, AttributeError, HTTPException) as error:
        print(json.dumps({"status": "TAICHUNG_REFRESH_FAILED", "error": type(error).__name__}))
        raise SystemExit(1)
