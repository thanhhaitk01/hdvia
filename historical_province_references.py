"""Historical province reference inventory, separate from current boundaries.
No network access, automatic collection, or verified factual claims.
Mapping baseline: Resolution 202/2025/QH15, June 12, 2025.
"""
from copy import deepcopy
DIRECTORY="https://vuthuvien.bvhttdl.gov.vn/thu-vien-quoc-gia-viet-nam-thu-vien-tinh-thanh-pho-truc-thuoc-trung-uong/"
LEGAL="https://xaydungchinhsach.chinhphu.vn/toan-van-nghi-quyet-so-202-2025-qh15-ve-sap-xep-don-vi-hanh-chinh-cap-tinh-119250612174148722.htm"
GROUPS=[["01","Hà Nội",["Hà Nội"]],["04","Cao Bằng",["Cao Bằng"]],["08","Tuyên Quang",["Tuyên Quang","Hà Giang"]],["11","Điện Biên",["Điện Biên"]],["12","Lai Châu",["Lai Châu"]],["14","Sơn La",["Sơn La"]],["15","Lào Cai",["Lào Cai","Yên Bái"]],["19","Thái Nguyên",["Thái Nguyên","Bắc Kạn"]],["20","Lạng Sơn",["Lạng Sơn"]],["22","Quảng Ninh",["Quảng Ninh"]],["24","Bắc Ninh",["Bắc Ninh","Bắc Giang"]],["25","Phú Thọ",["Phú Thọ","Vĩnh Phúc","Hòa Bình"]],["31","Hải Phòng",["Hải Phòng","Hải Dương"]],["33","Hưng Yên",["Hưng Yên","Thái Bình"]],["37","Ninh Bình",["Ninh Bình","Hà Nam","Nam Định"]],["38","Thanh Hóa",["Thanh Hóa"]],["40","Nghệ An",["Nghệ An"]],["42","Hà Tĩnh",["Hà Tĩnh"]],["44","Quảng Trị",["Quảng Trị","Quảng Bình"]],["46","Huế",["Huế"]],["48","Đà Nẵng",["Đà Nẵng","Quảng Nam"]],["51","Quảng Ngãi",["Quảng Ngãi","Kon Tum"]],["52","Gia Lai",["Gia Lai","Bình Định"]],["56","Khánh Hòa",["Khánh Hòa","Ninh Thuận"]],["66","Đắk Lắk",["Đắk Lắk","Phú Yên"]],["68","Lâm Đồng",["Lâm Đồng","Đắk Nông","Bình Thuận"]],["75","Đồng Nai",["Đồng Nai","Bình Phước"]],["79","Hồ Chí Minh",["Hồ Chí Minh","Bình Dương","Bà Rịa - Vũng Tàu"]],["80","Tây Ninh",["Tây Ninh","Long An"]],["82","Đồng Tháp",["Đồng Tháp","Tiền Giang"]],["86","Vĩnh Long",["Vĩnh Long","Bến Tre","Trà Vinh"]],["91","An Giang",["An Giang","Kiên Giang"]],["92","Cần Thơ",["Cần Thơ","Sóc Trăng","Hậu Giang"]],["96","Cà Mau",["Cà Mau","Bạc Liêu"]]]
LIBRARY_LOCATORS_AS_LISTED={"An Giang":"thuvienangiang.com","Bà Rịa - Vũng Tàu":"http://www.thuvienbrvt.com.vn; http://www.thuvienbrvt.vn","Bạc Liêu":"http://www.thuvienbaclieu.org.vn","Bắc Giang":"thuvienbacgiang.gov.vn","Bình Định":"pbl.vn /thuvienbinhdinh.com","Bình Phước":"thuvienbinhphuoc.org.vn","Cà Mau":"thuvien.camau.gov.vn","Đắk Lắk":"thuviendaklak.org.vn","Đắk Nông":"thuvien.daknong.gov.vn","Đồng Nai":"thuviendongnai.gov.vn","Đồng Tháp":"http://www.thuviendongthap.com","Gia Lai":"thuvientinhgialai.vn","Hà Giang":"http://thuvientinh.hagiang.gov.vn","Hà Nam":"http: //www.thuvienhanam.vn","Hà Tĩnh":"thuvienhatinh.org","Hải Dương":"thuvienhaiduong.gov.vn","Hậu Giang":"thuvien.haugiang.gov.vn","Hòa Bình":"http://thuvienhoabinh.vn","Hưng Yên":"http://www.thuvienhungyen.vn/","Khánh Hòa":"thuvienkhanhhoa.gov.vn","Kiên Giang":"thuvienkiengiang.vn","Kon Tum":"http://thuvienkontum.vn","Lạng Sơn":"http://thuvienlangson.vn","Lào Cai":"thuvientinhlaocai.vn","Lâm Đồng":"http://thuvienlamdong.org.vn/","Nam Định":"http://www.thuviennamdinh.vn","Nghệ An":"thuviennghean.org.vn","Ninh Thuận":"http://sobn.ninhthuan.gov.vn/library","Phú Thọ":"thuvienphutho.gov.vn","Phú Yên":"www.thuvienhaiphu.com.vn","Quảng Bình":"thuvienquangbinh.gov.vn","Quảng Nam":"http//www.thuvienquangnam.org.vn","Quảng Ngãi":"thuvienquangngai.vn","Quảng Ninh":"http://www.thuvienquangninh.org.vn/","Quảng Trị":"thuvienquangtri.gov.vn","Sóc Trăng":"thuviensoctrang.org.vn","Sơn La":"thuviensonla.com.vn","Thái Bình":"http://www.thuvienthaibinh.vn","Thái Nguyên":"www.thuvienthainguyen.vn","Thanh Hóa":"http://thuvientinhthanhhoa.vn/","Huế":"http://thuvien.hue.gov.vn/","Trà Vinh":"thuvientravinh.org.vn","Tuyên Quang":"thuvientuyenquang.com","Vĩnh Phúc":"thuvien.vinhphuc.gov.vn","Yên Bái":"thuvientinhyenbai.gov.vn"}
# Additional locators transcribed from the historical ministry directory on 2026-12-13.
LIBRARY_LOCATORS_AS_LISTED.update({"Hà Nội":"www.thuvienhanoi.org.vn","Hồ Chí Minh":"www.thuvientphcm.gov.vn","Hải Phòng":"thuvienhaiphong.org.vn","Đà Nẵng":"thuvien.danang.gov.vn","Cần Thơ":"www.thuviencantho.vn hoặc www.cantholib.org.vn","Bắc Ninh":"thuvientinh.bacninh.gov.vn","Bến Tre":"www.thuvienbentre.gov.vn","Bình Dương":"thuvienbinhduong.org.vn","Bình Thuận":"thuvienbinhthuan.com.vn","Điện Biên":"thuviendienbien.gov.vn","Lai Châu":"http:/thuvien.lichau.govvn/"})
DOCUMENT_LEADS=[["quang-nam-da-nang-place-gazetteer",["Quảng Nam","Đà Nẵng"],"https://cttdt.danangportal.gov.vn/vi/web/dng/w/gioi-thieu-dia-danh-quang-nam-da-nang-i","Địa danh trích địa chí xuất bản năm 2010; cần đối chiếu địa giới hiện hành."],["quang-nam-da-nang-chronology",["Quảng Nam","Đà Nẵng"],"https://cttdt.danangportal.gov.vn/vi/web/dng/w/gioi-thieu-nien-bieu-i","Niên biểu trích địa chí năm 2010; nguồn cùng họ với mục địa danh."],["quang-nam-da-nang-library",["Quảng Nam","Đà Nẵng"],"https://cttdt.danangportal.gov.vn/vi/web/dng/w/nhieu-hoat-dong-ky-niem-555-nam-ngay-thanh-lap-dao-thua-tuyen-quang-nam","Giới thiệu tài nguyên địa chí và tư liệu thư viện hai cơ sở."],["binh-dinh-gazetteer",["Bình Định"],"https://vpub.gialai.gov.vn/tin-tu-tinh/phat-huy-tu-lieu-dia-chi-binh-dinh.html","Đầu mối sách địa chí, nhân vật và tư liệu Hán Nôm."],["ha-giang-traditions",["Hà Giang"],"https://bvhttdl.gov.vn/Pages/chi-tiet.aspx?url=%2Fha-giang-bao-ton-van-hoa-truyen-thong-gan-phat-trien-du-lich-620282.htm","Tư liệu văn hóa lịch sử, không suy diễn hiện trạng."],["ben-tre-gazetteer",["Bến Tre"],"https://vuthuvien.bvhttdl.gov.vn/ben-tre-tong-ket-va-trao-giai-cuoc-thi-viet-cam-nhan-sach-ve-ben-tre-nam-2021/","Đầu mối tên sách về địa chí và con người Bến Tre."],["saigon-library",["Hồ Chí Minh"],"https://www.thuvientphcm.gov.vn/dich-vu-phong-thong-tin-tu-lieu","Thư mục địa chí Sài Gòn và tài liệu nghiên cứu."],["mekong-library-cooperation",["Bến Tre","Trà Vinh","Tiền Giang"],"https://vuthuvien.bvhttdl.gov.vn/lien-hiep-thu-vien-dong-bang-song-cuu-long-to-chuc-hop-truc-tuyen-trao-doi-chuyen-mon-nghiep-vu/","Đầu mối kế hoạch chia sẻ địa chí vùng; chưa xác nhận kho toàn văn đang hoạt động."],["hue-museum-inventory",["Huế"],"https://bvhttdl.gov.vn/Pages/chi-tiet.aspx?url=%2Fthanh-pho-hue-ra-soat-danh-gia-cong-tac-trung-bay-bao-quan-bao-ve-co-vat-hien-vat-20250618110648204.htm","Báo cáo hệ thống bảo tàng và di tích tháng 6/2025."]]
# Direct public catalogue/article pages examined on 2026-12-14.
# Preserve the bibliographic lead, not copied books or current geography.
DOCUMENT_LEADS.extend([
    [
        "quang-binh-nlv-1926",
        [
            "Quảng Bình"
        ],
        "https://sach.nlv.gov.vn/sach/cgi-bin/sach?a=d&d=BVgoDVwdc1926&e=-------vi-20--1--img-txIN-------",
        "Thư viện Quốc gia: Quảng Bình địa dư tiện đọc, Trần Kinh, 1926, ký hiệu M4166(9). Trang thư mục ghi Public Domain; chưa tải hoặc đọc từng trang. Không dùng làm hiện trạng."
    ],
    [
        "quang-binh-tho-ngoa-gazetteer",
        [
            "Quảng Bình"
        ],
        "https://phucvu.thuvientphcm.gov.vn/Item/ItemDetail/603357",
        "Thư viện KHTH TP.HCM: Địa chí làng Thổ Ngọa, Đỗ Duy Văn, 2010, ký hiệu VV 403/2011 và VV 404/2011. Thư mục lịch sử, văn hóa, kinh tế; chưa có quyền sao chép toàn văn."
    ],
    [
        "hai-duong-han-nom-gazetteers",
        [
            "Hải Dương"
        ],
        "https://hannom.vass.gov.vn/web/tchn/data/0406v.htm",
        "Tạp chí Hán Nôm số 6/2004, Nguyễn Thúy Nga: khảo cứu 14 tài liệu địa chí Hải Dương xưa. Có địa danh qua triều Nguyễn, nhân vật, phong tục, sản vật. Phạm vi lịch sử rộng hơn tỉnh trước 2025; cần gắn từng địa danh và thời kỳ."
    ],
    [
        "hai-duong-city-gazetteer-v1",
        [
            "Hải Dương"
        ],
        "https://phucvu.thuvientphcm.gov.vn//Item/ItemDetail/491813?siteid=2",
        "Thư viện KHTH TP.HCM: Địa chí thành phố Hải Dương, tập 1, 2013, ký hiệu K 6339. Chỉ phạm vi thành phố lịch sử, chưa đọc sách."
    ],
    [
        "hai-duong-city-gazetteer-v2",
        [
            "Hải Dương"
        ],
        "https://phucvu.thuvientphcm.gov.vn//Item/ItemDetail/492034?siteid=2",
        "Thư viện KHTH TP.HCM: Địa chí thành phố Hải Dương, tập 2, 2013, ký hiệu K 6340. Cùng bộ sách, không tính là nguồn độc lập với tập 1."
    ],
    [
        "bac-giang-library-digitization-2023",
        [
            "Bắc Giang"
        ],
        "https://bvhttdl.gov.vn/bac-giang-chuyen-doi-so-tai-cac-thu-vien-dao-tao-nhan-luc-dau-tu-ha-tang-cong-nghe-20230313094029686.htm",
        "Bộ VHTTDL, 13/03/2023: báo cáo hoạt động số hóa địa chí của Thư viện tỉnh Bắc Giang giai đoạn trước 2025. Đầu mối tìm kho kế thừa; không xác nhận kho toàn văn hiện truy cập được."
    ]
])
DOMAINS={"HISTORY","CULTURE","PEOPLE","RELIGION","FESTIVAL","ARCHITECTURE","GUIDE","TOURISM","ENTITY_DISCOVERY","GEOGRAPHY","FOOD"}

