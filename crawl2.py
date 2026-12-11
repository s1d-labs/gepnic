#!/usr/bin/env python3
"""GePNIC 2.x crawler (Prompt 04). Local-first runner; optional scrape-hub mode.

    python crawl2.py --portal manipurtenders.gov.in --max-pages 2
    python crawl2.py --portal wbtenders.gov.in --status "To Be Opened Tenders" --with-docs
    PORTAL=wbtenders.gov.in python pool_task.py crawl2        (hub mode, via --hub-project)

Method (BENCHMARKS.md winner): L1 API replay on nggepnic_home_service —
getToken session -> legacy-CNN captcha loop per list page (limit "10", offset paging)
-> tender-info-details / get-tender-summary-list / get-aoc-summary (no captcha)
-> document validate+GET downloads. Fallbacks if the API is refused: run with a
browser (agent-browser L5) — not automatic here; failures are recorded per tender.

Local mode writes one JSON per tender + summary.json under --outdir (default
/tmp/gepnic2-out/<host>). Hub mode (--hub-project NAME) records to scrape-hub
and uploads one tar per tender (raw JSON payloads + docs), mirroring crawl.py.
"""
import argparse
import gzip
import hashlib
import json
import os
import sys
import time
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "captcha"))

import gepnic2_adapter  # noqa: E402
from gepnic2_client import STATUSES, ApiError, GePNIC2Client  # noqa: E402


def _parse_dt(s):
    for fmt in ("%d-%b-%Y %I:%M %p", "%d-%b-%Y"):
        try:
            return datetime.strptime((s or "").strip(), fmt)
        except Exception:
            continue
    return None


def _safe(name):
    return "".join(c if c.isalnum() or c in "._-" else "_" for c in (name or "file")).strip("._") or "file"


