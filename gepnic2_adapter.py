"""Map GePNIC 2.x JSON (list row + tender-info-details + summary + AOC) onto the
September-2026 record shape used by the classic crawler (parsing.COLUMNS, 75 fields).

Field-diff summary (full report: docs/gepnic_2x/SCHEMA_MAPPING.md):
  direct   — most detail fields (fee/EMD/dates/workitem/docs metadata) exist under
             cleaner JSON names; values kept as the portal wrote them, like classic.
  renamed  — e.g. docSaleStartDate -> bid_download_start_date,
             invitingOfficer -> tia_name, evaluatorValue -> bid value.
  derived  — sno (offset+index), org_id (org-list mapping), has_boq_chart/
             has_tech_summary (from doc names), stage_done (process lists),
             date_flags (parsing.date_flags, reused).
  missing  — view_link has no stable URL (SPA route + opaque workItemId instead);
             document bytes come from the validate-then-GET download flow.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import parsing  # noqa: E402  (COLUMNS, money, date_flags — the September contract)


def _s(v):
    return "" if v is None else str(v)


def _int(v):
    s = "" if v is None else str(v).strip()
    return int(s) if s.isdigit() else None


def _doc_entries(detail_other):
    entries = []
    for coll, kind in (("nitDocuments", "nit_document"), ("workItemDocuments", "work_item_document"),
                       ("ndaDocuments", "nda_document")):
        for doc in (detail_other.get(coll) or []):
            size_kb = doc.get("docSize")
            entries.append({
                "name": doc.get("documentName") or "",
                "kind": doc.get("documentType") or kind,
                "declared_bytes": round(float(size_kb) * 1024) if isinstance(size_kb, (int, float)) else None,
                "doc_size_kb": size_kb,
                "description": doc.get("description") or "",
                "signed_by": doc.get("signedBy") or "",
                "signed_date": doc.get("signedDate") or "",
                "doc_code": doc.get("docCode") or "",
                "document_id": doc.get("id"),
                "collection": coll,
            })
    return entries


def map_tender(list_row, detail, summary=None, aoc=None, org_id="", org_name="",
               sno="", view_link="", window=None, host=""):
    """Returns the classic-shaped record dict (see crawl.py hub.record payload)."""
    td = (detail or {}).get("tenderDetails") or {}
    oi = (detail or {}).get("tenderOtherInfo") or {}
    basic = oi.get("tenderBasicDetails") or {}
    fee = oi.get("tenderFeeDetails") or {}
    emd = oi.get("emdfeeDetails") or {}
    work = oi.get("tenderWorkItemDetails") or {}
    dates = oi.get("tenderCriticalDates") or {}
    tia = oi.get("tenderInvitingAuthority") or {}
    summ = ((summary or {}).get("tenderSummaryOtherDetails") or {})
    tech_summ = summ.get("technicalEvalSummary") or {}

    tender_id = td.get("tenderId") or (list_row or {}).get("tenderId") or ""
    org_chain = td.get("orgChain") or (list_row or {}).get("orgChain") or ""
    if not org_name and org_chain:
        org_name = org_chain.split("||")[-1].strip()
    tender_title = td.get("tenderTitle") or (list_row or {}).get("tenderTitle") or ""

    # ---- bids / award outcomes (summary + AOC endpoints) ----
    bids_list = [{"bidder": b.get("bidderName") or "", "status": b.get("bidStatus") or "",
                  "reason": b.get("bidReason") or "", "bidder_number": b.get("bidderNumber"),
                  "submitted_date": b.get("bidSubmittedDate") or "",
                  "updated_date": b.get("bidUpdatedDate") or "", "id": b.get("id") or ""}
                 for b in (summ.get("bidsList") or [])]
    fin_list = []
    for b in (summ.get("finEvalBidsList") or []):
        reason = (b.get("finReason") or b.get("techReason") or "")
        fin_list.append({
            "bidder": b.get("tendererName") or b.get("bidder") or "",
            "rank_raw": _s(b.get("bidRank")), "rank_num": _int(b.get("bidRank")),
            "rank_kind": "L" if reason == "Lowest" else ("H" if reason == "Highest" else ""),
            "value": parsing.money(b.get("evaluatorValue")),
            "currency": (aoc or {}).get("bidsAocList", {}).get("currencyName") or "",
            "status": b.get("status") or "", "place_date": b.get("placeDate") or "",
            "opener": b.get("opener") or ""})
    awarded_list = [{"bidder": b.get("tendererName") or "",
                     "value": parsing.money(b.get("contractValue")),
                     "currency": b.get("currencyName") or "",
                     "contract_date": b.get("contractDate") or ""}
                    for b in ((aoc or {}).get("bidsList") or []) if b.get("tendererName")]
    if not awarded_list:
        awarded_list = [{"bidder": b["bidder"], "value": b["value"], "currency": b["currency"],
                         "contract_date": ""} for b in fin_list if "Accepted" in b["status"] and b["bidder"]]
    winners = [w["bidder"] for w in awarded_list if w["bidder"]]
    awarded_sum = round(sum(w["value"] for w in awarded_list
                            if w["value"] is not None and (w["currency"] or "INR").upper() in ("INR", "")), 2) if awarded_list else None
    priced = [b for b in fin_list if b["value"] is not None]
    l1 = [b for b in fin_list if b["rank_num"] == 1 and b["rank_kind"] in ("L", "H", "R", "rate_low", "rate_up")]
    inferred = False
    if not l1 and len(priced) == 1:
        l1, inferred = priced, True
    aoc_list = (aoc or {}).get("bidsAocList") or {}
    aoc_total_raw = _s(aoc_list.get("contractValue"))
    stage_done = []
    for proc in ((summary or {}).get("tenderProcessList") or {}).values():
        for st in (proc or []):
            if (st or {}).get("objectTwo") == "Completed" and st.get("objectOne"):
                stage_done.append(st["objectOne"])

    doc_entries = _doc_entries(oi)
    doc_names = [e["name"] for e in doc_entries]
    commercial_files = [n for n in doc_names if any(k in n.lower() for k in ("boq", "comparative", "techsummary", "technical"))]

    fields = {
        "tender_id": tender_id, "org_id": _s(org_id), "org_name": org_name, "org_chain": org_chain,
        "tender_ref_no": td.get("tenderRefNo") or (list_row or {}).get("tenderRefNo") or "",
        "tender_title": tender_title, "stage": td.get("tenderStage") or (list_row or {}).get("tenderStage") or "",
        "sno": sno, "view_link": view_link or (f"https://{host}/#/TenderStatusView" if host else ""),
        "tender_type": _s(basic.get("tenderType")), "form_of_contract": _s(basic.get("formOfContract") or td.get("formOfContract")),
        "tender_category": _s(basic.get("tenderCategory")), "no_of_covers": _int(basic.get("noOfCovers")),
        "payment_mode": _s(basic.get("paymentMode")),
        "is_multi_currency_boq": _s(basic.get("isAllowMultiCurrencyForBOQ")),
        "is_multi_currency_fee": _s(basic.get("isAllowMultiCurrencyForFee")),
        "allow_two_stage_bidding": _s(basic.get("isAllowTwoStageBidding")),
        "withdrawal_allowed": _s(basic.get("isAllowWithdrawl")),
        "general_tech_eval_allowed": _s(basic.get("isAllowGte")),
        "itemwise_tech_eval_allowed": _s(basic.get("isAllowItemwiseTechEval")),
        "tender_fee": _s(fee.get("tenderFee")), "fee_payable_to": _s(fee.get("feePayableTo")),
        "fee_payable_at": _s(fee.get("feePayableAt")), "tender_fee_exemption_allowed": _s(fee.get("exemptionAllowed")),
        "emd_amount": _s(emd.get("emdAmount")), "emd_fee_type": _s(emd.get("emdFeeType")),
        "emd_percentage": _s(emd.get("emdPercentage")), "emd_exemption_allowed": _s(emd.get("emdExemptionAllowed")),
        "emd_payable_to": _s(emd.get("emdPayableTo")), "emd_payable_at": _s(emd.get("emdPayableAt")),
        "work_description": _s(work.get("workDescription")) or tender_title,
        "pre_qualification": _s(work.get("preQualDetails")),
        "iem_remarks": _s(work.get("remarks")),
        "tender_value": _s(work.get("tenderValue")), "product_category": _s(work.get("productCategory")),
        "sub_category": _s(work.get("productSubCategory")), "contract_type": _s(work.get("contractType")),
        "bid_validity_days": _int(work.get("bidValidity")), "period_of_work_days": _int(work.get("periodOfWork")),
        "location": _s(work.get("location")), "pincode": _s(work.get("pincode")),
        "pre_bid_meeting_place": _s(work.get("prebidMeetingPlace")), "pre_bid_meeting_address": _s(work.get("prebidMeetingAddress")),
        "pre_bid_meeting_date": _s(work.get("preBidMeetingDate") or work.get("prebidMeetingDate")),
        "bid_opening_place": _s(work.get("bidOpeningPlace")),
        "published_date": _s(dates.get("publishDate")), "bid_opening_date": _s(dates.get("bidOpeningDate")),
        "bid_download_start_date": _s(dates.get("docSaleStartDate")), "bid_download_end_date": _s(dates.get("docSaleEndDate")),
        "clarification_start_date": _s(dates.get("clarificationStartDate")),
        "clarification_end_date": _s(dates.get("clarificationEndDate")),
        "bid_submission_start_date": _s(dates.get("bidSubStartDate")), "bid_submission_end_date": _s(dates.get("bidSubEndDate")),
        "tia_name": _s(tia.get("invitingOfficer")), "tia_address": _s(tia.get("invitingOfficerAddress")),
        "bids_count": len(bids_list) if bids_list else None,
        "qualified_bids_count": sum(1 for b in bids_list if b["status"].strip().lower().startswith(parsing.QUALIFIED_STATUSES)) if bids_list else None,
        "winner_bidder_name": "; ".join(winners),
        "awarded_value": aoc_total_raw or (str(awarded_sum) if awarded_sum is not None else ""),
        "award_date": _s(aoc_list.get("contractDate")),
        "has_boq_chart": 1 if any("BOQ" in n.upper() or "Comparative" in n for n in doc_names) else 0,
        "has_tech_summary": 1 if any("techsummary" in n.lower() or "technical" in n.lower() for n in doc_names) or bool(tech_summ.get("fileName")) else 0,
        "financial_bid_opening_date": _s(dates.get("finBidOpeningDate") or tech_summ.get("financialBidOpeningDate")),
        "contract_value_aoc_total": parsing.money(aoc_total_raw),
        "aoc_currency": _s(aoc_list.get("currencyName")),
        "awarded_value_sum": awarded_sum, "winners": winners,
        "priced_bidders": len(priced) if fin_list else None,
        "l1_bidder_name": "; ".join(b["bidder"] for b in l1),
        "l1_bid_value": l1[0]["value"] if len(l1) == 1 else None,
        "l1_rank_raw": "; ".join(b["rank_raw"] for b in l1), "l1_inferred": inferred,
        "stage_done": stage_done, "last_stage_completed": stage_done[-1] if stage_done else "",
        "date_flags": [],
    }
    fields["date_flags"] = parsing.date_flags(tender_id, fields)
    assert list(fields) == parsing.COLUMNS, "field order drifted from September COLUMNS"

    outcomes = {"tender_id": tender_id, "bids_list": bids_list, "stages": [],
                "technical_opening": {}, "technical_evaluation": tech_summ,
                "finance_opening": {}, "finance_evaluation": summ.get("finEvalBidsList") or [],
                "aoc": {"Contract Date": _s(aoc_list.get("contractDate")),
                        "Total Contract Value": aoc_total_raw,
                        "Contractor Name": winners[0] if winners else ""},
                "commercial_files": commercial_files, "additional_sections": {},
                "finance_bid_list": fin_list, "awarded_list": awarded_list,
                "stage_done": stage_done, "has_bids_list": bool(bids_list)}
    sections = {
        "nit_documents": [e for e in doc_entries if e["collection"] == "nitDocuments"],
        "work_item_documents": [e for e in doc_entries if e["collection"] != "nitDocuments"],
        "covers": [{"cover_type": c.get("coverType"), "sno": c.get("sno"),
                    "documents": [{"cover_no": d.get("coverNo"), "cover_desc": d.get("coverDesc"),
                                   "cover_type": d.get("coverType"), "doc_type": d.get("docType")}
                                  for d in (c.get("documentDTOList") or [])]}
                   for c in (oi.get("tenderCoverDocuments") or [])],
        "payment_instruments": ([{"instrument": p.get("paymentInstrument")} for p in (oi.get("offlinePayments") or [])]
                                + [{"instrument": b} for b in (oi.get("onlineBankers") or [])]),
        "corrigenda": oi.get("tenderCorrigendums") or [],
        "corrigendum_history_link": bool(oi.get("tenderCorrigendums")),
        "cover_count": _int(basic.get("noOfCovers")),
    }
    details = {"fields": fields, "outcomes": outcomes, "sections": sections,
               "documents": doc_entries, "bids": bids_list,
               "doc_down_block": bool(oi.get("docDownBlock")),
               "download_alert": oi.get("showAlertMsg") or ""}
    return {"tender_id": tender_id, "org_id": _s(org_id), "org_name": org_name,
            "window": window if window is not None else [fields["stage"], sno],
            "list": list_row or {}, "details": details}
