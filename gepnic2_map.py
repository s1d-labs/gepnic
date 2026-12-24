"""GePNIC 2.0 answers -> the `details` and `list` shape of the classic crawler (parsing.COLUMNS, outcomes, bids, sections, documents).

The SQL views, the GePNIC app, jobs/ops/bid_index.py, quality.facts and the MCP read records by that shape, so one reader serves both
front ends. Values are kept as the portal wrote them, like the classic parser does.

The field-by-field mapping starts from Ajeesh's gepnic2_adapter.py (s1d-labs/gepnic pull request 4). Differences, each checked on the
484 Manipur records of 2026-12-25 and on tenders that the hub holds from both front ends:
  - ranks: the portal sends "L1" / "H1", not a digit: parsing.rank reads them (else no L1 bidder is found);
  - bids: the classic keys (bidder_name, bid_number, remarks, status_updated_on), which bid_index.py and the MCP read;
  - award: aocDetails / aocBidsList are in the summary answer already (no third call); aocDetails.tendererName is the officer;
  - outcomes: the classic labels ("Total Contract Value", "Updated By", "Work Completion Period in days" ...);
  - stage names: "Technical Opening" -> "Technical Bid Opening", "Financial Opening" -> "Financial Bid Opening";
  - documents: only files with a download code (evaluation summaries, comparative chart, AOC, corrigendum). NIT and work-item files
    are lists in `sections`, as in the classic records: the portal has no download for them after the closing date.
"""
import re

import parsing

STAGE_NAMES = {"Technical Opening": "Technical Bid Opening", "Financial Opening": "Financial Bid Opening"}


def s(v):
    return "" if v is None else str(v).strip()


def whole(v):
    v = s(v)
    return int(v) if v.isdigit() else None


def size_kb(v):
    try:
        return float(s(v).replace(",", ""))
    except ValueError:
        return None


def with_size(name, kb):
    return "" if not s(name) else s(name) + (f" ( {s(kb)} KB )" if s(kb) else "")


def filled(d):
    return {k: v for k, v in d.items() if v not in (None, "")}


def list_row(row):
    """The search row with the classic names beside the portal's own."""
    row = row or {}
    return {**row, "tender_id": s(row.get("tenderId")), "title": s(row.get("tenderTitle")), "reference_no": s(row.get("tenderRefNo")),
            "organisation_chain": s(row.get("orgChain")), "stage": s(row.get("tenderStage")) or s(row.get("searched_status"))}


def bids(summary):
    return [{"sno": s(b.get("sno")), "bid_number": s(b.get("bidderNumber")), "bidder_name": s(b.get("bidderName")),
             "submitted_date": s(b.get("bidSubmittedDate")), "status": s(b.get("bidStatus")), "remarks": s(b.get("bidReason")),
             "status_updated_on": s(b.get("bidUpdatedDate"))} for b in summary.get("bidsList") or []]


def priced_bids(summary):
    out = []
    for b in summary.get("finEvalBidsList") or []:
        num, kind = parsing.rank(s(b.get("bidRank")))
        out.append({"bid_number": s(b.get("bidNumber")), "bidder": s(b.get("tendererName") or b.get("bidder")), "value_raw": s(b.get("evaluatorValue")),
                    "value": parsing.money(s(b.get("evaluatorValue"))), "rank_raw": s(b.get("bidRank")), "rank_num": num, "rank_kind": kind})
    return out


def awarded(summary):
    return [{"bid_number": s(b.get("bidNumber")), "bidder": s(b.get("tendererName")), "currency": s(b.get("currencyName")),
             "value_raw": s(b.get("contractValue")), "value": parsing.money(s(b.get("contractValue")))}
            for b in summary.get("aocBidsList") or [] if s(b.get("tendererName"))]


def stages(process_list):
    """(rows of the status table as the classic page showed them, names of the completed stages, corrigendum files of process 3)."""
    rows, done, files = [], [], []
    for name, steps in (process_list or {}).items():
        if steps:
            rows.append({"process_or_stage": name.replace("_", " ").capitalize(), "status": ""})
        for st in steps or []:
            label = STAGE_NAMES.get(s(st.get("objectOne")), s(st.get("objectOne")))
            state = st.get("objectTwo")
            if isinstance(state, dict):                   # process 3: a retender or cancellation with its document
                files.append({**state, "label": label})
                rows.append({"process_or_stage": label, "status": ""})
                continue
            rows.append({"process_or_stage": label, "status": "done" if state == "Completed" else s(state)})
            if state == "Completed" and label:
                done.append(label)
    return rows, done, files


