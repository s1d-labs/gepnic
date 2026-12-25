"""Tenders of the new front end (projects gepnic-<slug>-ng) beside the classic ones: tender lookup, bundles, portal stages, the bid index."""
import importlib.util
import json
import os

import pytest

from gepnic_app import bundles, db, fleet, scrapes

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TID = "2026_UREDA_98422_1"


def rec(stage, winner=None, status="stored"):
    return {"org_name": "UREDA", "list": {"title": "Solar", "stage": stage},
            "details": {"fields": {"tender_title": "Solar", "stage": stage, "winners": [winner] if winner else []},
                        "bids": [{"sno": "1", "bidder_name": "Mentor Water Experts Pvt. Ltd.", "status": "Accepted-AOC" if winner else "Admitted", "bid_number": "7"}],
                        "outcomes": {"awarded_list": [{"bidder": winner, "value": 965610.0}] if winner else []},
                        "documents": [{"name": "technical.pdf", "kind": "evaluation_summary", "status": status}]}}


def put(c, project, rid, data, minutes=0):
    c.execute("INSERT INTO projects (name) VALUES (%s) ON CONFLICT DO NOTHING", (project,))
    c.execute("INSERT INTO records (project, record_id, data, scraped_at) VALUES (%s, %s, %s::jsonb, now() - make_interval(mins => %s))",
              (project, rid, json.dumps(data), minutes))


def test_lookup_shows_the_new_stage_and_the_classic_documents(client, clean, login):
    with db.conn() as c:
        put(c, "gepnic-uktenders", TID, rec("Technical Evaluation"), 100)
        put(c, "gepnic-uktenders", "2026_UREDA_98000_1", rec("AOC"), 100)
        put(c, "gepnic-uktenders-ng", TID, rec("AOC", "Mentor Water Experts Pvt. Ltd.", "not_fetched"))
        put(c, "gepnic-uktenders-ng", "2026_UREDA_99999_1", rec("AOC"))
    d = login.get(f"/gepnic/api/tender?project=gepnic-uktenders&q={TID}").json()
    assert d["matches"] == [TID] and d["tender"]["fields"]["stage"] == "AOC" and d["tender"]["stored_in"] == ["gepnic-uktenders-ng", "gepnic-uktenders"]
    assert [x["status"] for x in d["tender"]["documents"]] == ["not_fetched", "stored"]
    assert login.get("/gepnic/api/tender?project=gepnic-uktenders&q=2026_UREDA").json()["matches"] == ["2026_UREDA_98000_1", TID, "2026_UREDA_99999_1"]
    with db.conn() as c:
        found = bundles.resolve(c, [f"gepnic-uktenders:{TID}"])["found"]
    assert [r["project"] for r in found] == ["gepnic-uktenders", "gepnic-uktenders-ng"]


def test_place_puts_ng_projects_on_their_portal():
    setup = {"family": "gepnic", "task": "ng"}                          # as gepnic2_setup.py writes them: no source, no stage
    assert scrapes.place("gepnic-uktenders-ng", setup) == ("gepnic", "uktenders", "ng")
    assert scrapes.place("gepnic-eprocure-ng", setup) == ("eprocure", "eprocure", "ng")
    assert scrapes.place("gepnic-pmgsytenders", {"family": "gepnic", "task": "crawl"}) == ("gepnic", "pmgsytenders", "crawl")
    assert scrapes.place("gepnic-wbtenders", {"family": "gepnic", "source": "wbtenders", "stage": "crawl"}) == ("gepnic", "wbtenders", "crawl")
    assert scrapes.place("gepnic-wbtenders-plan", None) == ("gepnic", "wbtenders", "count")


def test_links_cover_each_classic_project_once():
    classic = [c for _, _, c in fleet.ng_links()]
    assert len(classic) == len(set(classic)) == 38
    assert fleet.ng_project("eprocure-tenders") == "gepnic-eprocure-ng" and fleet.ng_project("gepnic-eprocuremdl") == "gepnic-eprocurebel-ng"
    assert fleet.ng_project("gepnic-sikkimtender") is None


