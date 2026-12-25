"""gepnic2.py on saved answers of pmgsytenders.gov.in (2026-12-16): a Tender Status page, one tender's details and its summary; plus how
pool_task.py and pool_settings.py send GePNIC 2.0 portals to gepnic2.py."""
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import gepnic2  # noqa: E402

FIX = os.path.join(ROOT, "tests", "fixtures", "gepnic2")


def load(name):
    return json.load(open(os.path.join(FIX, name)))


def test_numbers_in_indian_and_western_grouping():
    assert gepnic2.num("2,00,77,000") == 20077000.0
    assert gepnic2.num("20,067,801.66") == 20067801.66
    assert gepnic2.num("NA") is None and gepnic2.num(None) is None


def test_windows_split_into_two_halves_that_cover_the_period():
    a, b = gepnic2.split_window("AOC", "2000-01-01", "2026-12-16")
    assert a.startswith("w|AOC|2000-01-01|") and b.endswith("|2026-12-16")
    end_a, start_b = a.split("|")[3], b.split("|")[2]
    assert (gepnic2.datetime.date.fromisoformat(start_b) - gepnic2.datetime.date.fromisoformat(end_a)).days == 1
    assert gepnic2.split_window("AOC", "2026-12-16", "2026-12-16") is None


def test_status_rows_become_one_item_per_tender_with_the_stage_in_the_key():
    page = load("status_aoc_page1.json")
    assert page["tendersCount"] == 27807
    items = gepnic2.tender_items(page["tenderDetailsDto"] + page["tenderDetailsDto"][:1], "AOC", "2010-01-01", "2026-12-16")
    assert len(items) == len(page["tenderDetailsDto"])                    # duplicates folded
    first = items[0]
    assert first["key"] == "t|Aznn0rAjCDNzqvpulWIQew|AOC"
    assert first["payload"]["tenderId"] == "2026_WBSRD_149621_1" and first["payload"]["window"] == ["2010-01-01", "2026-12-16"]


def test_facts_of_an_awarded_tender():
    f = gepnic2.facts(load("info_2026_WBSRD_149621_1.json"), load("summary_2026_WBSRD_149621_1.json"))
    assert f["tender_id"] == "2026_WBSRD_149621_1" and f["stage"] == "AOC" and f["org_chain"] == "WBSRDA||PMGSY WB"
    assert f["tender_value"] == 20077000.0 and f["pincode"] == 700133 and f["product_category"] == "Civil Works - Roads"
    assert f["work_description"].startswith("L023-Jogesganj to Hemnagar")
    assert f["n_bids"] == 1 and f["bidders"] == ["MS KUNDU ENGINEERING AND CONSTRUCTION"]
    assert f["l1_bidder"] == "MS KUNDU ENGINEERING AND CONSTRUCTION" and f["l1_value"] == 20067801.66
    # the winner comes from aocBidsList; aocDetails.tendererName holds the officer who signed the AOC
    assert f["awarded_to"] == ["MS KUNDU ENGINEERING AND CONSTRUCTION"]
    assert f["contract_value"] == 20067801.66 and f["contract_date"] == "09-Dec-2026" and f["completion_period_days"] == 365
    assert f["published"] == "25-Sep-2026 05:00 PM" and f["bid_submission_end"] == "12-Oct-2026 05:00 PM"


def test_trim_drops_only_the_boilerplate():
    info = load("info_2026_WBSRD_149621_1.json")
    t = gepnic2.trim(info)
    assert not set(gepnic2.BOILERPLATE) & set(t["tenderOtherInfo"])
    assert t["tenderOtherInfo"]["tenderWorkItemDetails"] == info["tenderOtherInfo"]["tenderWorkItemDetails"]
    assert t["tenderDetails"] == info["tenderDetails"]


def test_only_gepnic2_portals_are_accepted():
    assert gepnic2.portal_entry("pmgsytenders.gov.in")["ui"] == "gepnic2"
    assert gepnic2.portal_entry("manipurtenders.gov.in")["ui"] == "gepnic2"
    for name in ("sikkimtender.gov.in", "example.gov.in"):
        try:
            gepnic2.portal_entry(name)
        except SystemExit:
            continue
        raise AssertionError(name)


def test_pool_task_sends_gepnic2_crawls_to_gepnic2_and_refuses_other_tasks():
    import pool_task
    seen = {}
    real = pool_task.os.execv
    pool_task.os.execv = lambda exe, cmd: seen.setdefault("cmd", cmd)
    try:
        os.environ["PORTAL"] = "pmgsytenders.gov.in"
        pool_task.main(["crawl"])
        assert seen["cmd"][1] == "gepnic2.py"
        assert pool_task.main(["count"]) == 2
    finally:
        pool_task.os.execv = real
        os.environ.pop("PORTAL", None)
        os.chdir(ROOT)


