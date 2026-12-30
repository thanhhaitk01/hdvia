"""A second reader for a narrow subset of Vietnamese question requirements.

Pure stdlib. No HDVIA imports, answer, retrieval plan, label or question ID.
Outputs are diagnostic hypotheses. Absence of a match never proves completeness.
"""
from __future__ import annotations
import re
import unicodedata as ud

VERSION = 'vn-requirements-lab-01'
TIME = {
 'birth_date':r'sinh(?: ra)?|chao doi|cat tieng khoc dau doi|ngay sinh',
 'death_date':r'qua doi|tu tran|hy sinh|hi sinh|tu the|mat(?! (?:bao lau|bao nhieu|phi|may|tich|dien|nuoc|tien|bang|troi|duong|thoi gian|cho|ngu|gao|do|bien))|ta the|bang ha|vien tich|khuat nui|roi coi tam',
 'start_date':r'khoi cong|khoi duc|khoi su thi cong|dong tho|dat vien da dau tien|bat dau (?:cong viec )?(?:thi cong|khoi dung|xay(?: dung)?|dung)|khoi su xay dung|dat mong',
 'completion_date':r'hoan (?:thanh|tat|cong|thien)|xay (?:dung )?xong|thi cong xong|lam xong|hoan tat xay dung|xong xuoi|ket thuc thi cong',
 'opening_date':r'khanh thanh|cat bang|cat bang khanh thanh|lam le mo cua|chinh thuc mo cua(?: don khach)?(?: lan dau)?|dua vao (?:su dung|hoat dong|khai thac)|khai truong|khai mac lan dau',
 'restoration_date':r'trung tu|trung kien|phuc hoi|ton tao|tu bo|phuc che|phuc dung|sua chua|dai tu|cai tao|tai thiet|xay (?:dung )?lai|tai dung|sua lai|dung lai|trung tao',
 'construction_date':r'xay(?: cat| dung)?|duoc dung|dung nen|kien tao|khoi dung|dung len|dung tu|dung vao|xay nen|cat nen|tao dung|kien thiet|khoi lap|dung (?:nam|khi|tu thoi)|duoc kien truc',
 'foundation_date':r'thanh lap|thiet lap|sang lap|lap nen|ra doi|khai sinh|hinh thanh|duoc lap|khoi lap|khai lap|lap lang|lap ap|thanh hinh|lap ra',
 'inscription_date':r'ghi (?:danh|ten)(?! (?:hoc|vao lop|tham gia))|unesco (?:da )?(?:cong nhan|vinh danh|xep hang|ghi nhan)|(?:cong nhan|duoc vinh danh).{0,48}(?:the gioi|unesco|nhan loai)|(?:dua|vao|them).{0,30}danh sach.{0,28}(?:the gioi|unesco|nhan loai)',
 'national_rank_date':r'(?:xep hang|cong nhan|xep loai|duoc xep|nhan bang|trao bang|nang hang|nhan danh hieu).{0,65}(?:di tich.{0,36}quoc gia|cap quoc gia|hang quoc gia|quoc gia dac biet)|di tich.{0,32}quoc gia.{0,35}(?:cong nhan|xep hang)|tro thanh di tich.{0,25}quoc gia',
 'designation_date':r'bao vat(?: cap)? quoc gia',
}
LABELS = {**TIME, **dict.fromkeys(('creator','designer','recipe_amount','witness_count'))}
def fold(text):
    s=ud.normalize('NFC',text.casefold())
    s=re.sub(r'\b(?:nằm|nắm)\b','vitri',s)
    s=re.sub(r'\b(?:mặt|mắt|mát|mật|mất điện)\b',lambda m:'tanmat' if m[0]=='mắt' else 'khac',s)
    return re.sub(r'[^a-z0-9,;!?.]+',' ',''.join(x for x in ud.normalize('NFD',s.replace('đ','d')) if ud.category(x)!='Mn')).strip()
def found(pattern,s):
    return bool(re.search(r'\b(?:'+pattern+r')\b',s))
