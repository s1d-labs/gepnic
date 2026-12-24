"""The portals of the classic crawl, read from their new front end: the mapping on two tenders that the hub holds from both front ends, the
project names, the captcha route of the documents, and the proof that a classic record is never replaced."""
import json
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "app"))

import gepnic2  # noqa: E402
import gepnic2_count  # noqa: E402
import gepnic2_map  # noqa: E402
import gepnic2_setup  # noqa: E402
from gepnic_app import fleet  # noqa: E402

BOTH = ["2026_UREDA_98422_1", "2026_KWA_824947_1"]      # AOC tenders, classic record of October, new answers of 2026-12-25


def load(tid):
    return json.load(open(os.path.join(ROOT, "tests", "fixtures", "gepnic2", f"both_{tid}.json")))


def norm(v):
    return " ".join(v.split()) if isinstance(v, str) else v


@pytest.mark.parametrize("tid", BOTH)
def test_the_new_answers_give_the_classic_fields_bids_and_awards(tid):
    x = load(tid)
    old, new = x["classic"]["details"], gepnic2_map.classic_details(x["tender-info-details"], x["get-tender-summary-list"])
    only_classic = {"org_id", "sno", "view_link"}                       # the classic site's own numbers and session links
    diff = {k: (v, new["fields"][k]) for k, v in old["fields"].items() if k not in only_classic and norm(v) != norm(new["fields"][k])}
    if tid == "2026_KWA_824947_1":
        assert diff.pop("has_boq_chart") == (0, 1)                      # the classic crawl had the link but no file name
        assert diff.pop("sub_category") == ("NA", "")
    assert diff == {}
    assert new["bids"] == old["bids"]
    for k in ("aoc", "awarded_list", "finance_bid_list", "stages", "stage_done", "technical_opening", "technical_evaluation", "finance_opening",
              "finance_evaluation"):
        assert json.loads(norm(json.dumps(new["outcomes"][k]))) == json.loads(norm(json.dumps(old["outcomes"][k]))), k
    for k in ("covers", "nit_documents", "work_item_documents", "corrigenda", "cover_count"):
        assert new["sections"][k] == old["sections"][k], k
    names = lambda docs: sorted(d["name"].replace("boqcomparativechart.xlsx", "BOQ_Comparative_Chart") for d in docs)
    assert set(names(old["documents"])) <= set(names(new["documents"]))
    assert {d["status"] for d in new["documents"]} == {"not_fetched"}    # not "not_stored": the hub's backfill index looks for that


def test_ranks_as_the_portals_write_them():
    for raw, want in (("L1", (1, "L")), ("l2", (2, "L")), ("1", (1, "L")), ("H1", (1, "H")), ("NA", (None, "other"))):
        b = gepnic2_map.priced_bids({"finEvalBidsList": [{"bidRank": raw, "tendererName": "A", "evaluatorValue": "2,00,67,801.66", "bidNumber": 5}]})[0]
        assert (b["rank_num"], b["rank_kind"], b["value"], b["bid_number"]) == (*want, 20067801.66, "5")
    f = gepnic2.facts({}, {"tenderSummaryOtherDetails": {"finEvalBidsList": [{"bidRank": "1", "tendererName": "A", "evaluatorValue": "10"}]}})
    assert (f["l1_bidder"], f["l1_value"]) == ("A", 10.0)


def test_a_record_keeps_the_portal_names_and_has_the_classic_ones():
    x = load(BOTH[0])
    d = gepnic2.record_data("uktenders.gov.in", "wid", {**x["row"], "searched_status": "AOC"}, x["tender-info-details"], x["get-tender-summary-list"], "now")
    assert d["details"]["tenderDetails"]["tenderId"] == d["details"]["fields"]["tender_id"] == d["facts"]["tender_id"] == BOTH[0]
    assert d["list"]["tenderStage"] == d["list"]["stage"] == "AOC" and d["list"]["organisation_chain"] == x["classic"]["list"]["organisation_chain"]
    assert d["org_name"] == x["classic"]["org_name"]


def test_the_stage_of_a_cancelled_tender_comes_from_the_search_row():
    """2026_ZPHD_999915_9 (wbtenders): a Cancelled search listed it, its details answer said Evaluated_Financial."""
    x = load(BOTH[0])
    x["tender-info-details"]["tenderDetails"]["tenderStage"] = "Evaluated_Financial"
    d = gepnic2.record_data("p", "wid", {**x["row"], "tenderStage": "Cancelled"}, x["tender-info-details"], x["get-tender-summary-list"], "now")
    assert d["details"]["fields"]["stage"] == d["list"]["stage"] == "Cancelled"


