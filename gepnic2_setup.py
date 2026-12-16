#!/usr/bin/env python3
"""GePNIC 2.0 portals (gepnic2.py): register each portal's gepnic-<slug> project, put it in the pool, and queue its searches.

    python gepnic2_setup.py [--portals a.gov.in,b.gov.in] [--setup] [--since YYYY-MM-DD] [--statuses "AOC,Cancelled"] [--dry-run]

Without --portals: every portal with ui "gepnic2" in data/gepnic_portals.json. --setup also registers the projects and writes their pool
settings (task "crawl" -> gepnic2.py, Indian proxies because the portals answer 403 to foreign addresses, 2 workers, 1 thread, 2 s between
requests). Each run queues one search per tender stage, w|<status>|<since>|<today>; a search above gepnic2.SPLIT_AT tenders splits
itself by date when it runs. Queue items that exist are kept, so a second run on the same day does nothing; a run on a later day lists
every stage again, and only tenders with a new stage are fetched again (their key holds the stage).
"""
import argparse
import datetime
import json
import os

import gepnic2

HERE = os.path.dirname(os.path.abspath(__file__))


def portals(want):
    for p in json.load(open(os.path.join(HERE, "data", "gepnic_portals.json")))["portals"]:
        if p.get("ui") == "gepnic2" and (not want or p["portal"] in want):
            yield p, f"gepnic-{gepnic2.slug(p['portal'])}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--portals", default="", help="comma-separated portals; empty = every GePNIC 2.0 portal")
    ap.add_argument("--setup", action="store_true", help="also register the projects and write their pool settings")
    ap.add_argument("--since", default=gepnic2.FIRST_DAY, help="first date of the searches (the portal filters on the stage's date)")
    ap.add_argument("--statuses", default="", help="comma-separated tender stages; empty = gepnic2.STATUSES")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    want = {x.strip() for x in a.portals.split(",") if x.strip()}
    statuses = [x.strip() for x in a.statuses.split(",") if x.strip()] or gepnic2.STATUSES
    today = datetime.date.today().isoformat()
    items = [{"key": gepnic2.window_key(s, a.since, today), "payload": {}} for s in statuses]
    if not a.dry_run:
        from scrape_hub_client import register_project, seed_queue, set_pool
    for p, project in portals(want):
        if a.dry_run:
            print(project, p["portal"], [i["key"] for i in items])
            continue
        if a.setup:
            register_project(project, title=f"{p['title']}: tenders, bids and awards (GePNIC 2.0)", unit_label="search or tender",
                             record_label="tender")
            set_pool(project, "gepnic", "crawl", target=p["portal"], env={"PORTAL": p["portal"]}, probe=f"gepnic:{p['portal']}",
                     max_workers=2, proxy="IN", threads=1, delay_ms=2000)
        print(project, seed_queue(project, items), flush=True)


if __name__ == "__main__":
    main()
