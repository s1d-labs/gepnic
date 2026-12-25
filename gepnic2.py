#!/usr/bin/env python3
"""Tenders from the JSON API of the new GePNIC interface (GePNIC 2.0).

Two groups of portals in data/gepnic_portals.json:
  ui "gepnic2"  pmgsytenders.gov.in, manipurtenders.gov.in: no classic /nicgep/app pages ever read. Hub project gepnic-<slug>.
  "ng": true    the portals that the classic crawl read until 2026-10-25 and that moved to the new front end by December 2026. Hub
                project gepnic-<slug>-ng, never the classic project: both use the tender id as record id and the hub replaces a record
                with the same id, so writing here into gepnic-<slug> would delete the classic record (documents list, pages). project_of
                is the only place that names the project, and main() refuses any other. docs/GEPNIC2-ALL-PORTALS.md.
A portal with "ng_skip" is left out and the text says why; "ng_same_as" names the portal that serves the same tenders.

The new interface is a single-page app over a JSON API (/nggepnic_home_service). Two kinds of queue item:

  w|<status>|<from>|<to>   one Tender Status search (one tender stage, dates from..to; the portal filters on the stage's date, not
                           the publish date: an AOC search for January 2025 returns a tender published in October 2024 and awarded
                           in January 2025. Two date halves add up to the whole: checked for AOC and Cancelled on 2026-12-16). The search needs a captcha (6 characters,
                           solved by captcha/captcha_solver.py), and again after every five pages (250 tenders). A search with more than
                           SPLIT_AT tenders is split in two date halves (two new items). Otherwise every page (50 rows) is read and one
                           "t|..." item is queued per tender.
  t|<workItemId>|<stage>   one tender: /home/tender-info-details (work item, value, location, dates, documents list, inviting
                           authority) and /home/get-tender-summary-list (stages, bids, financial evaluation with ranks and quoted
                           values, AOC). One record per tender, record id = the portal's tender id (e.g. 2026_WBSRD_149621_1). The raw
                           JSON goes to the bucket (gepnic2/<year>/<tender id>__<time>.json.gz). The stage is part of the key, so a
                           tender that moves to a later stage is fetched again by the next plan and its record is replaced; the
                           raw answers of the earlier stage stay in the bucket (details.pages_history holds their keys).
                           `details` holds the portal's answer and the classic names beside it (gepnic2_map.py).

Facts from the probe of 2026-12-16 (pmgsytenders.gov.in, through an Indian proxy; the portal answers 403 to foreign addresses):
  - No login. getToken opens the session (cookie). Page size 50 at most ("Your search criteria is not valid" above it).
  - workItemId (an encrypted id) is the same in every session; detail calls need no captcha.
  - pmgsytenders.gov.in serves every state: the 32 state hosts (pmgsytenders<state>.gov.in / .nic.in) redirect to it, and a search
    returns all states whatever the portalCode header says.
  - Counts per stage on 2026-12-16: To Be Opened 50,121; Technical Bid Opening 12,023; Technical Evaluation 43,932; Financial Bid
    Opening 58,184; Financial Evaluation 11,612; AOC 27,807; Retender 5,694; Cancelled 17,707; Concluded 0.

Documents (env GEPNIC2_DOCS=1 in the project's pool entry; off by default): the files that the summary answer gives a code for
(evaluation summaries, comparative chart, AOC, corrigendum). Each file costs one captcha and two requests: Api.download.

    PORTAL=pmgsytenders.gov.in python gepnic2.py [--max-items N]          # pool task (pool_task.py crawl, or ng for an "ng" portal)
    PORTAL=pmgsytenders.gov.in python gepnic2.py --local [STATUS FROM TO]  # one search page and its first tender, no hub
"""
import argparse
import datetime
import gzip
import json
import os
import re
import signal
import sys
import time
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import requests  # noqa: E402

