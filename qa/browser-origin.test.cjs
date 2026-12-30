const {test} = require('node:test');
const assert = require('node:assert/strict');
const testOrigin = require('./browser/test-origin.cjs');

test('use the canonical deployment without following the www redirect', () => {
  for (const input of [undefined, '', 'https://hdvia.vn', 'https://www.hdvia.vn/']) {
    assert.equal(testOrigin(input), 'https://hdvia.vn');
  }
});

test('never substitute production for an approved preview', () => {
  for (const project of ['hdvia', 'hdvia-1-0-staging']) {
    const url = 'https://' + project + '-a123b-thanhhaitk01.vercel.app';
    assert.equal(testOrigin(url + '/'), url);
  }
});

test('reject unapproved hosts and non-origin inputs before requesting anything', () => {
  for (const input of ['http://hdvia.vn', 'https://hdvia.vn:8080', 'https://example.invalid',
    'https://user@hdvia.vn', 'https://www.hdvia.vn/other', 'https://hdvia.vn/?x=1',
    'https://www.hdvia.vn/#test', 'https://hdvia.vn.example.invalid']) {
    assert.throws(() => testOrigin(input));
  }
});
