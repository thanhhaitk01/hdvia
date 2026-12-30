const {test} = require('node:test');
const assert = require('node:assert/strict');
const {waitForExactDeployment} = require('./browser/deployment-wait.cjs');
const sha = 'a'.repeat(40), previous = 'b'.repeat(40), wrong = 'c'.repeat(40);
const payload = commit => ({service:'HDVIA', version:'HDVIA 1.0.0', commit});
const options = (sequence, overrides={}) => {
  const checks = {calls:0, sleeps:0};
  return {checks, args:{base:'https://hdvia.vn', sha, version:'1.0.0', previous,
    attempts:3, delayMs:0, sleep:async()=>{checks.sleeps++},
    fetchImpl:async(url, request)=>{
      assert.equal(url, 'https://hdvia.vn/__version'); assert.equal(request.redirect,'error');
      assert.equal(request.cache,'no-store');
      const value=sequence[checks.calls++];
      if(value instanceof Error) throw value;
      return {ok:true, json:async()=>value};
    }, ...overrides}};
};
test('ready revision succeeds immediately', async()=>{
  const {args, checks}=options([payload(sha)]);
  assert.equal(await waitForExactDeployment(args),sha); assert.equal(checks.calls,1);
});
test('push waits for the exact previous revision to change',async()=>{
  const {args,checks}=options([payload(previous),payload(sha)]);
  assert.equal(await waitForExactDeployment(args),sha); assert.deepEqual(checks,{calls:2,sleeps:1});
});
test('never accepts a previous revision after the bounded wait',async()=>{
  const {args,checks}=options([payload(previous),payload(previous),payload(previous)]);
  await assert.rejects(waitForExactDeployment(args), /Exact deployment not verified/);
  assert.deepEqual(checks,{calls:3,sleeps:2});
});
test('unexpected revision fails immediately, no wait',async()=>{
  const {args,checks}=options([payload(wrong),payload(sha)]);
  await assert.rejects(waitForExactDeployment(args),/DEPLOYED_SHA_MISMATCH/);
  assert.deepEqual(checks,{calls:1,sleeps:0});
});
test('manual or preview checks cannot wait on a stale SHA',async()=>{
  const {args,checks}=options([payload(previous),payload(sha)],{previous:''});
  await assert.rejects(waitForExactDeployment(args),/DEPLOYED_SHA_MISMATCH/);assert.equal(checks.calls,1);
});
test('expected commit with wrong app identity is not accepted',async()=>{
  const {args,checks}=options([{...payload(sha),version:'HDVIA 2'}]);
  await assert.rejects(waitForExactDeployment(args), /DEPLOYED_IDENTITY_MISMATCH/);assert.equal(checks.calls,1);
});
test('temporary fetch failure does not weaken exact identity requirement',async()=>{
  const {args,checks}=options([new Error('temporary'),payload(sha)]);
  assert.equal(await waitForExactDeployment(args),sha); assert.equal(checks.calls,2);
});
test('invalid scope is rejected before any request',async()=>{
  const {args,checks}=options([payload(sha)],{sha:'main'});
  await assert.rejects(waitForExactDeployment(args), /Invalid deployment wait scope/);assert.equal(checks.calls,0);
});