def test_ng_portals_get_their_own_project_and_the_others_keep_theirs():
    reg = gepnic2.registry()
    names = {n: gepnic2.project_of(gepnic2.portal_entry(n)) for n in ("uktenders.gov.in", "eprocure.gov.in", "pmgsytenders.gov.in", "manipurtenders.gov.in")}
    assert names == {"uktenders.gov.in": "gepnic-uktenders-ng", "eprocure.gov.in": "gepnic-eprocure-ng", "pmgsytenders.gov.in": "gepnic-pmgsytenders",
                     "manipurtenders.gov.in": "gepnic-manipurtenders"}
    classic = {fleet.classic_project(p) for p in reg if reg[p]["ui"] != "gepnic2"}
    assert not classic & {gepnic2.project_of(p) for p in gepnic2.ng_portals()}
    assert len(gepnic2.ng_portals()) == 33
    # every portal of the classic crawl is collected, served by another one, or left out for a stated reason
    assert all(bool(p.get("ng")) + bool(p.get("ng_same_as")) + bool(p.get("ng_skip")) == 1 for p in reg.values() if p["ui"] != "gepnic2")
    for n in ("sikkimtender.gov.in", "eprocuremdl.nic.in", "eprocure.gov.in/epublish"):
        with pytest.raises(SystemExit):
            gepnic2.portal_entry(n)


def test_the_crawler_refuses_the_classic_project(monkeypatch):
    monkeypatch.setenv("PORTAL", "uktenders.gov.in")
    monkeypatch.setenv("SCRAPE_POOL_PROJECT", "gepnic-uktenders")
    monkeypatch.setattr(sys, "argv", ["gepnic2.py"])
    with pytest.raises(SystemExit, match="gepnic-uktenders-ng, not in gepnic-uktenders"):
        gepnic2.main()


def test_pool_task_ng(monkeypatch, capsys):
    import pool_task
    seen = {}
    monkeypatch.setattr(pool_task.os, "execv", lambda exe, cmd: seen.setdefault("cmd", cmd))
    monkeypatch.chdir(ROOT)
    monkeypatch.setenv("PORTAL", "uktenders.gov.in")
    pool_task.main(["ng"])
    assert seen.pop("cmd")[1] == "gepnic2.py"
    pool_task.main(["crawl"])
    assert seen.pop("cmd")[1] == "crawl.py"                              # the classic task is as before
    monkeypatch.setenv("PORTAL", "eprocuremdl.nic.in")
    assert pool_task.main(["ng"]) == 2 and "eprocurebel.co.in" in capsys.readouterr().out
    assert json.load(open(os.path.join(ROOT, "scrape.json")))["tasks"]["ng"] == ["python", "pool_task.py", "ng"]


def test_setup_queues_ng_portals_only_when_asked(monkeypatch, capsys):
    def run(*args):
        monkeypatch.setattr(sys, "argv", ["gepnic2_setup.py", "--dry-run", *args])
        gepnic2_setup.main()
        return capsys.readouterr().out.splitlines()
    assert [line.split()[0] for line in run()] == ["gepnic-manipurtenders", "gepnic-pmgsytenders"]
    out = run("--portals", "ng", "--from", "1", "--to", "3")
    assert len(out) == 3 and all("-ng " in line and "w|AOC|2026-10-20|" in line and "To Be Opened" not in line for line in out)
    assert len(run("--portals", "ng")) == 33
    import datetime
    assert f"w|AOC|{datetime.date.today() - datetime.timedelta(days=10)}|" in run("--portals", "uktenders.gov.in", "--days", "10")[0]


class Answer:
    def __init__(self, status=200, text="", content=b"x"):
        self.status_code, self.text, self.content = status, text, content