USER_AGENT = "Mozilla/5.0 (X11; Linux x86_64; rv:128.0) Gecko/20100101 Firefox/128.0"
PAGE = 50                     # the API's largest page
PAGES_PER_CAPTCHA = 5         # the portal shows five pages per captcha; page 6 answers 400 "Limit reached" (seen 2026-12-25)
SPLIT_AT = 3000               # a search above this is split by date (60 pages at most per window item)
CAPTCHA_TRIES = 10
# "To Be Opened Tenders" are open for bids: left out by default (owner's decision of 2026-11-13: do not fetch open tenders).
STATUSES = ["Technical Bid Opening", "Technical Evaluation", "Financial Bid Opening", "Financial Evaluation", "AOC", "Retender",
            "Cancelled", "Concluded"]
FIRST_DAY = "2000-01-01"          # 2010-01-01 missed 2 of 27,807 AOC tenders (2026-12-16)
SEARCH_FIELDS = ["tenderId", "tenderRefNo", "keyword", "formOfContractValue", "tenderTypeValue", "tenderCategoryValue",
                 "productCategoryValue", "secretariatValue", "organisationValue", "departmentValue", "divisionValue", "subDivisionValue",
                 "branchValue", "blockValue", "fromDate", "toDate"]
# Parts of the detail answer that are the same for every tender (payment banks, fee table headers): not kept in the record.
BOILERPLATE = ("onlineBankers", "offlinePayments", "feeHeaderDetails", "docDownBlock", "showAlertMsg")
DOCS = os.environ.get("GEPNIC2_DOCS") == "1"
stop = False


def on_signal(*_):
    global stop
    stop = True


def slug(name):
    s = re.sub(r"\.(gov|nic|co)\.in", "", name.lower())
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")


def registry():
    return {p["portal"]: p for p in json.load(open(os.path.join(HERE, "data", "gepnic_portals.json")))["portals"]}


def portal_entry(name):
    p = registry().get(name)
    if p is None or not (p.get("ui") == "gepnic2" or p.get("ng")):
        why = (p or {}).get("ng_skip") or (f"same tenders as {p['ng_same_as']}" if (p or {}).get("ng_same_as") else "")
        raise SystemExit(f"gepnic2: {name!r} is not collected from the new front end" + (f": {why}" if why else ""))
    return p


def project_of(entry):
    """The hub project of a portal's GePNIC 2.0 tenders. An "ng" portal has classic records in gepnic-<slug> (eprocure-tenders for
    eprocure.gov.in) under the same record ids, so it gets its own project."""
    return f"gepnic-{slug(entry['portal'])}" + ("" if entry.get("ui") == "gepnic2" else "-ng")


def ng_portals():
    """The "ng" portals, fewest tenders first: a problem shows on a small portal, and most portals finish early."""
    return sorted((p for p in registry().values() if p.get("ng")), key=lambda p: (p.get("ng_since_2026_10_20") or 0, p["portal"]))


# ---- answers -> data (pure, tested on saved answers in tests/fixtures/gepnic2)

def num(s):
    """'2,00,77,000' or '20,067,801.66' -> float; anything else -> None."""
    if s is None:
        return None
    try:
        return float(str(s).replace(",", "").strip())
    except ValueError:
        return None


def window_key(status, frm, to):
    return f"w|{status}|{frm}|{to}"


def split_window(status, frm, to):
    """Two halves of a date window, or None when it is one day (cannot be split)."""
    a, b = datetime.date.fromisoformat(frm), datetime.date.fromisoformat(to)
    if b <= a:
        return None
    mid = a + (b - a) // 2
    return [window_key(status, frm, mid.isoformat()), window_key(status, (mid + datetime.timedelta(days=1)).isoformat(), to)]


def tender_items(rows, status, frm, to):
    """Rows of a Tender Status search -> queue items, one per tender."""
    out = {}
    for r in rows or []:
        wid, tid = r.get("id"), r.get("tenderId")
        if not wid or not tid:
            continue
        stage = r.get("tenderStage") or status
        out[wid] = {"key": f"t|{wid}|{stage}", "payload": {**r, "searched_status": status, "window": [frm, to]}}
    return list(out.values())


