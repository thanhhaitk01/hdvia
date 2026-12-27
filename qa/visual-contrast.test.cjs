const assert = require('node:assert/strict');
const { test } = require('node:test');
const measureText = require('./browser/measure-text.cjs');

const white = 'rgb(255, 255, 255)';
const black = 'rgb(0, 0, 0)';
const clear = 'rgba(0, 0, 0, 0)';

function measure(options, layers = []) {
  const parentElement = layers.reduceRight((parent, layer) => ({
    style: {backgroundImage: 'none', ...layer}, parentElement: parent,
  }), null);
  const node = {
    tagName: 'LABEL', className: '', childNodes: [{ nodeType: 3, textContent: 'Email' }],
    getClientRects: () => [{}], parentElement,
    style: {visibility: 'visible', backgroundImage: 'none', backgroundColor: clear,
      color: 'rgb(20, 40, 60)', fontSize: '16px', fontWeight: '400', ...options},
  };
  // Match a serialized Playwright callback without installing browser globals.
  const inspect = new Function('Node', 'getComputedStyle', 'return (' + measureText.toString() + ')');
  return inspect({ TEXT_NODE: 3 }, element => element.style)({querySelectorAll: () => [node]})[0];
}

test('transparent text surface inherits the real light card', () => {
  const label = measure({}, [{backgroundColor: clear}, {backgroundColor: white}]);
  assert.ok(label.ratio > 14);
  assert.deepEqual(label.background, [255, 255, 255]);
});

test('a dark card still reports unreadable dark text', () => {
  const label = measure({}, [{backgroundColor: black}, {backgroundColor: white}]);
  assert.ok(label.ratio < label.minimum);
});

test('opaque local background shields an underlying image', () => {
  assert.equal(measure({color: black, backgroundColor: white}, [{backgroundImage: 'url(photo)'}]).ratio, 21);
});

test('background image is unresolved, never counted as passing', () => {
  assert.equal(measure({}, [{backgroundImage: 'linear-gradient(black,white)'}]).ratio, null);
});

test('both ink and surface alpha are composited', () => {
  const label = measure({color:'rgba(0, 0, 0, 0.1)', backgroundColor:'rgba(0, 0, 0, 0.5)'},
    [{backgroundColor: white}]);
  assert.deepEqual(label.background, [128, 128, 128]);
  assert.ok(label.ratio > 1 && label.ratio < 1.3);
});

test('large and normal text share Journey thresholds', () => {
  assert.equal(measure({fontSize: '24px'}).minimum, 3);
  assert.equal(measure({fontSize: '19px', fontWeight: '700'}).minimum, 3);
  assert.equal(measure({fontSize: '19px'}).minimum, 4.5);
});

const {inspectTitle} = require('./browser/title-contrast.cjs');
const row = (...values) => ({
  width: values.length, height: 1,
  data: values.flatMap(v => [v, v, v, 255]),
});

test('bright neighboring artwork does not count as text', () => {
  const result = inspectTitle([row(255, 0), row(255, 255), row(255, 0), row(255, 0)]);
  assert.equal(result.ratio, 21);
  assert.equal(result.pixels, 1);
  assert.equal(result.x, 1);
});

test('even a single white-on-white glyph pixel fails contrast', () => {
  const result = inspectTitle([row(20, 255), row(255, 255), row(0, 0), row(20, 255)]);
  assert.equal(result.ratio, 1);
  assert.equal(result.pixels, 2);
  assert.equal(result.x, 1);
});

test('invalid title samples cannot silently pass', () => {
  assert.throws(() => inspectTitle([row(0), row(0), row(0), row(0)]), /Missing title/);
  assert.throws(() => inspectTitle([row(0), row(255, 255), row(0), row(0)]), /geometry/);
});

test('allow one rounding level but reject a changing background', () => {
  const sample = [row(0), row(255), row(0)];
  assert.ok(inspectTitle([...sample, row(1)]).ratio < 21);
  assert.throws(() => inspectTitle([...sample, row(2)]), /moved/);
});
