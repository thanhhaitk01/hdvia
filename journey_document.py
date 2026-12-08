"""Bounded extraction of travel documents; no network, file execution or persistence."""
from io import BytesIO
from pathlib import Path, PurePath
import json
import subprocess
import sys
import re
import zipfile
import xml.etree.ElementTree as ET

MAX_BYTES = 4 * 1024 * 1024
MAX_TEXT = 19000  # Journey parser accepts at most 20000 characters.
MAX_XML = 2 * 1024 * 1024
MAX_EXPANDED = 16 * 1024 * 1024
MAX_PAGES = 20
SUPPORTED = {".txt", ".csv", ".pdf", ".docx", ".xlsx", ".pptx"}


class DocumentError(ValueError):
    pass


def _checked_text(text):
    if "\x00" in text:
        raise DocumentError("Tệp chứa dữ liệu không phải văn bản.")
    text = text.replace("\r\n", "\n").replace("\r", "\n").strip()
    if not text:
        raise DocumentError("Không tìm thấy văn bản. Ảnh và bản scan cần OCR tiếng Việt.")
    if len(text) > MAX_TEXT:
        raise DocumentError("Tài liệu có quá nhiều chữ; hãy chia nhỏ (tối đa 19.000 ký tự mỗi lần).")
    return text


def _xml(z, name):
    info = z.getinfo(name)
    if info.file_size > MAX_XML:
        raise DocumentError("Phần nội dung Office vượt giới hạn an toàn.")
    data = z.read(info).decode("utf-8-sig")
    if "\x00" in data or re.search(r"<!\s*(?:DOCTYPE|ENTITY)", data, re.I):
        raise DocumentError("Cấu trúc XML không được hỗ trợ.")
    return ET.fromstring(data)


def _office(data, ext):
    with zipfile.ZipFile(BytesIO(data)) as z:
        entries = z.infolist()
        if (len(entries) > 400 or sum(i.file_size for i in entries) > MAX_EXPANDED
                or len({i.filename for i in entries}) != len(entries)
                or any(i.flag_bits & 1 for i in entries)):
            raise DocumentError("Tệp Office quá lớn, mã hóa hoặc không an toàn.")
        names = set(z.namelist())
        if any("vbaproject" in n.lower() for n in names):
            raise DocumentError("Không hỗ trợ tài liệu có macro.")
        if "[Content_Types].xml" not in names:
            raise DocumentError("Không nhận diện được định dạng Office.")
        lines = []
        if ext == ".docx":
            root = _xml(z, "word/document.xml")
            ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
            for p in root.iter(ns + "p"):
                parts = []
                for node in p.iter():
                    if node.tag == ns + "t":
                        parts.append(node.text or "")
                    elif node.tag == ns + "tab":
                        parts.append("\t")
                    elif node.tag == ns + "br":
                        parts.append("\n")
                lines.append("".join(parts))
        elif ext == ".pptx":
            ns = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
            slides = sorted((n for n in names if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)),
                            key=lambda n: int(re.search(r"slide(\d+)", n)[1]))
            if not slides or len(slides) > MAX_PAGES:
                raise DocumentError("Chỉ hỗ trợ tối đa 20 slide có văn bản.")
            for index, name in enumerate(slides, 1):
                root = _xml(z, name)
                paragraphs = ["".join(t.text or "" for t in p.iter(ns + "t"))
                              for p in root.iter(ns + "p")]
                if not any(p.strip() for p in paragraphs):
                    raise DocumentError("Có slide không đọc được chữ; ảnh cần OCR.")
                lines.append(f"Slide {index}")
                lines.extend(paragraphs)
        else:
            ns = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
            shared = []
            if "xl/sharedStrings.xml" in names:
                shared = ["".join(t.text or "" for t in si.iter(ns + "t"))
                          for si in _xml(z, "xl/sharedStrings.xml").iter(ns + "si")]
            sheets = sorted((n for n in names if re.fullmatch(r"xl/worksheets/sheet\d+\.xml", n)),
                            key=lambda n: int(re.search(r"sheet(\d+)", n)[1]))
            if not sheets or len(sheets) > 10:
                raise DocumentError("Chỉ hỗ trợ tối đa 10 trang tính.")
            count = 0
            chars = 0
            for index, name in enumerate(sheets, 1):
                lines.append(f"Trang tính {index}")
                for row in _xml(z, name).iter(ns + "row"):
                    cells = []
                    for c in row.iter(ns + "c"):
                        count += 1
                        if count > 10000:
                            raise DocumentError("Bảng có quá nhiều ô; hãy chia nhỏ.")
                        v = c.findtext(ns + "v") or ""
                        if c.get("t") == "s" and v:
                            idx = int(v)
                            if idx < 0 or idx >= len(shared):
                                raise DocumentError("Bảng tham chiếu chữ không hợp lệ.")
                            v = shared[idx]
                        elif c.get("t") == "inlineStr":
                            v = "".join(t.text or "" for t in c.iter(ns + "t"))
                        elif c.find(ns + "f") is not None and not v:
                            v = "[chưa có giá trị tính sẵn]"
                        if v:
                            item = f"{c.get('r','')}: {v}"
                            chars += len(item) + 3
                            if chars > MAX_TEXT:
                                raise DocumentError("Bảng quá nhiều chữ; hãy chia nhỏ.")
                            cells.append(item)
                    if cells:
                        lines.append(" | ".join(cells))
        if ext == ".xlsx" and not count:
            raise DocumentError("Không tìm thấy dữ liệu bảng tính.")
        if ext == ".xlsx" and not chars:
            raise DocumentError("Không tìm thấy giá trị trong bảng tính.")
        return "\n".join(lines)


