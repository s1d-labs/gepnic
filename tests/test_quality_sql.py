"""jobs/ops/quality_facts.sql against a real Postgres (needs pgserver and psycopg; skipped where they are not installed)."""
import json
import os

import pytest

pgserver = pytest.importorskip("pgserver")
psycopg = pytest.importorskip("psycopg")

SQL = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "jobs", "ops", "quality_facts.sql")


def test_open_and_plan_projects_are_not_portals(tmp_path):
    """An open tender is stored again by the status crawl under the same id: counted from both projects it would count twice."""
    server = pgserver.get_server(str(tmp_path / "pg"))
    data = json.dumps({"details": {"fields": {"tender_title": "Road"}}})
    with psycopg.connect(server.get_uri(), autocommit=True) as c:
        c.execute("CREATE ROLE scrape_hub")
        c.execute("CREATE TABLE records (project text, record_id text, data jsonb, scraped_at timestamptz DEFAULT now(), PRIMARY KEY (project, record_id))")

        def store(tid):
            for project in ("eprocure-tenders", "gepnic-uktenders", "gepnic-uktenders-open", "gepnic-uktenders-plan", "mca-companies"):
                c.execute("INSERT INTO records (project, record_id, data) VALUES (%s, %s, %s::jsonb)", (project, tid, data))
        facts = lambda: c.execute("SELECT project, tender_id FROM quality.facts ORDER BY tender_id, project").fetchall()
        store("2026_PWD_1_1")
        server.psql("\\set ON_ERROR_STOP 1\n" + open(SQL).read())                       # the first run builds the table
        assert facts() == [("eprocure-tenders", "2026_PWD_1_1"), ("gepnic-uktenders", "2026_PWD_1_1")]
        store("2026_PWD_2_1")
        out = server.psql("\\set ON_ERROR_STOP 1\n" + open(SQL).read())                 # the second one adds the new records
        assert "re-parsed 2 records" in out
        assert facts()[2:] == [("eprocure-tenders", "2026_PWD_2_1"), ("gepnic-uktenders", "2026_PWD_2_1")]