def test_documents_use_the_captcha_route_and_no_token(monkeypatch):
    sent, bad = [], [True]

    def call(method, path, body=None, ok=(200,)):
        sent.append((method, path, body))
        if path == "/download/document/validate" and bad and bad.pop():
            return Answer(400, "Invalid CAPTCHA")
        return Answer(content=b"%PDF-1.4 body")
    import types
    monkeypatch.setitem(sys.modules, "captcha_solver", types.SimpleNamespace(solve_captcha=lambda png: ("abc123", 0.9)))
    api = object.__new__(gepnic2.Api)
    api.hub, api.call = None, call
    body, why = api.download("wid", {"name": "Corr.pdf", "doc_code": "code", "download_id": "corr-id"})
    assert body.startswith(b"%PDF") and why == ""
    posts = [b for m, p, b in sent if p == "/download/document/validate"]
    assert len(posts) == 2 and posts[1] == {"downloadId": "corr-id", "docCode": "code", "fileName": "Corr.pdf", "packetType": "", "captcha": "abc123"}
    assert sent[-1][:2] == ("GET", "/download/document")


class Hub:
    portal = "uktenders.gov.in"

    def __init__(self, put=None):
        self.put, self.files, self.n = put, [], {}

    def metric(self, name, n=1):
        self.n[name] = self.n.get(name, 0) + n

    def upload_many(self, files):
        self.files += files
        return [{"key": "proj/" + f[0]} for f in files]

    def record(self, rid, data):
        self.put(rid, data)


class Api:
    def __init__(self, x):
        self.x = x

    def tender(self, wid):
        return self.x["tender-info-details"], self.x["get-tender-summary-list"]

    def download(self, wid, doc):
        return (None, "HTTP 500 no file") if doc["name"].startswith("AOC") else (b"%PDF-1.4 " + doc["name"].encode(), "")


def test_documents_are_off_by_default_and_stored_when_on():
    x, got = load(BOTH[0]), {}
    hub = Hub(lambda rid, d: got.update({rid: d}))
    item = {"key": "t|wid|AOC", "payload": x["row"]}
    gepnic2.run_tender(hub, Api(x), item)
    assert len(hub.files) == 1 and hub.files[0][0].endswith(".json.gz") and got[BOTH[0]]["details"]["pages_key"] == got[BOTH[0]]["raw_key"]
    gepnic2.run_tender(hub, Api(x), item, docs=True)
    docs = {d["name"]: d for d in got[BOTH[0]]["details"]["documents"]}
    assert docs["technical_116135.pdf"]["status"] == "stored" and docs["technical_116135.pdf"]["key"].endswith("/01_technical_116135.pdf")
    assert docs["AOC.pdf"] == {**docs["AOC.pdf"], "status": "refused", "reason": "HTTP 500 no file"}
    assert docs["boqcomparativechart.xlsx"]["status"] == "stored"        # its bytes decide its type, not its name


# ---- never lose classic data: the hub's own upsert on a real Postgres

UPSERT = """INSERT INTO records (project, record_id, data, run_id) VALUES (%s,%s,%s::jsonb,%s)
   ON CONFLICT (project, record_id) DO UPDATE SET
       data = CASE WHEN EXCLUDED.data->'details' ? 'pages_key' AND (records.data->'details' ? 'pages_history'
                        OR records.data->'details'->>'pages_key' IS DISTINCT FROM EXCLUDED.data->'details'->>'pages_key')
                        AND records.data->'details'->>'pages_key' IS NOT NULL
                   THEN jsonb_set(EXCLUDED.data, '{details,pages_history}',
                                  coalesce(records.data->'details'->'pages_history', '[]'::jsonb)
                                  || CASE WHEN records.data->'details'->>'pages_key' IS DISTINCT FROM EXCLUDED.data->'details'->>'pages_key'
                                          THEN jsonb_build_array(records.data->'details'->>'pages_key') ELSE '[]'::jsonb END)
                   ELSE EXCLUDED.data END,
       run_id=EXCLUDED.run_id, scraped_at=now()"""          # scrape-hub app.py post_batch, 2026-12-25


@pytest.fixture(scope="module")
def pg(tmp_path_factory):
    pgserver, psycopg = pytest.importorskip("pgserver"), pytest.importorskip("psycopg")
    server = pgserver.get_server(str(tmp_path_factory.mktemp("pg")))
    with psycopg.connect(server.get_uri(), autocommit=True) as c:
        c.execute("""CREATE TABLE records (project text, record_id text, data jsonb NOT NULL, run_id bigint, scraped_at timestamptz DEFAULT now(),
                     PRIMARY KEY (project, record_id)); CREATE SCHEMA eprocure""")
        c.execute(open(os.path.join(ROOT, "sql", "latest.sql")).read())
        yield c