OFF=r'khong (?:con )?(?:muon|can|doi hoi|yeu cau|hoi|quan tam|de cap|tim hieu|muon biet|noi|ke|lay|tinh|ban|nhac|xin)|khoi(?: can)? (?:noi|neu|hoi|ke|tra loi|nhac|quan tam|tinh)|khoi can|mien (?:ke|ban|noi|nhac)|bo qua|luoc bo|tru ra|loai tru|ngoai tru|dung (?:noi|neu|nho|tinh|nhac|ke|hoi|cho biet|ghi)|thoi (?:dung|khoi) hoi|chang can|chua can|xin bo'
ON=r'nhung|tuy nhien|con (?:lai|ve|toi|minh|phan|ten|ai|so luong|nam|ngay|thoi diem)|chi (?:hoi|muon|can|xin|lay|cho|quan tam)|van (?:muon|can|hoi|phai)|hay (?:noi|cho|ke)|cho (?:toi|minh|biet)|thay vao do|toi muon|va can|chi rieng|thuc ra|chi noi|chi ke|chi neu|va hoi'
def active(text):
    # Preserve the order of scoped retractions and reintroduced clauses.
    marked=re.split(r'\b('+OFF+r'|'+ON+r')\b',text)
    skip=False
    for i,s in enumerate(marked):
        if i%2:
            skip=bool(re.fullmatch(OFF,s))
            continue
        if not s.strip():continue
        if skip:
            restart=re.search(r',|\b(?:con|va (?:ai|may|bao nhieu)|vay|ma|chuyen sang)\b',s)
            if restart:
                yield False,s[:restart.start()]
                yield True,s[restart.start():]
                skip=False
            else:yield False,s
        else:yield True,s

def dates(t):
    when=found(r'nam (?:nao|may|bao nhieu|gi|cu the|chinh xac)|(?:tu|vao|trong|la|khoang) nam (?:nao|may|bao nhieu)|(?:vao|tu) thoi (?:nao|ky nao|gian nao)|khi nao|luc nao|bao gio|hoi nao|thoi (?:gian|diem)|ngay (?:thang nam|nao|may|bao nhieu)|thang (?:may|nao)|the ki nao|the ky (?:thu )?(?:may|nao|bao nhieu)|moc (?:nam|thoi gian)|nien dai|nam thang|nam sinh|nam mat|sinh nam|mat nam|ngay sinh|ngay mat|vao nam|tu bao gio|bao nhieu nam truoc|cach day may nam|doi vua nao|trieu dai nao|thoi vua nao|giai doan nao|lan nao|nam nao vay|nhung nam nao|nam bao nhieu|khong ro nam nao|vao luc nao|moc nao|nam (?:khoi cong|khanh thanh|xay|dung|thanh lap|cong nhan|trung tu|hoan thanh|ghi danh|phuc dung|cat bang)|nam duoc|nam (?:unesco|sinh|qua doi|ban hanh)|ngay (?:xay dung|duoc cong nhan|thanh lap|khoi cong|khanh thanh|hoan thanh|trung tu|thanh lap|qua doi)',t)
    numeric=found(r'[1-9]\d{2,3}',t)
    if numeric and not found(r'nao|may|bao nhieu|luc nao|moc|thoi gian|thoi diem|nam (?:sinh|mat) (?:va|cua)',t):
        when=found(r'co (?:phai|dung)|phai khong|dung (?:khong|chua|chu)|hay (?:vao )?(?:nam )?\d+|phai chang|that khong|kiem (?:chung|tra)|xac (?:minh|nhan)|co dung|dung la',t) or bool(re.search(r'\d{3,4} (?:khong|a|ha|u)$',t.strip()))
    if not when:return set()
    clean=re.sub(r'\b(?:ve ban thiet ke|sinh hoat|sinh thai|sinh vien|sinh song|ky sinh|sinh ton|ve sinh|ngay sinh nhat|sinh nhat|hoc sinh|sinh ke|phat sinh|sinh vat|khong mat phi|mat bao lau|mat may gio|mat bao nhieu|mat tich|tu ngay|phat trien kinh te|dung tuong|su dung|san sinh|noi sinh)\b',' ',t)
    if found(r'khai sinh',t): clean=t.replace('khai sinh','thanh lap')
    hits=set()
    # An infinitive after "khởi công" is not a second dated event.
    for f in ['start_date','restoration_date','completion_date','opening_date','foundation_date']:
        marker=r'\b(?:'+TIME[f]+r')\b'
        if re.search(marker,clean):
            hits.add(f)
            clean=re.sub(marker+r'(?: (?:viec )?(?:thi cong|xay dung|xay|dung lai))?', ' ',clean)
    for f in ['birth_date','death_date','construction_date','national_rank_date','inscription_date','designation_date']:
        if found(TIME[f],clean):hits.add(f)
    if 'designation_date' in hits and not found(r'cong nhan|duoc xep|tro thanh|phong|vinh danh|ghi danh|danh hieu|vao danh sach|duoc cong bo|duoc thu tuong|duoc trao|quyet dinh|duoc chon|duoc dua|duoc liet|xep hang|duoc goi|co tu',t):
        hits.discard('designation_date')
    if 'designation_date' in hits and not found(r'unesco|the gioi|nhan loai',t):
        hits.discard('inscription_date')
    if 'designation_date' in hits and not found(r'di tich',t):hits.discard('national_rank_date')
    if 'inscription_date' in hits and not found(r'unesco|the gioi|nhan loai|di san|phi vat the|ghi danh',t):hits.discard('inscription_date')
    return hits
