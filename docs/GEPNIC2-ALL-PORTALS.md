# The portals of the classic crawl, from the new front end

State on 2026-12-25. The classic crawl of 45 portals ended on 2026-10-25. The portals then moved to the new front end (GePNIC 2.0). This
page describes how `gepnic2.py` collects the tenders that changed after that date. Nothing is switched on: the owner starts it.

## Which portals

| Group | Portals | In `data/gepnic_portals.json` |
|---|---|---|
| Collected | 33 | `"ng": true` |
| Same database as eprocurebel.co.in | eprocuregrse, eprocuregsl, eprocurehsl, eprocuremdl, eprocuremidhani | `"ng_same_as"`, `"org_code"` |
| Answered HTTP 403 on 2026-12-10, not asked again | arunachaltenders, ddtenders, dnhtenders, mizoramtenders, nagalandtenders, sikkimtender | `"ng_skip"` |
| Still on the classic pages | eprocure.gov.in/epublish | `"ng_skip"` |
| Collected before this change, project name kept | pmgsytenders, manipurtenders | `"ui": "gepnic2"` |

- **Six defence portals.** For AOC, Technical Evaluation and Cancelled since 2026-10-20, all six hosts gave the same tender ids and the same
  internal ids (27, 41 and 48 tenders). eprocurebel.co.in also finds one older tender of each of the other five. They are collected once.
- **ePublish.** `https://eprocure.gov.in/epublish/app` still has the classic pages and its search form. The JSON service of that host is
  the one of eprocure.gov.in. So a run with "ePublish" would store CPPP's tenders a second time. Its 2,852 classic windows are parked.
- Open tenders stay out (owner, 2026-11-13).

## Where the records go

A record id is the tender id, on both front ends. The hub replaces a record that has the same project and the same id
(`INSERT ... ON CONFLICT (project, record_id) DO UPDATE SET data = EXCLUDED.data`). A new record in `gepnic-wbtenders` would thus remove
the classic record: the list of stored documents, their keys in the bucket and the classic page key. Only the page key has a history.

So each portal gets a second project, `gepnic-<slug>-ng` (`gepnic-eprocure-ng` for eprocure.gov.in):

- `gepnic2.project_of` is the only place that names the project. `gepnic2.py` stops when the pool gives it another one.
- `tests/test_gepnic2_all.py` runs the hub's own upsert on a real Postgres. The classic record is identical after the new crawl. The same
  test writes into the classic project and shows the loss.
- The classic projects, their queues and their settings are not touched.

Other choices, and why not: a merge in the hub (the hub is generic and knows no tenders); a suffix on the record id (every reader takes the
record id as the tender id); a copy of the classic record inside the new one (an error in the copy step would lose the original).

### The record

`details` holds the portal's own answer (`tenderDetails`, `tenderOtherInfo`) and beside it the classic parts: `fields` (75), `bids`,
`outcomes`, `sections`, `documents`. `list` holds the portal's row and the classic names. `facts` and `summary` are as before. So a reader of
classic records reads the new ones, and a reader of the PMGSY records reads them as before. `gepnic2_map.py` makes the classic parts; it
starts from Ajeesh's adapter (pull request 4). Changes to it, each found by comparison:

- ranks: the portal sends "L1", "H1" or "1"; the adapter read digits only;
- bids: the classic keys, so that the bid index and the MCP read them;
- the award is in the summary answer already: no third call;
- the stage comes from the search row: for a cancelled tender the details answer still gives an earlier step.

Check: 4 tenders that the hub holds from both front ends (uktenders, etenders.gov.in, Kerala, Maharashtra). 71 of the 75 fields are equal.
The other four: `org_id`, `sno` and `view_link` exist only on the classic site, and `sub_category` is empty where the classic page said "NA".
On the Kerala tender `has_boq_chart` is 1; the classic record has 0 although the chart is there.

When a tender reaches a later stage, the next record replaces the first one in the `-ng` project. The raw answers of both stay in the
bucket, and `details.pages_history` keeps the earlier key.

### How to read both

