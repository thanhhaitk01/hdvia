"""Official-source province ID checks, effective 2025-07-01.
Supplemental source comparison, not the independent approval of the 10k queue.
The table was transcribed from the government publication, not runtime data.
"""
import json
import sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from knowledge_recognition import recognize,normalize
from province_data import PROVINCES_CURRENT

SOURCE="https://baochinhphu.vn/bang-danh-muc-va-ma-so-cua-34-tinh-thanh-moi-3321-don-vi-hanh-chinh-cap-xa-moi-102250704153652947.htm"
EFFECTIVE="2025-07-01"
GOLD={
"01":"Thành phố Hà Nội","04":"Tỉnh Cao Bằng","08":"Tỉnh Tuyên Quang","11":"Tỉnh Điện Biên",
"12":"Tỉnh Lai Châu","14":"Tỉnh Sơn La","15":"Tỉnh Lào Cai","19":"Tỉnh Thái Nguyên",
"20":"Tỉnh Lạng Sơn","22":"Tỉnh Quảng Ninh","24":"Tỉnh Bắc Ninh","25":"Tỉnh Phú Thọ",
"31":"Thành phố Hải Phòng","33":"Tỉnh Hưng Yên","37":"Tỉnh Ninh Bình","38":"Tỉnh Thanh Hóa",
"40":"Tỉnh Nghệ An","42":"Tỉnh Hà Tĩnh","44":"Tỉnh Quảng Trị","46":"Thành phố Huế",
"48":"Thành phố Đà Nẵng","51":"Tỉnh Quảng Ngãi","52":"Tỉnh Gia Lai","56":"Tỉnh Khánh Hòa",
"66":"Tỉnh Đắk Lắk","68":"Tỉnh Lâm Đồng","75":"Tỉnh Đồng Nai","79":"Thành phố Hồ Chí Minh",
"80":"Tỉnh Tây Ninh","82":"Tỉnh Đồng Tháp","86":"Tỉnh Vĩnh Long","91":"Tỉnh An Giang",
"92":"Thành phố Cần Thơ","96":"Tỉnh Cà Mau"}

def run():
    current={str(p["code"]):p["name"] for p in PROVINCES_CURRENT}
    results=[]
    for code,name in sorted(GOLD.items()):
        r=recognize("Xác định đúng đơn vị hành chính "+name)
        ids=[e["entity_id"] for e in r.get("entities",[])]
        catalog_match=normalize(current.get(code,""))==normalize(name)
        recognition_match=r.get("status")=="RECOGNIZED" and ids==["adm:"+code]
        results.append({"code":code,"name":name,"catalog_match":catalog_match,
                        "recognition_match":recognition_match,"observed_ids":ids})
    return {"scope":"SUPPLEMENTAL_OFFICIAL_PROVINCE_REFERENCE","effective":EFFECTIVE,"source":SOURCE,
            "total":len(results),"catalog_matches":sum(r["catalog_match"] for r in results),
            "recognition_matches":sum(r["recognition_match"] for r in results),
            "extra_catalog_codes":sorted(set(current)-set(GOLD)),"results":results,
            "limitations":["As-of 2025-07-01 only; not verification of later changes or all communes.",
                           "Not a human-approved factual benchmark or part of the 10000 case score."]}

if __name__=="__main__":
    result=run()
    Path("beta3-official-province-check.json").write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(json.dumps({k:v for k,v in result.items() if k!="results"},ensure_ascii=False,indent=2))
