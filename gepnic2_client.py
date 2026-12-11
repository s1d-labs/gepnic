"""GePNIC 2.x JSON API client (the nggepnic_home_service surface).

Discovered & benchmarked in Prompt 03 (docs/gepnic_2x/BENCHMARKS.md):
  GET  /home/getToken                     -> "Server is up" + JSESSIONID (session bootstrap)
  GET  /captcha/generate?cd=<millis>      -> PNG 124x30, session-bound, single-use per list call
  POST /home/tender-status-search-criteria {} -> 47-key search DTO
  POST /rightmenu/tender-status-list      -> {tenderDetailsDto, tendersCount}; limit MUST be "10"
  POST /home/tender-info-details          {workItemId} -> full detail JSON (no captcha)
  POST /home/get-tender-summary-list      {workItemId} -> bids + financial eval (no captcha)
  POST /home/get-aoc-summary              {workItemId} -> contract/winner facts (no captcha)
  POST /download/document/validate        {downloadId:workItemId, docCode, fileName, packetType, captcha}
  GET  /download/document                 -> file bytes (same session, right after validate)

Captcha solving reuses the legacy CNN in captcha/ (verified exact on 2.x captchas,
~40-60% first-try; callers retry with a fresh captcha). Transport: curl_cffi with
Chrome impersonation when available, plain requests otherwise (latency-equal in
benchmarks; the server, not the stack, is the bottleneck).
"""
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "captcha"))

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36")

STATUSES = ["To Be Opened Tenders", "Technical Bid Opening", "Technical Evaluation",
            "Financial Bid Opening", "Financial Evaluation", "AOC", "Retender",
            "Cancelled", "Concluded"]


class ApiError(RuntimeError):
    def __init__(self, status, body, path=""):
        super().__init__(f"{path} -> HTTP {status}: {body[:300]}")
        self.status, self.body, self.path = status, body, path


def _session():
    try:
        from curl_cffi import requests as creq
        return creq.Session(impersonate="chrome")
    except ImportError:
        import requests
        return requests.Session()


