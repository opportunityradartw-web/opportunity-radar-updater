"""Read-only Tainan failure-stage evidence, no raw response content or credentials."""
import json
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.error import HTTPError, URLError
import tainan_notices as notices
from probe_tainan import ProbeError

def classify(category):
    started=datetime.now(notices.TAIPEI)
    stage="retrieval"
    try:
        report, rows=notices.collect(started.date(), category=category)
        stage="coverage"
        if report["status"]!="OK":
            return {"code":5,"excluded":report["excluded"],"page_limit":report["page_limit_reached"],"pages":len(report["pages"])}
        stage="staging"
        report["generated_at"]=datetime.now(notices.TAIPEI).isoformat()
        with TemporaryDirectory() as tmp:
            path=Path(tmp)/"category.json"
            notices.publish_snapshot(path,report,rows,started,category=category)
            if notices.read_snapshot(path,category=category) is None:
                return {"code":6}
        return {"code":0,"rows":len(rows)}
    except HTTPError as exc:
        return {"code":1,"http":exc.code}
    except (URLError, TimeoutError, ConnectionError):
        return {"code":2}
    except ProbeError as exc:
        if exc.code in {"REDIRECT_REFUSED","UNEXPECTED_HTTP_STATUS","UNEXPECTED_RESPONSE_URL","UNEXPECTED_MEDIA_TYPE","INVALID_PAYLOAD_SIZE"}:
            return {"code":3,"reason":exc.code}
        return {"code":4,"reason":exc.code}
    except Exception as exc:
        return {"code":6 if stage=="staging" else 7,"error":type(exc).__name__,"stage":stage}

def main():
    results={category:classify(category) for category in notices.CATEGORIES}
    codes={v["code"] for v in results.values()}
    code=next(iter(codes)) if len(codes)==1 else 8
    receipt={"code":code,"categories":results}
    print(json.dumps(receipt,ensure_ascii=False),flush=True)
    dest=Path("/tmp/radar-diagnosis")
    dest.mkdir(exist_ok=True)
    (dest/"receipt.json").write_text(json.dumps(receipt),encoding="utf-8")

if __name__=="__main__":
    main()
