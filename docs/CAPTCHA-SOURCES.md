# Sources behind a captcha or an OTP (2026-12-10)

This list tells which captcha and OTP gates the lab can pass and collect behind.
It uses two lists:

- the data-rich list at india.s1d.me (16,880 sites, column `wall`);
- the source catalogue (`planned-sources`, 140 sources, column `access`).

## The rule

- A captcha may be solved (lab decisions, 2026-10).
- A login, an OTP, a token gate or a bot check is not passed. A sustained HTTP 403 or 429 stops the job until a person checks it.
- An OTP goes to a phone or an e-mail address, so no model can read it. A source that asks for an OTP is not collected.
- The privacy boundary applies also behind a captcha. Do not collect records about private individuals.

## Totals in the data-rich list

| `wall` | Sites |
|---|---|
| captcha | 1,451 |
| login | 2,716 |
| OTP | 0 (no site records an OTP as its wall) |

Of the 1,451 captcha sites:

- 285 are public;
- 147 are mixed (some pages need a login);
- 295 also need a login;
- 724 are district court sites with no access value.

## What the lab already has (checked on 2026-12-10)

Checked in three places:

- the record counts of every hub project (`tender_dash.sources`, the same numbers as Metabase);
- the 53 repositories of s1d-labs;
- the members' workspace databases (`ws_*`).

The short answer:

- **GePNIC tenders up to 2026-10-25 are already in the hub.** All 45 portals have records, about 17.6 million in all.
  The family's status crawl (`scrape_organization.py`) already used this captcha model on the classic front end.
- **The new reader adds only the tenders after 2026-10-25.** These are new tenders and new status changes. It does not download the
  history again.

## 1. Can be read now with this family's model

The family's model reads the GePNIC captcha with no change (13 of 17 first answers accepted, uktenders, 2026-12-10). `ng.py` uses it.

