"""Real OCR smoke gate; synthetic document only, no third-party runtime requests."""
from pathlib import Path
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
import os, threading, tempfile
from PIL import Image, ImageDraw, ImageFont
from playwright.sync_api import sync_playwright

root=Path(__file__).resolve().parents[1]
os.chdir(root)
class Handler(SimpleHTTPRequestHandler):
    def do_GET(self):
        if self.path=="/":
            self.send_response(200);self.send_header("Content-Type","text/html; charset=utf-8");self.end_headers()
            self.wfile.write(b'<html><head><script src="/static/hdvia-ocr.js"></script></head><body>OCR QA</body></html>');return
        super().do_GET()
    def end_headers(self):
        self.send_header("Content-Security-Policy","default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; worker-src 'self'; connect-src 'self'; img-src 'self' data: blob:; object-src 'none'")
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
                assert not external,external
            finally:browser.close()
finally:server.shutdown()