def semantic_fields(t):
    t=t.strip()
    out=dates(t)
    people=found(r'ai|nguoi nao|ho ten|ten (?:cua |cac |nhung |vi |nhom )?(?:nguoi|tac gia|kien truc su|nghe nhan|dau bep|vi|ky su)|ten tuoi|kien truc su nao|nhom nao|ca nhan nao|don vi nao|tac gia nao|cha de|nguoi dau bep nao|danh tinh|nguoi dung sau|cong (?:cua|la cua)|ban tay (?:cua )?ai|bac nao|ky su nao|vi nao|nha nao|ten nha thiet ke|do ai|nguoi dau tien|chu nhan|nguoi (?:nghi ra|ve ban|thiet ke|sang tao|phat minh|dat but|sang che|khoi xuong)|tac gia (?:ban|thiet ke|cua)',t)
    design=found(r'thiet ke|do an|ban (?:ve|thiet ke|phac thao|hoa do|ve thiet ke|ve dau tien)|ve (?:ra |nen |lai |len )?(?:ban|do an|cay cau|cau|ngoi|mau|so do|kieu|hinh|phac thao|kien truc|cong trinh|nha|phuong an)|kien truc su|kien truc (?:do|cua)|tao dang|phac (?:thao|hoa)|len y tuong kien truc|loi kien truc cua ai|kien truc cong trinh do|chu tri do an|lap hoa do|ve phuong an|kien truc su chu tri|chu tri kien truc|dung but ve|tac gia kien truc|kien truc cua vi nao|ve nen|thiet ke bo cuc|kien tao hinh dang|chiu trach nhiem ve kien truc',t)
    role=found(r'nghi (?:ra|nen)|sang (?:tao|che)|phat minh|che (?:ra|tac|bien lan dau|bien dau tien)|khoi xuong|lam ra|khoi nguon tu ai|dat nen mong|bien tau dau tien|lam (?:mon )?.{0,27}dau tien|dau tien.{0,28}(?:lam|nau|che bien|tao|ban|bien tau)|tao ra|khoi sinh|khai sinh|tao nen|tao mon|phat kien|bay ra|nay ra|sang tac|phat trien cong thuc|nau (?:ra|dau tien)|thu nay dau tien|bat nguon tu ai|truyen nghe dau tien|phat tich tu ai|lam dau tien|nghi ngay ra|nguoi khoi dau|khoi thuy|cha de|ong to|ba to|tac gia (?:cua )?(?:mon|cong thuc)|nghi ra dau tien',t)
    if people and design and not (found(r'(?:nam nao|bao nhieu|kieu|phong cach|tieu su|que|o dau|khi nao|nam sinh|mat nam)',t) and not found(r'ai|ten|danh tinh|nguoi nao|tac gia nao|do ai|kien truc su nao',t)):
        out.add('designer')
    if people and role and not (design and not found(r'mon|cong thuc|thuc an|am thuc|dac san|cong thuc',t)) and not found(r'ai (?:thanh lap|khai sinh) (?:tinh|thanh pho|xa|huyen|vung|bao tang)',t):
        out.add('creator')
    count=found(r'bao nhieu|may|so (?:nguoi|nhan chung|luong|luot|dan|nguoi co mat)|dem|bao nhieu|con so|tong so|dong (?:khong|co)|uoc tinh|nguoi (?:duoc )?ghi nhan|co (?:dung )?\d+ (?:nguoi|nhan chung)',t)
    witness=found(r'chung kien|nhan chung|muc kich|tan ?mat|tan tai|thay (?:su viec|canh|su kien|truc tiep)|truc tiep (?:nhin|thay|quan sat)|nhin thay|tan thay|co mat de xem|lam chung|co mat tai cho|tung thay|thay tan',t)
    if count and witness:out.add('witness_count')
    cooking=found(r'nguyen lieu|gia vi|suat|khau phan|moi phan|cong thuc|che bien|bep|lam mon|mon an|bot|muoi|gao|nuoc mam|nuoc dung|thit|ca tuoi|ngo|tom|hanh|rau|dau an|sua|tron|pha|ca phe|nau|goi|moi to|moi bat|tung thu|moi thu',t)
    amt=found(r'gam|gram|gr|gramme|kg|ki lo|kilogam|miligam|ml|mililit|lit|lang|thia|muong|chen|coc|chut|phan tram|[0-9]+(?:g|kg|ml)|g',t)
    if (found(r'dinh luong|trong luong (?:moi|tung|nguyen lieu)|khoi luong (?:cua |cho )?(?:moi|tung|cac|nguyen lieu|gia vi)|luong (?:cua |moi |tung |cho )?(?:nguyen lieu|gia vi)|ti le (?:pha|tron|cac|tung|moi|nguyen lieu)|ty le (?:pha|tron|cac|tung|moi|nguyen lieu)',t)
       or cooking and (found(r'can bao nhieu|dung bao nhieu|bao nhieu (?:cho|de|bot|gao|muoi|thit|tom|nuoc|duong)|can may|bao nhieu (?:gam|gram|g|kg|ml|lit|lang)|can (?:dung )?(?:bao nhieu|may)|cho vao (?:may|bao nhieu)|moi thu bao nhieu|can dong|lieu luong|can nang (?:moi|tung)|luong (?:gao|bot|muoi|thit|duong)|moi loai bao nhieu|can cu the|phan luong|tong luong',t) or amt and found(r'bao nhieu|may|moi|tung|cho|theo|dung|can|mot suat|mot phan|phan an|chinh xac',t))
       or found(r'bao nhieu (?:gam|gram|gr|g|ml)|may (?:gam|gram|ml)',t) and not found(r'vang|bac|dong ho|hien vat|bao vat|tuong|buc tuong|chuong|kiem|da quy',t)):
        if not found(r'bao nhieu (?:tien|dong|vnd|nguoi|phut|gio|loai|mon|ngay|nam|km|met|buoc|khach|cay so)|gia (?:mot|bao nhieu)',t) or found(r'bao nhieu (?:gam|gram|g|kg|ml|lit)|dinh luong|ty le|ti le',t):
            out.add('recipe_amount')
    return out

