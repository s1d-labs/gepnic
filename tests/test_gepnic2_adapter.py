import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import gepnic2_adapter
import parsing

LIST_ROW = {"id": "yeXgeRokKaif6orW6KQB3g", "tenderId": "2026_TCML_3472_1",
            "tenderRefNo": "No. 02/02/2019-TCML(Pt 18)", "tenderTitle": "Water Amusement Park",
            "orgChain": "Tourism Corporation of Manipur Limited", "tenderStage": "To_be_Opened",
            "packetNumber": 2, "tenderStatus": "Published", "twoStageTender": False}

DETAIL = {
    "tenderDetails": {"id": "yeXgeRokKaif6orW6KQB3g", "tenderId": "2026_TCML_3472_1",
                      "tenderRefNo": "No. 02/02/2019-TCML(Pt 18)", "tenderTitle": "Water Amusement Park",
                      "orgChain": "Tourism Corporation of Manipur Limited", "tenderBasicId": "cXtrRYt6scq4kYXdfFa2cg",
                      "tenderStage": "To_be_Opened", "formOfContract": "Works", "packetNumber": 2,
                      "boTypeId": 3, "tenderStatus": "Published", "enableTemplateDetail": "Yes", "twoStageTender": False},
    "tenderOtherInfo": {
        "tenderBasicDetails": {"tenderType": "Open Tender", "tenderCategory": "Services", "isAllowGte": "No",
                               "paymentMode": "Offline", "isAllowMultiCurrencyForBOQ": "No",
                               "isAllowMultiCurrencyForFee": "No", "isAllowTwoStageBidding": "No",
                               "isAllowWithdrawl": "Yes", "formOfContract": "Works", "noOfCovers": 2,
                               "isAllowItemwiseTechEval": "No", "publishDate": "11-Sep-2026 06:00 PM"},
        "tenderFeeDetails": {"tenderFee": "5,000", "feePayableTo": "Project Director TCML",
                             "feePayableAt": "Imphal.", "exemptionAllowed": "No"},
        "emdfeeDetails": {"emdAmount": "48,00,000", "emdFeeType": "fixed", "emdPercentage": "NA",
                          "emdExemptionAllowed": "No", "emdPayableTo": "Project Director TCML", "emdPayableAt": "Imphal."},
        "tenderWorkItemDetails": {"workDescription": "Water Amusement Park", "preQualDetails": "Please refer Tender documents.",
                                  "remarks": "NA", "tenderValue": "NA", "productCategory": "Miscellaneous Services",
                                  "productSubCategory": None, "contractType": "Tender", "bidValidity": 90,
                                  "periodOfWork": "NA", "location": "As Per Tender Document", "pincode": 795001,
                                  "prebidMeetingPlace": "Imphal", "prebidMeetingAddress": "Directorate of Tourism",
                                  "preBidMeetingDate": "18-Sep-2026 11:00 AM", "bidOpeningPlace": "Imphal"},
        "tenderCriticalDates": {"publishDate": "11-Sep-2026 06:00 PM", "docSaleStartDate": "11-Sep-2026 06:00 PM",
                                "docSaleEndDate": "30-Sep-2026 05:00 PM", "clarificationStartDate": "NA",
                                "clarificationEndDate": "NA", "bidSubStartDate": "11-Sep-2026 06:00 PM",
                                "bidSubEndDate": "30-Sep-2026 05:00 PM", "bidOpeningDate": "01-Oct-2026 03:00 PM",
                                "finBidOpeningDate": None},
        "nitDocuments": [{"id": 1, "documentName": "Tendernotice_1.pdf", "description": "NIT", "docSize": 92.67,
                          "signedBy": "W C SINGH", "signedDate": "11-Sep-2026 05:12 PM"}],
        "workItemDocuments": [{"id": 1, "documentType": "Tender Documents", "documentName": "RFP.pdf",
                               "description": "RFP", "docSize": 3123.24, "docCode": "Px0KAn02fTSBp2I7yQDcHg",
                               "signedBy": "W C SINGH", "signedDate": "11-Sep-2026 05:20 PM"}],
        "tenderCoverDocuments": [{"coverType": "Fee/PreQual/Technical", "sno": 1,
                                  "documentDTOList": [{"coverNo": "uIzLkrQNr7_VoGDTIWq09g", "coverType": "Fee/PreQual/Technical",
                                                       "coverDesc": "Fee and EMD", "docType": ".pdf"}]}],
        "offlinePayments": [{"id": 1, "paymentInstrument": "DD - Demand Draft"}], "onlineBankers": [],
        "tenderInvitingAuthority": {"invitingOfficer": "Project Director TCML Manipur.",
                                    "invitingOfficerAddress": "Directorate of Tourism North AOC Imphal, Manipur."},
        "docDownBlock": True, "showAlertMsg": "Document download date is over", "tenderCorrigendums": []},
}

