#!/usr/bin/env python3
"""Count, per portal and tender stage, the tenders that the new front end lists since a date, and size the crawl from the counts.

    HTTPS_PROXY=... python gepnic2_count.py count  --since 2026-10-20 [--until D] [--portals a,b] --out counts.jsonl
    python gepnic2_count.py estimate counts.jsonl [--workers 4] [--write]

count: one count search per portal and stage (one captcha each), 2 s between requests, one portal after the other: nothing is stored or
queued. The answers are appended to --out, so a run that stops continues where it was. A portal that answers 403 or 429 is left alone.
estimate: a Markdown table in the order of the crawl, with the requests, hours and storage that the counts give. --write puts each
portal's total into data/gepnic_portals.json (ng_since_2026_10_20), which gepnic2_setup.py uses for the order.
"""
import argparse
import collections
import datetime
import json
import math
import os
import sys
import time

import gepnic2 as g

# Measured on 2026-12-25 (docs/GEPNIC2-ALL-PORTALS.md)
CAPTCHA_REQUESTS = 3.2         # image + search, with the images the portal refused: 264 captchas in 842 requests
GAP_S = 2.0                    # settings.delay_ms: from the end of a request to the start of the next
ANSWER_S = 0.17                # the portals' answer time through an Indian proxy
TENDER_REQUESTS = 2
RECORD_KB, RAW_KB = 9.0, 3.5   # one record in Postgres (488 records measured), one raw file in the bucket (23 measured)
DOC_REQUESTS = 4.1             # a captcha and the download, per file (75 files of 20 tenders)
# files and MB per tender at each stage: 8,300 tenders of 2026 on 7 portals, as the classic crawl stored them
DOCS = {"Technical Bid Opening": (0.6, 0.17), "Technical Evaluation": (1.8, 0.76), "Financial Bid Opening": (3.3, 0.95),
        "Financial Evaluation": (4.0, 1.18), "AOC": (4.6, 2.03), "Retender": (2.2, 0.67), "Cancelled": (2.3, 1.15)}


class Meter:
    """Takes the place of the hub client: counts what Api reports."""

    def __init__(self):
        self.n = collections.Counter()

    def metric(self, name, n=1):
        self.n[name] += n

    def error(self, *_):
        pass

    block = error


def count(a):
    done = set()
    if os.path.exists(a.out):
        done = {(r["portal"], r["status"]) for r in map(json.loads, open(a.out)) if "count" in r}
    want = [x for x in a.portals.split(",") if x] or [p["portal"] for p in g.ng_portals()]
    reg = g.registry()
    for name in want:
        todo = [s for s in g.STATUSES if (name, s) not in done]
        if not todo:
            continue
        m, api = Meter(), None
        for status in todo:
            rec, t0, before = {"portal": name, "status": status, "since": a.since, "until": a.until}, time.time(), collections.Counter(m.n)
            try:
                api = api or g.Api(reg[name], m, GAP_S)
                rec["count"] = int(api.search(status, a.since, a.until).get("tendersCount") or 0)
            except Exception as e:  # noqa: BLE001 - note it and go on with the next stage; the next run asks again
                rec["error"] = type(e).__name__ + (f" {e.response.status_code}" if getattr(e, "response", None) is not None else f": {str(e)[:80]}")
                rec["error"] = rec["error"].split("://")[0]                  # never a proxy address
                api = None
            rec.update(requests=m.n["n_http"] - before["n_http"], captcha_ok=m.n["captcha_ok"] - before["captcha_ok"],
                       captcha_bad=m.n["captcha_bad"] + m.n["captcha_unread"] - before["captcha_bad"] - before["captcha_unread"],
                       http_s=round(m.n["t_http_s"] - before["t_http_s"], 2), s=round(time.time() - t0, 1), at=time.strftime("%Y-%m-%dT%H:%M:%S%z"))
            with open(a.out, "a") as f:
                f.write(json.dumps(rec) + "\n")
            print(json.dumps(rec), flush=True)
            if m.n["http_403"] or m.n["http_429"]:
                print(f"{name}: refused; left alone", flush=True)
                break