def test_bid_index_counts_a_tender_once_with_its_latest_bids(client, clean, monkeypatch):
    spec = importlib.util.spec_from_file_location("bid_index", os.path.join(ROOT, "jobs", "ops", "bid_index.py"))
    bi = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bi)
    monkeypatch.setattr(bi, "DSN", os.environ["DATABASE_URL"])
    monkeypatch.setattr(bi, "PAUSE", 0)
    winner = "Mentor Water Experts Pvt. Ltd."
    with db.conn() as c:
        c.execute("DROP SCHEMA IF EXISTS eprocure CASCADE")
        if not c.execute("SELECT 1 FROM pg_roles WHERE rolname = 'scrape_hub'").fetchone():
            c.execute("CREATE ROLE scrape_hub")
        put(c, "gepnic-uktenders", TID, rec("Technical Evaluation"), 100)
        put(c, "gepnic-uktenders", "2026_UREDA_98000_1", rec("AOC"), 100)
    bi.build()

    def rows():
        with db.conn() as c:
            return [tuple(r.values()) for r in c.execute("""SELECT p.project, i.tender_id, i.flags & 2 > 0 AS won FROM eprocure.bid_index i
                                                            JOIN eprocure.bid_projects p USING (pid) ORDER BY 2""").fetchall()]
    assert rows() == [("gepnic-uktenders", "2026_UREDA_98000_1", False), ("gepnic-uktenders", TID, False)]
    with db.conn() as c:
        put(c, "gepnic-uktenders-ng", TID, rec("AOC", winner))
    want = [("gepnic-uktenders", "2026_UREDA_98000_1", False), ("gepnic-uktenders", TID, True)]
    bi.refresh()
    assert rows() == want
    bi.build()                                                          # a full build gives the same as the refresh
    assert rows() == want

    # the nightly job on advance-5 has its own loop over READ and Ids.project: the same result
    c, w = bi.connect(), bi.connect()
    ids = bi.Ids(c)
    pid, project = ids.project(w, "gepnic-uktenders-ng"), "gepnic-uktenders-ng"
    w.execute("DELETE FROM eprocure.bid_index WHERE pid=%s AND tender_id = ANY(%s)", (pid, [TID]))
    got = [r for x in c.execute(bi.READ.replace("record_id BETWEEN %s AND %s", "record_id = ANY(%s)"), (project, [TID])) for r in bi.rows_for(w, ids, pid, *x)]
    bi.write(w, ids, got)
    c.close(), w.close()
    assert rows() == want
    with db.conn() as c:
        assert dict(c.execute("SELECT tenders, wins FROM eprocure.bidder_stats").fetchone()) == {"tenders": 2, "wins": 1}


def test_a_resumed_build_skips_only_the_finished_projects(client, clean):
    """build --resume compares names in Python; a database in en_US sorts gepnic-etender-up after gepnic-etenders-kerala."""
    spec = importlib.util.spec_from_file_location("bid_index", os.path.join(ROOT, "jobs", "ops", "bid_index.py"))
    bi = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bi)
    names = ["gepnic-etenders-kerala", "gepnic-etender-up", "gepnic-eprocurebhel", "gepnic-eprocure-goa", "gepnic-etenders", "eprocure-tenders"]
    with bi.psycopg.connect(os.environ["DATABASE_URL"]) as c:
        if not c.execute("SELECT 1 FROM pg_collation WHERE collname = 'en_US.utf8'").fetchone():
            pytest.skip("this machine has no en_US locale")
        c.execute('CREATE TEMP TABLE projects (name text COLLATE "en_US.utf8") ON COMMIT DROP')          # hides the hub's table here
        for n in names:
            c.execute("INSERT INTO projects VALUES (%s)", (n,))
        assert [r[0] for r in c.execute("SELECT name FROM projects ORDER BY name")] != sorted(names)
        assert bi.projects(c) == sorted(names)