def trim(info):
    """The detail answer without the parts that are the same for every tender."""
    other = {k: v for k, v in (info.get("tenderOtherInfo") or {}).items() if k not in BOILERPLATE}
    return {**info, "tenderOtherInfo": other}


def facts(info, summary):
    """Flat fields for one tender from the detail and summary answers."""
    td = info.get("tenderDetails") or {}
    other = info.get("tenderOtherInfo") or {}
    basic = other.get("tenderBasicDetails") or {}
    work = other.get("tenderWorkItemDetails") or {}
    dates = other.get("tenderCriticalDates") or {}
    auth = other.get("tenderInvitingAuthority") or {}
    s = (summary or {}).get("tenderSummaryOtherDetails") or {}
    bids = s.get("bidsList") or []
    fin = s.get("finEvalBidsList") or []
    aoc = s.get("aocDetails") or {}
    aoc_bids = s.get("aocBidsList") or []
    l1 = next((b for b in fin if (b.get("bidRank") or "").strip().upper() in ("L1", "1")), None)      # some portals send "1"
    return {
        "tender_id": td.get("tenderId"), "reference_no": td.get("tenderRefNo"), "title": td.get("tenderTitle"),
        "work_description": work.get("workDescription"), "org_chain": td.get("orgChain"), "stage": td.get("tenderStage"),
        "status": td.get("tenderStatus"), "tender_type": basic.get("tenderType"), "category": basic.get("tenderCategory"),
        "form_of_contract": td.get("formOfContract") or basic.get("formOfContract"), "product_category": work.get("productCategory"),
        "tender_value": num(work.get("tenderValue")), "period_of_work_days": num(work.get("periodOfWork")),
        "location": work.get("location"), "pincode": work.get("pincode"),
        "inviting_officer": auth.get("invitingOfficer"), "inviting_officer_address": auth.get("invitingOfficerAddress"),
        "published": dates.get("publishDate") or basic.get("publishDate"), "bid_submission_end": dates.get("bidSubEndDate"),
        "bid_opening": dates.get("bidOpeningDate"), "financial_bid_opening": dates.get("finBidOpeningDate"),
        "n_bids": len(bids), "bidders": [b.get("bidderName") for b in bids if b.get("bidderName")],
        "l1_bidder": l1.get("tendererName") if l1 else None, "l1_value": num(l1.get("evaluatorValue")) if l1 else None,
        "awarded_to": [b.get("tendererName") for b in aoc_bids if b.get("tendererName")],
        "contract_value": num(aoc.get("contractValue")), "contract_date": aoc.get("contractDate"),
        "completion_period_days": aoc.get("completionPeriod"), "cancellation": s.get("tenderCancellationMsg"),
    }


# ---- the portal

