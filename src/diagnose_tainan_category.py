"""One category's official retrieval and staging check; never publish."""
import argparse
from datetime import datetime
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from tainan_notices import CATEGORIES, TAIPEI, collect, publish_snapshot, read_snapshot
from probe_tainan import ProbeError

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("category", choices=CATEGORIES)
    args=parser.parse_args()
    started=datetime.now(TAIPEI)
    try:
        report, rows=collect(started.date(), category=args.category)
        print(json.dumps({"category":args.category,"status":report["status"],"pages":len(report["pages"]),"rows":len(rows),"excluded":report["excluded"]}),flush=True)
        if report["status"]!="OK":
            return 1
        report["generated_at"]=datetime.now(TAIPEI).isoformat()
        with TemporaryDirectory() as tmp:
            path=Path(tmp)/"category.json"
            publish_snapshot(path,report,rows,started,category=args.category)
            if read_snapshot(path,category=args.category) is None:
                return 1
        return 0
    except Exception as exc:
        # No upstream bodies, exception strings, URLs or credentials.
        print(json.dumps({"category":args.category,"status":"FAILED","error":type(exc).__name__,
            "reason":exc.code if isinstance(exc,ProbeError) else "COLLECT_OR_STAGE"}),flush=True)
        return 1

if __name__=="__main__":
    raise SystemExit(main())
