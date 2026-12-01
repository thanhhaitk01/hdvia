import assert from 'node:assert/strict';

const base = process.env.HDVIA_QA_BASE || 'http://127.0.0.1:8000';
const results = [];

async function get(path) {
  const response = await fetch(new URL(path, base), {
    redirect: 'manual',
    headers: {Accept: 'application/json'},
  });
  const text = await response.text();
  let body = null;
  try { body = JSON.parse(text); } catch {}
  return {status: response.status, body, text};
}

function pass(name, ok, detail={}) {
  assert.equal(ok, true, name + ' failed');
  results.push({case:name, ok, ...detail});
}

const weather = await get('/api/v1/public-api/weather?lat=16.0544&lon=108.2022&days=3');
pass('weather-contract', weather.status === 200 && weather.body?.ok === true && weather.body?.data?.daily, {
  status: weather.status,
  provider: weather.body?.provider
});

const geocode = await get('/api/v1/public-api/geocode?q=Da%20Nang&count=3');
pass('geocode-contract', geocode.status === 200 && geocode.body?.ok === true && geocode.body?.data, {
  status: geocode.status,
  provider: geocode.body?.provider
});

const route = await get('/api/v1/public-api/route?coords=108.2022,16.0544;108.3350,16.0678&profile=driving');
pass('route-contract', route.status === 200 && route.body?.ok === true && route.body?.data?.routes, {
  status: route.status,
  provider: route.body?.provider
});

console.log(JSON.stringify({base, passed: results.length, results}, null, 2));