def opening(o, kind):
    o = o or {}
    out = filled({"Type": kind, "Summary": s(o.get("summary")), "Document": s(o.get("summaryDoc")), "Updated By": s(o.get("opener")),
                  "Updated On": s(o.get("updatedDate"))}) if o else {}
    if out and o.get("viewBoq") and o.get("boqDocCode"):
        out["BOQ Comparative Chart"] = "BOQ Comparative Chart"
    return out


def bid_openings(summary):
    """The two opening blocks. A tender with one cover has its only (financial) opening in technicalOpeningSummary, with summaryType Finance."""
    tech, fin = summary.get("technicalOpeningSummary") or {}, summary.get("financialOpeningSummary") or {}
    if s(tech.get("summaryType")).lower().startswith("fin"):
        tech, fin = {}, fin or tech
    return {"technical_opening": opening(tech, "Technical"), "finance_opening": opening(fin, "Finance")}


def evaluation(e, updated="Updated On"):
    e = e or {}
    return filled({"Document": with_size(e.get("fileName"), e.get("fileSize")), "Updated By": s(e.get("uploadedBy")), updated: s(e.get("uploadedDate")),
                   "Committee Members": s(e.get("committeeAdd")), "Committee Chairperson/Co-ordinator Name": s(e.get("chairpersonName")),
                   "Committee Chairperson/Co-ordinator Type": s(e.get("chairpersonType")),
                   "Financial Bid Opening Date": s(e.get("financialBidOpeningDate"))}) if e else {}


def contract_value(a):
    v = s(a.get("contractValue"))
    return f"{s(a.get('currencyName')) or 'INR'} {v}" if v else ""


def aoc_block(a):
    a = a or {}
    return filled({"Contract Date": s(a.get("contractDate")), "Total Contract Value": contract_value(a), "AOC Description": s(a.get("description")),
                   "Work Completion Period in days": s(a.get("completionPeriod")), "AOC document": with_size(a.get("fileName"), a.get("fileSize")),
                   "Updated By": s(a.get("tendererName")), "Updated on": s(a.get("signedDate"))})


def downloads(summary, stage_files):
    """The files that carry a download code, under the names and kinds of the classic crawler: status "not_fetched" until downloaded."""
    out, seen = [], set()

    def add(name, code, kind, kb=None, holder=None):
        name, code = s(name), s(code)
        if not code or name in ("", "--", "None") or (name, code) in seen:         # "None": the page shows it when no file was uploaded
            return
        seen.add((name, code))
        kb = size_kb(kb)
        out.append({"name": name, "kind": kind, "status": "not_fetched", "doc_code": code,
                    "declared_bytes": round(kb * 1024) if kb is not None else None, **({"download_id": s(holder)} if holder else {})})

    tech, fin = summary.get("technicalOpeningSummary") or {}, summary.get("financialOpeningSummary") or {}
    te, fe, aoc = (summary.get(k) or {} for k in ("technicalEvalSummary", "financialEvalSummary", "aocDetails"))
    add(tech.get("summaryDoc"), tech.get("docCode"), "evaluation_summary")
    add(te.get("fileName"), te.get("docCode"), "evaluation_summary", te.get("fileSize"))
    add(fin.get("summaryDoc"), fin.get("docCode"), "evaluation_summary")
    for o in (fin, tech):                                 # a single-cover tender has its chart on the technical opening
        if o.get("viewBoq"):
            add(o.get("boqFileName"), o.get("boqDocCode"), "boq_comparative_chart")
    add(fe.get("fileName"), fe.get("docCode"), "evaluation_summary", fe.get("fileSize"))
    add(aoc.get("fileName"), aoc.get("docCode"), "document")          # its fileSize repeats the financial summary's: not used
    for f in stage_files:
        add(f.get("fileName"), f.get("docCode"), "status_document", f.get("docsize"), f.get("workitemId") or f.get("workItemArcId"))      # stored under the corrigendum's own id
    for f in summary.get("tenderRevocationSummaryList") or []:
        add(f.get("fileName"), f.get("docCode"), "document", f.get("fileSize"), f.get("workItemArcId"))
    return out


