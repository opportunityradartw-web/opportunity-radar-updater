"""Publish a fully verified public snapshot to one GitHub data branch, then read it back."""
import argparse
import base64
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import time
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, Request, build_opener

REPO = "opportunityradartw-web/opportunity-radar-updater"
API = "https://api.github.com/repos/" + REPO
RAW = "https://raw.githubusercontent.com/" + REPO
BRANCH = "data"
FILE = "data/notices.json"
ORIGIN = "https://opportunity-radar.opportunityradar-tw.workers.dev"
DATASETS = {"6574", "7260", "7261"}
MAX_BYTES = 900_000
TAIPEI = timezone(timedelta(hours=8))


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


def validate(payload, *, fresh=False):
    if not 0 < len(payload) <= MAX_BYTES:
        raise ValueError("snapshot size outside bounds")
    obj = json.loads(payload.decode("utf-8-sig"), object_pairs_hook=unique_object)
    if type(obj) is not dict or set(obj) != {"schema", "generatedAt", "observations", "rows"} or type(obj["schema"]) is not int or obj["schema"] != 1:
        raise ValueError("unexpected snapshot schema")
    raw_generated = obj["generatedAt"]
    if (type(raw_generated) is not str or not re.fullmatch(
            r"[1-9][0-9]{3}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,6})?(?:Z|[+-](?:[01][0-9]|2[0-3]):[0-5][0-9])", raw_generated)):
        raise ValueError("invalid generation timestamp format")
    generated = datetime.fromisoformat(raw_generated)
    now = datetime.now(timezone.utc)
    if generated.tzinfo is None or generated > now + timedelta(minutes=2):
        raise ValueError("invalid generation timestamp")
    if fresh and generated < now - timedelta(minutes=15):
        raise ValueError("candidate is not fresh")
    obs = obj["observations"]
    if type(obs) is not dict or set(obs) != DATASETS:
        raise ValueError("missing sources")
    times = {}
    for dataset, entry in obs.items():
        if type(entry) is not dict or set(entry) != {"observedAt", "sha256"} or not re.fullmatch(r"[0-9a-f]{64}", entry["sha256"]):
            raise ValueError("invalid source receipt")
        raw_observed = entry["observedAt"]
        if (type(raw_observed) is not str or not re.fullmatch(
                r"[1-9][0-9]{3}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}:[0-9]{2}", raw_observed)):
            raise ValueError("invalid observation timestamp format")
        observed = datetime.strptime(raw_observed, "%Y-%m-%d %H:%M:%S").replace(tzinfo=TAIPEI)
        if observed > generated + timedelta(seconds=1) or (fresh and generated - observed > timedelta(minutes=15)):
            raise ValueError("invalid observation timestamp")
        times[dataset] = observed
    rows = obj["rows"]
    if type(rows) is not list or not rows:
        raise ValueError("empty snapshot")
    found = set()
    for row in rows:
        if type(row) is not dict or set(row) != {"dataset", "title", "agency", "caseId", "period"} or row["dataset"] not in DATASETS:
            raise ValueError("unexpected row schema")
        for value in row.values():
            if type(value) is not str or not value.strip("\t\n\v\f\r \u00a0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a\u2028\u2029\u202f\u205f\u3000\ufeff") or len(value.encode("utf-16-le")) // 2 > 2000 or any(ord(c) < 32 or 127 <= ord(c) < 160 for c in value):
                raise ValueError("invalid display value")
        found.add(row["dataset"])
    if found != DATASETS:
        raise ValueError("source missing displayable records")
    return generated, times, len(rows)


def require_newer(candidate, old):
    if candidate[0] <= old[0] or any(candidate[1][key] < old[1][key] for key in DATASETS):
        raise ValueError("stale or out-of-order candidate")


