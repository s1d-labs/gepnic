"""The new GePNIC front end (version 1.09.24, seen on every portal that answered on 2026-12-10).

The public pages are a web app over a JSON service at https://<portal>/nggepnic_home_service/. The calls below are the ones the
app's own pages make, with the same headers (the service answers HTTP 500 without the portal's address as Referer).

  GET  home/getToken                                session cookie (JSESSIONID)
  GET  captcha/generate?cd=<ms>                     a captcha image (PNG, 6 characters), tied to the session
  POST rightmenu/tenders-organisation-list          organisations with active tenders: actualOrgId, orgName, orgCount   (captcha)
  POST rightmenu/tender-list-by-organisation        one organisation's active tenders (encryptedValue = actualOrgId)     (captcha)
  POST home/tender-info-details                     one tender (workItemId = the list row's id)                         (no captcha)
  POST home/tender-info-details-view-more           its qualification details                                           (no captcha)

Each list call needs a captcha. The lab may solve a captcha (decision of 2026-10, docs/22 of the team docs); this module reads it
with the family's model (captcha/captcha_solver.py, the one the status crawl uses) and tries again with a new image when the
service answers "Invalid CAPTCHA". It never passes a login, an OTP or a bot check.
"""
import gzip
import json
import os
import sys
import time

import requests

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import portal  # noqa: E402

USER_AGENT = "Mozilla/5.0 (X11; Linux x86_64; rv:128.0) Gecko/20100101 Firefox/128.0"
TRIES = 5                     # captcha tries per list call; the model passed 13 of 17 first tries on uktenders (2026-12-10)
PAGE = 50                     # rows per list call: the service refuses 100 ("Your search criteria is not valid"); the app sends 10


class CaptchaFailed(RuntimeError):
    pass


def model_solver(png):
    """The family's captcha model: PNG bytes -> 6 characters."""
    sys.path.insert(0, os.path.join(HERE, "captcha"))
    import captcha_solver       # noqa: E402  (torch loads only when a list is read)
    out = captcha_solver.solve_captcha(png)
    return out[0] if out else ""


class Ng:
    """One session on the new front end, at most one request per `gap` seconds, with the hub's request metrics."""

    def __init__(self, hub=None, gap=2.0, solve=model_solver, session=None):
        self.hub, self.gap, self.solve, self.last = hub, gap, solve, 0.0
        self.base = portal.ORIGIN + "/nggepnic_home_service/"
        self.s = session or requests.Session()
        self.s.headers.update({"User-Agent": USER_AGENT, "Accept-Language": "en-US,en;q=0.5", "Referer": portal.ORIGIN + "/"})
        self.fresh()

    def metric(self, name, n=1):
        if self.hub:
            self.hub.metric(name, n)

    def fresh(self):
        self.s.cookies.clear()
        self._send("GET", "home/getToken")

    def _send(self, method, path, body=None):
        wait = self.last + self.gap - time.time()
        if wait > 0:
            time.sleep(wait)
        t = time.time()
        try:
            r = self.s.request(method, self.base + path, json=body, timeout=90, verify=portal.VERIFY)
        finally:
            self.last = time.time()
        self.metric("n_http")
        self.metric("t_http_s", self.last - t)
        if r.status_code in (403, 429, 503):
            self.metric(f"http_{r.status_code}")
            if self.hub:
                self.hub.block()
            r.raise_for_status()
        return r

    def call(self, path, body):
        """A call without a captcha: the JSON answer."""
        r = self._send("POST", path, body)
        r.raise_for_status()
        return r.json()

    def call_with_captcha(self, path, body):
        """A list call: solve the session's captcha, send it, and try a new image when the answer is 'Invalid CAPTCHA'."""
        for _ in range(TRIES):
            png = self._send("GET", f"captcha/generate?cd={int(time.time() * 1000)}").content
            self.metric("captcha_seen")
            r = self._send("POST", path, {**body, "captcha": self.solve(png)})
            if r.status_code == 200:
                self.metric("captcha_solved")
                return r.json()
            if r.status_code == 400 and "captcha" in r.text.lower():
                self.metric("captcha_wrong")
                continue
            raise RuntimeError(f"{path}: HTTP {r.status_code}: {r.text[:200]}")
        raise CaptchaFailed(f"{path}: {TRIES} captcha answers refused")

    # ---- the three things the open-tender task reads

    def organisations(self):
        """[{"org", "count", "org_id"}] for every organisation with active tenders."""
        out, offset = [], 0
        while True:
            d = self.call_with_captcha("rightmenu/tenders-organisation-list", list_body(offset, True, ""))
            rows = d.get("tenderOrganisationDTO") or []
            out += [{"org": o.get("orgName", ""), "count": int(o.get("orgCount") or 0), "org_id": o["actualOrgId"]} for o in rows]
            offset += len(rows)
            if rows and not d.get("tendersCount"):
                raise RuntimeError(f"the portal listed {len(rows)} organisations without a total")
            if not rows or offset >= int(d.get("tendersCount") or 0):
                return out

    def org_tenders(self, org, count):
        """One organisation's active tenders, in the row shape of open_tenders.tender_rows (work_item_id in place of view_link)."""
        out, offset = [], 0
        while offset < max(count, 1):
            rows = self.call_with_captcha("rightmenu/tender-list-by-organisation", list_body(offset, False, org))
            if not isinstance(rows, list) or not rows:
                break
            out += [row(t) for t in rows]
            offset += len(rows)
        return out

    def tender(self, work_item_id):
        """(details, view_more): the two JSON answers of a tender's page."""
        body = {"workItemId": work_item_id}
        return self.call("home/tender-info-details", body), self.call("home/tender-info-details-view-more", body)


