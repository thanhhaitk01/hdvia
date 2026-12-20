import assert from 'node:assert/strict';
import fs from 'node:fs';

const app = fs.readFileSync('app.py', 'utf8');
const journey = fs.readFileSync('journey_intelligence_2_4.py', 'utf8');
const orchestrator = fs.readFileSync('intelligence_orchestrator.py', 'utf8');

assert.match(app, /from journey_intelligence_2_4 import JourneyIntelligence24/);
assert.match(app, /hdvia21_orchestrator\s*=\s*IntelligenceOrchestrator\(BASE,\s*runtime_root=[^\n]+\bRUNTIME_DIR\)/);
assert.match(app, /result\["journey_intelligence_24"\]\s*=\s*JourneyIntelligence24\(\)\.plan/);
assert.match(app, /result\["intelligence_orchestration"\]\s*=\s*hdvia21_orchestrator\.plan_user_query/);
assert.match(app, /result\["journey_intelligence_24"\]\s*=\s*\{[^\n]*"status":"DEGRADED"/s);
assert.match(journey, /class JourneyIntelligence24/);
assert.match(journey, /def plan\(/);
assert.match(orchestrator, /self\.journey24\s*=\s*JourneyIntelligence24\(\)/);
assert.match(orchestrator, /def plan_user_query\(/);

console.log(JSON.stringify({
  ok: true,
  checks: 9,
  contract: 'journey-intelligence-2.4-wiring'
}, null, 2));
