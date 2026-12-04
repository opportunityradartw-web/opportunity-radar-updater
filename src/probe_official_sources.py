"""Read-only probe of official PCC XML feeds; never imports into the catalog/DB.

Downloads are bounded and written outside the repository by default. The JSON
report contains structure and hashes only, never record values or raw responses.
"""
import hashlib
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
import xml.etree.ElementTree as ET

MAX_BYTES = 20 * 1024 * 1024
TIMEOUT_SECONDS = 25
ALLOWED_HOST = "web.pcc.gov.tw"
SOURCES = (
    {
        "dataset_id": "6574",
        "title": "採購預告",
        "metadata_url": "https://data.gov.tw/dataset/6574",
        "resource_url": "https://web.pcc.gov.tw/tps/tp/OpenData/downloadPredictOpenDataFile",
    },
    {
        "dataset_id": "7260",
        "title": "公開閱覽公告",
        "metadata_url": "https://data.gov.tw/dataset/7260",
        "resource_url": "https://web.pcc.gov.tw/tps/tp/OpenData/downloadTpReadOpenDataFile",
    },
    {
        "dataset_id": "7261",
        "title": "公開徵求公告",
        "metadata_url": "https://data.gov.tw/dataset/7261",
        "resource_url": "https://web.pcc.gov.tw/tps/tp/OpenData/download?file=tpAppeal_info.xml",
    },
)


class ProbeError(ValueError):
    pass


def validate_url(url):
    # urlsplit silently strips some control characters; reject them before parsing.
    if type(url) is not str or not url or any(ord(c) <= 32 or ord(c) == 127 for c in url):
        raise ProbeError("invalid URL")
    try:
        parsed = urlsplit(url)
        port = parsed.port
    except ValueError:
        raise ProbeError("invalid URL") from None
    if (parsed.scheme != "https" or parsed.hostname != ALLOWED_HOST
            or parsed.username is not None or parsed.password is not None
            or port not in (None, 443) or parsed.fragment):
        raise ProbeError("URL outside official HTTPS host allowlist")
    return url


class SafeRedirectHandler(HTTPRedirectHandler):
    max_redirections = 3

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        validate_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def local_name(tag):
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else str(tag)


def inspect_xml(payload):
    if type(payload) is not bytes or not payload or len(payload) > MAX_BYTES:
        raise ProbeError("invalid XML payload size or type")
    if b"\x00" in payload:
        raise ProbeError("only UTF-8 XML is accepted")
    try:
        decoded = payload.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ProbeError("only UTF-8 XML is accepted") from None
    upper = decoded.upper()
    if "<!DOCTYPE" in upper or "<!ENTITY" in upper:
        raise ProbeError("DTD/entity declarations are not accepted")
    try:
        root = ET.fromstring(payload)
    except ET.ParseError:
        raise ProbeError("response is not well-formed XML") from None
    root_tag = local_name(root.tag)
    if root_tag.casefold() in {"html", "body"}:
        raise ProbeError("HTML response is not a dataset")

    direct = list(root)
    rows = direct
    if len(direct) == 1:
        nested = list(direct[0])
        if nested and all(list(item) for item in nested):
            rows = nested
    records = [item for item in rows if list(item)]
    first = records[0] if records else (root if list(root) else None)
    fields = []
    if first is not None:
        for child in list(first):
            name = local_name(child.tag)
            if name not in fields:
                fields.append(name)
    return {
        "xml_root": root_tag,
        "record_element": local_name(records[0].tag) if records else None,
        "record_count": len(records),
        "first_record_field_names": fields,
        "direct_child_names": list(dict.fromkeys(local_name(x.tag) for x in direct))[:20],
    }


def probe_one(source, output_dir, opener=None):
    url = validate_url(source["resource_url"])
    opener = opener or build_opener(SafeRedirectHandler())
    request = Request(url, headers={
        "Accept": "application/xml,text/xml;q=0.9,*/*;q=0.1",
        "User-Agent": "OpportunityRadar-ReadOnly-SourceProbe/1.0",
        "Cache-Control": "no-cache",
    }, method="GET")
    response = opener.open(request, timeout=TIMEOUT_SECONDS)
    try:
        status = getattr(response, "status", None) or response.getcode()
        final_url = validate_url(response.geturl())
        if status != 200:
            raise ProbeError("unexpected HTTP status")
        headers = response.headers
        content_type = headers.get("Content-Type", "")
        content_length = headers.get("Content-Length")
        if content_length:
            try:
                declared_length = int(content_length)
            except ValueError:
                raise ProbeError("invalid Content-Length") from None
            if declared_length < 0:
                raise ProbeError("invalid Content-Length")
            if declared_length > MAX_BYTES:
                raise ProbeError("response exceeds size limit")
        chunks = []
        remaining = MAX_BYTES + 1
        while remaining:
            chunk = response.read(min(64 * 1024, remaining))
            if not chunk:
                break
            chunks.append(chunk)
            remaining -= len(chunk)
        payload = b"".join(chunks)
    finally:
        response.close()

    if len(payload) > MAX_BYTES:
        raise ProbeError("response exceeds size limit")
    if content_length and len(payload) != declared_length:
        raise ProbeError("response length mismatch")
    structure = inspect_xml(payload)
    digest = hashlib.sha256(payload).hexdigest()
    output_dir.mkdir(parents=True, exist_ok=True)
    raw_path = output_dir / ("dataset-" + source["dataset_id"] + ".xml")
    raw_path.write_bytes(payload)
    return {
        "dataset_id": source["dataset_id"],
        "title": source["title"],
        "metadata_url": source["metadata_url"],
        "resource_url": url,
        "final_url": final_url,
        "http_status": status,
        "content_type": content_type,
        "bytes": len(payload),
        "sha256": digest,
        "raw_file": raw_path.name,
        "retrieval": "PASS",
        **structure,
    }
