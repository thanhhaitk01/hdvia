import assert from 'node:assert/strict';

const base = process.env.HDVIA_QA_BASE || 'http://127.0.0.1:8000';

async function get(path, options={}) {
  const response = await fetch(new URL(path, base), {
    redirect: 'manual',
    ...options,
    headers: {'Accept':'application/json', ...(options.headers||{})},
  });
  const text = await response.text();
  let body = null;
  try { body = JSON.parse(text); } catch {}
  return {response, body, text};
}

const results = [];

const invalid = await get('/api/v1/location-context?lat=999&lon=999');
assert.equal(invalid.response.status, 400, 'invalid coordinates must return HTTP 400');
assert.equal(invalid.body?.ok, false, 'invalid coordinates must return ok=false');
results.push({case:'invalid-coordinates',status:invalid.response.status,ok:invalid.body?.ok});

const danang = await get('/api/v1/location-context?lat=16.0544&lon=108.2022');
assert.equal(danang.response.status, 200, 'Da Nang coordinates must return HTTP 200');
assert.equal(danang.body?.ok, true, 'Da Nang response must return ok=true');
assert.ok(danang.body?.destination, 'destination must be resolved');
assert.ok(danang.body?.slug, 'destination slug must be resolved');
assert.equal(typeof danang.body?.distance_km, 'number', 'distance_km must be numeric');
results.push({case:'valid-location-context',status:danang.response.status,destination:danang.body.destination,slug:danang.body.slug});

console.log(JSON.stringify({base, passed:results.length, results}, null, 2));