def catalog():
    rows=[]
    for code,current,names in GROUPS:
        for name in names:
            rows.append({"historical_name":name,"historical_scope_id":"province-pre-2025-06-12:"+name,
                         "successor_entity_id":"adm:"+code,"successor_name_2025":current,
                         "baseline_date":"2025-06-12","legal_reference":LEGAL,
                         "library_directory_url":DIRECTORY,
                         "library_locator_as_listed":LIBRARY_LOCATORS_AS_LISTED.get(name),
                         "library_locator_live_verified":False,
                         "historical_aliases":["Thừa Thiên Huế"] if name=="Huế" else [],
                         "document_leads":[{"reference_id":rid,"scope_names":list(scope),"url":url,"scope_note":note,
                             "status":"DOCUMENT_REFERENCE_ONLY","publication_authorized":False} for rid,scope,url,note in DOCUMENT_LEADS if name in scope],
                         "discovery_preapproved":True,"automatic_collection":False,
                         "verified":False,"publication_authorized":False,
                         "required_record_fields":["exact_subject_id","historical_scope","current_scope_if_verified","source_document","date_or_period","claim_evidence","reuse_review"]})
    return rows

def reference_leads(entity_id,domain):
    if not isinstance(entity_id,str) or domain not in DOMAINS:
        return []
    return [r for r in catalog() if entity_id in (r["successor_entity_id"],r["historical_scope_id"])]