def crawl(pg, x, project):
    hub = Hub(lambda rid, d: pg.execute(UPSERT, (project, rid, json.dumps(d), 1)))
    gepnic2.run_tender(hub, Api(x), {"key": "t|wid|AOC", "payload": x["row"]})


def test_the_classic_record_stays_and_both_can_be_read(pg):
    x, tid = load(BOTH[0]), BOTH[0]
    classic = x["classic"]
    project = gepnic2.project_of(gepnic2.registry()["uktenders.gov.in"])
    pg.execute(UPSERT, ("gepnic-uktenders", tid, json.dumps(classic), 1))
    pg.execute(UPSERT, ("gepnic-uktenders", "2025_OLD_1_1", json.dumps(classic), 1))
    crawl(pg, x, project)
    assert pg.execute("SELECT data FROM records WHERE project = 'gepnic-uktenders' AND record_id = %s", (tid,)).fetchone()[0] == classic

    rows = pg.execute("SELECT tender_id, stored_in, data, classic_data FROM eprocure.tender_latest WHERE project = 'gepnic-uktenders' ORDER BY 1").fetchall()
    assert [(r[0], r[1]) for r in rows] == [("2025_OLD_1_1", "gepnic-uktenders"), (tid, "gepnic-uktenders-ng")]      # one row per tender
    assert rows[1][2]["source"] == "nggepnic_home_service" and rows[1][3] == classic
    assert [d["status"] for d in rows[1][3]["details"]["documents"]].count("stored") == 6                           # the classic files

    # the reason for the separate project: in the classic one the same write loses the stored documents
    pg.execute("BEGIN")
    crawl(pg, x, "gepnic-uktenders")
    lost = pg.execute("SELECT data FROM records WHERE project = 'gepnic-uktenders' AND record_id = %s", (tid,)).fetchone()[0]
    pg.execute("ROLLBACK")
    assert lost != classic and "stored" not in {d["status"] for d in lost["details"]["documents"]}


def test_a_later_stage_keeps_the_key_of_the_earlier_answers(pg, monkeypatch):
    x = load(BOTH[1])
    for stamp in ("20261226T000000Z", "20270102T000000Z"):
        monkeypatch.setattr(gepnic2.time, "strftime", lambda fmt, t=None, stamp=stamp: stamp)
        crawl(pg, x, "gepnic-etenders-kerala-ng")
    d = pg.execute("SELECT data->'details' FROM records WHERE project = 'gepnic-etenders-kerala-ng'").fetchone()[0]
    assert "20270102" in d["pages_key"] and len(d["pages_history"]) == 1 and "20261226" in d["pages_history"][0]


def test_tenders_of_the_shared_defence_portal_go_to_their_own_classic_project(pg):
    for rid in ("2026_MDL_1_1", "2026_BEL_1_1", "2026_BEML_1_1"):
        pg.execute(UPSERT, ("gepnic-eprocurebel-ng", rid, "{}", 1))
    got = dict(pg.execute("SELECT tender_id, project FROM eprocure.tender_latest WHERE stored_in = 'gepnic-eprocurebel-ng'").fetchall())
    assert got == {"2026_MDL_1_1": "gepnic-eprocuremdl", "2026_BEL_1_1": "gepnic-eprocurebel", "2026_BEML_1_1": "gepnic-eprocurebel"}
    assert all(fleet.home_project("gepnic-eprocurebel-ng", rid) == p for rid, p in got.items())


def test_the_sql_file_is_the_generated_one():
    import subprocess
    out = subprocess.run([sys.executable, "sql/make_latest_sql.py"], cwd=ROOT, capture_output=True, text=True, check=True).stdout
    assert out == open(os.path.join(ROOT, "sql", "latest.sql")).read()


def test_estimate_counts_splits_pages_and_captchas():
    c = gepnic2_count.CAPTCHA_REQUESTS
    assert gepnic2_count.searches(0, 60) == (1, c)                      # an empty stage: one search
    assert gepnic2_count.searches(251, 60) == (1, 2 * c + 4)            # six pages, two captchas
    assert gepnic2_count.searches(3000, 60) == (1, 12 * c + 48)
    items, req = gepnic2_count.searches(18842, 60)                      # above SPLIT_AT: eight parts, seven searches only to split
    assert items == 15 and req == pytest.approx(7 * c + 8 * (10 * c + 38))