| Reader | What it does |
|---|---|
| SQL | `eprocure.tender_latest` (`sql/latest.sql`): one row per tender, `project` = the classic project name, `data` = the latest record, `classic_data` = the classic record when both exist, `stored_in` = the project of `data`. A lookup by project and tender id takes less than 1 ms. |
| GePNIC app | The tender lookup and the bundles search both projects. The lookup shows the latest fields and the documents of both. The overview shows `-ng` as a stage of its portal. |
| Bid index | `jobs/ops/bid_index.py` files the bids of an `-ng` record under the classic project and replaces the classic rows of that tender. |
| MCP (s1d-labs/mcp, not changed here) | `tender()` and `linkage/30_tenders.py` read `records` by project. Change: read `eprocure.tender_latest` (column `tender_id` for `record_id`), and leave out `%-ng` in `all_missing`. Until then the MCP does not show the new records under the classic name. |
| `quality.facts` | Takes `-ng` projects as separate projects: a tender of both front ends has two rows. Filter on `project NOT LIKE '%-ng'` for the classic state. |

## Documents

The files of a tender's summary (technical and financial summaries, comparative chart, AOC, corrigendum) can be downloaded. The page's own
route is: captcha dialog, `POST download/document/validate`, then `GET download/document` in the same session. `Api.download` does the same.

- Test on 4 tenders that the hub holds: 18 files asked for, 17 received. 16 of the 17 have the same SHA-256 as the classic file. The other
  is a comparative chart that the classic crawl did not have.
- The refused file was a cancellation corrigendum. Its download needs the corrigendum's own id. With that id, 4 of 4 were received.
- Then 20 tenders on 6 portals: 75 names, 68 files received. The other 7 had the name "None" (no file was uploaded); they are now skipped.
- The front end has a second route without a captcha. It sends a token that the page computes. The lab rules do not allow a token, so it
  is not used.
- NIT and work-item files have no download after the closing date. The record lists them in `sections`, as the classic one does.

Documents are off. `GEPNIC2_DOCS=1` in a project's pool entry (`env`) switches them on for that project. One file needs about 4.1
requests. The size is about 2.0 MB for each awarded tender (4.6 files) and 0.2 to 1.2 MB for the other stages. For all 402,428 tenders
that is 1.24 million files, 472 GB and about 32 days with 4 workers. Without documents, `documents` lists each file with its code and the
status "not_fetched", so a later run can add them.

## The size of the crawl

One count search for each portal and stage, 2026-10-20 to 2026-12-25, through one proxy: 264 searches, no error, 31 minutes
(`data/gepnic2_counts_2026-12-25.jsonl`). A tender is counted once, at its present stage. The order is the order of the crawl: the
smallest first, so that a problem shows early.