# A failed retrieval is not evidence that a website has closed.
RETRIEVAL_REVIEW_DATE="2026-12-14"
RETRIEVAL_REVIEW={
    "quang-nam-da-nang-place-gazetteer":"FULL_TEXT_NOT_RETRIEVED",
    "quang-nam-da-nang-chronology":"FULL_TEXT_NOT_RETRIEVED",
    "binh-dinh-gazetteer":"FULL_TEXT_NOT_RETRIEVED",
}
RETRIEVAL_REVIEW.update({
    "quang-binh-nlv-1926": "CATALOGUE_READ_FULL_TEXT_NOT_RETRIEVED",
    "quang-binh-tho-ngoa-gazetteer": "CATALOGUE_READ_FULL_TEXT_NOT_RETRIEVED",
    "hai-duong-han-nom-gazetteers": "PUBLIC_ARTICLE_READ_NOT_FULL_TEXT_ARCHIVED",
    "hai-duong-city-gazetteer-v1": "CATALOGUE_READ_FULL_TEXT_NOT_RETRIEVED",
    "hai-duong-city-gazetteer-v2": "CATALOGUE_READ_FULL_TEXT_NOT_RETRIEVED",
    "bac-giang-library-digitization-2023": "PUBLIC_ARTICLE_READ_NOT_FULL_TEXT_ARCHIVED"
})
ARCHIVE_HANDOVER_REFERENCE="https://luutru.gov.vn/tin-noi-bat/bo-noi-vu-huong-dan-ban-giao-tiep-nhan-chinh-ly-so-hoa-va-quan-ly-ho-so-tai-lieu-luu-tru-sau-sap-xep.htm"

