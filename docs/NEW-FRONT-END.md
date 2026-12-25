# The new GePNIC front end (seen 2026-12-10)

## What changed

- The portals run GePNIC version 1.09.24 (10 Jun 2026). The footer service gives this version.
- The public pages are now a web app at `https://<portal>/#/<page>`, for example `https://uktenders.gov.in/#/TendersByOrganisation`.
- The app gets its data from a JSON service at `https://<portal>/nggepnic_home_service/`.
- The service refuses a request without the portal's own address as `Referer` (HTTP 500).
- The login and the bidder pages stay at `/nicgep/app` (Tapestry).

## Which portals

On 2026-12-10 one GET of each portal home page, through an Indian proxy, gave these results:

| State | Portals |
|---|---|
| New front end | 37 (all portals that answered, eprocure.gov.in and etenders.gov.in included) |
| HTTP 403 | arunachaltenders, ddtenders, dnhtenders, mizoramtenders, nagalandtenders, sikkimtender |
| HTTP 500 | defproc.gov.in, eprocure.gov.in/epublish |
| Timeout | mptenders.gov.in |

No portal that answered still has the classic home page.

## The captcha

- Each tender list asks for a captcha before it shows rows. This includes "Tenders by Organisation", "Active Tenders",
  "Tenders by Closing Date", "Corrigendum", "Results of Tenders" and "Tender Status".
- Before a search, each list page shows "No Record Found".
- In the classic front end, "Tenders by Organisation" had no captcha. The open-tender task (`open_tenders.py`) used only that page.

## The old addresses

- `/nicgep/app?page=FrontEndTendersByOrganisation&service=page` gives the page "Your session in the client area has expired",
  also on a new session from the same IP address.
- `/nicgep/app?page=WebTenderStatusLists&service=page` goes to `UnauthorisedAccessPage`.
- The old parsers find no rows in these pages. Before this change, a poll stored "0 organisations, 0 active tenders" as a success.

## JSON calls that the app makes without a captcha

These calls give menus and search choices only, not tenders:

| Call | Gives |
|---|---|
| `GET home/get-home-page-content-by-portal-url` | portal code, language, sub-domain |
| `POST home/get-home-page-header-content` | menus (page paths), announcements |
| `POST home/get-home-page-footer-content` | version, copyright, footer menus |
| `POST rightmenu/tenders-organisation-search-criteria` | tender and product categories |
| `POST home/tender-status-search-criteria` | tender status values (AOC = 43, Cancelled = 45 ...) |
| `POST activesearch/get-org-list-active` | organisations with their ids |
| `POST activesearch/active-tenders-search-criteria` | sort options |

## JSON calls with a captcha (the tender lists)

A session starts with `GET home/getToken` (cookie `JSESSIONID`). Each list call needs a new image from
`GET captcha/generate?cd=<ms>`: a PNG of 134 x 30 pixels with 6 characters, blue dots and black squares.

| Call | Body | Gives |
|---|---|---|
| `POST rightmenu/tenders-organisation-list` | `limit` (at most 50), `offset`, `isCountRequest: true`, `encryptedValue: ""`, `captcha` | `tendersCount` (the number of organisations) and `tenderOrganisationDTO` [`actualOrgId`, `orgName`, `orgCount`] |
| `POST rightmenu/tender-list-by-organisation` | the same, with `isCountRequest: false` and `encryptedValue: <actualOrgId>` | the organisation's active tenders [`id`, `tenderId`, `tenderTitle`, `tenderRefNo`, `publishDate`, `closingDate`, `openingDate`, `orgChain`] |

- A wrong captcha gives HTTP 400 `{"error-details": {"captcha": "Invalid CAPTCHA"}, "error": "VALIDATION FAILED"}`.
- `limit` 100 gives HTTP 400 "Your search criteria is not valid.".

## JSON calls for one tender (no captcha)

| Call | Body | Gives |
|---|---|---|
| `POST home/tender-info-details` | `{"workItemId": <id from the list>}` | `tenderDetails` and `tenderOtherInfo`: basic details, work item, critical dates, fees, EMD, NIT and work-item documents, corrigenda, inviting authority |
| `POST home/tender-info-details-view-more` | the same | QCBS and experience, turnover and resource rules |

## The captcha model

- The family's model (`captcha/char_cnn.pth`, `captcha/captcha_solver.py`) reads the new images with no change and no retraining.
- On uktenders on 2026-12-10 the portal accepted 13 of 17 first answers.
- `ng.py` tries a new image after a refused answer, at most 5 times for each call (`TRIES`).
- With 13 of 17, the chance that 5 tries all fail is less than 1 in 1,000.
- The hub metrics `captcha_seen`, `captcha_solved` and `captcha_wrong` show the rate on each run.
- The lab rule (decisions, 2026-10) permits a captcha. It does not permit a login, an OTP, a token gate or a bot check.

## What this repository does now

- The history is already in the hub: all 45 portals, about 17.6 million records, up to the last download on 2026-10-25.
  The new reader is for the tenders after that date only. It does not download the history again.
- `open_tenders.py` opens the classic pages first. When the home page calls `nggepnic_home_service`, it reads the lists with `ng.py`.
- A poll reads the organisation list (1 captcha for each 50 organisations) and the tenders of each organisation (1 captcha for each 50 tenders).
- On uktenders (75 organisations) a poll needs about 76 captchas, at the hub's request gap.
- A tender item reads the two tender calls (no captcha). It stores the two JSON answers, gzipped, in the tender's tar in the bucket.
- The record keeps the classic shape: `list`, `seen_open`, and `details` with `fields` (the names of `parsing.parse_tender`) and `documents`.
- The new parts of the record are `list.work_item_id` and `details.source = "nggepnic_home_service"`.
- The task still stops a classic poll that gets a "session expired" page, so that an empty day is not stored as a success.
- A poll that reads no active tender at all fails, on both front ends. The list did not load; the poll is tried again.
- A tender item queued from the classic front end fails with a clear error, because it has no `work_item_id`. Clear these items from the queue.
- The status crawl (`scrape_organization.py`) is not changed. It already fails a tender on a "session expired" page and retries it later.

## Not done

- **Documents:** an open tender's record lists the NIT and work-item documents with `status: "not_fetched"`. `gepnic2.py` downloads the
  files of a closed tender's summary (docs/GEPNIC2-ALL-PORTALS.md); `open_tenders.py` does not use that call.
- **Tender status and results of tenders (AOC):** done in `gepnic2.py` (December 2026).
- **MIS reports** at `gepnicreports.gov.in/eprocreports/<state>/`: the site did not answer on 2026-12-10.
- **Portals not in the registry:** 33 PMGSY tender portals (`pmgsytenders*.gov.in`, `*.nic.in`) run the same new front end. `pmgsytenders.gov.in` answered `home/getToken` with HTTP 200. No family collects their tender pages. Their awards are already in the hub from PMGSY OMMAS (`contractor-registration-pmgsy-agreements`).
- **Other portals:** only uktenders was tested live. The 6 portals with HTTP 403 stay stopped (the lab rule).