class Api:
    """One API session on a GePNIC 2.0 portal, at most one request per `gap` seconds, with the hub's request metrics."""

    def __init__(self, entry, hub=None, gap=2.0):
        u = urllib.parse.urlsplit(entry["app_url"])
        self.origin = f"{u.scheme}://{u.netloc}"
        self.base = self.origin + "/nggepnic_home_service"
        self.hub, self.gap, self.last = hub, gap, 0.0
        self.fresh()

    def fresh(self):
        self.s = requests.Session()
        self.s.headers.update({"User-Agent": USER_AGENT, "Referer": self.origin + "/", "Origin": self.origin,
                               "Accept": "application/json, text/plain, */*"})
        r = self.call("GET", "/home/getToken")
        if "Server is up" not in r.text:
            raise RuntimeError(f"getToken: {r.text[:100]!r}")

    def metric(self, name, n=1):
        if self.hub:
            self.hub.metric(name, n)

    def call(self, method, path, body=None, ok=(200,)):
        wait = self.last + self.gap - time.time()
        if wait > 0:
            time.sleep(wait)
        t = time.time()
        try:
            r = self.s.request(method, self.base + path, json=body, timeout=90)
        except requests.RequestException:
            self.last = time.time()
            self.metric("http_error")
            if self.hub:
                self.hub.error()
            raise
        self.last = time.time()
        self.metric("n_http")
        self.metric("t_http_s", self.last - t)
        if r.status_code not in ok:
            self.metric(f"http_{r.status_code}")
            if r.status_code in (403, 429, 503) and self.hub:
                self.hub.block()
            if r.status_code not in (400,):
                r.raise_for_status()
        return r

    def post(self, path, body):
        r = self.call("POST", path, body)
        if r.status_code != 200:
            raise RuntimeError(f"{path}: HTTP {r.status_code} {r.text[:150]}")
        return r.json()

    def search(self, status, frm, to, offset=0, first=True):
        """One page of a Tender Status search. first=True solves a captcha and returns the count; the next pages reuse the search,
        PAGES_PER_CAPTCHA in all."""
        body = {k: None for k in SEARCH_FIELDS}
        body.update(tenderStatusValue=status, fromDate=frm, toDate=to, isCountRequest=first, limit=PAGE, offset=offset)
        if not first:
            return self.post("/rightmenu/tender-status-list", body)
        r = self.solved("/rightmenu/tender-status-list", body)
        if r.status_code != 200:
            raise RuntimeError(f"tender-status-list: HTTP {r.status_code} {r.text[:150]}")
        return r.json()

    def solved(self, path, body, ok=(200,)):
        """POST a body that needs a captcha: a new image after each refused answer."""
        if os.path.join(HERE, "captcha") not in sys.path:
            sys.path.append(os.path.join(HERE, "captcha"))
        import captcha_solver
        for _ in range(CAPTCHA_TRIES):
            sol = captcha_solver.solve_captcha(self.call("GET", "/captcha/generate").content)
            if not sol:
                self.metric("captcha_unread")
                continue
            r = self.call("POST", path, {**body, "captcha": sol[0]}, ok)
            if r.status_code == 400 and "CAPTCHA" in r.text.upper():
                self.metric("captcha_bad")
                continue
            if r.status_code == 200:
                self.metric("captcha_ok")
            return r
        raise RuntimeError(f"captcha not solved in {CAPTCHA_TRIES} tries")

    def download(self, wid, doc):
        """(bytes, "") of one file of a tender's summary, or (None, why) when the portal refuses it. The page's own route: the captcha
        dialog posts to /download/document/validate, then the browser opens /download/document in the same session."""
        r = self.solved("/download/document/validate", {"downloadId": doc.get("download_id") or wid, "docCode": doc["doc_code"], "fileName": doc["name"], "packetType": ""},
                        ok=(200, 500))
        if r.status_code != 200:
            return None, f"HTTP {r.status_code} {r.text[:150]}"
        r = self.call("GET", "/download/document", ok=(200, 404, 500))
        if r.status_code != 200 or not r.content:
            return None, f"HTTP {r.status_code}, {len(r.content)} bytes"
        return r.content, ""

    def tender(self, wid):
        info = self.post("/home/tender-info-details", {"workItemId": wid})
        if (info.get("tenderDetails") or {}).get("id") != wid:
            raise RuntimeError("tender-info-details answered for another tender (session expired?)")
        summary = self.post("/home/get-tender-summary-list", {"workItemId": wid})
        return info, summary


# ---- the two item kinds