def sections(other, basic):
    docs = lambda key, typed: [{"no": s(d.get("id")), **({"type": s(d.get("documentType"))} if typed else {}), "name": s(d.get("documentName")),
                                "description": s(d.get("description")), "size_kb": size_kb(d.get("docSize"))} for d in other.get(key) or []]
    kinds = lambda key, mode: [{"mode": mode, "type": s(p if isinstance(p, str) else p.get("instrumentType") or p.get("paymentInstrument"))}
                               for p in other.get(key) or [] if p]
    return {"nit_documents": docs("nitDocuments", False),
            "work_item_documents": docs("workItemDocuments", True) + docs("ndaDocuments", True) + docs("preBidMeetingDocuments", True),
            "covers": [{"no": s(c.get("sno")), "cover": s(c.get("coverType")), "document_type": s(d.get("docType")), "description": s(d.get("coverDesc"))}
                       for c in other.get("tenderCoverDocuments") or [] for d in c.get("documentDTOList") or []],
            "payment_instruments": [p for p in kinds("offlinePayments", "Offline") if p["type"]],
            "corrigenda": [{"no": s(c.get("id")), "title": s(c.get("corrigendumTitle")), "type": s(c.get("corrigendumType"))}
                           for c in other.get("tenderCorrigendums") or []],
            "corrigendum_history_link": bool(other.get("tenderCorrigendums")), "cover_count": whole(basic.get("noOfCovers"))}


