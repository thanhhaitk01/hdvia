import io
import unittest
import zipfile
from journey_document import DocumentError, extract_document, extract_document_bounded, MAX_BYTES


def office(name, xml):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr(name, xml)
    return out.getvalue()


class DocumentTests(unittest.TestCase):
    def test_text_keeps_days(self):
        raw = "Ngày 1: Lý Sơn\r\nNgày 2: Đà Nẵng"
        self.assertEqual(extract_document("tour.txt", raw.encode()), raw.replace("\r\n", "\n"))

    def test_docx_paragraphs(self):
        doc = office("word/document.xml", '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:p><w:r><w:t>Ngày 1: Lý Sơn</w:t></w:r></w:p><w:p><w:r><w:t>Ngày 2: Đà Nẵng</w:t></w:r></w:p></w:document>')
        self.assertEqual(extract_document("tour.docx", doc), "Ngày 1: Lý Sơn\nNgày 2: Đà Nẵng")

    def test_xlsx_cells(self):
        book = office("xl/worksheets/sheet1.xml", '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData><row><c r="A1" t="inlineStr"><is><t>Ngày 1</t></is></c><c r="B1" t="inlineStr"><is><t>Sa Kỳ</t></is></c></row></sheetData></worksheet>')
        self.assertIn("A1: Ngày 1 | B1: Sa Kỳ", extract_document("tour.xlsx", book))

    def test_pptx(self):
        deck = office("ppt/slides/slide1.xml", '<s xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><a:p><a:r><a:t>Đảo Bé</a:t></a:r></a:p></s>')
        self.assertIn("Đảo Bé", extract_document("tour.pptx", deck))

    def test_csv(self):
        self.assertEqual(extract_document("tour.csv", b"day,place\n1,Hue"), "day,place\n1,Hue")

    def test_rejections(self):
        for name, data in [("tour.jpg", b"test"), ("tour.exe", b"test"), ("tour.pdf", b"fake"), ("tour.txt", b"\x00"), ("tour.txt", b"a" * (MAX_BYTES + 1)), ("tour.docx", b"notzip")]:
            with self.subTest(name=name), self.assertRaises(DocumentError):
                extract_document(name, data)

    def test_dtd_rejected(self):
        doc = office("word/document.xml", '<!DOCTYPE x [<!ENTITY a "test">]><x>&a;</x>')
        with self.assertRaises(DocumentError):
            extract_document("tour.docx", doc)

    def test_blank_pdf_rejected(self):
        from pypdf import PdfWriter
        out = io.BytesIO()
        writer = PdfWriter()
        writer.add_blank_page(width=612, height=792)
        writer.write(out)
        with self.assertRaises(DocumentError):
            extract_document("scan.pdf", out.getvalue())

    def test_bounded_worker(self):
        raw = "Ngày 1: Lý Sơn\nNgày 2: Đà Nẵng"
        self.assertEqual(extract_document_bounded("tour.txt", raw.encode()), raw)

    def test_empty_office_parts_are_not_text(self):
        book = office("xl/worksheets/sheet1.xml", '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData/></worksheet>')
        with self.assertRaises(DocumentError):
            extract_document("empty.xlsx", book)
        deck = office("ppt/slides/slide1.xml", '<s/>')
        with self.assertRaises(DocumentError):
            extract_document("empty.pptx", deck)


    def test_attachment_picker_contract(self):
        from pathlib import Path
        root = Path(__file__).resolve().parents[1]
        html = (root / "templates/journey.html").read_text(encoding="utf-8")
        js = (root / "static/hdvia-journey-chat.js").read_text(encoding="utf-8")
        css = (root / "static/hdvia-1-0-approved-shell.css").read_text(encoding="utf-8")
        for item in ("journey-attachment-plus", "journey-camera-button", "journey-photo-button", "journey-document-button"):
            self.assertEqual(html.count('id="' + item + '"'), 1)
            self.assertIn(item, js)
        self.assertIn('capture="environment"', html)
        self.assertIn('aria-controls="journey-attachment-options"', html)
        self.assertIn('reader.readAsDataURL(file)', js)
        self.assertIn('ảnh không được tải lên máy chủ', js)
        self.assertIn('.journey-attachment-options[hidden]', css)

    def test_enter_to_send_contract(self):
        from pathlib import Path
        root = Path(__file__).resolve().parents[1]
        html = (root / "templates/journey.html").read_text(encoding="utf-8")
        js = (root / "static/hdvia-journey-chat.js").read_text(encoding="utf-8")
        self.assertIn('enterkeyhint="send"', html)
        self.assertIn('event.key !== "Enter" || event.shiftKey', js)
        self.assertIn('event.isComposing || composingText || event.keyCode === 229', js)
        self.assertIn('busy || event.repeat || !(input.value.trim() || stagedFile)', js)


    def test_reference_pill_composer_contract(self):
        from pathlib import Path
        root = Path(__file__).resolve().parents[1]
        html = (root / "templates/journey.html").read_text(encoding="utf-8")
        css = (root / "static/hdvia-1-0-approved-shell.css").read_text(encoding="utf-8")
        js = (root / "static/hdvia-journey-chat.js").read_text(encoding="utf-8")
        start = html.index('class="journey-composer-bar"')
        end = html.index('class="journey-document-tools"', start)
        composer = html[start:end]
        self.assertLess(composer.index('id="journey-attachment-plus"'), composer.index('id="query"'))
        self.assertLess(composer.index('id="query"'), composer.index('id="journey-voice"'))
        self.assertIn('placeholder="{{ request_label }}"', composer)
        self.assertIn('<label for="query" class="journey-composer-label">{{ request_label }}</label>', html)
        for prompt in ("Nhập câu hỏi, điểm đến hoặc lịch trình", "Nhập tên điểm đến hoặc chủ đề cần tra cứu",
                       "Nhập câu hỏi hoặc tình huống nghiệp vụ", "Nhập yêu cầu soạn hoặc chỉnh thuyết minh",
                       "Nhập lịch trình hoặc yêu cầu lập hành trình"):
            self.assertIn(prompt, html)
        self.assertNotIn('journey-composer-tools', composer)
        self.assertIn('flex-direction:row!important', css)
        self.assertIn('submit.hidden = !hasMessage && !busy', js)
        self.assertIn('voice.hidden = hasMessage || busy', js)

    def test_chat_messages_align_by_speaker(self):
        from pathlib import Path
        root = Path(__file__).resolve().parents[1]
        css = (root / "static/hdvia-1-0-approved-shell.css").read_text(encoding="utf-8")
        js = (root / "static/hdvia-journey-chat.js").read_text(encoding="utf-8")
        self.assertIn("align-self:flex-end!important;width:fit-content!important", css)
        self.assertIn("align-self:flex-start!important;width:100%!important", css)
        self.assertIn("max-width:87%!important", css)
        self.assertIn("white-space:pre-wrap!important;overflow-wrap:anywhere!important", css)
        self.assertIn('role === "user" ? "Bạn" : "HDVIA"', js)


    def test_ocr_trial_composer_contract(self):
        from pathlib import Path
        root = Path(__file__).resolve().parents[1]
        html = (root / "templates/journey.html").read_text(encoding="utf-8")
        js = (root / "static/hdvia-journey-chat.js").read_text(encoding="utf-8")
        self.assertIn('class="journey-composer-surface"', html)
        self.assertLess(html.index('id="journey-photo-preview"'), html.index('class="journey-composer-bar"'))
        self.assertNotIn('id="journey-photo-ocr"', html)
        self.assertIn("window.HDVIAOCR.readImage(file)", js)
        self.assertIn("window.HDVIAOCR.readPdf(file)", js)
        self.assertIn("await readAttachment(file)", js)
        self.assertIn("response.status === 422", js)
        self.assertIn("stagedFile", js)
