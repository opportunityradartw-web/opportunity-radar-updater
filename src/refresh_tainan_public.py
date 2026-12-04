"""Refresh the independent Tainan public projection in a local publication directory."""
import argparse
from datetime import datetime
from http.client import HTTPException
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from export_tainan_public import export_candidate
from tainan_notices import CATEGORIES, TAIPEI, collect, publish_snapshot, snapshot_lock


def refresh(output, *, clock=lambda: datetime.now(TAIPEI)):
    target = Path(output).resolve()
    if not target.parent.is_dir():
        raise ValueError("OUTPUT_DIRECTORY_MISSING")
    reader = Path(__file__).resolve().parents[1] / "public-site" / "dist" / "tainan-reader.mjs"
    verifier = """
        import { readFileSync } from 'node:fs';
        import { pathToFileURL } from 'node:url';
        const [modulePath, candidatePath, previousPath] = process.argv.slice(1);
        const { reader } = await import(pathToFileURL(modulePath));
        const read = path => reader.validate(new TextDecoder('utf-8', {fatal: true}).decode(readFileSync(path)));
        const candidate = read(candidatePath);
        if (candidate.stale) process.exit(1);
        if (previousPath && !reader.canReplace(candidate, read(previousPath))) process.exit(1);
    """
    started = clock()
    with TemporaryDirectory(prefix=".tainan-refresh-", dir=target.parent) as directory:
        staging = Path(directory)
        category_directory = staging / "categories"
        category_directory.mkdir()
        paths = {}
        for category in CATEGORIES:
            report, notices = collect(started.date(), category=category)
            if report["status"] != "OK":
                raise ValueError(f"{category}: {report['status']}")
            report["generated_at"] = clock().isoformat()
            paths[category] = category_directory / f"{category}.json"
            publish_snapshot(paths[category], report, notices, started, category=category)

        candidate = staging / target.name
        receipt = export_candidate(paths, candidate, now=clock())
        with snapshot_lock(target):
            previous = [str(target)] if target.exists() else []
            subprocess.run(
                ["node", "--input-type=module", "-e", verifier, str(reader), str(candidate), *previous],
                check=True, timeout=30, capture_output=True,
            )
            candidate.replace(target)
    return receipt


def main():
    import json
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    try:
        receipt = refresh(args.output)
    except (OSError, ValueError, RuntimeError, HTTPException, subprocess.SubprocessError) as error:
        print(json.dumps({"status": "TAINAN_REFRESH_FAILED", "error": type(error).__name__}))
        return 1
    print(json.dumps({**receipt, "status": "TAINAN_PUBLISHED_LOCALLY"}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