| # | Portal | Technical Bid Opening | Technical Evaluation | Financial Bid Opening | Financial Evaluation | AOC | Retender | Cancelled | Concluded | Total | Requests | Hours, 1 worker |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | meghalayatenders.gov.in | 4 | 10 | 1 | 2 | 5 | 0 | 9 | 0 | 31 | 88 | 0.1 |
| 2 | cpcletenders.nic.in | 13 | 0 | 12 | 0 | 5 | 0 | 6 | 0 | 36 | 98 | 0.1 |
| 3 | tendersutl.gov.in | 12 | 9 | 21 | 2 | 2 | 9 | 7 | 0 | 62 | 150 | 0.1 |
| 4 | tenders.ladakh.gov.in | 5 | 149 | 38 | 29 | 2 | 61 | 23 | 0 | 307 | 643 | 0.4 |
| 5 | pudutenders.gov.in | 18 | 20 | 5 | 143 | 246 | 6 | 46 | 0 | 484 | 1,000 | 0.6 |
| 6 | eprocurebel.co.in | 196 | 41 | 177 | 197 | 27 | 25 | 48 | 0 | 711 | 1,457 | 0.9 |
| 7 | iocletenders.nic.in | 360 | 39 | 389 | 59 | 292 | 15 | 92 | 0 | 1,246 | 2,545 | 1.5 |
| 8 | eprocure.andamannicobar.gov.in | 84 | 150 | 406 | 706 | 32 | 74 | 204 | 0 | 1,656 | 3,374 | 2.0 |
| 9 | eprocurentpc.nic.in | 800 | 119 | 611 | 45 | 232 | 32 | 72 | 0 | 1,911 | 3,893 | 2.3 |
| 10 | etenders.chd.nic.in | 201 | 78 | 104 | 483 | 795 | 184 | 85 | 0 | 1,930 | 3,929 | 2.4 |
| 11 | assamtenders.gov.in | 217 | 278 | 265 | 251 | 826 | 39 | 234 | 0 | 2,110 | 4,298 | 2.6 |
| 12 | eprocurebhel.co.in | 483 | 582 | 851 | 58 | 59 | 49 | 76 | 0 | 2,158 | 4,395 | 2.6 |
| 13 | tripuratenders.gov.in | 520 | 172 | 236 | 36 | 1,333 | 32 | 316 | 0 | 2,645 | 5,382 | 3.2 |
| 14 | eprocure.goa.gov.in | 252 | 120 | 895 | 590 | 622 | 6 | 288 | 0 | 2,773 | 5,643 | 3.4 |
| 15 | uktenders.gov.in | 586 | 452 | 659 | 462 | 270 | 116 | 319 | 0 | 2,864 | 5,826 | 3.5 |
| 16 | govtprocurement.delhi.gov.in | 233 | 278 | 1,621 | 1,004 | 49 | 87 | 478 | 0 | 3,750 | 7,623 | 4.6 |
| 17 | jharkhandtenders.gov.in | 1,573 | 401 | 799 | 260 | 1,806 | 113 | 686 | 0 | 5,638 | 11,456 | 6.9 |
| 18 | coalindiatenders.nic.in | 1,703 | 241 | 876 | 396 | 2,356 | 27 | 384 | 0 | 5,983 | 12,152 | 7.3 |
| 19 | etenders.gov.in | 1,969 | 901 | 1,821 | 1,623 | 2,069 | 229 | 771 | 0 | 9,383 | 19,051 | 11.5 |
| 20 | hptenders.gov.in | 406 | 1,114 | 965 | 2,283 | 2,986 | 286 | 1,602 | 0 | 9,642 | 19,577 | 11.8 |
| 21 | eprocure.gov.in | 2,311 | 1,528 | 2,736 | 958 | 935 | 472 | 1,193 | 0 | 10,133 | 20,570 | 12.4 |
| 22 | eproc.rajasthan.gov.in | 1,868 | 949 | 5,813 | 559 | 147 | 48 | 1,181 | 0 | 10,565 | 21,453 | 12.9 |
| 23 | eproc.punjab.gov.in | 470 | 1,316 | 1,820 | 1,433 | 3,388 | 473 | 2,588 | 0 | 11,488 | 23,323 | 14.1 |
| 24 | defproc.gov.in | 579 | 639 | 2,476 | 1,288 | 7,129 | 1,592 | 342 | 0 | 14,045 | 28,525 | 17.2 |
| 25 | etenders.hry.nic.in | 358 | 1,362 | 1,557 | 513 | 7,604 | 3,368 | 1,422 | 0 | 16,184 | 32,870 | 19.8 |
| 26 | tendersodisha.gov.in | 4,518 | 747 | 1,552 | 1,210 | 5,484 | 74 | 3,027 | 0 | 16,612 | 33,733 | 20.3 |
| 27 | jktenders.gov.in | 8,319 | 938 | 6,613 | 679 | 36 | 325 | 1,508 | 0 | 18,418 | 37,413 | 22.6 |
| 28 | mptenders.gov.in | 1,790 | 2,391 | 4,309 | 4,579 | 6,578 | 780 | 2,509 | 0 | 22,936 | 46,572 | 28.1 |
| 29 | wbtenders.gov.in | 1,717 | 1,799 | 3,212 | 3,589 | 13,336 | 128 | 5,268 | 0 | 29,049 | 58,996 | 35.6 |
| 30 | tntenders.gov.in | 5,327 | 1,878 | 2,637 | 5,926 | 15,232 | 1,945 | 4,220 | 16 | 37,181 | 75,494 | 45.5 |
| 31 | mahatenders.gov.in | 5,819 | 4,875 | 7,468 | 8,084 | 11,968 | 1,203 | 2,842 | 0 | 42,259 | 85,800 | 51.7 |
| 32 | etenders.kerala.gov.in | 11,139 | 601 | 646 | 3,368 | 19,669 | 7,439 | 1,977 | 0 | 44,839 | 91,050 | 54.9 |
| 33 | etender.up.nic.in | 7,445 | 12,974 | 12,890 | 14,871 | 14,835 | 4,493 | 5,891 | 0 | 73,399 | 149,094 | 89.9 |
| | **Total (33)** | 61,295 | 37,151 | 64,481 | 55,686 | 120,355 | 23,730 | 39,714 | 16 | 402,428 | 817,470 | 493 |