def test_pool_settings_give_each_gepnic2_portal_one_proxied_project():
    out = subprocess.run([sys.executable, "pool_settings.py"], cwd=ROOT, capture_output=True, text=True, check=True).stdout
    rows = {r["project"]: r["settings"] for r in map(json.loads, out.splitlines())}
    s = rows["gepnic-pmgsytenders"]
    assert (s["task"], s["proxy"], s["env"], s["probe"]) == ("crawl", "IN", {"PORTAL": "pmgsytenders.gov.in"}, "gepnic:pmgsytenders.gov.in")
    assert "gepnic-pmgsytenders-plan" not in rows and "gepnic-manipurtenders" in rows


def test_a_long_search_solves_a_new_captcha_every_five_pages():
    """The portal shows five pages (250 tenders) per captcha and answers page 6 with 400 "Limit reached" (Manipur, 2026-12-25)."""
    total, calls, queued = 631, [], []

    class Api:
        pages_left = 0

        def search(self, status, frm, to, offset=0, first=True):
            calls.append((offset, first))
            if first:
                self.pages_left = gepnic2.PAGES_PER_CAPTCHA
            if not self.pages_left:
                raise RuntimeError("tender-status-list: HTTP 400 Limit reached")
            self.pages_left -= 1
            rows = [{"id": f"w{i}", "tenderId": f"T{i}"} for i in range(offset, min(offset + gepnic2.PAGE, total))]
            return {"tendersCount": total, "tenderDetailsDto": rows}

    class Hub:
        def metric(self, *a): pass
        def note(self, text): raise AssertionError(text)

    def seed(project, items):
        queued.extend(items)
        return {"added": len(items)}

    n = gepnic2.run_window(Hub(), Api(), {"key": "w|Cancelled|2000-01-01|2026-12-25"}, seed, "gepnic-manipurtenders")
    assert n == total and len({i["key"] for i in queued}) == total
    assert [o for o, first in calls if first] == [0, 250, 500]
    assert [o for o, _ in calls] == list(range(0, total, gepnic2.PAGE))


class Notes:
    def __init__(self):
        self.metrics, self.notes = {}, []

    def metric(self, name, n=1):
        self.metrics[name] = self.metrics.get(name, 0) + n

    def note(self, text):
        self.notes.append(text)


def window(answer):
    hub, queued = Notes(), []
    api = type("Api", (), {"search": lambda self, *a, **kw: answer})()
    n = gepnic2.run_window(hub, api, {"key": "w|AOC|2026-01-01|2026-01-31"}, lambda p, items: queued.extend(items) or {"added": len(items)}, "p")
    return n, hub, queued


def test_a_list_without_its_total_is_not_a_finished_window():
    rows = [{"id": f"w{i}", "tenderId": f"T{i}"} for i in range(50)]
    for answer in ({"tenderDetailsDto": rows}, {"tendersCount": None, "tenderDetailsDto": rows}):
        try:
            window(answer)
        except RuntimeError as e:
            assert "without a total" in str(e)
        else:
            raise AssertionError("only the first page was read, and the window was done")
    assert window({"tendersCount": 0, "tenderDetailsDto": None})[0] == 0          # an empty window is done


def test_rows_without_a_tender_id_are_reported():
    n, hub, queued = window({"tendersCount": 3, "tenderDetailsDto": [{"id": "w1", "tenderId": "T1"}, {"id": "w2"}, {"tenderId": "T3"}]})
    assert n == 1 and hub.metrics["rows_without_id"] == 2 and "2 of 3 rows" in hub.notes[0]


def test_a_pause_at_the_claim_is_not_an_empty_queue(monkeypatch):
    """The hub answers a claim of a paused project without items: both runners that stop on an empty claim must hold."""
    import scrape_hub_client
    monkeypatch.setenv("PORTAL", "pmgsytenders.gov.in")
    monkeypatch.delenv("SCRAPE_POOL_PROJECT", raising=False)
    import open_tenders
    class Paused(dict):
        """Paused at the claim; resumed by the time that the run looks again."""
        asked = 0

        def get(self, key, default=None):
            if key != "paused":
                return default
            self.asked += 1
            return self.asked == 1

    for module in (gepnic2, open_tenders):
        done = []

        class Hub:
            claims = ["paused", [{"key": "t|w1|AOC"}], []]

            def __init__(self, *a, **kw):
                self.settings = {}

            def claim(self, *a, **kw):
                c = self.claims.pop(0)
                self.settings = Paused() if c == "paused" else {}
                return [] if c == "paused" else c

            def complete(self, keys, status, **kw):
                done.append((keys[0], status))

            def close(self, *a):
                pass

        monkeypatch.setattr(scrape_hub_client, "HubClient", Hub)
        monkeypatch.setattr(module, "Api" if module is gepnic2 else "open_portal", lambda *a: None)
        monkeypatch.setattr(module, "run_tender", lambda *a: None)
        monkeypatch.setattr(module.signal, "signal", lambda *a: None)
        monkeypatch.setattr(module.sys, "argv", ["x"])
        monkeypatch.setattr(module.time, "sleep", lambda s: None)
        module.main()
        assert done == [("t|w1|AOC", "done")], module.__name__