class GePNIC2Client:
    """One portal host. `portal` may be a bare host ("wbtenders.gov.in"),
    a registry portal string with path ("eprocure.gov.in/epublish"), or a URL."""

    def __init__(self, portal, session=None):
        p = portal.strip()
        for scheme in ("https://", "http://"):
            if p.startswith(scheme):
                p = p[len(scheme):]
                break
        self.host = p.split("/")[0]
        self.base = f"https://{self.host}/nggepnic_home_service"
        self.session = session or _session()
        self.session.headers.update({
            "User-Agent": UA, "Referer": f"https://{self.host}/",
            "Accept": "application/json, text/plain, */*", "Content-Type": "application/json"})

    # -- low level ---------------------------------------------------------
    def _request(self, method, path, json_body=None, tries=3):
        url = self.base + path
        last = None
        for attempt in range(tries):
            try:
                r = self.session.request(method, url, json=json_body, timeout=30)
            except Exception as e:  # network blip: back off and retry
                last = e
                time.sleep(0.5 * (2 ** attempt))
                continue
            if r.status_code >= 500 and attempt < tries - 1:
                time.sleep(0.5 * (2 ** attempt))
                continue
            return r
        raise ApiError(0, str(last), path)

    def _post(self, path, payload):
        r = self._request("POST", path, json_body=payload)
        if r.status_code != 200:
            raise ApiError(r.status_code, r.text, path)
        return r.json()

    def _solve_captcha(self):
        """Fresh captcha + legacy CNN. Returns (text, confidence) or (None, 0)."""
        import captcha_solver  # lazy: needs torch (scrape.json setup installs it)
        r = self.session.get(self.base + f"/captcha/generate?cd={int(time.time() * 1000)}", timeout=30)
        if r.status_code != 200 or not r.content:
            return None, 0.0
        sol = captcha_solver.solve_captcha(r.content)
        return sol if sol else (None, 0.0)

    def _post_with_captcha(self, path, payload, tries=8):
        """POST that needs a fresh single-use captcha; retries on captcha rejection only."""
        p = dict(payload)
        last_body = ""
        for _ in range(tries):
            text, _conf = self._solve_captcha()
            if not text:
                continue
            p["captcha"] = text
            r = self.session.post(self.base + path, json=p, timeout=30)
            last_body = r.text
            if r.status_code == 200:
                return r.json()
            if "captcha" not in r.text.lower() and "session" not in r.text.lower():
                raise ApiError(r.status_code, r.text, path)
            time.sleep(0.6)
        raise ApiError(400, f"captcha loop exhausted: {last_body[:300]}", path)

    # -- endpoints ---------------------------------------------------------
    def get_token(self):
        r = self._request("GET", "/home/getToken")
        if r.status_code != 200 or "Server is up" not in r.text:
            raise ApiError(r.status_code, r.text, "/home/getToken")
        return True

    def bootstrap(self):
        return self.get_token()

    def criteria(self):
        return self._post("/home/tender-status-search-criteria", {})

    def tender_status_list(self, status=None, org=None, from_date=None, to_date=None,
                           tender_id=None, ref_no=None, keyword=None,
                           is_count=True, limit="10", offset=0, extra=None, tries=8):
        payload = {"tenderId": tender_id, "tenderRefNo": ref_no,
                   "tenderStatusValue": status, "keyword": keyword,
                   "formOfContractValue": None, "tenderTypeValue": None,
                   "tenderCategoryValue": None, "productCategoryValue": None,
                   "secretariatValue": None, "organisationValue": None,
                   "departmentValue": None, "divisionValue": None,
                   "subDivisionValue": None, "branchValue": None, "blockValue": None,
                   "fromDate": from_date, "toDate": to_date,
                   "isCountRequest": is_count, "limit": str(limit), "offset": offset,
                   "captcha": None}
        if org:  # org: {"organisationValue": id, "departmentValue": id, ...}
            payload.update(org)
        if extra:
            payload.update(extra)
        return self._post_with_captcha("/rightmenu/tender-status-list", payload, tries=tries)

    def closing_list(self, closing_type="Bid Submission Closing", closing_on="Closing within 7 days",
                     is_count=True, limit="10", offset=0, tries=8):
        return self._post_with_captcha("/activesearch/tender-auction-by-closing-list",
                                       {"limit": str(limit), "offset": offset,
                                        "isCountRequest": is_count,
                                        "closingTypeValue": closing_type,
                                        "closingOnValue": closing_on}, tries=tries)

    def active_corrigendum_list(self, tender_title=None, tender_id=None, offset=0, limit="10", tries=8):
        return self._post_with_captcha("/activesearch/active-corrigendum-list",
                                       {"tenderId": tender_id, "tenderTitle": tender_title,
                                        "isCountRequest": True, "limit": str(limit), "offset": offset},
                                       tries=tries)

    def org_list_active(self):
        return self._post("/activesearch/get-org-list-active", {"id": ""})

    def tender_info_details(self, work_item_id):
        return self._post("/home/tender-info-details", {"workItemId": work_item_id})

    def tender_info_details_view_more(self, work_item_id):
        return self._post("/home/tender-info-details-view-more", {"workItemId": work_item_id})

    def tender_summary_list(self, work_item_id):
        return self._post("/home/get-tender-summary-list", {"workItemId": work_item_id})

    def aoc_summary(self, work_item_id):
        return self._post("/home/get-aoc-summary", {"workItemId": work_item_id})

    def corrigendum_details(self, work_item_id, is_count=True, limit="10", offset=0):
        return self._post("/activesearch/active-corrigendum-details",
                          {"workItemId": work_item_id, "isCountRequest": is_count,
                           "limit": str(limit), "offset": offset})

    def corrigendum_view(self, corr_id, corr_type):
        return self._post("/home/corrigendum-view-details",
                          {"encryptedValue": corr_id, "stringValue": corr_type})

    # -- documents -----------------------------------------------------------
    def download_document(self, work_item_id, doc, tries=8):
        """Validate-then-GET download (BENCHMARKS §7). Returns raw bytes."""
        payload = {"downloadId": work_item_id, "docCode": doc.get("docCode") or "",
                   "fileName": doc.get("documentName") or doc.get("name") or "",
                   "packetType": ""}
        for _ in range(tries):
            text, _conf = self._solve_captcha()
            if not text:
                continue
            p = dict(payload, captcha=text)
            r = self.session.post(self.base + "/download/document/validate", json=p, timeout=30)
            if r.status_code == 200 and "success" in r.text:
                g = self.session.get(self.base + "/download/document", timeout=90)
                if g.status_code == 200 and g.content:
                    return g.content
                raise ApiError(g.status_code, g.text[:300], "/download/document")
            if "captcha" not in r.text.lower():
                raise ApiError(r.status_code, r.text, "/download/document/validate")
            time.sleep(0.6)
        raise ApiError(400, "captcha loop exhausted (download validate)", "/download/document/validate")
