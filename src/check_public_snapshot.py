"""Read-only baseline check. Never publishes or requests credentials."""
import hashlib
import json
from urllib.request import Request, build_opener, HTTPRedirectHandler

URL = "https://opportunity-radar-tw.notablebuckle256.chatgpt.site/notices.json"
MAX_BYTES = 20 * 1024 * 1024
DATASETS = {"6574", "7260", "7261"}


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def main():
    request = Request(URL, headers={"Cache-Control": "no-cache", "Accept": "application/json"})
    with build_opener(NoRedirect()).open(request, timeout=25) as response:
        if response.status != 200:
            raise ValueError("Public snapshot HTTP status not 200")
        payload = response.read(MAX_BYTES + 1)
    if not 0 < len(payload) <= MAX_BYTES:
        raise ValueError("Public snapshot outside size limit")
    snapshot = json.loads(payload)
    if not isinstance(snapshot, dict) or snapshot.get("schema") != 1:
        raise ValueError("Unexpected public snapshot schema")
    if not isinstance(snapshot.get("observations"), dict) or set(snapshot["observations"]) != DATASETS:
        raise ValueError("Unexpected public snapshot source observations")
    rows = snapshot.get("rows")
    if not isinstance(rows, list) or not rows or {r["dataset"] for r in rows} != DATASETS:
        raise ValueError("Public snapshot missing expected rows")
    print(json.dumps({"status": "PUBLIC_BASELINE_READ_ONLY", "rows": len(rows),
                      "sha256": hashlib.sha256(payload).hexdigest(),
                      "generatedAt": snapshot.get("generatedAt")}, ensure_ascii=True))


if __name__ == "__main__":
    main()
