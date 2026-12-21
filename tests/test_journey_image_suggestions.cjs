// Isolated behavior tests: mocked DOM and fetch; no browser or provider calls.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');
const src = fs.readFileSync(process.env.HDVIA_CHAT_SOURCE || path.join(__dirname, '../static/hdvia-journey-chat.js'), 'utf8');
function section(start,end) {
  const a=src.indexOf(start), b=src.indexOf(end,a+start.length);
  assert.ok(a>=0 && b>a, 'Missing source section: '+start);
  return src.slice(a,b);
}
class Element {
  get childNodes() {return this.children;}
  constructor(tag='div') {this.tag=tag;this.dataset={};this.children=[];this.hidden=false;this.isConnected=true;this.listeners={};}
  append(...children) {for(const c of children)this.appendChild(c);}
  appendChild(c){this.children.push(c);if(typeof c==='object')c.parent=this;return c;}
  replaceChildren(){this.children=[];}
  remove(){if(this.parent)this.parent.children=this.parent.children.filter(c=>c!==this);}
  querySelectorAll(s){return this.children.filter(c=>typeof c==='object'&&(s.startsWith('.')?c.className===s.slice(1):c.tag===s));}
  querySelector(s){return this.querySelectorAll(s)[0]||null;}
  addEventListener(name,fn){this.listeners[name]=fn;}
  focus(){this.focused=true;}
  dispatchEvent(e){this.event=e.type;}
  setAttribute(k,v){this[k]=String(v);}
  removeAttribute(k){delete this[k];}
}
const good={ok:true,image_url:'https://example.invalid/photo.jpg',source_url:'https://example.invalid/file',artist:'Fixture author',provenance:{license:'CC BY 4.0'}};
function harness(fetcher=async()=>({ok:true,json:async()=>good})) {
  const log=new Element(),input=new Element('textarea'),calls=[];
  const ctx=vm.createContext({busy:false,document:{createElement:t=>new Element(t)},log,input,URL,URLSearchParams,AbortController,Event,setTimeout,clearTimeout,fetch:async (...args)=>{calls.push(args[0]);return fetcher(...args);}});
  vm.runInContext('const imageRequests=new Map(); const MAX_IMAGE_REQUESTS=3; const imageQueue=[]; let activeImageRequests=0; let imageObserver=null;\n'+section('  function make(', '  function registerImages(')+section('  function showSuggestions(', '  const narrationRequest =')+'\nthis.api={applyImage,resolveImage,fetchImageData,enqueueImage,showSuggestions};',ctx);
  return {api:ctx.api,log,input,calls,setBusy:v=>{ctx.busy=v;}};
}
function card(dataset={},decode=async()=>{}) {
  const n=new Element();n.dataset={placeImage:'An Bình',...dataset};
  const img=n.appendChild(new Element('img'));img.hidden=true;img.decode=decode;
  const icon=n.appendChild(new Element());icon.className='journey-place-icon';
  const source=n.appendChild(new Element());source.className='journey-image-source';source.hidden=true;
  return {n,img,icon,source};
}
const curated={imageUrl:good.image_url,imageSource:good.source_url,imageArtist:good.artist,imageLicense:good.provenance.license};
test('curated image retains attribution and avoids fetch',async()=>{const h=harness(),c=card(curated);await h.api.resolveImage(c.n);assert.equal(h.calls.length,0);assert.equal(c.img.hidden,false);assert.equal(c.source.hidden,false);assert.equal(c.source.children[1].href,good.source_url);assert.ok(c.source.children.join(' ').includes('CC BY 4.0'));});
test('decode failure falls back to API',async()=>{const h=harness(),c=card({...curated,imageUrl:'https://example.invalid/broken.jpg'});c.img.decode=async()=>{if(c.img.src.includes('broken'))throw Error('decode');};await h.api.resolveImage(c.n);assert.equal(h.calls.length,1);assert.equal(c.img.src,good.image_url);assert.equal(c.img.hidden,false);});
test('missing license never displays an image',async()=>{const h=harness(async()=>({ok:true,json:async()=>({...good,provenance:{}})})),c=card();await h.api.resolveImage(c.n);assert.equal(c.img.hidden,true);assert.equal(c.source.hidden,true);assert.equal(c.icon.hidden,false);});
test('non-HTTPS image is rejected',async()=>{const h=harness(async()=>({ok:true,json:async()=>({...good,image_url:'http://example.invalid/a.jpg'})})),c=card();await h.api.resolveImage(c.n);assert.equal(c.img.hidden,true);});
test('404 preserves icon without invented attribution',async()=>{const h=harness(async()=>({ok:false,status:404})),c=card();await h.api.resolveImage(c.n);assert.equal(c.icon.hidden,false);assert.equal(c.source.hidden,true);});
test('same name but distinct coordinates have separate requests',async()=>{const h=harness(),a=card({lat:'10',lon:'105'}),b=card({lat:'16',lon:'108'});await Promise.all([h.api.resolveImage(a.n),h.api.resolveImage(b.n)]);assert.equal(h.calls.length,2);assert.match(h.calls[0],/lat=10&lon=105/);assert.match(h.calls[1],/lat=16&lon=108/);});
test('same normalized name and coordinate share request',async()=>{const h=harness(),a=card({lat:'16',lon:'108'}),b=card({placeImage:' AN  BÌNH ',lat:'16',lon:'108'});await Promise.all([h.api.resolveImage(a.n),h.api.resolveImage(b.n)]);assert.equal(h.calls.length,1);});
test('new suggestions replace old and limit to four',()=>{const h=harness();h.api.showSuggestions(['Cũ']);h.api.showSuggestions(['Mới 1','Mới 2','Mới 3','Mới 4','Mới 5']);assert.equal(h.log.children.length,1);assert.equal(h.log.children[0].children.length,4);assert.equal(h.log.children[0]['aria-label'],'Câu hỏi tiếp theo');assert.equal(h.log.children[0].children[0].textContent,'Mới 1');});
test('suggestion click fills input without submitting',()=>{const h=harness();h.api.showSuggestions(['Hỏi tiếp về Huế']);h.log.children[0].children[0].listeners.click();assert.equal(h.input.value,'Hỏi tiếp về Huế');assert.equal(h.input.focused,true);assert.equal(h.input.event,'input');});
test('busy composer ignores suggestion clicks',()=>{const h=harness();h.api.showSuggestions(['Hỏi tiếp']);h.setBusy(true);h.log.children[0].children[0].listeners.click();assert.equal(h.input.value,undefined);});
test('no suggestions clears stale suggestions',()=>{const h=harness();h.api.showSuggestions(['Cũ']);h.api.showSuggestions([]);assert.equal(h.log.children.length,0);});
test('temporarily detached queued card can be re-enqueued',async()=>{const h=harness(),c=card();c.n.isConnected=false;h.api.enqueueImage(c.n);assert.notEqual(c.n.dataset.imageQueued,'1');c.n.isConnected=true;h.api.enqueueImage(c.n);await new Promise(r=>setImmediate(r));assert.equal(c.n.dataset.imageResolved,'1');});