| Source | Sites | Already in the lab | Still to do |
|---|---|---|---|
| GePNIC portals in `data/gepnic_portals.json` (P01) | 45 | **Yes, up to 2026-10-25.** All 45 portals have records: largest `gepnic-wbtenders` 2,454,920, `gepnic-etender-up` 2,190,326, `gepnic-mahatenders` 2,188,483; smallest `gepnic-mizoramtenders` 473. The last download was 2026-10-25. | Tenders after 2026-10-25 (#3 for open tenders; the status crawl on the new front end is not done). 6 portals give HTTP 403 and stay stopped. |
| PMGSY tender portals (`pmgsytenders*.gov.in`, `pmgsytenders*.nic.in`) | 33 | **Partly.** The awards are in the hub from PMGSY OMMAS: `contractor-registration-pmgsy-agreements` 208,050 works with contractor and cost, `pmgsy-reports-roads` 212,663. The tender pages (bids, tender stage) are not. | Add the 33 portals to the registry only to get bids and the tender stage. Low priority: the awards are already in. |
| GePNIC "Debarment List" page (P02, D01) | 1 on each portal | **No.** Other ban lists are in: PSU lists `contractor-registration-banlists` 481 and `-banlists-in` 376, `world-bank-debarred` 1,534, medical corporation blacklists. | Check its call and whether it needs a captcha. |

## 2. Captcha only, public data: a new model is necessary

Each site uses a different captcha image. This model reads only the GePNIC image.
A new model needs about 500–2,000 labelled images of that site's captcha.
This repository has no training script, so a new model starts with one.

| Source | Catalogue | Sites | Already in the lab | Note |
|---|---|---|---|---|
| Bihar eProc 2.0 (`eproc2.bihar.gov.in`) | P10 | 1 | **Yes.** `state-tenders-bihar` 103,719 records (tenders since 2020, contracts with firm and value), last download 2026-12-10. | Nothing to do. |
| High Courts and the Supreme Court | J02 | | **Yes,** from the public AWS data sets (no captcha): `court-judgments-hc` 18,464,335, `court-judgments-hc-cases` 796,960, `court-judgments-sc` 38,397. | Nothing to do. |
| NCLT and NCLAT | | | **Yes.** `nclt-nclt-orders` 427,544, `nclt-nclt-judgements` 32,234. | Nothing to do. |
| eCourts district courts (S3WaaS court sites, `services.ecourts.gov.in`) | J04 | 724 | **No.** Only the High Courts, the Supreme Court and the PWD Delhi cases (`pwd-delhi-court-cases` 2,149) are in. | One captcha for each search. Collect only cases where a company or a government body is a party. |
| e-Jagriti consumer commissions | J07 | 1 | **No.** | The same party limit. |
| GST taxpayer search | F10 | 1 | **No.** | One captcha for each GSTIN or PAN. Look up only GSTINs that are already in tender or GeM records. |
| EPFO establishment search | F15 | 1 | **No.** The repository `s1d-labs/epfo-pf` exists, but it still has only the template code and no hub project. | One captcha for each search. |
| DGFT importer-exporter code | F17 | 1 | **No.** | Check first. The catalogue marks the captcha as not sure. |
| FSSAI licences (FoSCoS) | F18 | 1 | **No.** | Check first. The catalogue marks the captcha as not sure. |
| Udyam verification | F12 | 1 | **No.** | Check first. Some Udyam pages ask for an OTP. Stop if the search asks for one. |
| CDSCO "Not of Standard Quality" alerts | F19 | 1 | **Partly.** 6,155 alerts (2019-01 to 2026-06) in `ws_trideep.medproc.cdsco_nsq`, loaded from the MedCheck data set (CC0). No family collects them. | No captcha. Licences are not in. |
| Jal Jeevan Mission dashboards (`ejalshakti.gov.in`) | G08 | 1 | **No.** | |
| Panchayat audit reports (`auditonline.gov.in`) | none | 1 | **No.** `mgnrega-socialaudit` (7,617,129) is the MGNREGA social audit, a different source. | Mixed: some pages need a login. |
| Trade and price statistics (`ppac.gov.in`, `agriexchange.apeda.gov.in`, `fcainfoweb.nic.in`, `ftddp.dgciskol.gov.in`) | none | 4 | **No.** | Context data for price checks. Low priority. |
| Vahan and Sarathi analytics (`analytics.parivahan.gov.in`) | none | 1 | **No.** | Only the counts. Do not collect records of persons or vehicles. |

## 3. Not collected: login, OTP or bot check

| Source | Gate |
|---|---|
| 295 captcha sites that also need a login (for example pollution consent systems `*ocmms.nic.in`, state land MIS) | login |
| NeVA assembly content systems (`cms*.neva.gov.in`, 38 sites) | login. The public NeVA pages have no login; the Delhi assembly is in (`delhi-sites-assembly` 4,975) |
| AgriStack farmer registries (12 sites) | login |
| MCA company and director search (F06) | bot check (blocked from the lab). The company master is already in from other files: `mca-companies`, `mca-incorporations`, `mca-strikeoff` |
| Asian Development Bank documents | Cloudflare bot check |
| IREPS railway tenders (P11) | Check. The lab's IREPS vendor tool is on hold because it needs a person to sign in. |
| GePNIC portals with HTTP 403 (arunachaltenders, ddtenders, dnhtenders, mizoramtenders, nagalandtenders, sikkimtender) | HTTP 403 |

## 4. Not collected: private individuals

These sites need only a captcha, but their records are about private individuals:

- land records and property deeds, for example jamabandi, bhulekh, entebhoomi and `igrsup.gov.in`;
- electoral roll search (`electoralsearch.eci.gov.in`);
- ration card and PDS beneficiary lists;
- vehicle and driving licence lookups for one person.

## Not checked

- Only the GePNIC captcha was tested. The captcha type of each source in section 2 comes from the two lists, not from a test.
- An OTP can appear after the captcha. Before a family starts, test its search once by hand.
