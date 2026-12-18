"""Practical guide/traveler scenarios. Roles label the test, not user permissions.

Templates ask for useful answers, not descriptions of the research pipeline.
Official province names preserve scope. Current data in offline tests remains
unconfirmed; these are diagnostic questions, not reference answers.
"""
from collections import Counter

GUIDE=(
 ("GUIDE","interpretation","Mai tôi dẫn đoàn đến {name}. Viết giúp tôi đoạn giới thiệu 3 phút trên xe về địa phương này."),
 ("HISTORY","history","Khách hỏi {name} hình thành như thế nào. Tôi nên kể các mốc lịch sử nào theo thứ tự?"),
 ("FOOD","local_products","Tôi muốn giới thiệu vài món đặc sản có nguồn gốc ở {name} cho đoàn, có câu chuyện nào hay không?"),
 ("SAFETY","disaster_alert","Tôi sắp đưa đoàn đến {name}. Có cảnh báo thiên tai nào đang hiệu lực mà tôi cần lưu ý không?"),
 ("TOURISM","accessible_tourism","Đoàn tôi có người lớn tuổi, muốn tham quan {name} mà đi bộ ít. Nên bố trí những điểm nào?"),
 ("EVENT","event_update","Đoàn tôi muốn tham gia lễ hội hoặc sự kiện du lịch sắp tới tại {name}. Có lịch nào đã công bố không?"),
 ("SERVICE","service_update","Tôi cần chọn nhà hàng phục vụ đoàn 25 khách tại {name}. Có thông tin dịch vụ nào đã xác minh được?"),
 ("CULTURE","community_tourism","Tôi muốn đưa đoàn trải nghiệm làng nghề ở {name}, nên giới thiệu nghề nào và kể câu chuyện gì?"),
 ("GEOGRAPHY","geography","Đang chuẩn bị tour {name}, tôi muốn hiểu địa hình và vị trí những điểm tham quan tiêu biểu để bố trí tuyến hợp lý."),
 ("RELIGION","belief","Khi dẫn đoàn tham quan nơi thờ tự ở {name}, tôi nên giải thích những tín ngưỡng nào và lưu ý gì khi vào?"),
 ("PEOPLE","history_people","Đoàn tôi quan tâm danh nhân ở {name}. Kể giúp tôi vài người thật sự có liên hệ với địa phương và giải thích mối liên hệ đó."),
 ("TOURISM","green_tourism","Tôi muốn thiết kế một ngày du lịch xanh tại {name}, có trải nghiệm nào phù hợp và cần lưu ý điều gì về bảo tồn?"),
 ("MEDIA","image_identity","Tôi cần hình ảnh đúng địa danh {name} để giới thiệu cho đoàn. Có ảnh nào đã xác minh được đối tượng và quyền sử dụng không?"),
 ("CURRENT","operator_notices","Tôi cần báo giá tour {name} cho khách, các điểm tham quan tiêu biểu có giá vé và giờ mở cửa hiện hành thế nào?"),
 ("SAFETY","route_disruption","Giả sử một điểm tham quan ở {name} phải đóng cửa vì mưa lớn, tôi nên chuẩn bị phương án thay thế an toàn nào cho đoàn?"),
 ("CULTURE","cross_cultural","Tôi dẫn khách quốc tế lần đầu đến {name}. Có phong tục và nét văn hóa nào cần giải thích để khách hiểu và tôn trọng?")
)
TRAVELER=(
 ("DESTINATION","integrated_knowledge","Mình chưa từng đến {name}. Nơi này có gì đặc biệt, đáng đi chơi ở đâu?"),
 ("TOURISM","family_trip","Gia đình mình có hai ngày ở {name}, nên chọn những trải nghiệm nào để cả trẻ em và người lớn đều tham gia được?"),
 ("FOOD","food_origin","Đến {name} thì nên thử món gì đặc trưng? Món đó có nguồn gốc từ đâu?"),
 ("EVENT","event_update","Sắp tới ở {name} có lễ hội hoặc sự kiện nào thú vị không? Tổ chức ở đâu và khi nào?"),
 ("CURRENT","operator_notices","Mình định tham quan {name}, có thể cho mình biết giá vé và giờ mở cửa các điểm nổi bật hiện nay không?"),
 ("SAFETY","travel_safety","Mình sắp đi {name}, khu vực này hiện có cảnh báo thiên tai hay hạn chế tham quan nào không?"),
 ("NATURE","conservation","Mình thích ngắm thiên nhiên ở {name}. Có cảnh quan nào nổi bật và cần lưu ý gì để bảo vệ môi trường?"),
 ("HISTORY","chronology","Tại sao {name} lại có diện mạo như ngày nay? Kể mình nghe những mốc lịch sử đáng nhớ."),
 ("FESTIVAL","festival_tradition","Ở {name} có lễ hội truyền thống gì? Người dân thường thực hiện những nghi lễ nào?"),
 ("SERVICE","accessibility","Mình đi cùng người khó đi bộ đến {name}. Có dịch vụ hoặc điểm tham quan nào thuận tiện và đã được xác minh không?"),
 ("ARCHITECTURE","architecture","Mình thích tìm hiểu kiến trúc cổ. Ở {name} có công trình nào đặc sắc, vì sao?"),
 ("CULTURE","heritage","Mình muốn hiểu văn hóa và phong tục của người dân {name}, có điều gì thú vị nên biết trước khi đến?"),
 ("GEOGRAPHY","transport_scope","Mình chưa rõ các điểm tham quan ở {name} phân bố ra sao. Những khu vực nào thuận tiện để bố trí chuyến đi?"),
 ("MEDIA","similar_names","Cho mình xem hình ảnh đại diện đúng của {name}, đừng nhầm với địa danh khác cùng tên."),
 ("SERVICE","service_disruption","Mình chưa đặt chỗ ở {name}. Có khu vực lưu trú nào thuận tiện để tham quan và cần xác minh gì trước khi đặt?"),
 ("PEOPLE","causal_reasoning","Những nhân vật lịch sử nào từng gắn bó với {name}, họ có đóng góp gì cho nơi này?")
)