SUMMARY = {"tenderProcessList": {"process_1": [{"objectOne": "Technical Opening", "objectTwo": "Completed"}],
                                 "process_2": [{"objectOne": "Financial Opening", "objectTwo": "Completed"},
                                               {"objectOne": "AOC", "objectTwo": "Completed"}]},
           "tenderSummaryOtherDetails": {
               "bidsList": [{"bidderName": "Lunkhoneh", "bidStatus": "Rejected-AOC", "bidReason": "L2"},
                            {"bidderName": "Tualzakhup Special Contractor", "bidStatus": "Accepted-AOC", "bidReason": "L1"}],
               "finEvalBidsList": [{"bidRank": "1", "tendererName": "Tualzakhup Special Contractor",
                                    "status": "Accepted-AOC", "finReason": "Lowest", "evaluatorValue": "4,40,60,006.91"},
                                   {"bidRank": "2", "tendererName": "Lunkhoneh", "status": "Rejected-AOC",
                                    "finReason": "Highest", "evaluatorValue": "4,41,92,614.38"}],
               "technicalEvalSummary": {"financialBidOpeningDate": "29-Jan-2026 03:35 PM", "fileName": "techsummary_3500.pdf"}}}

AOC = {"bidsAocList": {"contractDate": "22-Mar-2026", "contractValue": "44,060,006.91", "currencyName": "INR"},
       "bidsList": [{"tendererName": "Tualzakhup Special Contractor", "contractValue": "44,060,006.91", "currencyName": "INR"}]}


def test_adapter_maps_to_september_columns():
    rec = gepnic2_adapter.map_tender(LIST_ROW, DETAIL, summary=SUMMARY, aoc=AOC,
                                     org_id="33", sno="1", host="manipurtenders.gov.in")
    f = rec["details"]["fields"]
    assert list(f) == parsing.COLUMNS
    assert f["tender_id"] == "2026_TCML_3472_1" and f["org_id"] == "33"
    assert f["tender_type"] == "Open Tender" and f["form_of_contract"] == "Works"
    assert f["no_of_covers"] == 2 and f["tender_fee"] == "5,000" and f["emd_amount"] == "48,00,000"
    assert f["bid_validity_days"] == 90 and f["period_of_work_days"] is None
    assert f["published_date"] == "11-Sep-2026 06:00 PM"
    assert f["bid_download_end_date"] == "30-Sep-2026 05:00 PM"
    assert f["tia_name"].startswith("Project Director")
    assert f["bids_count"] == 2 and f["qualified_bids_count"] == 1
    assert f["winner_bidder_name"] == "Tualzakhup Special Contractor"
    assert f["awarded_value"] == "44,060,006.91" and f["award_date"] == "22-Mar-2026"
    assert f["contract_value_aoc_total"] == 44060006.91 and f["awarded_value_sum"] == 44060006.91
    assert f["l1_bidder_name"] == "Tualzakhup Special Contractor" and f["l1_bid_value"] == 44060006.91
    assert f["financial_bid_opening_date"] == "29-Jan-2026 03:35 PM"
    assert f["has_tech_summary"] == 1
    assert f["stage_done"] == ["Technical Opening", "Financial Opening", "AOC"]
    docs = rec["details"]["documents"]
    assert docs[0]["name"] == "Tendernotice_1.pdf" and docs[0]["declared_bytes"] == round(92.67 * 1024)
    assert docs[1]["doc_code"] == "Px0KAn02fTSBp2I7yQDcHg"
    assert rec["details"]["sections"]["covers"][0]["documents"][0]["cover_desc"] == "Fee and EMD"
    assert rec["details"]["doc_down_block"] is True


def test_adapter_without_summary_or_aoc():
    rec = gepnic2_adapter.map_tender(LIST_ROW, DETAIL, host="manipurtenders.gov.in")
    f = rec["details"]["fields"]
    assert list(f) == parsing.COLUMNS
    assert f["bids_count"] is None and f["winner_bidder_name"] == "" and f["awarded_value_sum"] is None
    assert f["date_flags"] == []
