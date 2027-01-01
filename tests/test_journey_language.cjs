const test = require("node:test");
const assert = require("node:assert/strict");
const vm = require("node:vm");
const fs = require("node:fs");
const path = require("node:path");
const script = fs.readFileSync(path.join(__dirname, "../static/hdvia-display-preferences.js"), "utf8");

test("language preference updates only opted-in labels and survives refresh", () => {
  const events = [], listeners = {}, storage = {"hdvia-display-language": "en"};
  const blank = {textContent: "Bản đồ", dataset: {uiEn: "Map"}};
  const select = {addEventListener: (key, fn) => {listeners[key] = fn;}};
  const input = {placeholder: "Nhập câu hỏi", value: "Huế → Hội An"};
  const document = {
    documentElement: {dataset: {}}, readyState: "complete",
    querySelectorAll: key => key === "[data-ui-en]" ? [blank] :
      key.includes('"language"') ? [select] : [],
    getElementById: id => id === "query" ? input : id === "journey-chat-form" ? {} : null,
    querySelector: () => null, dispatchEvent: e => events.push(e)
  };
  const context = {document, CustomEvent: class {constructor(name, obj) {this.name=name; this.detail=obj.detail;}},
    localStorage: {getItem: k => storage[k], setItem: (k,v) => storage[k]=v},
    window: {addEventListener: (key, fn) => {listeners[key] = fn;}}};
  vm.runInNewContext(script, context);
  assert.equal(select.value, "en");
  assert.equal(blank.textContent, "Map");
  assert.equal(events[0].name, "hdvia:language");
  assert.equal(events[0].detail.language, "en");
  select.value = "vi";
  listeners.change();
  assert.equal(storage["hdvia-display-language"], "vi");
  assert.equal(input.placeholder, "Nhập câu hỏi");
  assert.equal(blank.textContent, "Bản đồ");
  storage["hdvia-display-language"] = "en";
  listeners.storage({key:"hdvia-display-language"});
  assert.equal(select.value, "en");
  assert.equal(input.value, "Huế → Hội An");
  storage["hdvia-display-language"] = "invalid";
  listeners.pageshow({persisted:true});
  assert.equal(select.value, "vi");
});
