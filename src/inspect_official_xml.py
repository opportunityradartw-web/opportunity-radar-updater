"""Bounded UTF-8 XML parsing for early notice feeds."""
from collections import defaultdict
import xml.etree.ElementTree as ET

MAX_BYTES = 20 * 1024 * 1024

class ProfileError(ValueError):
    pass

def local_name(tag):
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else str(tag)


def _decode_xml(payload):
    if type(payload) is not bytes or not payload or len(payload) > MAX_BYTES:
        raise ProfileError("invalid XML size or type")
    if b"\x00" in payload:
        raise ProfileError("only UTF-8 XML is accepted")
    try:
        decoded = payload.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ProfileError("only UTF-8 XML is accepted") from None
    upper = decoded.upper()
    if "<!DOCTYPE" in upper or "<!ENTITY" in upper:
        raise ProfileError("DTD/entity declarations are not accepted")
    try:
        return ET.fromstring(payload)
    except ET.ParseError:
        raise ProfileError("malformed XML") from None


def _record_nodes(root):
    direct = list(root)
    rows = direct
    if len(direct) == 1:
        nested = list(direct[0])
        nested_names = {local_name(item.tag) for item in nested}
        if nested and len(nested_names) == 1 and all(list(item) for item in nested):
            rows = nested
    # Never silently discard an empty row or a non-record element.
    if any(not list(node) for node in rows):
        raise ProfileError("empty or unexpected record element")
    if len({local_name(node.tag) for node in rows}) > 1:
        raise ProfileError("mixed record element names")
    return rows


def _parse_rows(payload):
    root = _decode_xml(payload)
    records = _record_nodes(root)
    row_maps = []
    field_order = []
    seen_fields = set()
    for record in records:
        row = defaultdict(list)
        for child in list(record):
            if not isinstance(child.tag, str) or list(child):
                raise ProfileError("unexpected nested field element")
            name = local_name(child.tag)
            value = "".join(child.itertext()).strip()
            row[name].append(value)
            if name not in seen_fields:
                seen_fields.add(name)
                field_order.append(name)
        row_maps.append(dict(row))
    return local_name(root.tag), (
        local_name(records[0].tag) if records else None
    ), row_maps, field_order