# Search-index receipts checked 2026-12-13; no full-text or reuse clearance.
SUCCESSOR_DISCOVERY_RECEIPTS={
    "quang-nam-da-nang-place-gazetteer":[
        {"url":"https://cttdt.danangportal.gov.vn/web/dng/dia-danh",
         "title":"Địa danh Quảng Nam – Đà Nẵng","publisher":"Cổng thông tin điện tử thành phố Đà Nẵng",
         "bibliographic_note":"Trích Địa chí Quảng Nam – Đà Nẵng, NXB Khoa học Xã hội, 2010; Thạch Phương và Nguyễn Đình An chủ biên.",
         "retrieval_state":"SEARCH_INDEX_FOUND_FULL_TEXT_UNAVAILABLE"},
        {"url":"https://cttdt.danangportal.gov.vn/vi/w/gioi-thieu-dia-danh-quang-nam-da-nang-i",
         "title":"Giới thiệu Địa danh Quảng Nam – Đà Nẵng","publisher":"Cổng thông tin điện tử thành phố Đà Nẵng",
         "retrieval_state":"SEARCH_INDEX_FOUND"}],
    "quang-nam-da-nang-chronology":[
        {"url":"https://danangportal.gov.vn/web/dng/nien-bieu",
         "title":"Niên biểu Quảng Nam – Đà Nẵng","publisher":"Cổng thông tin điện tử thành phố Đà Nẵng",
         "retrieval_state":"SEARCH_INDEX_FOUND"}],
    "binh-dinh-gazetteer":[
        {"url":"https://dlib.vuc.vn/s/bpl/item/5711","title":"Địa chí Bình Định",
         "publisher":"Kho lưu trữ số Thư viện tỉnh Gia Lai (mới)",
         "retrieval_state":"SEARCH_INDEX_FOUND_FULL_TEXT_UNAVAILABLE"},
        {"url":"https://dlib.vuc.vn/s/bpl/page/welcome","title":"Thư viện tỉnh Gia Lai (mới)",
         "publisher":"Kho lưu trữ số Thư viện tỉnh Gia Lai (mới)",
         "retrieval_state":"SEARCH_INDEX_FOUND"},
        {"url":"https://skhcn.gialai.gov.vn/nhiemvukhcn/chitietdetai/?detaiId=Nzc%3D",
         "title":"Hồ sơ nhiệm vụ số hóa tư liệu Thư viện Bình Định",
         "publisher":"Sở Khoa học và Công nghệ Gia Lai","retrieval_state":"SEARCH_INDEX_FOUND"}],
}

