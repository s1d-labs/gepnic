#!/usr/bin/env python3
"""GePNIC 2.0 portals (gepnic2.py): register each portal's project, put it in the pool, and queue its searches.

    python gepnic2_setup.py [--portals a.gov.in,b.gov.in | --portals ng [--from N --to M]] [--setup] [--since YYYY-MM-DD | --days N]
                            [--statuses "AOC,Cancelled"] [--dry-run]

Without --portals: the portals with ui "gepnic2" in data/gepnic_portals.json (PMGSY, Manipur). "ng": the portals of the classic crawl,
read from their new front end into gepnic-<slug>-ng, fewest tenders first; --from / --to take a part of that order (1 = the first).
--setup also registers the projects and writes their pool settings (task "crawl" or "ng" -> gepnic2.py, Indian proxies because the
portals answer 403 to foreign addresses, 2 workers, 1 thread, 2 s between requests).

Each run queues one search per tender stage, w|<status>|<since>|<today>; a search above gepnic2.SPLIT_AT tenders splits itself by date
when it runs. Queue items that exist are kept, so a second run on the same day does nothing; a run on a later day lists the stages
again, and only tenders with a new stage are fetched again (their key holds the stage). The date is the stage's date, so --days 10 every
week finds every tender that reached a new stage, however old it is.
The classic crawl ended on 2026-10-25: without --since or --days an "ng" portal starts at NG_SINCE, the others at gepnic2.FIRST_DAY.
"""
import argparse
import datetime

import gepnic2

NG_SINCE = "2026-10-20"          # five days before the last classic download


def portals(want, first=1, last=None):
    reg = gepnic2.registry()
    if want == ["ng"]:
        return gepnic2.ng_portals()[first - 1:last]
    for name in want:
        gepnic2.portal_entry(name)                   # stops with the reason when the portal is not collected
    return [p for p in reg.values() if (p["portal"] in want if want else p.get("ui") == "gepnic2")]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--portals", default="", help='comma-separated portals, or "ng"; empty = PMGSY and Manipur')
    ap.add_argument("--from", dest="first", type=int, default=1, help='with "ng": the first portal of the order')
    ap.add_argument("--to", dest="last", type=int, default=None, help='with "ng": the last portal of the order')
    ap.add_argument("--setup", action="store_true", help="also register the projects and write their pool settings")
    ap.add_argument("--since", default="", help="first date of the searches (the portal filters on the stage's date)")
    ap.add_argument("--days", type=int, default=0, help="instead of --since: the last N days")
    ap.add_argument("--statuses", default="", help="comma-separated tender stages; empty = gepnic2.STATUSES")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    statuses = [x.strip() for x in a.statuses.split(",") if x.strip()] or gepnic2.STATUSES
    if bad := set(statuses) - set(gepnic2.STATUSES):
        ap.error(f"not a collected stage: {', '.join(sorted(bad))}")
    today = datetime.date.today()
    since = (today - datetime.timedelta(days=a.days)).isoformat() if a.days else a.since
    chosen = portals([x.strip() for x in a.portals.split(",") if x.strip()], a.first, a.last)
    if not a.dry_run:
        from scrape_hub_client import register_project, seed_queue, set_pool
    for p in chosen:
        project, ng = gepnic2.project_of(p), p.get("ui") != "gepnic2"
        frm = since or (NG_SINCE if ng else gepnic2.FIRST_DAY)
        items = [{"key": gepnic2.window_key(s, frm, today.isoformat()), "payload": {}} for s in statuses]
        if a.dry_run:
            print(project, p["portal"], [i["key"] for i in items])
            continue
        if a.setup:
            register_project(project, title=f"{p['title']}: tenders, bids and awards (GePNIC 2.0)", unit_label="search or tender",
                             record_label="tender")
            set_pool(project, "gepnic", "ng" if ng else "crawl", target=p["portal"], env={"PORTAL": p["portal"]},
                     probe=f"gepnic{'-ng' if ng else ''}:{p['portal']}", max_workers=2, proxy="IN", threads=1, delay_ms=2000)
        print(project, seed_queue(project, items), flush=True)


if __name__ == "__main__":
    main()
