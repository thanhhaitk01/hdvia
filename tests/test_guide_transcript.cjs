// DOM behavior for compact itinerary replies. No credentials, network or browser.
const test = require("node:test");
const assert = require("node:assert/strict");
const vm = require("node:vm");
const src = require("node:fs").readFileSync(require("node:path").join(__dirname, "../static/hdvia-journey-chat.js"), "utf8");
class Element {
  constructor(tag) { this.tag = tag; this.children = []; this.open = false; }
  append(...items) {
    for (const child of items) {
      child.parent = this;
      this.children.push(child);
    }
  }
  get childElementCount() { return this.children.length; }
  remove() { this.parent.children = this.parent.children.filter(item => item !== this); }
  replaceWith(next) {
    this.parent.children[this.parent.children.indexOf(this)] = next;
    next.parent = this.parent;
  }
  querySelector(tag) { return this.children.find(item => item.tag === tag); }
}
const ctx = vm.createContext({document: { createElement: tag => new Element(tag) }});
vm.runInContext(src.slice(src.indexOf("  function make("), src.indexOf("  function norm(")) +
  src.slice(src.indexOf("  function urgentTour("), src.indexOf("  function bubble(")), ctx);

function fixture() {
  return { result: { operations: { kind: "SUPPLIED_TOUR", days: [{day: 1}, {day: 2}], issues: [] } } };
}

test("Long itinerary folds without changing or rendering markup, short messages remain visible", () => {
  const article = new Element("article");
  const copy = new Element("p");
  article.append(copy);
  copy.textContent = "Đi Huế";
  ctx.collapseSentSchedule(article, 2);
  assert.equal(article.children[0], copy);
  const raw = ("<b>Ngày đi</b> · Hà Giang\n").repeat(20);
  copy.textContent = raw;
  ctx.collapseSentSchedule(article, 2);
  const details = article.querySelector("details");
  assert.equal(details.open, false);
  assert.equal(details.querySelector("p").textContent, raw);
  assert.match(details.querySelector("summary").textContent, /2 ngày/);
});

test("A new schedule gets one closed dossier, ordinary follow-ups none, proposals retain review", () => {
  const data = fixture();
  const dossier = ctx.dossierForTurn(data, true);
  assert.equal(dossier.tag, "details");
  assert.equal(dossier.open, false);
  assert.ok(dossier.children.filter(x => x.tag === "details").every(x => x.childElementCount > 1));
  assert.equal(ctx.dossierForTurn(data, false), null);
  assert.ok(ctx.dossierForTurn({...data, departure_proposal: {date:"2028-03-01"}}, false));
  assert.equal(ctx.dossierForTurn({result:{}}, true), null);
});

test("Conflicts and official weather notices stay open", () => {
  const data = fixture();
  data.result.operations.issues = [{ severity: "HIGH", day: 2, message: "Trùng giờ" }];
  const urgent = ctx.dossierForTurn(data, true);
  assert.ok(urgent.open);
  assert.ok(urgent.children.some(group => group.open &&
    group.children.some(row => row.textContent?.includes("Trùng giờ"))));
  data.result.operations.issues = [];
  data.result.weather_impact = [{ day: 1, official_messages: ["Cảnh báo lũ"] }];
  const weather = ctx.dossierForTurn(data, true);
  assert.ok(weather.open);
  assert.ok(weather.children.some(group => group.open &&
    group.children.some(row => row.textContent?.includes("Cảnh báo lũ"))));
});

test("Only known guide destinations become links, no supplied markup is interpreted", () => {
  const ticket = "https://eticket.hueworldheritage.org.vn/chon-ve";
  const node = new Element("p");
  ctx.presentGuideAnswer(node, {result:{guide_sources:["javascript:alert(1)"]}}, ticket);
  assert.equal(node.childElementCount, 0);
  ctx.presentGuideAnswer(node, {result:{guide_sources:[ticket]}}, "Tra " + ticket + " <b>vé</b>");
  assert.equal(node.querySelector("a").href, ticket);
  assert.equal(node.querySelector("a").rel, "noopener noreferrer");
  assert.equal(node.querySelector("span").textContent, " <b>vé</b>");
});

test("Conversation IDs use native crypto or a secure v4 fallback on older browsers", () => {
  const probe = vm.createContext({window: {crypto: { randomUUID: () => "native-id" }}});
  vm.runInContext(src.slice(src.indexOf("  function secureUUID("), src.indexOf("  function workspaceUrl(")), probe);
  assert.equal(probe.secureUUID(), "native-id");
  probe.window.crypto = {getRandomValues: b => require("node:crypto").webcrypto.getRandomValues(b)};
  const keys = new Set(Array.from({length: 128}, () => probe.secureUUID()));
  assert.equal(keys.size, 128);
  for (const id of keys) assert.match(id, /^[a-f0-9]{8}-[a-f0-9]{4}-4[a-f0-9]{3}-[89ab][a-f0-9]{3}-[a-f0-9]{12}$/);
  probe.window.crypto = {};
  assert.throws(() => probe.secureUUID());
  assert.ok(src.indexOf("if (!window.crypto?.randomUUID") < src.indexOf("busy = true;"));
});