NATIONAL=(
 ("CURRENT","tourism_statistics","Du lịch Việt Nam hiện thu hút bao nhiêu khách quốc tế và nội địa?","Mình muốn biết lượng khách quốc tế và nội địa đến Việt Nam gần đây là bao nhiêu."),
 ("CURRENT","entry_policy","Đoàn khách nước ngoài hỏi quy định nhập cảnh Việt Nam hiện nay, cần xác minh thông tin gì trước khi tư vấn?","Mình là khách nước ngoài chuẩn bị đến Việt Nam, cần kiểm tra quy định thị thực và nhập cảnh ở đâu?"),
 ("TOURISM","green_tourism","Tôi muốn tư vấn tour xanh ở Việt Nam, nên chọn trải nghiệm nào để giảm ảnh hưởng tới môi trường?","Mình muốn đi du lịch xanh ở Việt Nam, nên chọn loại trải nghiệm nào?"),
 ("CULTURE","community_tourism","Tôi cần giới thiệu du lịch cộng đồng và làng nghề Việt Nam sao cho đúng bản sắc và có lợi cho người dân.","Mình muốn trải nghiệm làng nghề và cuộc sống người dân Việt Nam, có gợi ý nào phù hợp?"),
 ("EVENT","event_discovery","Có những sự kiện du lịch mới nào ở Việt Nam đã được công bố mà tôi có thể giới thiệu cho đoàn?","Sắp tới ở Việt Nam có lễ hội du lịch mới nào đáng quan tâm?"),
 ("SERVICE","digital_services","Tôi cần những công cụ số nào để điều hành tour Việt Nam thuận tiện và bảo vệ dữ liệu khách?","Mình đi du lịch Việt Nam, cần chuẩn bị công cụ số nào để tra cứu điểm đến và di chuyển?"),
 ("SAFETY","travel_safety","Tôi đang lập tour qua nhiều tỉnh Việt Nam, cần kiểm tra cảnh báo thiên tai chính thức ở đâu?","Mình đang đi du lịch Việt Nam, làm sao biết khu vực sắp đến có cảnh báo chính thức hay không?")
)
GUIDE_CONTEXT=("Đoàn khách nội địa đi nhiều tỉnh","Đoàn khách quốc tế lần đầu đến","Đoàn gia đình nhiều thế hệ","Đoàn khách cao tuổi")
TRAVELER_CONTEXT=("Mình đi tự túc lần đầu","Mình đang lên kế hoạch cùng bạn bè","Mình đi cùng gia đình","Mình đi cùng người lớn tuổi")

