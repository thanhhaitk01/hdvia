"""HDVIA 2.4 temporal entity intelligence: names, boundaries and status by period."""
from __future__ import annotations
import re
from typing import Any, Dict
VERSION="2.4.2.3"

class TemporalEntityEngine:
    VERSION=VERSION
    def analyze(self, entity: str, question: str = "", *, historical: Dict[str,Any] | None = None, current: Dict[str,Any] | None = None) -> Dict[str,Any]:
        q=str(question or "").lower(); n=str(entity or "").lower()
        time_requested=any(x in q for x in ["trước đây","ngày xưa","lịch sử","trước năm","hiện nay","bây giờ","sau năm","năm 2025","2025","2024"])
        timeline=[]
        if "đà nẵng" in n:
            timeline=[{"period":"pre_2025","name":"Thành phố Đà Nẵng (phạm vi cũ)","status":"historical_reference"},{"period":"from_2025","name":"Thành phố Đà Nẵng mới","status":"current_reference","note":"Phạm vi hành chính được mở rộng sau sắp xếp năm 2025; cần dùng nguồn pháp lý/địa phương để xác định chi tiết."}]
        elif "huế" in n or "thừa thiên" in n:
            timeline=[{"period":"pre_2025","name":"Tỉnh Thừa Thiên Huế / địa danh Huế theo ngữ cảnh","status":"historical_reference"},{"period":"from_2025","name":"Thành phố Huế trực thuộc Trung ương","status":"current_reference"}]
        elif "sài gòn" in n:
            timeline=[{"period":"historical","name":"Sài Gòn","status":"historical_or_cultural_name"},{"period":"current","name":"Thành phố Hồ Chí Minh","status":"current_administrative_entity","note":"Sài Gòn vẫn được dùng như tên gọi quen thuộc/historical, nhưng không phải mọi ngữ cảnh đều đồng nghĩa tuyệt đối về phạm vi."}]
        return {"version":self.VERSION,"entity":entity,"time_sensitive":time_requested or bool(timeline),"timeline":timeline,"historical_data":historical or {},"current_data":current or {},"rule":"Không dùng địa giới hiện tại để suy ngược cho lịch sử nếu chưa có mốc thời gian và nguồn xác nhận."}
