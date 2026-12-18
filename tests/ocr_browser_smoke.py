"""Real OCR smoke gate; synthetic document only, no third-party runtime requests."""
from pathlib import Path
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
import os, sys, threading, tempfile
from PIL import Image, ImageDraw, ImageFont
from playwright.sync_api import sync_playwright

root=Path(__file__).resolve().parents[1]
os.chdir(root)
sys.path.insert(0, str(root))
from journey_operations import DAY, supplied_tour, resolve_departure, review_schedule, normalize_tour_layout


def check_tour_text(raw):
    assert supplied_tour(raw), raw
    normalized = normalize_tour_layout(raw)
    matches = list(DAY.finditer(normalized))
    days = [{"day": int(m[1]), "text": normalized[m.end():matches[i+1].start() if i+1<len(matches) else len(normalized)], "places": []} for i,m in enumerate(matches)]
    assert [d["day"] for d in days] == [1, 2, 3, 4], raw
    assert resolve_departure(raw) is None, raw
    ops = review_schedule(raw, days)
    assert [d["day"] for d in ops["days"]] == [1, 2, 3, 4]
    for day, time in zip(ops["days"], ("07:10", "14:00", "08:30", "16:00")):
        assert any(event["start"] == time for event in day["events"]), day
    assert not any(issue["code"] == "DAY_COVERAGE_REVIEW" for issue in ops["issues"])


class Handler(SimpleHTTPRequestHandler):
    def do_GET(self):
        if self.path=="/":
            self.send_response(200);self.send_header("Content-Type","text/html; charset=utf-8");self.end_headers()
            self.wfile.write(b'<html><head><script src="/static/hdvia-ocr.js"></script></head><body>OCR QA</body></html>');return
        super().do_GET()
    def end_headers(self):
        if self.path in ("/static/ocr/v1/worker.min.js", "/static/ocr/v1/pdf/pdf.worker.mjs"):
            policy = "default-src 'none'; script-src 'self' 'wasm-unsafe-eval'; connect-src 'self'; worker-src 'self'"
        elif self.path == "/":
            policy = "default-src 'self'; script-src 'self' 'unsafe-inline' 'wasm-unsafe-eval'; worker-src 'self'; connect-src 'self'; img-src 'self' data:; object-src 'none'"
        else:
            policy = "default-src 'self'; script-src 'self' 'unsafe-inline'; object-src 'none'"
        self.send_header("Content-Security-Policy",policy)
        super().end_headers()

def make_image(text):
    img=Image.new("RGB",(1200,450),"white")
    ImageDraw.Draw(img).multiline_text((45,50),text,font=ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",52),fill="black",spacing=24)
    return img

server=ThreadingHTTPServer(("127.0.0.1",0),Handler)
threading.Thread(target=server.serve_forever,daemon=True).start()
origin=f"http://127.0.0.1:{server.server_port}"
try:
    with tempfile.TemporaryDirectory() as d,sync_playwright() as p:
        base=Path(d)
        one=make_image("Ngày 1: Huế\n08:00 Visit the museum")
        two=make_image("Ngày 2: Hội An\n09:00 Walking tour")
        one.save(base/"tour.png");one.save(base/"tour.pdf",save_all=True,append_images=[two])
        one.save(base/"tour.jpeg",quality=92)
        poster=Image.new("RGB",(1400,850),"white")
        draw=ImageDraw.Draw(poster)
        font=ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",42)
        draw.multiline_text((40,65),"22/12 (Thứ Ba)\nHUẾ\n\n23/12 (Thứ Tư)\nĐÀ NẴNG",font=font,fill="black",spacing=34)
        draw.multiline_text((540,65),"14:30 Quốc Học Huế\n15:40 Đầm Chuồn\n\n08:15 Đại Nội\n10:35 Chùa Thiên Mụ",font=font,fill="black",spacing=34)
        poster.save(base/"poster.jpeg",quality=93)
        four=Image.new("RGB",(1400,1200),"white")
        ImageDraw.Draw(four).multiline_text((60,60), "Ngay 1: CHU LAI\n07:10: Flight VN1641\n\nNgay 2: LY SON\n14:00: Ferry\n\nNgay 3: DA NANG\n08:30: City tour\n\nNgay 4: HA NOI\n16:00: Return",font=font,fill="black",spacing=24)
        four.save(base/"four_days.png")
        for browser_type in (p.chromium,p.webkit):
            browser=browser_type.launch()
            try:
                page=browser.new_page(viewport={"width":390,"height":844})
                external=[]
                def intercept(route):
                    if route.request.url.startswith(origin+"/"):route.continue_()
                    else:external.append(route.request.url);route.abort()
                page.route("**/*",intercept);page.goto(origin)
                for filename,typ,method in [("tour.png","image/png","readImage"),("tour.pdf","application/pdf","readPdf")]:
                    result=page.evaluate("""async ({bytes,name,type,method})=>window.HDVIAOCR[method](new File([new Uint8Array(bytes)],name,{type}))""",{"bytes":list((base/filename).read_bytes()),"name":filename,"type":typ,"method":method})
                    text=result["text"]
                    assert "Huế" in text and "08:00" in text and "museum" in text.lower(),(browser_type.name,filename,text)
                    if method=="readPdf":assert "Hội An" in text and "09:00" in text and text.index("Huế")<text.index("Hội An"),text
                    print(browser_type.name,filename,"PASS",result["confidence"])
                # JPEG and multi-column poster with the same browser-native
                # HTML image decode path used on phones. No global API mocking.
                # The OCR implementation itself no longer requires createImageBitmap.
                for filename in ("tour.jpeg","poster.jpeg"):
                    result=page.evaluate("""async ({bytes,name})=>window.HDVIAOCR.readImage(new File([new Uint8Array(bytes)],name,{type:'image/jpeg'}))""",{"bytes":list((base/filename).read_bytes()),"name":filename})
                    recognized=result["text"]
                    if filename=="tour.jpeg":
                        assert "Huế" in recognized and "08:00" in recognized,recognized
                    else:
                        assert "14:30" in recognized and "10:35" in recognized and "Đại Nội" in recognized,recognized
                    print(browser_type.name,filename,"FALLBACK PASS",result["confidence"])
                result=page.evaluate("""async ({bytes,name})=>window.HDVIAOCR.readImage(new File([new Uint8Array(bytes)],name,{type:'image/png'}))""",{"bytes":list((base/"four_days.png").read_bytes()),"name":"four_days.png"})
                check_tour_text(result["text"])
                print(browser_type.name,"four_days.png","OCR_TO_SCHEDULE PASS",result["confidence"])
                assert not external,external
            finally:browser.close()
finally:server.shutdown()