2026-10-20 to 2026-12-25: 402,428 tenders, 817,470 requests. 4 workers (one proxy each): 123 hours. Postgres 3.6 GB, bucket 1.4 GB.
With documents (off by default): 1,236,361 files, 5,069,081 more requests, 764 more hours with 4 workers, 472 GB.

How the numbers are made (`gepnic2_count.py estimate`):

- 2 requests for each tender, 2 s between requests, 0.17 s for an answer. The test runs took 4.1 s for each tender.
- 50 rows on a page, 5 pages for each captcha (`PAGES_PER_CAPTCHA`), 3.2 requests for each solved captcha (the portals accepted 264 of 421).
- A search above 3,000 tenders (`SPLIT_AT`) is halved by date. Kerala AOC (19,669) becomes 8 searches and 7 searches that only split.
- Lists and captchas are 1.5 % of the requests. `SPLIT_AT` and the page limit do not change the total; the tender pages do.
- One worker uses one proxy. The gepnic family may borrow 4 proxies. The PMGSY crawl uses up to 2 of them until it ends.

| Step | Portals (number in the order) | Tenders | Hours, 4 workers | Hours, 2 workers |
|---|---|---|---|---|
| 0 | 1 (Meghalaya, trial) | 31 | 0.1 | 0.1 |
| 1 | 2 to 15 | 20,893 | 6 | 13 |
| 2 | 16 to 21 | 44,529 | 14 | 27 |
| 3 | 22 to 28 | 110,248 | 34 | 67 |
| 4 | 29 to 33 (West Bengal, Tamil Nadu, Maharashtra, Kerala, Uttar Pradesh) | 226,727 | 69 | 139 |

Steps 1 to 4 can overlap. The pool gives a free worker the portal with the fewest workers, then the one with the most work.

## Start

After the owner's go, and after the merge:

1. Apply the view: `psql -d scrape_hub -f sql/latest.sql` as the role `scrape_hub`. Update the GePNIC app on advance-5 to `main`.
2. Trial: `gh workflow run gepnic2-setup.yml -R s1d-labs/gepnic -f portals=ng -f first=1 -f last=1`
3. Check on scrape.s1d.me that `gepnic-meghalayatenders-ng` has 31 records or a few more, and that `gepnic-meghalayatenders` still has 2,008.
4. `gh workflow run gepnic2-setup.yml -R s1d-labs/gepnic -f portals=ng -f first=2 -f last=15`, then `first=16 last=21`, `first=22 last=28`,
   `first=29 last=33`.

The workflow "gepnic2 setup" registers the projects and the health checks (`gepnic-ng:<portal>`), writes the pool settings and queues 8
searches for each portal. A second run on the same day changes nothing.

## Keep it up to date

The workflow "gepnic2 refresh" queues the last 10 days for each `ng` portal (`gepnic2_setup.py --portals ng --days 10`). It has a weekly
schedule in a comment; the owner switches it on. The date filter is on the stage's date, so an old tender that reaches a new stage comes
back. A queue item holds the stage, so a tender at the same stage is not fetched again. At the rate of these 67 days (6,000 tenders a
day) one week needs about 13 hours with 4 workers.

## Open points

- A change without a new stage (for example a corrected AOC) does not bring a tender back.
- A merge to `main` makes the pool workers take the new commit. A running PMGSY item can stay claimed for up to 3 hours.
- PMGSY and Manipur records stored before the merge do not have the classic parts. Their raw answers are in the bucket.
- The old checks `gepnic:<portal>` fail since the change of the front end, and must keep failing: they hold the classic projects.
