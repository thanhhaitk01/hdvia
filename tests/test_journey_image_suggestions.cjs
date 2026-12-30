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
  get childElementCount() {return this.children.filter(c => c instanceof Element).length;}
  get childNodes() {return this.children;}
  constructor(tag='div') {this.tag=tag;this.dataset={};this.children=[];this.hidden=false;this.isConnected=true;this.listeners={};}
  prepend(c){c.remove();c.parent=this;this.children.unshift(c);}
  append(...children) {for(const c of children)this.appendChild(c);}
  appendChild(c){if(typeof c==='object'){c.remove();c.parent=this;}this.children.push(c);return c;}
  insertBefore(c,anchor){c.remove();const i=this.children.indexOf(anchor);assert.ok(i>=0);this.children.splice(i,0,c);c.parent=this;return c;}
  replaceChildren(){this.children=[];}
  remove(){if(this.parent)this.parent.children=this.parent.children.filter(c=>c!==this);}
  querySelectorAll(s){return this.children.filter(c=>typeof c==='object'&&(s.startsWith('.')?c.className===s.slice(1):c.tag===s));}
  querySelector(s){return this.querySelectorAll(s)[0]||this.children.filter(c=>c instanceof Element).map(c=>c.querySelector(s)).find(Boolean)||null;}
  addEventListener(name,fn){this.listeners[name]=fn;}
  focus(){this.focused=true;}
  dispatchEvent(e){this.event=e.type;}
  scrollIntoView(){}
  after(item){this.parent.append(item);}
  setAttribute(k,v){this[k]=String(v);}
  removeAttribute(k){delete this[k];}
}
const good={ok:true,image_url:'https://example.invalid/photo.jpg',source_url:'https://example.invalid/file',artist:'Fixture author',provenance:{license:'CC BY 4.0'}};
function harness(fetcher=async()=>({ok:true,json:async()=>good}), globals={}) {
  const log=new Element(),input=new Element('textarea'),calls=[];
  const ctx=vm.createContext({busy:false,window:{},...globals,document:{createElement:t=>new Element(t)},log,input,URL,URLSearchParams,AbortController,Event,setTimeout,clearTimeout,fetch:async (...args)=>{calls.push(args[0]);return fetcher(...args);}});
  vm.runInContext('const imageRequests=new Map(); const MAX_IMAGE_REQUESTS=3; const imageQueue=[]; let activeImageRequests=0; let imageObserver=null;\n'+section('  function make(', '  function registerImages(')+section('  function showSuggestions(', '  const narrationRequest =')+'\nthis.api={applyImage,resolveImage,fetchImageData,enqueueImage,showSuggestions,appendAnswerPhoto,allowProfilePhoto};',ctx);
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
function illustratedReply(overrides={}) {
  const hash='a'.repeat(64);
  return {ok:true,answer:'Dữ kiện mẫu.',result:{intent:'MEDIA',places:[{entity_id:'qa:bridge',name:'Cầu Mẫu'}]},
    answer_illustrations:[{status:'REVIEWED_PHOTO',entity_id:'qa:bridge',entity_name:'Cầu Mẫu',
      caption:'Cầu Mẫu nhìn từ bờ sông',year:2021,artist:'Tác giả QA',license:'CC BY-SA 4.0',
      url:'/static/answer-photos/'+hash+'.jpg',asset_sha256:hash,
      source_url:'https://commons.wikimedia.org/wiki/File:QA_bridge.jpg',
      license_url:'https://creativecommons.org/licenses/by-sa/4.0/',...overrides}]};
}
test('reviewed photo-only and factual answers show one local photo with source and license',()=>{
  for (const intent of ['MEDIA','HISTORY']) {
    const h=harness(), data=illustratedReply(), photo=data.answer_illustrations[0];
    data.result.intent=intent;
    if(intent==='HISTORY'){data.result.subjects=data.result.places;delete data.result.places;}
    h.api.appendAnswerPhoto(h.log,data);
    assert.equal(h.api.allowProfilePhoto(data),false);
    const img=h.log.querySelector('img'), credit=h.log.querySelector('figcaption');
    assert.equal(img.src, photo.url);
    assert.ok(img.alt.includes('Cầu Mẫu'));
    assert.equal(h.log.querySelector('a').href,photo.source_url);
    assert.ok(credit.querySelectorAll('a').some(a=>a.href===photo.license_url));
    assert.equal(h.log.children.length,1);
    assert.deepEqual(h.calls,[]);
    img.listeners.error();
    assert.equal(h.log.children.length,0);
  }
});
test('invalid photo metadata cannot load a remote image or trigger a generic fallback',()=>{
  for (const fields of [{status:'CANDIDATE'}, {entity_id:'qa:city'}, {entity_name:'Cầu khác'},
    {url:good.image_url}, {url:'/static/answer-photos/../other.jpg'}, {asset_sha256:'f'.repeat(64)},
    {source_url:'https://commons.wikimedia.org.attacker.invalid/wiki/File:QA.jpg'},
    {source_url:'https://user@commons.wikimedia.org/wiki/File:QA.jpg'},
    {license:'CC BY-NC 4.0'}, {license_url:'https://creativecommons.org/licenses/by/4.0/'},
    {artist:''}, {year:'2022'}, {caption:''}, {publication_authorized:false}]) {
    const h=harness(), data=illustratedReply(fields);
    h.api.appendAnswerPhoto(h.log,data);
    assert.equal(h.log.children.length,0,JSON.stringify(fields));
    assert.equal(h.api.allowProfilePhoto(data),false);
    assert.deepEqual(h.calls,[]);
  }
});
test('CC BY 2.0 displays only the checked JPEG bytes and credits, never a redirected or changed asset',async()=>{
  const {createHash,webcrypto}=require('node:crypto');
  const bytes=Uint8Array.from([255,216,255,224,0,0,255,217]);
  const hash=createHash('sha256').update(bytes).digest('hex');
  const data=illustratedReply({asset_sha256:hash,url:'/static/answer-photos/'+hash+'.jpg',
    artist:'David Bacon', license:'CC BY 2.0',license_url:'https://creativecommons.org/licenses/by/2.0/'});
  class FileReader {
    async readAsDataURL(blob) {
      this.result='data:'+blob.type+';base64,'+Buffer.from(await blob.arrayBuffer()).toString('base64');
      this.onload();
    }
  }
  for (const mode of ['pass','preview','mismatch','redirect','mime','unavailable']) {
    const h=harness(async(url,options)=>{
      assert.equal(options.redirect,'error');
      assert.equal(options.mode,'same-origin');
      assert.equal(options.credentials,mode==='preview'?'same-origin':'omit');
      if(mode==='unavailable')throw new Error('offline');
      return {ok:true,redirected:mode==='redirect',
        headers:{get:key=>key==='Content-Type'?(mode==='mime'?'text/html':'image/jpeg'):null},
        arrayBuffer:async()=>mode==='mismatch'?bytes.slice(1).buffer:bytes.buffer};
    },{window:{crypto:webcrypto},FileReader,Blob});
    if(mode==='preview') h.log.dataset.hdviaTrial='1';
    await h.api.appendAnswerPhoto(h.log,data);
    assert.deepEqual(h.calls,[data.answer_illustrations[0].url]);
    if(mode==='pass'||mode==='preview'){
      const image=h.log.querySelector('img');
      assert.equal(image.src,'data:image/jpeg;base64,'+Buffer.from(bytes).toString('base64'));
      image.listeners.load();
      assert.equal(h.log.querySelector('figure').hidden,false);
      assert.ok(h.log.querySelector('figcaption').children.includes('David Bacon · '));
      assert.equal(h.log.querySelector('figcaption').children.at(-1).href,data.answer_illustrations[0].license_url);
    }else assert.equal(h.log.children.length,0,mode);
  }
});
test('ambiguous, archived, held and unbound media never select a place photo',()=>{
  for(const update of [
    d=>{d.result.scope_resolution={state:'UNRESOLVED_IDENTITY'};},
    d=>{d.result.places.push({entity_id:'qa:city',name:'Cầu Mẫu'});},
    d=>{d.result.subjects=[{entity_id:'qa:other',name:'Cầu Mẫu'}];},
    d=>{d.adaptive_content={state:'ARCHIVED'};},
    d=>{d.error='unavailable';},
    d=>{d.answer_illustrations=[];},
    d=>{delete d.answer_illustrations;d.result.media_evidence=[good];},
  ]) {
    const h=harness(), data=illustratedReply();update(data);
    h.api.appendAnswerPhoto(h.log,data);
    assert.equal(h.log.children.length,0);
    assert.equal(h.api.allowProfilePhoto(data),false);
  }
  assert.equal(harness().api.allowProfilePhoto({result:{intent:'DESTINATION'}}),true);
});
test('an explicit image rejection cannot be retried by place name',async()=>{
  for(const status of ['IMAGE_TRUTH_REJECTED','LICENSE_REJECTED','ATTRIBUTION_REQUIRED']){
    const h=harness(),c=card({...curated,imageStatus:status});
    await h.api.resolveImage(c.n);
    assert.equal(c.img.src,undefined);
    assert.equal(h.calls.length,0);
  }
});
test('chat submit binds the photo to that answer only and never requests a replacement',async()=>{
  const log=new Element(),form=new Element('form'),input=new Element('textarea'),calls=[];
  Object.assign(input,{style:{},value:'Cho xem ảnh Cầu Mẫu',scrollHeight:45});
  const data=illustratedReply();
  data.result.destination_context=[{name:'Cầu Mẫu',overview:'Địa danh mẫu.',image_url:good.image_url}];
  data.adaptive_content={schema_version:1,kind:'DESTINATION_PROFILE',state:'VERIFIED',
    subjects:[{label:'Cầu Mẫu',type:'DESTINATION'}],sections:[]};
  const document=new Element();
  document.getElementById=id=>({'journey-chat-form':form,query:input,'hdvia-chat-log':log})[id];
  document.createElement=t=>new Element(t);
  const ctx=vm.createContext({document,window:{crypto:{randomUUID:()=> 'qa'},matchMedia:()=>({matches:true})},
    navigator:{onLine:true},URL,AbortController,Event,CustomEvent:Event,setTimeout,clearTimeout,
    requestAnimationFrame:f=>f(),fetch:async url=>{calls.push(url);return {ok:true,json:async()=>data};}});
  vm.runInContext(src,ctx);
  await form.listeners.submit({preventDefault(){}});
  const first=log.children.at(-1), figure=first.querySelector('figure');
  assert.equal(first.querySelector('p').textContent,data.answer);
  assert.equal(figure.hidden,true);
  figure.querySelector('img').listeners.load();
  assert.equal(figure.hidden,false);
  assert.equal(first.querySelector('.ai-knowledge-image-wrap'),null);
  input.value='Ảnh một cầu khác';
  data.answer_illustrations[0].entity_id='qa:another';
  await form.listeners.submit({preventDefault(){}});
  assert.equal(log.children.at(-1).querySelector('img'),null);
  assert.equal(first.querySelector('figure'),figure);
  assert.deepEqual(calls,['/api/v1/conversation','/api/v1/conversation']);
});
test('curated image is the only visible credit link, retains attribution and avoids fetch',async()=>{
  const h=harness(),c=card(curated);await h.api.resolveImage(c.n);
  assert.equal(h.calls.length,0); assert.equal(c.img.hidden,false);
  const link=c.n.querySelector('.journey-image-link');
  assert.equal(link.children[0],c.img); assert.equal(link.href,good.source_url);
  assert.equal(link.target,'_blank');assert.equal(link.rel,'noopener noreferrer');
  assert.equal(link.hidden,false);assert.equal(c.source.hidden,true);
  assert.equal(link['aria-describedby'],c.source.id);
  assert.ok(c.source.textContent.includes(good.artist)); assert.ok(c.source.textContent.includes('CC BY 4.0'));
  assert.equal(link.children.length,1);assert.equal(c.icon.hidden,true);
});
test('long creator credit stays hidden and failure hides the old photo link',async()=>{
  const h=harness(),c=card(curated);
  await h.api.applyImage(c.n,{...good,artist:'Fixture author '.repeat(100)});
  const link=c.n.querySelector('.journey-image-link');
  assert.equal(c.source.hidden,true);assert.ok(c.source.textContent.length>1000);
  c.img.decode=async()=>{throw Error('decode failure');};
  assert.equal(await h.api.applyImage(c.n,good),false);
  assert.equal(link.hidden,true);assert.equal(link.href,undefined);
  assert.equal(c.source.hidden,true);assert.equal(c.img.hidden,true);
});
test('separate images receive distinct credit descriptions',async()=>{
  const h=harness(),a=card(curated),b=card(curated);
  await Promise.all([h.api.resolveImage(a.n),h.api.resolveImage(b.n)]);
  assert.notEqual(a.source.id,b.source.id);
  assert.equal(a.n.querySelector('.journey-image-link')['aria-describedby'],a.source.id);
  assert.equal(b.n.querySelector('.journey-image-link')['aria-describedby'],b.source.id);
});
test('source link containing credentials is rejected',async()=>{
  const h=harness(async()=>({ok:true,json:async()=>({...good,source_url:'https://user:pass@example.invalid/source'})})),c=card();
  await h.api.resolveImage(c.n);assert.equal(c.img.hidden,true);assert.equal(c.n.querySelector('.journey-image-link'),null);
});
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
function renderDays(extra={},inspect=null) {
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
  if(inspect)inspect(root);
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

const airportTitle = 'File:2024 Da Nang International Airport (DAD) - international terminal - img 10.jpg';
test('city image refuses airport title before decoding, keeps icon and hides credit', async () => {
  const h = harness(async () => ({ok:true, json:async () => ({...good, title:airportTitle})}));
  const c = card({placeImage:'Đà Nẵng'});
  await h.api.resolveImage(c.n);
  assert.equal(c.img.src, undefined);
  assert.equal(c.source.hidden, true);
  assert.equal(c.icon.hidden, false);
});
test('legacy station URLs on city cards fall back to a valid image and its attribution', async () => {
  for (const fields of [
    {imageUrl:'https://example.invalid/' + encodeURIComponent(airportTitle)},
    {imageSource:'https://example.invalid/wiki/File:' + encodeURIComponent('Nhà_ga_Đà_Nẵng.jpg')},
    {imageTitle:'Da Nang railway station'},
    {imageTitle:'File:2024 Ga Đà Nẵng.jpg'},
    {imageSource:'https://example.invalid/wiki/File:Da_Nang_Station.jpg'},
    {imageTitle:'Cổng chính Ga Đà Nẵng'},
    {imageTitle:'File:Đà Nẵng - cổng Ga Đà Nẵng.jpg'},
  ]) {
    const h = harness();
    const c = card({...curated, placeImage:'Đà Nẵng', ...fields});
    await h.api.resolveImage(c.n);
    assert.equal(h.calls.length, 1);
    assert.equal(c.img.src, good.image_url);
    assert.equal(c.n.querySelector('.journey-image-link').href, good.source_url);
    assert.equal(c.source.hidden, true);
  }
});
test('an explicitly rejected saved image is never decoded', async () => {
  const h = harness(async () => ({ok:false, status:404}));
  const c = card({...curated, imageStatus:'IMAGE_TRUTH_REJECTED'});
  await h.api.resolveImage(c.n);
  assert.equal(c.img.src, undefined);
  assert.equal(c.icon.hidden, false);
});
test('requested transport locations and genuine city photos stay visible', async () => {
  for (const [placeImage, imageTitle] of [
    ['Sân bay Đà Nẵng', airportTitle],
    ['Ga Đà Nẵng', 'Da Nang railway station'],
    ['Đà Nẵng', 'Cầu Rồng - Đà Nẵng'],
    ['Đà Nẵng', 'Da Nang Panorama'],
  ]) {
    const h = harness();
    const c = card({...curated, placeImage, placeType:'Đô thị', imageTitle,
      imageSource:'https://airport.example.invalid/file?from=airport'});
    await h.api.resolveImage(c.n);
    assert.equal(h.calls.length, 0);
    assert.equal(c.img.hidden, false);
    assert.equal(c.source.hidden, true);
  }
});

const observation = 'Ở Đà Nẵng, Ngũ Hành Sơn nổi bật với những sườn núi dốc và đá cẩm thạch nhiều màu. ' +
  'Khi quan sát đá, khách có thể nhận ra các sắc trắng sữa, hồng và xám có vân đỏ.';
const reply = 'Đà Nẵng:\n• Tổng quan: ' + observation;
function renderEvidence(answerText, facts, preserveLink = false) {
  const ctx = vm.createContext({URL, document:{createElement:t => new Element(t)}});
  vm.runInContext(section('  function make(', '  function norm(') +
    section('  function httpsUrl(', '  function appendVerifiedSources(') +
    section('  const contentLabels =', '  function renderStructuredResult('), ctx);
  const pending = new Element(), heading = new Element('strong'), answer = new Element('p');
  heading.className = 'hdvia-chat-speaker';
  heading.after = state => pending.append(state);
  pending.append(heading, answer);
  answer.textContent = answerText;
  if (preserveLink) answer.append(new Element('a'));
  ctx.renderAdaptive({schema_version:1, kind:'DESTINATION_PROFILE', state:'VERIFIED',
    subjects:[{label:'Đà Nẵng'}], sources:[{url:'https://example.invalid/one'}, {url:'https://example.invalid/two'}],
    sections:[{kind:'FACTS', title:'Tổng quan', state:'VERIFIED', subject_ref:0, facts}]
  }, pending, answer);
  return {answer, details:pending.querySelector('details')};
}
test('a complete quoted fact moves its original citations inline without repeating a facts box', () => {
  const {answer, details} = renderEvidence(reply, [{text:observation, source_refs:[0,1]}]);
  assert.equal(details, null);
  assert.equal(answer.children.filter(value => typeof value === 'string').join(''), reply);
  assert.deepEqual(answer.querySelectorAll('a').map(a => a.href), ['https://example.invalid/one', 'https://example.invalid/two']);
  assert.equal(answer.querySelector('a').rel, 'noopener noreferrer');
});
test('only repeated evidence is moved, new information keeps its own source', () => {
  const extra = 'Quần thể gồm năm ngọn núi.';
  const {answer, details} = renderEvidence(reply, [
    {text:observation.normalize('NFD'), source_refs:[0]}, {text:extra, source_refs:[1]},
  ]);
  assert.equal(answer.querySelector('a').href, 'https://example.invalid/one');
  assert.equal(details.querySelectorAll('p').length, 1);
  assert.equal(details.querySelector('p').textContent, extra);
  assert.equal(details.querySelector('p').querySelector('a').href, 'https://example.invalid/two');
});
test('partial matches, unlinked evidence and existing guide links stay intact', () => {
  for (const [text, fact, refs, guide] of [
    ['Không có năm ngọn núi.', 'có năm ngọn núi.', [0], false],
    ['Dài 50 km.', 'Dài 5', [0], false],
    [reply, observation, [], false],
    [reply, observation, [0], true],
  ]) {
    const {answer, details} = renderEvidence(text, [{text:fact, source_refs:refs}], guide);
    assert.equal(answer.textContent, text);
    assert.equal(answer.querySelectorAll('a').length, guide ? 1 : 0);
    assert.equal(details.querySelector('p').textContent, fact);
  }
});

const baNaIntro = 'Sun World Bà Nà Hills là khu du lịch trên vùng Núi Chúa thuộc Đà Nẵng, nổi bật với cảnh quan núi rừng, cáp treo, kiến trúc theo chủ đề và các không gian giải trí.';
const baNaReply = 'Bà Nà Hills. ' + baNaIntro + ' Các điểm có thể tìm hiểu gồm Cầu Vàng, Làng Pháp, Vườn hoa.';
function profileCard(text, {workspace, hidden, linked, secondPlace, overview = baNaIntro} = {}) {
  const ctx = vm.createContext({window:{}, document:{createElement:t => new Element(t), createTextNode:t => t}});
  vm.runInContext(section('  function make(', '  function norm(') +
    section('  function imageMetadata(', '  function renderItinerary(') +
    section('  function displayedFactEnd(', '  function renderAdaptive(') +
    section('  function renderStructuredResult(', '  function urgentTour('), ctx);
  const place = {name:'Bà Nà Hills', region:'Miền Trung', overview,
    highlights:['Cầu Vàng','Làng Pháp','Vườn hoa','Hệ thống cáp treo'],
    culture:'Kiến trúc', history:'Lịch sử cáp treo', food:'Nhà hàng', image_source_url:good.source_url};
  const result = {destination_context:[place]};
  if (secondPlace) result.destination_context.push({name:'Đà Nẵng', overview:'Đô thị biển'});
  const answer = new Element('p');
  answer.textContent = text;
  answer.hidden = Boolean(hidden);
  if (linked) answer.append(new Element('a'));
  const profile = ctx.profileForChat(result, workspace ? null : answer);
  const root = ctx.renderStructuredResult(profile);
  assert.equal(result.destination_context[0].overview, overview);
  return root.querySelector('.ai-knowledge-results').querySelector('.ai-knowledge-item');
}

test('single chat profile removes only the exact visible Bà Nà introduction', () => {
  const card = profileCard(baNaReply.normalize('NFD'));
  assert.deepEqual(card.querySelectorAll('p').map(p => p.textContent),
    ['Văn hóa: Kiến trúc', 'Lịch sử: Lịch sử cáp treo', 'Ẩm thực: Nhà hàng']);
  assert.equal(card.querySelector('.ai-knowledge-region').textContent, 'Miền Trung');
  assert.equal(card.querySelectorAll('div')[1].children[1], 'Cầu Vàng · Làng Pháp · Vườn hoa · Hệ thống cáp treo');
  assert.equal(card.querySelector('.ai-knowledge-image-wrap').dataset.imageSource, good.source_url);
});
test('workspace, other places, linked answers, brief and incomplete matches preserve the profile', () => {
  for (const options of [{workspace:true},{secondPlace:true},{linked:true},{hidden:true}]) {
    assert.equal(profileCard(baNaReply, options).querySelector('p').textContent, baNaIntro);
  }
  for (const text of ['Tóm tắt', baNaIntro.slice(0, 24), 'Không phải ' + baNaIntro]) {
    assert.equal(profileCard(text).querySelector('p').textContent, baNaIntro);
  }
  assert.equal(profileCard('Độ cao 1500 m.', {overview:'Độ cao 150'}).querySelector('p').textContent, 'Độ cao 150');
});

test('itinerary photo contains no visible place label; title remains outside',()=>{
  renderDays({},root=>{
    const row=root.querySelector('.journey-place-intel');
    const visual=row.children[0], main=row.children[1];
    assert.equal(visual.querySelector('span'),null);
    assert.equal(main.children[0].className,'journey-place-name');
    assert.equal(main.children[0].textContent,'Hội An');
  });
});
test('supplied name-only programme still skips empty profile cards',()=>{
  renderDays({operations:{kind:'SUPPLIED_TOUR',days:[{day:1,date:'2027-01-01',source_heading:'Hội An'}]}},root=>{
    assert.equal(root.querySelector('.journey-place-intel'),null);
  });
});

test('reviewed alternative providers need matching licences and an honest date label',()=>{
  for (const fields of [
    {license:'Pexels License',license_url:'https://www.pexels.com/license/',
      source_url:'https://www.pexels.com/photo/bridge-40158748/',date_type:'captured',
      year:2024,taken_on:'2024-01-02',published_on:'2024-03-04'},
    {license:'Unsplash License',license_url:'https://unsplash.com/license',
      source_url:'https://unsplash.com/photos/bridge-0gTXjmeOYfw',date_type:'published',
      year:2024,taken_on:'',published_on:'2024-03-04'}]) {
    const h=harness();
    h.api.appendAnswerPhoto(h.log,illustratedReply(fields));
    const credit=h.log.querySelector('figcaption');
    assert.ok(credit);
    const links=credit.querySelectorAll('a');
    assert.equal(links[0].href,fields.source_url);
    assert.equal(links[1].href,fields.license_url);
    const label=credit.querySelector('span').textContent;
    assert.ok(label.includes(fields.taken_on ? 'Chụp ngày 02/01/2024' : 'chưa xác nhận năm chụp'));
    for(const bad of [{license:'CC BY 4.0'}, {license_url:'https://example.org/'},
      {source_url:fields.source_url.replace('.com/', '.com.invalid/')}, {source_url:fields.source_url+'?x=2'},
      {source_url:fields.source_url.replace('//','//qa@')}, {taken_on:'2030-04-16'},
      {date_type:'unknown'}, {published_on:'2024-02-31'}, {year:2021}]) {
      const blocked=harness();
      blocked.api.appendAnswerPhoto(blocked.log,illustratedReply({...fields,...bad}));
      assert.equal(blocked.log.children.length,0,JSON.stringify(bad));
    }
  }
});

test('trial feedback stays local, covers an error and supports manual copying',async()=>{
  const log=new Element(),form=new Element('form'),input=new Element('textarea'),calls=[],copies=[];
  Object.assign(input,{style:{},value:'Riêng tư',scrollHeight:45});
  const document=new Element();
  document.getElementById=id=>({'journey-chat-form':form,query:input,'hdvia-chat-log':log})[id];
  document.createElement=t=>new Element(t);
  const navigator={onLine:true,clipboard:{writeText:async value=>{copies.push(value);}}};
  const ctx=vm.createContext({document,window:{crypto:{randomUUID:()=> 'qa'},matchMedia:()=>({matches:true})},
    navigator,URL,AbortController,Event,CustomEvent:Event,setTimeout,clearTimeout,
    requestAnimationFrame:f=>f(),fetch:async url=>{calls.push(url);return {ok:calls.length!==3,
      json:async()=>({ok:true,answer:'Bản trả lời riêng tư',result:{}})};}});
  vm.runInContext(src,ctx);
  const send=async()=>{
    input.value='Thông tin của khách';
    await form.listeners.submit({preventDefault(){}});
    return log.children.at(-1);
  };
  assert.equal((await send()).querySelector('.hdvia-trial-panel'),null);
  log.dataset.hdviaTrial='1';
  for(const failure of [false,true]){
    const article=await send(),panel=article.querySelector('.hdvia-trial-panel');
    assert.ok(panel);
    assert.equal(article.querySelector('summary').textContent,'Góp ý bản thử');
    assert.equal(log.children.at(-2).querySelector('.hdvia-trial-panel'),null);
    assert.equal(article.querySelector('p').textContent.includes('Chưa nhận được'),failure);
    const [type,rating]=panel.querySelector('div').querySelectorAll('label').map(l=>l.querySelector('select'));
    const note=panel.querySelector('label').querySelector('textarea'),manual=panel.querySelector('textarea');
    const button=panel.querySelector('button');
    assert.equal(button.type,'button');
    type.value='';rating.value='';
    await button.listeners.click();
    assert.equal(type.focused,true);
    assert.deepEqual(rating.children.map(c=>c.value),['','1','2','3','4','5']);
    type.value='Hình ảnh';rating.value='4';note.value='  Cần thêm ảnh  ';
    const expected='HDVIA · Góp ý bản thử\nHình ảnh\nMức độ hữu ích 4/5\nCần thêm ảnh';
    if(failure){navigator.clipboard=undefined;manual.select=()=>{manual.selected=true;};}
    await button.listeners.click();
    assert.deepEqual(copies,[expected]);
    assert.equal(manual.hidden,!failure);
    if(failure){assert.equal(manual.value,expected);assert.equal(manual.selected,true);}
    panel.listeners.input();assert.equal(manual.hidden,true);assert.equal(manual.value,'');
  }
  assert.deepEqual(calls,Array(3).fill('/api/v1/conversation'));
});
test('field reference links require exactly one approved host and reference status',()=>{
  const ctx=vm.createContext({document:{createElement:t=>new Element(t)}});
  vm.runInContext(section('  function make(', '  function norm('),ctx);
  const url='https://csdl.vietnamtourism.gov.vn/dest/?item=84';
  for(const [urls,status,ok] of [[[url],'REFERENCE',true],[[url,url],'REFERENCE',false],
    [[url],'PENDING',false],[['https://bvhttdl.gov.vn.example.org/a'],'REFERENCE',false]]){
    const node=new Element('p');
    ctx.presentGuideAnswer(node,{result:{field_task:'FIELD_REFERENCE',data_status:status,
      guide_sources:urls,guide_source_label:'Du lịch'}},'Thông tin');
    const link=node.querySelector('a');
    assert.equal(Boolean(link),ok);
    if(ok){assert.equal(link.href,url);assert.equal(link.textContent,'Nguồn · Du lịch');}
  }
});
