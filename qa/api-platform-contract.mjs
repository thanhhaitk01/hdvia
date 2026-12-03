import assert from 'node:assert/strict';

const base = process.env.HDVIA_QA_BASE || 'http://127.0.0.1:8000';
const cases = [];

async function request(path, init={}) {
  const response = await fetch(new URL(path, base), {
    redirect: 'manual',
    ...init,
    headers: {'Accept':'application/json', ...(init.headers||{})},
  });
  const text = await response.text();
  let body = null;
  try { body = JSON.parse(text); } catch {}
  return {status: response.status, body, text};
}

function record(name, status, ok) {
  cases.push({name, status, ok});
  assert.equal(ok, true, name + ' failed');
}

const health = await request('/api/v1/public-api/health');
record('public-api-health', health.status, health.status === 200 && health.body?.ok === true);

const catalog = await request('/api/v1/public-api/catalog');
record('public-api-catalog', catalog.status, catalog.status === 200 && catalog.body?.ok === true && Array.isArray(catalog.body?.providers));

const sources = await request('/api/v1/public-api/sources');
record('public-api-sources', sources.status, sources.status === 200 && sources.body?.ok === true && Array.isArray(sources.body?.sources));

const sourceStatus = await request('/api/v1/public-api/sources/status');
record('public-api-source-status', sourceStatus.status, sourceStatus.status === 200 && sourceStatus.body !== null);

const aiStatus = await request('/api/v1/ai-connect/status');
record('ai-connect-status', aiStatus.status, aiStatus.status === 200 && aiStatus.body?.ok === true);

const journeyUnauth = await request('/api/v1/journey/analyze', {
  method: 'POST',
  headers: {'Content-Type':'application/json'},
  body: JSON.stringify({title:'QA', itinerary:'Ngày 1: Đà Nẵng'})
});
record('journey-auth-guard', journeyUnauth.status, journeyUnauth.status === 401 || journeyUnauth.status === 403 || journeyUnauth.status === 302);

const openapiUnauth = await request('/api/v1/openapi/status');
record('openapi-auth-guard', openapiUnauth.status, openapiUnauth.status === 401 || openapiUnauth.status === 403);

const locationBad = await request('/api/v1/location-context?lat=999&lon=999');
record('location-invalid-guard', locationBad.status, locationBad.status === 400 && locationBad.body?.ok === false);

const locationGood = await request('/api/v1/location-context?lat=16.0544&lon=108.2022');
record('location-valid-contract', locationGood.status, locationGood.status === 200 && locationGood.body?.ok === true && typeof locationGood.body?.distance_km === 'number');

console.log(JSON.stringify({base, passed:cases.length, cases}, null, 2));