def preservation_inventory():
    """Metadata preservation and bounded source review, never crawl authority."""
    rows=[]
    for row in catalog():
        for doc in row["document_leads"]:
            rows.append({"reference_id":doc["reference_id"],
                         "historical_scope_id":row["historical_scope_id"],
                         "url":doc["url"],"priority":"P0_DOCUMENT_REVIEW",
                         "retrieval_state":RETRIEVAL_REVIEW.get(doc["reference_id"],"NOT_RECHECKED"),
                         "next_action":"LOCATE_AUTHORIZED_DOCUMENT_OR_SUCCESSOR_ARCHIVE",
                         "full_text_saved":False,"automatic_collection":False})
        rows.append({"reference_id":"library:"+row["historical_scope_id"],
                     "historical_scope_id":row["historical_scope_id"],
                     "locator_as_listed":row["library_locator_as_listed"],
                     "directory_url":DIRECTORY,"priority":"P1_LEGACY_LIBRARY_DISCOVERY",
                     "retrieval_state":"NOT_RECHECKED" if row["library_locator_as_listed"] else "NO_LOCATOR_IN_INVENTORY",
                     "next_action":"VERIFY_CURRENT_PUBLISHER_AND_ACCESS_OR_FIND_SUCCESSOR",
                     "full_text_saved":False,"automatic_collection":False})
    return {"reviewed_on":RETRIEVAL_REVIEW_DATE,"handover_reference":ARCHIVE_HANDOVER_REFERENCE,
            "policy":"PRESERVE_PUBLIC_METADATA_AND_AUTHORIZED_DOCUMENTS_ONLY",
            "tasks":rows,"full_text_saved":0,"external_calls":0,
            "publication_authorized":False}


