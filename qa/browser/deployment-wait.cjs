const SHA = /^[a-f0-9]{40}$/;

/** Read-only, bounded condition polling. The ready SHA is never substituted. */
async function waitForExactDeployment({base, sha, version, previous = '', fetchImpl = fetch,
  sleep = ms => new Promise(resolve => setTimeout(resolve, ms)), attempts = 12, delayMs = 5000,
  log = () => {}}) {
  if (!SHA.test(sha) || !version || (previous && (!SHA.test(previous) || previous === sha)) ||
      !Number.isInteger(attempts) || attempts < 1 || attempts > 12 ||
      !Number.isInteger(delayMs) || delayMs < 0 || delayMs > 5000) {
    throw new Error('Invalid deployment wait scope');
  }
  for (let attempt = 1; attempt <= attempts; attempt++) {
    let response, data;
    try {
      response = await fetchImpl(base + '/__version', {
        cache: 'no-store', redirect: 'error', signal: AbortSignal.timeout(8000)
      });
      data = await response.json();
    } catch {
      log('Deployment identity unavailable', attempt);
    }
    if (response?.ok && data && SHA.test(data.commit || '')) {
      if (data.commit === sha) {
        if (data.service !== 'HDVIA' || data.version !== 'HDVIA ' + version) {
          throw new Error('DEPLOYED_IDENTITY_MISMATCH');
        }
        return sha;
      }
      // A push may briefly serve its exact previous deployment while Vercel
      // builds. Any other commit is unexpected and fails immediately.
      if (data.commit !== previous || data.service !== 'HDVIA') {
        throw new Error(`DEPLOYED_SHA_MISMATCH ${data.commit}`);
      }
      log('Previous deployment still active', attempt);
    }
    if (attempt < attempts) await sleep(delayMs);
  }
  throw new Error('Exact deployment not verified; no browser QA on an older build.');
}
module.exports = { waitForExactDeployment };
