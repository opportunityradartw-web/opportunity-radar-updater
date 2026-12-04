"""Six independent public projections; use existing GitHub data branch and runner."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
from urllib.error import HTTPError
from urllib.request import Request, build_opener
from publish_github_snapshot import API, RAW, BRANCH, MAX_BYTES, ORIGIN, GitHub, NoRedirect, publication_token, read_public

ROOT = Path(__file__).resolve().parents[1]
NAMES = ("tainan", "taichung-plan", "taichung-land", "fnp-lease", "taisugar-landscape", "twport-hq")
SEED_SHA = {
    "tainan": "3a805c18371a4a9ac1e3e03f6a7130e70cdf8f098547fc04189584477118801b",
    "taichung-plan": "7cb718ae174df89c8076b40ca2fda7f4aa361419831213023640ed0434eddd39",
    "taichung-land": "18be2333ba3eaad811dcbe70d6146a2cb9251b775a46d4dc9e56f1a75b18bfc4",
    "fnp-lease": "705abb5af88de432ece5e53fa31f567e9bcb728cddb1b11d2d6fd68a1ee2b2bd",
    "taisugar-landscape": "932c4dabac776234055dfdb11d33bb7c52e99a2c61a213f8a289ee2db50ce443",
    "twport-hq": "ee59c1a4761499bf43696ad44ef154cd6fc572e5921ab6833d20dfce2fadf43f",
}

def bounded(url, *, limit=MAX_BYTES):
    req = Request(url, headers={"User-Agent": "OpportunityRadarLocal/1", "Cache-Control": "no-cache", "Origin": ORIGIN})
    with build_opener(NoRedirect()).open(req, timeout=20) as res:
        if res.status != 200:
            raise ValueError("HTTP")
        data = res.read(limit + 1)
        if not 0 < len(data) <= limit:
            raise ValueError("SIZE")
        return data

def branch_head():
    value = json.loads(bounded(API + "/branches/" + BRANCH, limit=100000))
    head = value["commit"]["sha"]
    if not re.fullmatch(r"[0-9a-f]{40}", head):
        raise ValueError("HEAD")
    return head

def baseline(name, head):
    try:
        return bounded(RAW + "/" + head + "/data/" + name + ".json")
    except HTTPError as exc:
        if exc.code != 404:
            raise
        seed = (ROOT / "seeds" / (name + ".json")).read_bytes()
        if hashlib.sha256(seed).hexdigest() != SEED_SHA[name]:
            raise ValueError("SEED_HASH")
        return seed

def clean_env():
    return {key: value for key, value in os.environ.items()
            if key in {"PATH", "HOME", "TMPDIR", "LANG", "LC_ALL", "SSL_CERT_FILE", "SSL_CERT_DIR", "PYTHONUTF8"}}

def refresh_one(name, head, directory):
    target = directory / (name + ".json")
    try:
        previous = baseline(name, head)
        target.write_bytes(previous)
        prior = directory / "previous.json"
        prior.write_bytes(previous)
        script = ("refresh_tainan_public.py" if name == "tainan" else
                  "refresh_taichung_public.py" if name == "taichung-plan" else "source_ingestion.py")
        args = [sys.executable, "-B", str(ROOT / "src" / script)]
        args += ["--output", str(target)] if name in ("tainan", "taichung-plan") else [name, "--output", str(directory)]
        run = subprocess.run(args, env=clean_env(), capture_output=True, timeout=150)
        if run.returncode != 0:
            raise ValueError("SOURCE_REFRESH_REJECTED")
        candidate = target.read_bytes()
        if candidate == previous or not 0 < len(candidate) <= MAX_BYTES:
            raise ValueError("NO_NEW_VALID_DATA")
        subprocess.run(["node", str(ROOT / "public-site" / "candidates" / "verify-local-source.mjs"),
                        name, str(target), str(prior)], env=clean_env(),
                       capture_output=True, check=True, timeout=30)
        print(json.dumps({"source": name, "status": "VERIFIED", "sha256": hashlib.sha256(candidate).hexdigest(),
                          "rows": len(json.loads(candidate)["rows"])}), flush=True)
        return candidate
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
        print(json.dumps({"source": name, "status": "RETAIN_PREVIOUS", "error": type(exc).__name__}), flush=True)
        return None

def collect(head, directory, names=NAMES):
    updates = {}
    for name in names:
        stage = directory / name
        stage.mkdir()
        candidate = refresh_one(name, head, stage)
        if candidate is not None:
            updates["data/" + name + ".json"] = candidate
    return updates

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--publish", action="store_true")
    parser.add_argument("--source", choices=NAMES, help="Single-source read-only diagnosis")
    args = parser.parse_args()
    if args.publish:
        if args.source:
            raise ValueError('PARTIAL_PUBLISH_NOT_ALLOWED')
        if (os.environ.get("CIRCLE_BRANCH"), os.environ.get("CIRCLE_PROJECT_REPONAME"),
            os.environ.get("CIRCLE_PROJECT_USERNAME"), os.environ.get("SCHEDULED_PUBLICATION")) != (
                "main", "opportunity-radar-updater", "opportunityradartw-web", "true"):
            raise ValueError("PUBLISH_JOB_REQUIRED")
        client = GitHub(publication_token(os.environ, ""))
        head = client.api("/branches/" + BRANCH)["commit"]["sha"]
        if not re.fullmatch(r"[0-9a-f]{40}", head):
            raise ValueError("HEAD")
        client.baseline_commit = head
    else:
        if os.environ.get("RADAR_GITHUB_TOKEN") or os.environ.get("RADAR_SCHEDULED_GITHUB_TOKEN"):
            raise ValueError("VERIFY_MUST_BE_CREDENTIAL_FREE")
        head = branch_head()
    with TemporaryDirectory(prefix="radar-local-") as tmp:
        names = (args.source,) if args.source else NAMES
        updates = collect(head, Path(tmp), names)
        print(json.dumps({"status": "LOCAL_SOURCE_SUMMARY", "verified": len(updates), "expected": len(names)}), flush=True)
        if not args.publish:
            return int(len(updates) != len(names))
        if not updates:
            return 0
        commit = client.commit_files(updates)
        print(json.dumps({"status": "LOCAL_COMMITTED_READBACK_PENDING", "commit": commit}), flush=True)
        for path, data in updates.items():
            read_public(commit, data, path=path)
        for attempt in range(4):
            try:
                for path, data in updates.items():
                    read_public(BRANCH, data, path=path)
                break
            except (OSError, ValueError):
                if attempt == 3:
                    raise
                time.sleep(10)
        print(json.dumps({"status": "LOCAL_READBACK_VERIFIED", "commit": commit, "files": sorted(updates)}), flush=True)
    return 0

if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print("LOCAL_UPDATE_FAILED " + type(exc).__name__, file=sys.stderr)
        raise SystemExit(1)