def build(provinces,previous,normalize,digest):
    provinces=sorted(provinces,key=lambda p:str(p["code"]))
    if len(provinces)!=34 or len({str(p["code"]) for p in provinces})!=34:
        raise ValueError("Review administrative inventory before QA")
    if len(GUIDE)!=16 or len(TRAVELER)!=16:
        raise ValueError("Incomplete role inventory")
    seen=set(previous);out=[]
    for block in range(4):
        batch=[]
        def add(q,domain,subject,theme,role,code=None):
            key=normalize(q)
            if key in seen:raise ValueError("Duplicate persona question")
            seen.add(key)
            batch.append({"question":q,"domain":domain,"subject":subject,"case_id":digest(key)[:24],
                          "theme":theme,"role":role,"scope":"PROVINCE" if code else "NATIONAL",
                          "province_code":code})
        for offset,p in enumerate(provinces):
            name=p["name"];code=str(p["code"])
            for role,scenarios in (("GUIDE",GUIDE),("TRAVELER",TRAVELER)):
                for i in range(4):
                    domain,theme,template=scenarios[(offset+4*block+i)%16]
                    add(template.format(name=name),domain,name,theme,role,code)
        for domain,theme,g,t in NATIONAL:
            for role,question,context,other in (("GUIDE",g,GUIDE_CONTEXT[block],GUIDE_CONTEXT[(block+1)%4]),
                                               ("TRAVELER",t,TRAVELER_CONTEXT[block],TRAVELER_CONTEXT[(block+1)%4])):
                # Two perspectives: direct request and a request with a concrete
                # audience constraint. Label variants to avoid misleading novelty.
                add(context+". "+question,domain,"Việt Nam",theme,role)
                add(other+". "+question+" Có lưu ý gì riêng cho chuyến đi này?",domain,"Việt Nam",theme,role)
        if len(batch)!=300 or Counter(x["role"] for x in batch)!={"GUIDE":150,"TRAVELER":150}:
            raise ValueError("Incomplete persona batch")
        out.extend(sorted(batch,key=lambda r:r["case_id"]))
    return out

# Real named points/people/foods across multiple regions. No unsafe activities
# or travel clearance; scope and evidence still need independent review.
THREADS=(
 ("GUIDE","Lịch sử Mỹ Sơn","Còn kiến trúc thì sao?"),
 ("TRAVELER","Giới thiệu về Hội An","Còn ẩm thực thì sao?"),
 ("GUIDE","Lịch sử Đại Nội Huế","Còn giờ mở cửa thì sao?"),
 ("TRAVELER","Giới thiệu về Hạ Long","Còn giá vé thì sao?"),
 ("GUIDE","Giới thiệu về Văn Miếu Quốc Tử Giám","Còn lịch sử thì sao?"),
 ("TRAVELER","Giới thiệu về Đà Lạt","Còn lễ hội thì sao?"),
 ("GUIDE","Giới thiệu về Dinh Độc Lập","Còn kiến trúc thì sao?"),
 ("TRAVELER","Nguồn gốc Bún bò Huế","Còn nguyên liệu thì sao?")
)
def context_trials(engine,block):
    from chat_context import issue_context,read_context,contextualize
    from knowledge_recognition import recognize
    out=[]
    for role,first,follow in THREADS[2*block:2*block+2]:
        a=engine.answer(first,allow_inline_research=False)
        token=issue_context("isolated-persona-qa","fixture","1",a)
        context=read_context("isolated-persona-qa",token,"fixture","1")
        rec=recognize(follow)
        effective,uses_journey,clarification=contextualize(follow,context,explicit_subject=bool(rec.get("entities")))
        b=engine.answer(effective,allow_inline_research=False) if not clarification and not uses_journey else {}
        expected={r["entity_id"] for r in context.get("subject_refs",[])}
        actual={r.get("entity_id") for r in (b.get("subjects") or b.get("places") or []) if isinstance(r,dict)}
        out.append({"role":role,"first_question":first,"first_answer":a.get("answer"),
                    "followup":follow,"effective_query":effective,"clarification":clarification,
                    "followup_answer":b.get("answer"),"followup_status":b.get("data_status"),
                    "expected_subject_ids":sorted(expected),"actual_subject_ids":sorted(x for x in actual if x),
                    "context_preserved":bool(expected) and actual==expected,
                    "human_review":"REQUIRED"})
    return out
