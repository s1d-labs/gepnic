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

## What this repository does now

- `open_tenders.py` stops with `PortalChanged` when the home page calls `nggepnic_home_service`.
- It also stops a poll that gets a "session expired" page, so that an empty day is not stored as a success.
- The status crawl (`scrape_organization.py`) already fails a tender on a "session expired" page and retries it later.

## Not checked

- The tender detail page of the new front end, and whether it needs a captcha.
- The search requests (with a captcha): their address and fields.
- The MIS reports at `gepnicreports.gov.in/eprocreports/<state>/` (a link in the new menu).
