import assert from 'node:assert/strict';

const base = process.env.HDVIA_QA_BASE || 'http://127.0.0.1:8000';
const results = [];
const fixtureAttribution = 'HDVIA QA fixture';
assert(['127.0.0.1', 'localhost', '[::1]'].includes(new URL(base).hostname),
  'Run the contract against the local Journey QA fixture');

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
pass('weather-contract', weather.status === 200 && weather.body?.ok === true
  && weather.body?.attribution === fixtureAttribution && weather.body?.data?.daily?.time?.length === 3,
  {status: weather.status, state: 'FIXTURE'});

const geocode = await get('/api/v1/public-api/geocode?q=Da%20Nang&count=3');
pass('geocode-contract', geocode.status === 200 && geocode.body?.ok === true
  && geocode.body?.attribution === fixtureAttribution && geocode.body?.data?.results?.[0]?.name === 'Da Nang',
  {status: geocode.status, state: 'FIXTURE'});

const badWeather = await get('/api/v1/public-api/weather?lat=999&lon=108.2&days=3');
pass('weather-invalid-coordinates', badWeather.status === 400 && badWeather.body?.ok === false && badWeather.body?.code === 'INVALID_COORDINATES', {
  status: badWeather.status,
  code: badWeather.body?.code
});

const badDays = await get('/api/v1/public-api/weather?lat=16.0544&lon=108.2022&days=99');
pass('weather-invalid-days', badDays.status === 400 && badDays.body?.ok === false && badDays.body?.code === 'INVALID_DAYS', {
  status: badDays.status,
  code: badDays.body?.code
});

const badGeocode = await get('/api/v1/public-api/geocode?q=');
pass('geocode-missing-query', badGeocode.status === 400 && badGeocode.body?.ok === false && badGeocode.body?.code === 'MISSING_Q', {
  status: badGeocode.status,
  code: badGeocode.body?.code
});

const badRoute = await get('/api/v1/public-api/route?coords=invalid');
pass('route-invalid-coords', badRoute.status === 400 && badRoute.body?.ok === false && badRoute.body?.code === 'INVALID_COORDS', {
  status: badRoute.status,
  code: badRoute.body?.code
});

const badProfile = await get('/api/v1/public-api/route?coords=108.2022,16.0544;108.3350,16.0678&profile=teleport');
pass('route-invalid-profile', badProfile.status === 400 && badProfile.body?.ok === false && badProfile.body?.code === 'INVALID_PROFILE', {
  status: badProfile.status,
  code: badProfile.body?.code
});

const route = await get('/api/v1/public-api/route?coords=108.2022,16.0544;108.3350,16.0678&profile=driving');
pass('route-held-without-approval', route.status === 200 && route.body?.ok === false
  && typeof route.body?.message === 'string'
  && !('data' in route.body) && !('provider' in route.body),
  {status: route.status, state: 'HOLD'});

console.log(JSON.stringify({base, passed: results.length, results}, null, 2));