def classic_details(info, answer, row=None):
    """{"fields", "outcomes", "bids", "sections", "documents"} from the tender-info-details and get-tender-summary-list answers.
    The stage comes from the search row: the details answer gives the last step before a cancellation ("Evaluated_Financial" for a
    cancelled tender), the row gives the stage in the words of the classic list ("Cancelled")."""
    td, other = info.get("tenderDetails") or {}, info.get("tenderOtherInfo") or {}
    basic, fee, emd, work, dates, tia = (other.get(k) or {} for k in ("tenderBasicDetails", "tenderFeeDetails", "emdfeeDetails",
                                                                      "tenderWorkItemDetails", "tenderCriticalDates", "tenderInvitingAuthority"))
    summary = (answer or {}).get("tenderSummaryOtherDetails") or {}
    tid, chain = s(td.get("tenderId")), s(td.get("orgChain"))
    title = s(td.get("tenderTitle"))
    bid_rows, fin, awd = bids(summary), priced_bids(summary), awarded(summary)
    has_list = bool(bid_rows) or bool(summary.get("showBidList") and summary.get("bidsList") is not None)
    stage_rows, done, stage_files = stages((answer or {}).get("tenderProcessList"))
    docs = downloads(summary, stage_files)
    aoc = summary.get("aocDetails") or {}
    total = contract_value(aoc)
    winners = [a["bidder"] for a in awd]
    awarded_sum = round(sum(a["value"] for a in awd if a["value"] is not None and (a["currency"] or "INR").upper() == "INR"), 2) if awd else None
    priced = [b for b in fin if b["value"] is not None]
    l1 = [b for b in fin if b["rank_num"] == 1 and b["rank_kind"] in ("L", "H", "R", "rate_low", "rate_up")]
    inferred = not l1 and len(priced) == 1
    if inferred:
        l1 = priced
    kinds = {d["kind"] for d in docs}
    f = {
        "tender_id": tid, "org_id": "", "org_name": chain.split("||")[0].strip(), "org_chain": chain, "tender_ref_no": s(td.get("tenderRefNo")),
        "tender_title": title, "stage": list_row(row)["stage"] or s(td.get("tenderStage")), "sno": "", "view_link": "",
        "tender_type": s(basic.get("tenderType")), "form_of_contract": s(basic.get("formOfContract") or td.get("formOfContract")),
        "tender_category": s(basic.get("tenderCategory")), "no_of_covers": whole(basic.get("noOfCovers")), "payment_mode": s(basic.get("paymentMode")),
        "is_multi_currency_boq": s(basic.get("isAllowMultiCurrencyForBOQ")), "is_multi_currency_fee": s(basic.get("isAllowMultiCurrencyForFee")),
        "allow_two_stage_bidding": s(basic.get("isAllowTwoStageBidding")), "withdrawal_allowed": s(basic.get("isAllowWithdrawl")),
        "general_tech_eval_allowed": s(basic.get("isAllowGte")), "itemwise_tech_eval_allowed": s(basic.get("isAllowItemwiseTechEval")),
        "tender_fee": s(fee.get("tenderFee")), "fee_payable_to": s(fee.get("feePayableTo")), "fee_payable_at": s(fee.get("feePayableAt")),
        "tender_fee_exemption_allowed": s(fee.get("exemptionAllowed")),
        "emd_amount": s(emd.get("emdAmount")), "emd_fee_type": s(emd.get("emdFeeType")), "emd_percentage": s(emd.get("emdPercentage")),
        "emd_exemption_allowed": s(emd.get("emdExemptionAllowed")), "emd_payable_to": s(emd.get("emdPayableTo")), "emd_payable_at": s(emd.get("emdPayableAt")),
        "work_description": s(work.get("workDescription")) or title, "pre_qualification": s(work.get("preQualDetails")), "iem_remarks": s(work.get("remarks")),
        "tender_value": s(work.get("tenderValue")), "product_category": s(work.get("productCategory")), "sub_category": s(work.get("productSubCategory")),
        "contract_type": s(work.get("contractType")), "bid_validity_days": whole(work.get("bidValidity")), "period_of_work_days": whole(work.get("periodOfWork")),
        "location": s(work.get("location")), "pincode": s(work.get("pincode")),
        "pre_bid_meeting_place": s(work.get("prebidMeetingPlace")), "pre_bid_meeting_address": s(work.get("prebidMeetingAddress")),
        "pre_bid_meeting_date": s(work.get("preBidMeetingDate") or dates.get("preBidMeetingDate")), "bid_opening_place": s(work.get("bidOpeningPlace")),
        "published_date": s(dates.get("publishDate") or basic.get("publishDate")), "bid_opening_date": s(dates.get("bidOpeningDate")),
        "bid_download_start_date": s(dates.get("docSaleStartDate")), "bid_download_end_date": s(dates.get("docSaleEndDate")),
        "clarification_start_date": s(dates.get("clarificationStartDate")), "clarification_end_date": s(dates.get("clarificationEndDate")),
        "bid_submission_start_date": s(dates.get("bidSubStartDate")), "bid_submission_end_date": s(dates.get("bidSubEndDate")),
        "tia_name": s(tia.get("invitingOfficer")), "tia_address": s(tia.get("invitingOfficerAddress")),
        "bids_count": len(bid_rows) if has_list else None,
        "qualified_bids_count": sum(1 for b in bid_rows if b["status"].lower().startswith(parsing.QUALIFIED_STATUSES)) if has_list else None,
        "winner_bidder_name": "; ".join(winners), "awarded_value": total or (str(awarded_sum) if awarded_sum is not None else ""),
        "award_date": s(aoc.get("contractDate")), "has_boq_chart": int("boq_comparative_chart" in kinds),
        "has_tech_summary": int(any(re.search("techsummary|technical", d["name"]) for d in docs)),
        "financial_bid_opening_date": s(dates.get("finBidOpeningDate")),
        "contract_value_aoc_total": parsing.money(total), "aoc_currency": s(aoc.get("currencyName")).upper(),
        "awarded_value_sum": awarded_sum, "winners": winners, "priced_bidders": len(priced) if fin else None,
        "l1_bidder_name": "; ".join(b["bidder"] for b in l1), "l1_bid_value": l1[0]["value"] if len(l1) == 1 else None,
        "l1_rank_raw": "; ".join(b["rank_raw"] for b in l1), "l1_inferred": inferred,
        "stage_done": done, "last_stage_completed": done[-1] if done else "", "date_flags": [],
    }
    f["date_flags"] = parsing.date_flags(tid, f)
    assert list(f) == parsing.COLUMNS
    openings = bid_openings(summary)
    outcomes = {"tender_id": tid, "stages": stage_rows, "technical_opening": openings["technical_opening"],
                "technical_evaluation": evaluation(summary.get("technicalEvalSummary")), "finance_opening": openings["finance_opening"],
                "finance_evaluation": evaluation(summary.get("financialEvalSummary"), "Updated on"), "aoc": aoc_block(aoc),
                "commercial_files": [d["name"] for d in docs], "additional_sections": {}, "finance_bid_list": fin, "awarded_list": awd,
                "stage_done": done, "has_bids_list": has_list}
    msg = [s(m.get("stringValue")) for m in summary.get("tenderCancellationMsg") or [] if isinstance(m, dict)]
    if msg:
        outcomes["additional_sections"]["Tender Cancellation"] = [["Message", m] for m in msg]
    return {"fields": f, "outcomes": outcomes, "bids": bid_rows, "sections": sections(other, basic), "documents": docs}