def read_question(question):
    if not isinstance(question,str) or not 0<len(question.strip())<=4096:raise ValueError('invalid question size')
    result=set()
    for sentence in re.split('[;.!?]+',fold(question)):
        sentence=re.sub(r'\bkhong (?:chi|nhung|the khong)\b',' ',sentence)
        for enabled,span in active(sentence):
            # Soft conjunctions between a date request and a person request
            # must not make "born" or "designed" into a second request.
            parts=re.split(r',|\b(?:va|roi|con|kem theo|cung nhu|dong thoi)\b',span)
            seen=set()
            for part in parts:
                if not part.strip():continue
                seen.update(semantic_fields(part.strip()))
            # Coordinated events may share a final interrogative.
            dated=dates(span)
            if len(dated)>1 and not any(found(r'ai|bao nhieu nguoi|bao nhieu gam|da duoc',t) and not dates(t) for t in parts):
                seen.update(dated)
            if len(parts)>1 and (not seen or found(r'(?:nguoi|tac gia|kien truc su) nao|do ai|la ai|ai la|ai da|bao nhieu gam|may gam|dinh luong|bao nhieu nhan chung',span)):
                seen.update(semantic_fields(span)-set(TIME))
            if enabled:result.update(seen)
            else:result.difference_update(seen)
    return sorted(result)