def searches(n, days):
    """(window items, listing requests) of one stage with n tenders: halved by date until every search is at most SPLIT_AT."""
    parts = 1
    while n / parts > g.SPLIT_AT and parts < days:
        parts *= 2
    pages = max(1, math.ceil(n / parts / g.PAGE))
    captchas = math.ceil(pages / g.PAGES_PER_CAPTCHA)
    return 2 * parts - 1, (parts - 1) * CAPTCHA_REQUESTS + parts * (captchas * CAPTCHA_REQUESTS + pages - captchas)


def estimate(a):
    by = collections.defaultdict(dict)
    span = None
    for r in map(json.loads, open(a.file)):
        if "count" in r:
            by[r["portal"]][r["status"]] = r["count"]
            span = span or (r["since"], r["until"])
    days = (datetime.date.fromisoformat(span[1]) - datetime.date.fromisoformat(span[0])).days + 1
    rows = []
    for name, c in by.items():
        n = sum(c.values())
        listing = sum(searches(c.get(s, 0), days)[1] for s in g.STATUSES)
        rows.append((n, name, c, listing, listing + n * TENDER_REQUESTS))
    rows.sort()
    print(f"| # | Portal | {' | '.join(g.STATUSES)} | Total | Requests | Hours, 1 worker |\n|{'---|' * (len(g.STATUSES) + 5)}")
    hours = lambda req: req * (GAP_S + ANSWER_S) / 3600
    for i, (n, name, c, listing, req) in enumerate(rows, 1):
        print(f"| {i} | {name} | " + " | ".join(f"{c[s]:,}" if s in c else "?" for s in g.STATUSES) + f" | {n:,} | {req:,.0f} | {hours(req):,.1f} |")
    total, req = sum(r[0] for r in rows), sum(r[4] for r in rows)
    print(f"| | **Total ({len(rows)})** | " + " | ".join(f"{sum(r[2].get(s, 0) for r in rows):,}" for s in g.STATUSES)
          + f" | {total:,} | {req:,.0f} | {hours(req):,.0f} |")
    biggest = max(hours(r[4]) for r in rows)
    print(f"\n{span[0]} to {span[1]}: {total:,} tenders, {req:,.0f} requests. {a.workers} workers (one proxy each): "
          f"{max(hours(req) / a.workers, biggest / a.per_portal):,.0f} hours. Postgres {total * RECORD_KB / 1e6:.1f} GB, bucket {total * RAW_KB / 1e6:.1f} GB.")
    files = sum(DOCS[s][0] * sum(r[2].get(s, 0) for r in rows) for s in DOCS)
    gb = sum(DOCS[s][1] * sum(r[2].get(s, 0) for r in rows) for s in DOCS) / 1000
    print(f"With documents (off by default): {files:,.0f} files, {files * DOC_REQUESTS:,.0f} more requests, {hours(files * DOC_REQUESTS) / a.workers:,.0f} "
          f"more hours with {a.workers} workers, {gb:,.0f} GB.")
    if a.write:
        path = os.path.join(g.HERE, "data", "gepnic_portals.json")
        doc = json.load(open(path))
        for p in doc["portals"]:
            if p.get("ng") and p["portal"] in by:
                p["ng_since_2026_10_20"] = sum(by[p["portal"]].values())
        with open(path, "w") as f:
            f.write(json.dumps(doc, indent=1, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("count")
    c.add_argument("--since", required=True)
    c.add_argument("--until", default=datetime.date.today().isoformat())
    c.add_argument("--portals", default="")
    c.add_argument("--out", required=True)
    e = sub.add_parser("estimate")
    e.add_argument("file")
    e.add_argument("--workers", type=int, default=4)
    e.add_argument("--per-portal", type=int, default=2)
    e.add_argument("--write", action="store_true")
    a = ap.parse_args()
    sys.exit(count(a) if a.cmd == "count" else estimate(a))