def run_window(hub, api, item, seed, project):
    """One search: split it, or read every page and queue its tenders. Returns the number of tenders queued (new)."""
    _, status, frm, to = item["key"].split("|")
    first = api.search(status, frm, to)
    rows = list(first.get("tenderDetailsDto") or [])
    count = int(first.get("tendersCount") or 0)
    if rows and not count:
        raise RuntimeError(f"the portal listed {len(rows)} tenders without a total")
    if count > SPLIT_AT:
        halves = split_window(status, frm, to)
        if halves:
            seed(project, [{"key": k, "payload": {}} for k in halves])
            hub.metric("windows_split")
            return 0
        hub.note(f"{status} {frm}: {count} tenders on one day; reading all of them")
    offset = PAGE
    while offset < count and not stop:
        new_captcha = offset // PAGE % PAGES_PER_CAPTCHA == 0
        rows += api.search(status, frm, to, offset, first=new_captcha).get("tenderDetailsDto") or []
        offset += PAGE
    if stop:
        raise RuntimeError("stopped by signal")
    items = tender_items(rows, status, frm, to)
    no_id = sum(1 for r in rows if not r.get("id") or not r.get("tenderId"))
    if no_id:                                     # tender_items cannot queue these
        hub.metric("rows_without_id", no_id)
        hub.note(f"{status} {frm}..{to}: {no_id} of {len(rows)} rows have no tender id")
    added = seed(project, items)["added"] if items else 0
    hub.metric("window_tenders", len(rows))
    hub.metric("tenders_queued", added)
    if len(rows) < count * 0.98 - 5:              # tenders move between stages while the pages are read; more than that is a broken list
        raise RuntimeError(f"the portal listed {len(rows)} of {count}")
    if len(rows) < count:
        hub.note(f"{status} {frm}..{to}: the portal listed {len(rows)} of {count}")
    return added


def record_data(portal, wid, row, info, summary, now):
    """The hub record of one tender. `details` and `list` hold the portal's own names and the classic ones side by side."""
    import gepnic2_map
    details = {**trim(info), **gepnic2_map.classic_details(info, summary, row)}
    return {"portal": portal, "source": "nggepnic_home_service", "org_name": details["fields"]["org_name"], "work_item_id": wid,
            "list": gepnic2_map.list_row(row), "facts": facts(info, summary), "details": details, "summary": summary, "fetched_at": now}


def run_tender(hub, api, item, store=True, docs=None):
    _, wid, _stage = item["key"].split("|", 2)
    row = item.get("payload") or {}
    info, summary = api.tender(wid)
    now = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    data = record_data(getattr(hub, "portal", None), wid, row, info, summary, now)
    f = data["facts"]
    tid = f["tender_id"] or row.get("tenderId")
    if not tid:
        raise RuntimeError("the answer has no tender id")
    stem = f"gepnic2/{tid[:4]}/{tid}__{now}"
    if DOCS if docs is None else docs:
        fetch_documents(hub, api, wid, data["details"]["documents"], stem, store)
    if store:
        raw = gzip.compress(json.dumps({"tender-info-details": info, "get-tender-summary-list": summary}).encode())
        # the hub keeps the pages_key of the record it replaces in details.pages_history
        data["raw_key"] = data["details"]["pages_key"] = hub.upload_many([(f"{stem}.json.gz", raw, "application/gzip")])[0]["key"]
    hub.record(tid, data)
    hub.metric("n_tenders")
    if f["contract_value"] is not None:
        hub.metric("n_awards")
    return data