def extract_document(filename, data):
    """Accept only bounded data and explicitly reject unsupported/empty documents."""
    ext = PurePath(filename or "").suffix.lower()
    if ext not in SUPPORTED:
        raise DocumentError("Hỗ trợ PDF có chữ, DOCX, XLSX, PPTX, TXT và CSV. Ảnh/scan chưa hỗ trợ OCR.")
    if not data or len(data) > MAX_BYTES:
        raise DocumentError("Tệp rỗng hoặc vượt 4 MB.")
    try:
        if ext in {".txt", ".csv"}:
            text = data.decode("utf-8-sig")
        elif ext == ".pdf":
            if not data.startswith(b"%PDF-"):
                raise DocumentError("Tệp không đúng định dạng PDF.")
            from pypdf import PdfReader
            reader = PdfReader(BytesIO(data), strict=True)
            if reader.is_encrypted:
                raise DocumentError("PDF có mật khẩu không được hỗ trợ.")
            if len(reader.pages) > MAX_PAGES:
                raise DocumentError("PDF tối đa 20 trang mỗi lần.")
            pages = []
            for page in reader.pages:
                value = page.extract_text() or ""
                if not value.strip():
                    raise DocumentError("PDF có trang không đọc được chữ; cần bản PDF có văn bản hoặc OCR.")
                pages.append(value)
                if sum(map(len, pages)) > MAX_TEXT:
                    raise DocumentError("PDF quá nhiều chữ; hãy chia nhỏ.")
            text = "\n".join(pages)
        else:
            text = _office(data, ext)
        return _checked_text(text)
    except DocumentError:
        raise
    except Exception:
        raise DocumentError("Không đọc được tệp. Hãy kiểm tra định dạng hoặc thử bản khác.") from None



def extract_document_bounded(filename, data):
    """Run untrusted parsing in a short-lived worker with resource limits."""
    ext = PurePath(filename or "").suffix.lower()
    if ext not in SUPPORTED or not data or len(data) > MAX_BYTES:
        return extract_document(filename, data)  # validation only; no parsing
    try:
        proc = subprocess.run(
            [sys.executable, str(Path(__file__).resolve()), "upload" + ext],
            input=data, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            timeout=12, check=False,
        )
        if proc.returncode != 0 or len(proc.stdout) > MAX_TEXT * 8 + 4096:
            raise DocumentError("Không đọc được tệp trong giới hạn tài nguyên.")
        result = json.loads(proc.stdout)
        if result.get("error"):
            raise DocumentError(str(result["error"])[:300])
        return _checked_text(result["text"])
    except DocumentError:
        raise
    except (OSError, subprocess.TimeoutExpired, ValueError, KeyError, TypeError):
        raise DocumentError("Không đọc được tệp trong giới hạn tài nguyên.") from None


if __name__ == "__main__":
    # Production runs on Linux. Fail closed if the worker cannot set limits.
    import resource
    resource.setrlimit(resource.RLIMIT_AS, (512 * 1024 * 1024, 512 * 1024 * 1024))
    resource.setrlimit(resource.RLIMIT_CPU, (8, 8))
    try:
        result = {"text": extract_document(sys.argv[1], sys.stdin.buffer.read(MAX_BYTES + 1))}
    except DocumentError as exc:
        result = {"error": str(exc)}
    print(json.dumps(result, ensure_ascii=True))