def preserved_factual_receipts():
    """Load manually read public facts without granting claim publication."""
    import json
    from pathlib import Path
    path=Path(__file__).resolve().parent / "data" / "warehouse" / "historical_public_fact_receipts.json"
    try:
        data=json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        # Clean 1.0 has no inherited evidence. Missing optional receipts
        # are not a failed research task and do not establish any facts.
        return {"records":[],"publication_authorized":False,"full_text_saved":0}
    if data.get("publication_authorized") is not False or data.get("full_text_saved") != 0:
        raise ValueError("Unexpected preservation scope")
    if any(r.get("publication_authorized") is not False for r in data["records"]):
        raise ValueError("Unexpected fact publication authorization")
    return data

# Stable packaged, individually read source receipts. The subject and old
# territorial scope remain distinct from a present-day administrative ID.
def factual_research_leads(entity_id,domain):
    from copy import deepcopy
    if domain not in {"HISTORY","ADMIN","GEOGRAPHY","CULTURE","TOURISM","GUIDE","FOOD","PEOPLE","RELIGION"}:
        return []
    result=[]
    for row in preserved_factual_receipts()["records"]:
        if entity_id not in (row["historical_scope_id"],row["successor_entity_id"]):
            continue
        rid=row["record_id"]
        if rid.startswith(("dn-old-","qn-administrative-")):
            allowed={"HISTORY","ADMIN","GEOGRAPHY","GUIDE"}
        elif rid=="qn-hoi-an-trade":
            allowed={"HISTORY","CULTURE","GUIDE","TOURISM"}
        else:
            allowed={"HISTORY","CULTURE","GUIDE","TOURISM"}
        if domain not in allowed or row.get("source_read") is not True:
            continue
        result.append({**deepcopy(row),
                       "requested_entity_id":entity_id,
                       "scope_relation":"EXACT_HISTORICAL_PROVINCE_CONTAINER" if entity_id==row["historical_scope_id"]
                           else "HISTORICAL_AREA_WITHIN_SUCCESSOR",
                       "research_priority":"READ_OFFICIAL_FACTS_BEFORE_GENERAL_REFERENCE_SEARCH",
                       "requires_subject_and_period_review":True,
                       "source_read_authorized":False,"automatic_collection":False,
                       "current_operation_verified":False,"publication_authorized":False})
    return result

def urgent_preservation_handoff():
    """One bounded, deduplicated worklist for the isolated HDVIA QA runner."""
    from collections import Counter
    from national_heritage_designations import coverage_report
    from national_treasure_references import coverage_report as treasure_coverage
    inventory=preservation_inventory()
    items={}
    for row in inventory["tasks"]:
        rid=row["reference_id"]
        if rid not in items:
            items[rid]={**row,"historical_scope_ids":[],
                        "assigned_component":"RESEARCH_BRAIN",
                        "target_date":"2026-12-31",
                        "execution_state":"WAIT_AUTHORIZED_SOURCE_ACCESS",
                        "source_read_authorized":False,"publication_authorized":False}
        item=items[rid]
        item["historical_scope_ids"].append(row["historical_scope_id"])
    for rid,item in items.items():
        item.pop("historical_scope_id",None)
        item["successor_discovery_receipts"]=[
            {**receipt,"checked_on":"2026-12-13","full_text_saved":False,"reuse_authorized":False}
            for receipt in SUCCESSOR_DISCOVERY_RECEIPTS.get(rid,[])]
    rows=sorted(items.values(),key=lambda r:(r["priority"],not bool(r["successor_discovery_receipts"]),r["reference_id"]))
    return {"campaign":"URGENT_HISTORICAL_SOURCE_PRESERVATION_2026",
            "priority":"P0","target_date":"2026-12-31",
            "deadline_basis":"Internal prioritization; no confirmed universal shutdown date.",
            "tasks":rows,"task_count":len(rows),"by_priority":dict(Counter(r["priority"] for r in rows)),
            "external_calls":0,"full_text_saved":0,
            "manual_fact_receipts":len(preserved_factual_receipts()["records"]),
            "manual_fact_scope_count":len({r["historical_scope_id"] for r in preserved_factual_receipts()["records"]}),
            "national_designation_coverage":coverage_report(),
            "national_treasure_coverage":treasure_coverage(),
            "publication_authorized":False}