def fetch_tender(client, row, args, outdir, hub=None):
    tender_id = row.get("tenderId") or ""
    wid = row.get("id") or ""
    detail = client.tender_info_details(wid)
    summary = aoc = None
    if args.summary:
        summary = client.tender_summary_list(wid)
    stage = row.get("tenderStage") or ""
    if args.summary and (stage.startswith("AOC") or row.get("tenderStatus") == "Expired"):
        try:
            aoc = client.aoc_summary(wid)
        except ApiError:
            aoc = None
    rec = gepnic2_adapter.map_tender(row, detail, summary=summary, aoc=aoc,
                                     sno=str(row.get("sno") or ""), host=client.host,
                                     window=[row.get("tenderStatusValue") or stage, row.get("offset")])
    oi_blocked = bool(rec["details"].get("doc_down_block"))
    entries = rec["details"]["documents"]
    docs_dir = os.path.join(outdir, "docs", tender_id)
    for n, e in enumerate(entries, 1):
        if n > args.docs_limit:
            e["status"] = "not_stored"
            continue
        if not args.with_docs:
            e["status"] = "not_stored"
            continue
        if oi_blocked:
            e.update(status="refused", reason=rec["details"].get("download_alert") or "docDownBlock")
            continue
        try:
            content = client.download_document(wid, {"docCode": e.get("doc_code"),
                                                     "documentName": e.get("name")})
            declared = e.get("declared_bytes")
            e.update(status="stored", bytes=len(content),
                     sha256=hashlib.sha256(content).hexdigest(),
                     size_ok=(declared is None or abs(len(content) - declared) <= 2),
                     content_type="application/pdf" if content[:4] == b"%PDF" else "application/octet-stream")
            if hub is None:
                os.makedirs(docs_dir, exist_ok=True)
                with open(os.path.join(docs_dir, f"{n:02d}_{_safe(e['name'])}"), "wb") as fh:
                    fh.write(content)
        except Exception as exc:
            e.update(status="failed", reason=f"{type(exc).__name__}: {str(exc)[:160]}")
    rec["details"]["raw"] = {"list": row, "detail": detail, "summary": summary, "aoc": aoc}
    rec["details"]["fetched_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    return rec


def main():
    ap = argparse.ArgumentParser(description="GePNIC 2.x crawler (API replay + legacy CNN captcha)")
    ap.add_argument("--portal", required=True, help="host or registry portal string, e.g. wbtenders.gov.in")
    ap.add_argument("--status", action="append", dest="statuses", help="tenderStatusValue(s); default: all 9")
    ap.add_argument("--max-pages", type=int, default=1, help="pages (10 tenders) per status; 0 = until exhausted")
    ap.add_argument("--max-tenders", type=int, default=0)
    ap.add_argument("--no-details", action="store_true")
    ap.add_argument("--no-summary", dest="summary", action="store_false", default=True)
    ap.add_argument("--with-docs", action="store_true")
    ap.add_argument("--docs-limit", type=int, default=3)
    ap.add_argument("--counts-only", action="store_true")
    ap.add_argument("--published-from", default="", help="ISO date incl., filters on detail publishDate (backfill)")
    ap.add_argument("--published-to", default="", help="ISO date incl.")
    ap.add_argument("--list-from", default="", help="server-side fromDate YYYY-MM-DD passed to tender-status-list")
    ap.add_argument("--list-to", default="", help="server-side toDate YYYY-MM-DD passed to tender-status-list")
    ap.add_argument("--outdir", default="")
    ap.add_argument("--delay-ms", type=int, default=150)
    ap.add_argument("--hub-project", default="", help="scrape-hub project name; empty = local mode")
    ap.add_argument("--job-index", type=int, default=0)
    ap.add_argument("--total-jobs", type=int, default=1)
    ap.add_argument("--max-hours", type=float, default=5.5)
    args = ap.parse_args()

    host = args.portal.split("/")[0].replace("https://", "").replace("http://", "")
    outdir = args.outdir or os.path.join("/tmp", "gepnic2-out", host)
    os.makedirs(outdir, exist_ok=True)
    statuses = args.statuses or STATUSES
    from_dt = datetime.fromisoformat(args.published_from) if args.published_from else None
    to_dt = datetime.fromisoformat(args.published_to) if args.published_to else None

    client = GePNIC2Client(host)
    client.bootstrap()
    hub = None
    if args.hub_project:
        from scrape_hub_client import HubClient  # hub mode: project must be registered (plan/pool_settings)
        hub = HubClient(args.hub_project, args.job_index, args.total_jobs, note="gepnic2 crawl")

    summary = {"portal": host, "started_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
               "statuses": {}, "tenders_seen": 0, "details_ok": 0, "docs": {}, "errors": []}
    seen = set()
    deadline = time.time() + args.max_hours * 3600

    def nap():
        if args.delay_ms:
            time.sleep(args.delay_ms / 1000)

    try:
        for status in statuses:
            if time.time() > deadline or (args.max_tenders and summary["tenders_seen"] >= args.max_tenders):
                break
            offset, pages = 0, 0
            total = None
            summary["statuses"][status] = {"portal_count": None, "fetched": 0, "filtered_out": 0}
            while True:
                if time.time() > deadline or (args.max_tenders and summary["tenders_seen"] >= args.max_tenders):
                    break
                if args.max_pages and pages >= args.max_pages:
                    break
                try:
                    page = client.tender_status_list(status=status, offset=offset, limit="10",
                                                     from_date=args.list_from or None,
                                                     to_date=args.list_to or None)
                except ApiError as e:
                    summary["errors"].append({"status": status, "offset": offset, "error": str(e)[:200]})
                    break
                nap()
                rows = page.get("tenderDetailsDto") or []
                total = page.get("tendersCount", total)
                summary["statuses"][status]["portal_count"] = total
                pages += 1
                if not rows:
                    break
                for row in rows:
                    tid = row.get("tenderId") or ""
                    if tid in seen:
                        continue
                    seen.add(tid)
                    summary["tenders_seen"] += 1
                    summary["statuses"][status]["fetched"] += 1
                    if args.counts_only or args.no_details:
                        continue
                    try:
                        rec_row = dict(row, tenderStatusValue=status, offset=offset)
                        rec = fetch_tender(client, rec_row, args, outdir, hub=hub)
                        nap()
                        pub = _parse_dt(rec["details"]["fields"].get("published_date"))
                        if (from_dt and pub and pub < from_dt) or (to_dt and pub and pub > to_dt):
                            summary["statuses"][status]["filtered_out"] += 1
                            continue
                        for e in rec["details"]["documents"]:
                            summary["docs"][e.get("status", "?")] = summary["docs"].get(e.get("status", "?"), 0) + 1
                        summary["details_ok"] += 1
                        if hub is not None:
                            hub.record(tid, {"org_id": rec["org_id"], "org_name": rec["org_name"],
                                             "window": rec["window"], "list": rec["list"], "details": rec["details"]})
                        else:
                            with open(os.path.join(outdir, f"{_safe(tid)}.json"), "w") as fh:
                                json.dump(rec, fh, indent=1, default=str)
                    except Exception as exc:
                        summary["errors"].append({"tender": tid, "error": f"{type(exc).__name__}: {str(exc)[:200]}"})
                offset += len(rows)
                if total is not None and offset >= total:
                    break
                if len(rows) < 10:
                    break
    finally:
        summary["finished_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        with open(os.path.join(outdir, "summary.json"), "w") as fh:
            json.dump(summary, fh, indent=1)
        if hub is not None:
            hub.close("finished", f"{summary['details_ok']} tenders")
    print(json.dumps(summary, indent=1))
    print(f"outdir: {outdir}")


if __name__ == "__main__":
    main()
