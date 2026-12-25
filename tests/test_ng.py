"""The new GePNIC front end (ng.py): captcha retries, list paging, and the tender record, offline.
The fixture is one live answer set from uktenders.gov.in (2026-12-10): 3 organisations, one organisation's 2 tenders, one tender's details."""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest  # noqa: E402

import ng  # noqa: E402
import open_tenders as ot  # noqa: E402
from test_open import FakeHub, as_uktenders  # noqa: E402,F401  (as_uktenders: autouse fixture)

SAMPLE = json.load(open(os.path.join(os.path.dirname(__file__), "fixtures", "open", "uk_ng_2026-12-10.json")))
BAD = (400, {"error-details": {"captcha": "Invalid CAPTCHA"}, "error": "VALIDATION FAILED"})


class Resp:
    def __init__(self, status, body):
        self.status_code, self._body = status, body
        self.content = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.text = self.content.decode("latin-1")

    def json(self):
        return self._body

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


class Session:
    """Answers the service's calls from a script: path -> list of (status, body), in order."""
    def __init__(self, script):
        self.script, self.sent, self.headers, self.cookies = script, [], {}, type("C", (), {"clear": lambda s: None})()

    def request(self, method, url, json=None, **kw):
        path = url.split("/nggepnic_home_service/")[1].split("?")[0]
        self.sent.append((path, json))
        if path == "home/getToken":
            return Resp(200, {})
        if path == "captcha/generate":
            return Resp(200, b"\x89PNG")
        return Resp(*self.script[path].pop(0))


def client(script, hub=None):
    return ng.Ng(hub, gap=0, solve=lambda png: "abc123", session=Session(script))


def test_a_refused_captcha_is_tried_again_with_a_new_image():
    hub = FakeHub()
    C = client({"x": [BAD, BAD, (200, {"ok": 1})]}, hub)
    assert C.call_with_captcha("x", {"a": 1}) == {"ok": 1}
    assert hub.metrics["captcha_seen"] == 3 and hub.metrics["captcha_wrong"] == 2 and hub.metrics["captcha_solved"] == 1
    assert [b["captcha"] for p, b in C.s.sent if p == "x"] == ["abc123"] * 3


def test_the_call_stops_after_the_last_try_and_on_other_errors():
    with pytest.raises(ng.CaptchaFailed):
        client({"x": [BAD] * ng.TRIES}).call_with_captcha("x", {})
    with pytest.raises(RuntimeError, match="HTTP 400"):     # "Your search criteria is not valid." is not a captcha error
        client({"x": [(400, {"error": "Your search criteria is not valid."})]}).call_with_captcha("x", {})


def test_organisation_list_pages_until_the_count():
    first = [{"orgName": f"O{i}", "orgCount": 1, "actualOrgId": f"id{i}"} for i in range(ng.PAGE)]
    C = client({"rightmenu/tenders-organisation-list": [(200, {"tendersCount": ng.PAGE + 2, "tenderOrganisationDTO": first}),
                                                        (200, {"tendersCount": ng.PAGE + 2, "tenderOrganisationDTO": first[:2]})]})
    orgs = C.organisations()
    assert len(orgs) == ng.PAGE + 2 and orgs[0] == {"org": "O0", "count": 1, "org_id": "id0"}
    assert [b["offset"] for p, b in C.s.sent if p.startswith("rightmenu")] == [0, ng.PAGE]


def test_poll_queues_road_like_tenders_from_the_new_front_end():
    raw_rows = [{"id": r["work_item_id"], "tenderId": r["tender_id"], "tenderTitle": r["title"], "tenderRefNo": r["reference_no"],
                 "publishDate": r["published"], "closingDate": r["closing"], "openingDate": r["opening"], "orgChain": r["org_chain"]}
                for r in SAMPLE["rows"]]
    raw_rows.append({**raw_rows[0], "id": "w2", "tenderId": "2026_PWD_1_1", "tenderTitle": "Construction of road from A to B"})
    C = client({"rightmenu/tenders-organisation-list": [(200, {"tendersCount": 1, "tenderOrganisationDTO": [
                    {"orgName": "PWD", "orgCount": len(raw_rows), "actualOrgId": "p1"}]})],
                "rightmenu/tender-list-by-organisation": [(200, raw_rows)]})
    queued = []
    active, road, added = ot.run_poll(FakeHub(), C, {"key": "poll-2026-12-10"}, lambda p, items: queued.extend(items) or {"added": len(items)}, "p")
    assert (active, road, added) == (len(raw_rows), 1, 1)
    assert queued[0]["key"] == "t-2026_PWD_1_1" and queued[0]["payload"]["work_item_id"] == "w2" and queued[0]["payload"]["org"] == "PWD"


def test_tender_item_stores_the_json_and_the_record():
    hub = FakeHub()
    C = client({"home/tender-info-details": [(200, SAMPLE["details"])], "home/tender-info-details-view-more": [(200, SAMPLE["view_more"])]})
    r = SAMPLE["rows"][0]
    d = ot.run_tender(hub, C, {"key": "t-" + r["tender_id"], "payload": {**r, "org": "UD", "seen": "2026-12-10"}})
    assert not [p for p, b in C.s.sent if p == "captcha/generate"]          # details need no captcha
    assert d["fields"]["tender_id"] == r["tender_id"] and d["source"] == "nggepnic_home_service"
    assert {e["name"] for e in d["documents"]} >= {"Tendernotice_1.pdf"} and all(e["status"] == "not_fetched" for e in d["documents"])
    assert hub.uploads[0][0].startswith("tenders/2026/UD/" + r["tender_id"] + "__") and d["bundle_key"].endswith(".tar")
    rec = hub.records[r["tender_id"]]
    assert rec["list"]["work_item_id"] == r["work_item_id"] and rec["seen_open"] == "2026-12-10" and hub.metrics["n_tenders"] == 1


def test_tender_item_from_the_classic_front_end_fails_clearly():
    C = client({})
    with pytest.raises(RuntimeError, match="classic front end"):
        ot.run_tender(FakeHub(), C, {"key": "t-x", "payload": {"tender_id": "x", "view_link": "http://old"}})


def test_an_organisation_list_without_its_total_is_not_complete():
    C = client({"rightmenu/tenders-organisation-list": [(200, {"tenderOrganisationDTO": [{"orgName": "PWD", "orgCount": 4, "actualOrgId": "p"}] * ng.PAGE})]})
    with pytest.raises(RuntimeError, match="without a total"):
        C.organisations()


def test_a_poll_that_reads_no_tenders_fails():
    """An answer without organisations, or a list whose rows are not recognised, is not a day without tenders."""
    seed = lambda p, items: {"added": len(items)}
    for script in ({"rightmenu/tenders-organisation-list": [(200, {})]},
                   {"rightmenu/tenders-organisation-list": [(200, {"tendersCount": 1, "tenderOrganisationDTO": [{"orgName": "PWD", "orgCount": 4, "actualOrgId": "p"}]})],
                    "rightmenu/tender-list-by-organisation": [(200, [])]}):
        with pytest.raises(RuntimeError, match="no active tenders"):
            ot.run_poll(FakeHub(), client(script), {"key": "poll-2026-12-10"}, seed, "p")

    class Classic:
        def get(self, url):
            return type("R", (), {"content": b"<html>maintenance</html>", "text": "<html>maintenance</html>"})()
    with pytest.raises(RuntimeError, match="no active tenders at 0 organisations"):
        ot.run_poll(FakeHub(), Classic(), {"key": "poll-2026-12-10"}, seed, "p")