def list_body(offset, count_request, org):
    return {"limit": str(PAGE), "offset": offset, "isCountRequest": count_request, "tenderCategoryId": None, "productCategoryId": None,
            "tenderExpire": None, "encryptedValue": org}


def row(t):
    return {"tender_id": t.get("tenderId", ""), "title": (t.get("tenderTitle") or "").strip(), "reference_no": t.get("tenderRefNo", ""),
            "published": t.get("publishDate", ""), "closing": t.get("closingDate", ""), "opening": t.get("openingDate", ""),
            "org_chain": t.get("orgChain", ""), "work_item_id": t.get("id", "")}


def fields(details):
    """The tender's fields under the names of parsing.parse_tender (values as the portal shows them; "NA" and empty left out)."""
    t, o = details.get("tenderDetails") or {}, details.get("tenderOtherInfo") or {}
    b, w, c, f, e = (o.get(k) or {} for k in ("tenderBasicDetails", "tenderWorkItemDetails", "tenderCriticalDates", "tenderFeeDetails", "emdfeeDetails"))
    out = {
        "tender_id": t.get("tenderId"), "tender_ref_no": t.get("tenderRefNo"), "tender_title": t.get("tenderTitle"),
        "tender_type": b.get("tenderType"), "tender_category": b.get("tenderCategory"), "form_of_contract": b.get("formOfContract"),
        "work_description": w.get("workDescription"), "tender_value": w.get("tenderValue"), "product_category": w.get("productCategory"),
        "bid_validity_days": w.get("bidValidity"), "location": w.get("location"), "pincode": w.get("pincode"),
        "bid_opening_place": w.get("bidOpeningPlace"),
        "published_date": c.get("publishDate"), "bid_download_start_date": c.get("docSaleStartDate"), "bid_download_end_date": c.get("docSaleEndDate"),
        "clarification_start_date": c.get("clarificationStartDate"), "clarification_end_date": c.get("clarificationEndDate"),
        "bid_submission_start_date": c.get("bidSubStartDate"), "bid_submission_end_date": c.get("bidSubEndDate"),
        "bid_opening_date": c.get("bidOpeningDate"), "pre_bid_meeting_date": c.get("preBidMeetingDate"),
        "tender_fee": f.get("tenderFee"), "tender_fee_exemption_allowed": f.get("exemptionAllowed"),
        "emd_amount": e.get("emdAmount"), "emd_fee_type": e.get("emdFeeType"), "emd_percentage": e.get("emdPercentage"),
        "emd_exemption_allowed": e.get("emdExemptionAllowed"), "emd_payable_to": e.get("emdPayableTo"), "emd_payable_at": e.get("emdPayableAt"),
        "tender_stage": t.get("tenderStage"), "tender_status": t.get("tenderStatus"),
    }
    return {k: str(v).strip() for k, v in out.items() if v not in (None, "", "NA")}


def documents(details):
    """The NIT and work-item documents a tender lists. Their download needs a captcha too; this module does not fetch them yet."""
    o = details.get("tenderOtherInfo") or {}
    out = []
    for kind, key in (("nit", "nitDocuments"), ("work_item", "workItemDocuments")):
        for d in o.get(key) or []:
            kb = d.get("docSize")
            out.append({"name": d.get("documentName", ""), "kind": kind, "type": d.get("documentType") or d.get("description", ""),
                        "description": d.get("description", ""), "declared_bytes": int(float(kb) * 1024) if kb not in (None, "") else None,
                        "status": "not_fetched"})
    return out


def bundle(details, view_more):
    """The raw answers, kept as they came (gzip JSON): a parser fix reads them again without a new request."""
    return gzip.compress(json.dumps({"tender-info-details": details, "tender-info-details-view-more": view_more}, ensure_ascii=False).encode())