def fetch_documents(hub, api, wid, entries, stem, store=True):
    """Download the tender's files with a code and set each entry's status: stored, refused (the portal has no file) or failed."""
    import documents
    for n, e in enumerate(entries, 1):
        if stop:
            raise RuntimeError("stopped by signal")
        try:
            body, why = api.download(wid, e)
        except requests.RequestException as x:
            body, why = None, f"{type(x).__name__}"
            e["status"] = "failed"
        if body is None:
            e.update(status="failed" if e["status"] == "failed" else "refused", reason=why[:200])
            hub.metric("doc_" + e["status"])
            continue
        v = documents.verify_download(e, body)
        if not v["ok"]:
            e.update(status="refused", reason=v["reason"])
            hub.metric("doc_refused")
            continue
        e.update(status="stored", content_type=v["content_type"], bytes=v["bytes"], sha256=v["sha256"], size_ok=v["size_ok"])
        if store:
            e["key"] = hub.upload_many([(f"{stem}/{n:02d}_{documents.safe_part(v['filename'])}", body, "application/octet-stream")])[0]["key"]
        hub.metric("doc_stored")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--job-index", type=int, default=int(os.environ.get("SCRAPE_JOB_INDEX", 0)))
    ap.add_argument("--total-jobs", type=int, default=int(os.environ.get("SCRAPE_TOTAL_JOBS", 1)))
    ap.add_argument("--max-hours", type=float, default=float(os.environ.get("SCRAPE_MAX_HOURS", 1)))
    ap.add_argument("--max-items", type=int, default=0)
    a = ap.parse_args()
    name = os.environ.get("PORTAL", "")
    entry = portal_entry(name)
    project = project_of(entry)
    if os.environ.get("SCRAPE_POOL_PROJECT") not in (None, "", project):       # never write into the classic project of the portal
        raise SystemExit(f"gepnic2: {name} is stored in {project}, not in {os.environ['SCRAPE_POOL_PROJECT']}")
    from scrape_hub_client import HubClient, seed_queue
    deadline = time.time() + a.max_hours * 3600 - 300
    hub = HubClient(project, a.job_index, a.total_jobs, note=f"gepnic2 {name}")
    hub.portal = name
    signal.signal(signal.SIGINT, on_signal)
    signal.signal(signal.SIGTERM, on_signal)
    done = 0
    try:
        api = Api(entry, hub, max(1.0, hub.settings.get("delay_ms", 2000) / 1000))
        while time.time() < deadline and not stop and not (a.max_items and done >= a.max_items):
            if hub.settings.get("paused"):
                time.sleep(30)
                continue
            items = hub.claim(1, steal=True, retry_failed=True)
            if not items:
                if hub.settings.get("paused"):       # a paused project hands out nothing: the queue is not empty
                    continue
                break
            item = items[0]
            try:
                if item["key"].startswith("w|"):
                    hub.complete([item["key"]], "done", fetched=run_window(hub, api, item, seed_queue, project))
                else:
                    run_tender(hub, api, item)
                    hub.complete([item["key"]], "done", fetched=1)
            except Exception as e:      # one bad item must not stop the run; open a new session for the next one
                hub.failure("gepnic2-item", item["key"], f"{type(e).__name__}: {e}"[:200])
                hub.complete([item["key"]], "failed", error=f"{type(e).__name__}: {e}"[:200])
                try:
                    api.fresh()
                except Exception:
                    pass
            done += 1
        hub.close("finished" if not stop else "failed", f"{done} items" + ("" if not stop else ", stopped by signal"))
    except BaseException as e:
        hub.close("failed", f"{type(e).__name__}: {e}"[:200])
        raise


class LocalHub:
    """Stand-in for --local: prints what would be sent."""
    portal = None
    def metric(self, *a): pass
    def error(self, *a): pass
    def block(self, *a): pass
    def note(self, t): print("note:", t)
    def record(self, rid, data): print("record", rid, json.dumps(data["facts"], ensure_ascii=False, indent=1))


def local(args):
    name = os.environ.get("PORTAL", "pmgsytenders.gov.in")
    status, frm, to = (args + ["AOC", "2025-01-01", "2025-01-31"][len(args):])[:3]
    api = Api(portal_entry(name), None, 2.0)
    first = api.search(status, frm, to)
    rows = first.get("tenderDetailsDto") or []
    print(f"{name}: {status} {frm}..{to}: {first.get('tendersCount')} tenders; first page {len(rows)} rows")
    items = tender_items(rows, status, frm, to)
    if items:
        hub = LocalHub()
        hub.portal = name
        run_tender(hub, api, items[0], store=False)


if __name__ == "__main__":
    if sys.argv[1:2] == ["--local"]:
        sys.exit(local(sys.argv[2:]))
    sys.exit(main())
