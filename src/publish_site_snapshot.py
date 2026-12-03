"""Publish a verified snapshot using the current GitHub job's short-lived identity."""
import json
import os
from pathlib import Path
import sys
from urllib.parse import urlencode
import hashlib
from urllib.request import HTTPRedirectHandler, Request, build_opener


SITE = 'https://opportunity-radar-tw.notablebuckle256.chatgpt.site'
WRITE_URL = SITE + '/api/snapshot'


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def main():
    opener = build_opener(NoRedirect())
    endpoint = os.environ['ACTIONS_ID_TOKEN_REQUEST_URL']
    endpoint += ('&' if '?' in endpoint else '?') + urlencode({'audience': WRITE_URL})
    request = Request(endpoint, headers={'Authorization': 'Bearer ' + os.environ['ACTIONS_ID_TOKEN_REQUEST_TOKEN']})
    with opener.open(request, timeout=20) as response:
        token = json.load(response)['value']

    payload = Path(sys.argv[1]).read_bytes()
    write = Request(WRITE_URL, data=payload, method='PUT',
                    headers={'Content-Type': 'application/json', 'Authorization': 'Bearer ' + token})
    with opener.open(write, timeout=30) as response:
        receipt = json.load(response)
    read = Request(SITE + '/notices.json', headers={'Cache-Control': 'no-cache'})
    with opener.open(read, timeout=20) as response:
        if response.read(len(payload) + 1) != payload:
            raise SystemExit('The public site did not return the published snapshot')
    print(json.dumps({'status': 'READBACK_VERIFIED', 'sha256': hashlib.sha256(payload).hexdigest(),
                      'bytes': len(payload), 'rows': len(json.loads(payload)['rows'])}))


if __name__ == '__main__':
    main()
