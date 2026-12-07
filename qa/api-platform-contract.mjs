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
  // Collect every independent check before failing, so one mismatch cannot hide others.
  if (!ok) console.error(`${name}: failed (HTTP ${status})`);
}

const health = await request('/api/v1/public-api/health');
record('public-api-health', health.status, health.status === 200 && health.body?.ok === true);

const catalog = await request('/api/v1/public-api/catalog');
record('public-api-catalog', catalog.status, catalog.status === 200 && catalog.body?.ok === true && Array.isArray(catalog.body?.capabilities) && catalog.body.capabilities.length > 0 && catalog.body.capabilities.every(v => typeof v === 'string' && v.trim().length > 0) && Object.keys(catalog.body).every(k => ['ok','capabilities'].includes(k)));

const sources = await request('/api/v1/public-api/sources');
record('public-api-sources', sources.status, sources.status === 200 && sources.body?.ok === true && Array.isArray(sources.body?.capabilities) && sources.body.capabilities.length > 0 && sources.body.capabilities.every(v => v && typeof v.domain === 'string' && typeof v.capability === 'string' && Object.keys(v).every(k => ['domain','capability'].includes(k))) && Object.keys(sources.body).every(k => ['ok','capabilities'].includes(k)));

const sourceStatus = await request('/api/v1/public-api/sources/status');
record('public-api-source-status', sourceStatus.status, sourceStatus.status === 200 && sourceStatus.body?.ok === true && sourceStatus.body?.service === 'available' && Object.keys(sourceStatus.body).every(k => ['ok','service','detail'].includes(k)));

const domain = await request('/api/v1/public-api/sources?domain=GEOGRAPHY');
record('public-api-domain', domain.status, domain.status === 200 && domain.body?.ok === true && domain.body?.capabilities?.length === 1 && domain.body.capabilities[0]?.domain === 'GEOGRAPHY');
const badDomain = await request('/api/v1/public-api/sources?domain=INVALID_QA_DOMAIN');
record('public-api-invalid-domain', badDomain.status, badDomain.status === 400 && badDomain.body?.ok === false);
const connectivity = await request('/api/v1/public-api/connectivity');
record('public-api-connectivity-guard', connectivity.status, [302,401,403].includes(connectivity.status));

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

const failed = cases.filter(c => !c.ok);
console.log(JSON.stringify({base, passed:cases.length-failed.length, failed:failed.length, cases}, null, 2));
assert.equal(failed.length, 0, 'API contract regression failed');