class GitHub:
    def __init__(self, token):
        if not token:
            raise ValueError("publisher context missing")
        self.token = token
        self.opener = build_opener(NoRedirect())

    def api(self, path, *, method="GET", data=None):
        headers = {"Authorization": "Bearer " + self.token, "Accept": "application/vnd.github+json",
                   "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "OpportunityRadarPublisher/1"}
        if data is not None:
            headers["Content-Type"] = "application/json"
        req = Request(API + path, data=None if data is None else json.dumps(data).encode(), headers=headers, method=method)
        stage = ("WRITE_SNAPSHOT" if method == "PUT" else
                 "READ_BRANCH" if path.startswith("/branches/") else "READ_EXISTING_SNAPSHOT")
        try:
            with self.opener.open(req, timeout=25) as response:
                payload = response.read(2_000_001)
        except HTTPError as exc:
            # Print only fixed categories and tightly allowlisted response metadata.
            # Never print request headers, raw response bodies or credentials.
            if not (stage == "READ_EXISTING_SNAPSHOT" and exc.code == 404):
                message = ""
                try:
                    value = json.loads(exc.read(8192)).get("message", "")
                    if isinstance(value, str):
                        message = value.lower()
                except (ValueError, AttributeError, OSError):
                    pass
                if exc.headers.get("X-RateLimit-Remaining") == "0" or "rate limit" in message:
                    reason = "RATE_LIMIT"
                elif "resource not accessible" in message:
                    reason = "TOKEN_PERMISSION"
                elif "bad credentials" in message:
                    reason = "BAD_CREDENTIALS"
                elif "protected branch" in message or "repository rule" in message:
                    reason = "BRANCH_RULE"
                else:
                    reason = "UNCLASSIFIED"
                permissions = exc.headers.get("X-Accepted-GitHub-Permissions", "")
                accepted = permissions if re.fullmatch(r"[a-z_]+=(?:read|write|admin)(?:[,; ]+[a-z_]+=(?:read|write|admin))*", permissions) else "unavailable"
                print(json.dumps({"status": "GITHUB_API_ERROR", "stage": stage,
                                  "http": exc.code, "reason": reason,
                                  "required_permissions": accepted}), file=sys.stderr, flush=True)
            raise
        if len(payload) > 2_000_000:
            raise ValueError("API response too large")
        return json.loads(payload)

    def existing(self):
        # Verify branch access first. A missing file is allowed only for initial publication.
        self.baseline_commit = self.api("/branches/" + BRANCH)["commit"]["sha"]
        if not re.fullmatch(r"[0-9a-f]{40}", self.baseline_commit):
            raise ValueError("invalid baseline commit")
        print("GITHUB_BRANCH_READ_OK", flush=True)
        try:
            current = self.api("/contents/" + FILE + "?ref=" + self.baseline_commit)
        except HTTPError as exc:
            if exc.code == 404:
                print("GITHUB_SNAPSHOT_NOT_CREATED_YET", flush=True)
                return None
            raise
        if current.get("type") != "file" or current.get("encoding") != "base64":
            raise ValueError("existing snapshot unavailable")
        previous = base64.b64decode(current["content"].replace("\n", ""), validate=True)
        self._baseline_blob = current["sha"]
        return self._baseline_blob, previous

    def put(self, payload, sha):
        # A file blob alone cannot distinguish a rollback to identical bytes.
        # GitHub performs the expectedHeadOid check atomically with the commit.
        baseline = getattr(self, "baseline_commit", None)
        if (getattr(self, "_write_attempted", False) or type(baseline) is not str
                or not re.fullmatch(r"[0-9a-f]{40}", baseline)
                or type(sha) is not str or sha != getattr(self, "_baseline_blob", None)):
            raise ValueError("UNVERIFIED_ATOMIC_WRITE")
        validate(payload, fresh=True)
        return self.commit_files({FILE: payload})

    def commit_files(self, files):
        baseline = getattr(self, "baseline_commit", None)
        if (getattr(self, "_write_attempted", False) or not isinstance(baseline, str)
                or not re.fullmatch(r"[0-9a-f]{40}", baseline) or not files):
            raise ValueError("UNVERIFIED_ATOMIC_WRITE")
        allowed = {FILE, "data/tainan.json", "data/taichung-plan.json", "data/taichung-land.json",
                   "data/fnp-lease.json", "data/taisugar-landscape.json", "data/twport-hq.json"}
        if not set(files) <= allowed or any(type(b) is not bytes or not 0 < len(b) <= MAX_BYTES for b in files.values()):
            raise ValueError("INVALID_PUBLIC_FILES")
        self._write_attempted = True
        body = {"query": "mutation RadarPublish($input: CreateCommitOnBranchInput!) { "
                         "createCommitOnBranch(input: $input) { commit { oid } } }",
                "variables": {"input": {
                    "branch": {"repositoryNameWithOwner": REPO, "refName": "refs/heads/" + BRANCH},
                    "expectedHeadOid": baseline,
                    "message": {"headline": "Publish verified procurement snapshot [skip ci]"},
                    "fileChanges": {"additions": [{"path": path,
                                    "contents": base64.b64encode(payload).decode("ascii")} for path, payload in sorted(files.items())]}}}}
        request = Request("https://api.github.com/graphql", method="POST",
                          data=json.dumps(body).encode("utf-8"),
                          headers={"Authorization": "Bearer " + self.token,
                                   "Accept": "application/json",
                                   "Content-Type": "application/json",
                                   "User-Agent": "OpportunityRadarPublisher/2"})
        # Never retry a mutation; a network failure can have an unknown outcome.
        with self.opener.open(request, timeout=25) as response:
            raw = response.read(2_000_001)
        if len(raw) > 2_000_000:
            raise ValueError("ATOMIC_RESPONSE_SIZE")
        result = json.loads(raw)
        if not isinstance(result, dict) or result.get("errors"):
            raise ValueError("ATOMIC_COMMIT_REJECTED")
        try:
            commit = result["data"]["createCommitOnBranch"]["commit"]["oid"]
        except (KeyError, TypeError):
            raise ValueError("INVALID_ATOMIC_COMMIT_RECEIPT") from None
        if type(commit) is not str or not re.fullmatch(r"[0-9a-f]{40}", commit):
            raise ValueError("INVALID_ATOMIC_COMMIT_RECEIPT")
        return commit


def read_public(ref, payload, path=FILE):
    # Deliberately anonymous and no redirects. Origin tests browser cross-origin policy.
    req = Request(RAW + "/" + ref + "/" + path,
                  headers={"Cache-Control": "no-cache", "Origin": ORIGIN, "Accept": "application/json",
                           "User-Agent": "OpportunityRadarReadback/1"})
    with build_opener(NoRedirect()).open(req, timeout=15) as response:
        if response.status != 200 or response.headers.get("Access-Control-Allow-Origin") not in ("*", ORIGIN):
            raise ValueError("public readback or CORS denied")
        if response.read(len(payload) + 1) != payload:
            raise ValueError("public bytes differ")


def publish(client, payload, reader=read_public, sleep=time.sleep):
    candidate = validate(payload, fresh=True)
    previous = client.existing()
    sha = None
    if previous is not None:
        sha, old = previous
        require_newer(candidate, validate(old))
    # If this request fails or times out, the remote outcome must be checked, not blindly retried.
    commit = client.put(payload, sha)
    print(json.dumps({"status": "COMMITTED_READBACK_PENDING", "commit": commit,
                      "sha256": hashlib.sha256(payload).hexdigest()}), flush=True)
    reader(commit, payload)
    # Branch URLs can lag behind immutable commit URLs. Retry read-only, not the write.
    for attempt in range(4):
        try:
            reader(BRANCH, payload)
            break
        except (OSError, ValueError):
            if attempt == 3:
                raise
            sleep(10)
    print(json.dumps({"status": "GITHUB_READBACK_VERIFIED", "commit": commit,
                      "rows": candidate[2], "sha256": hashlib.sha256(payload).hexdigest()}))
    return commit


def publication_token(env, approval):
    """Defence in depth only; CI environment variables are not identity proofs."""
    if env.get("CIRCLECI") != "true" or env.get("CIRCLE_JOB") != "publish-candidate":
        raise ValueError("PUBLISH_JOB_REQUIRED")
    mode = env.get("SCHEDULED_PUBLICATION")
    trigger = env.get("RADAR_PUBLISH_TRIGGER")
    manual = env.get("RADAR_GITHUB_TOKEN")
    scheduled = env.get("RADAR_SCHEDULED_GITHUB_TOKEN")
    if mode == "false" and trigger == "api" and manual and not scheduled:
        return manual
    if mode == "true" and trigger == "schedule" and scheduled and not manual and not approval:
        return scheduled
    raise ValueError("PUBLISH_CONTEXT_MISMATCH")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("--count-review-receipt", default="")
    args = parser.parse_args()
    if os.environ.get("CIRCLE_BRANCH") != "main" or os.environ.get("CIRCLE_PROJECT_REPONAME") != "opportunity-radar-updater" or os.environ.get("CIRCLE_PROJECT_USERNAME") != "opportunityradartw-web":
        raise ValueError("unexpected publishing project or branch")
    with args.snapshot.open("rb") as stream:
        payload = stream.read(MAX_BYTES + 1)
    from publication_guard import GuardRejected, parse_policy, publish_guarded
    try:
        policy = parse_policy(os.environ.get("RADAR_COUNT_POLICY"))
        token = publication_token(os.environ, args.count_review_receipt)
        from refresh_notices import confirm_source
        publish_guarded(GitHub(token), payload,
                        policy=policy, reader=read_public, sleep=time.sleep,
                        approval=args.count_review_receipt,
                        confirm=confirm_source if os.environ.get("SCHEDULED_PUBLICATION") == "true" else None)
    except GuardRejected as exc:
        print("GUARD_REJECTED " + str(exc), file=sys.stderr)
        return 1
    except HTTPError as exc:
        print("PUBLISH_OR_READBACK_FAILED HTTP " + str(exc.code) + "; inspect remote state before retry", file=sys.stderr)
        return 1
    except Exception as exc:
        print("PUBLISH_OR_READBACK_FAILED " + type(exc).__name__ + "; inspect remote state before retry", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