// Run the actual timeline renderer, keeping each day's DOM separate so that
// a correct forecast attached to the wrong date cannot satisfy the test.
function renderDays(extra={}) {
  const root=new Element();
  const context=vm.createContext({window:{},document:{createElement:t=>new Element(t)}});
  vm.runInContext(section('  function make(', '  function norm(')+
    section('  function imageMetadata(', '  const contentLabels ='),context);
  const place='Hội An';
  const days=[
    {day:1,visit_date:'2026-12-31',places:[place]},
    {day:2,visit_date:'2027-01-01',places:[place]},
    {day:8,visit_date:'2027-01-07',places:[place]},
  ];
  const weather={[place]:[
    {date:'2026-12-30',condition:'Sai ngày'},
    {date:'2027-01-02',condition:'Ngày khác'},
    {date:'2027-01-01',condition:'Mưa đầu năm'},
    {date:'2026-12-31',condition:'Nắng cuối năm'},
  ]};
  context.renderItinerary({start_date:'2026-12-31',places:[{name:place}],days,weather,...extra},root);
  const timeline=root.querySelector('.journey-overview-card').querySelector('.journey-timeline');
  return timeline.querySelectorAll('.journey-day-intel').map(article=>{
    const marker=article.querySelector('.journey-day-marker').querySelector('small');
    const sections=article.querySelector('.journey-day-body').querySelectorAll('.journey-integrated-section');
    const forecasts=sections.map(section=>section.querySelector('.weather-destination-list')
      .querySelector('.weather-destination-card').querySelector('.weather-place-head')
      .querySelector('span').textContent.split(' · ')[0]);
    return {date:marker?.textContent,forecasts};
  });
}

test('proposed itinerary matches out-of-order forecasts by visit date across New Year',()=>{
  const [first,second]=renderDays();
  assert.deepEqual(first,{date:'2026-12-31',forecasts:['Nắng cuối năm']});
  assert.deepEqual(second,{date:'2027-01-01',forecasts:['Mưa đầu năm']});
});
test('day eight without a matching forecast never borrows the first row',()=>{
  assert.deepEqual(renderDays()[2],{date:'2027-01-07',forecasts:[]});
});
test('supplied programme retains precedence over proposed visit dates',()=>{
  const [first]=renderDays({operations:{kind:'SUPPLIED_TOUR',days:[{day:1,date:'2027-01-01'}]}});
  assert.deepEqual(first,{date:'2027-01-01',forecasts:['Mưa đầu năm']});
});
