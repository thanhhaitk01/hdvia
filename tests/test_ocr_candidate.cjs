const {test}=require('node:test');const a=require('node:assert/strict');
const o=require('../static/hdvia-ocr.js');
function png(w,h){const b=new ArrayBuffer(33),v=new DataView(b);v.setUint32(0,0x89504e47);v.setUint32(4,0x0d0a1a0a);v.setUint32(8,13);v.setUint32(12,0x49484452);v.setUint32(16,w);v.setUint32(20,h);return b;}
test('accept PNG header',()=>a.deepEqual(o.imageDimensions(png(800,1200),'image/png'),{width:800,height:1200}));
test('reject malformed and oversized headers',()=>{a.throws(()=>o.imageDimensions(new ArrayBuffer(4),'image/png'));a.throws(()=>o.imageDimensions(png(10000,10000),'image/png'));});
test('bound file size',()=>{a.throws(()=>o.validate({size:0,type:'image/png'},false));a.throws(()=>o.validate({size:o.LIMIT.bytes+1,type:'image/png'},false));});
test('accept JPG and PDF',()=>{o.validate({size:100,type:'image/jpeg'},false);o.validate({size:100,name:'Tour.PDF'},true);});
test('reject unsupported formats',()=>{a.throws(()=>o.validate({size:100,type:'image/svg+xml'},false));a.throws(()=>o.validate({size:100,name:'a.exe'},true));});
test('bound raster',()=>{for(const [w,h] of [[4000,3000],[2000,10000],[612,792]]){let v=o.rasterSize(w,h,2.5);a.ok(v.width*v.height<=o.LIMIT.rasterPixels);a.ok(Math.max(v.width,v.height)<=o.LIMIT.side);}});
test('preserve Vietnamese',()=>a.equal(o.checkedText('Ngày 1: Huế\r\nNgày 2: Hội An'),'Ngày 1: Huế\nNgày 2: Hội An'));
test('reject blank',()=>a.throws(()=>o.checkedText('  ',2),/Trang 2/));
test('reject long text',()=>a.throws(()=>o.checkedText('a'.repeat(o.LIMIT.chars+1))));
test('preserve page order',()=>a.equal(o.composePages(['Ngày 1: Huế','Ngày 2: Đà Nẵng']),'Trang 1\nNgày 1: Huế\n\nTrang 2\nNgày 2: Đà Nẵng'));
test('reject blank page',()=>a.throws(()=>o.composePages(['a',' ']),/Trang 2/));
test('bound page count and text',()=>{a.throws(()=>o.composePages(Array(6).fill('a')));a.throws(()=>o.composePages(['a'.repeat(10000),'b'.repeat(10000)]));});

test('WebKit and iOS OCR use the local scalar LSTM core',()=>{
  for(const ua of [
    'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/26.0 Safari/605.1.15',
    'Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 Mobile/15E148',
    'Mozilla/5.0 (iPad; CPU OS 18_1) AppleWebKit/605.1.15 CriOS/130.0 Mobile/15E148 Safari/604.1',
    'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/605.1.15 Version/17.0 Safari/605.1.15'
  ])a.equal(o.corePath(ua),'/static/ocr/v1/core/tesseract-core-lstm.wasm.js');
});
test('Chromium, Gecko and unknown engines retain the local automatic selector',()=>{
  for(const ua of [
    'Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/138.0 Mobile Safari/537.36',
    'Mozilla/5.0 AppleWebKit/537.36 Chromium/121.0 Safari/537.36',
    'Mozilla/5.0 Gecko/20100101 Firefox/141.0','',undefined
  ])a.equal(o.corePath(ua),'/static/ocr/v1/core/');
});
