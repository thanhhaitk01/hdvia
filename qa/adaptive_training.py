"""Adaptive, isolated HDVIA training and verification.

Only approved, pinned facts and authored rubrics are inputs. Development may
select a bounded presentation policy; acceptance never updates that policy.
No source acquisition, publication, model-weight update or release authority.
"""
from __future__ import annotations

import argparse
from collections import defaultdict, Counter
from contextlib import contextmanager
from dataclasses import asdict, dataclass
import hashlib
import json
import math
import os
from pathlib import Path
import re
import sqlite3
import time
import unicodedata
import uuid

from knowledge_claims import has_public_evidence, validate_ledger_record
from knowledge_recognition import normalize
from learning_recheck import traceable

VERSION = "hdvia-adaptive-training-v1"
LEASE_SECONDS = 120
MAX_ATTEMPTS = 3
STATES = frozenset(("PASS", "PARTIAL", "GAP", "UNMATCHED_VERIFIED", "ERROR"))
MIN_POLICY_ENTITIES = 12
MIN_GAIN_ENTITIES = 5
MIN_LEVEL_ENTITIES = 30
LEVEL_LOWER_BOUND = .80
TEMPLATES = (
    ("bare", "", 1), ("group", "Khách trong đoàn hỏi: ", 3),
    ("tourist", "Du khách hỏi: ", 3), ("customer", "Khách hỏi: ", 3),
    ("question", "Câu hỏi của khách: ", 3),
    ("source_full", "Vui lòng trả lời đúng trọng tâm và dẫn nguồn cho câu hỏi: ", 4),
    ("source_polite", "Xin trả lời và dẫn nguồn cho câu hỏi: ", 4),
    ("source_direct", "Trả lời và dẫn nguồn cho câu hỏi: ", 4),
    ("guest", "Một vị khách đặt câu hỏi: ", 3),
    ("visit", "Khách đang tham quan thắc mắc: ", 3),
    ("group_extra", "Anh chị trong đoàn muốn biết: ", 3),
    ("source_extra", "Xin giải thích và cho biết nguồn tham khảo: ", 4),
)
# Finite, explicitly reviewed transformations. Never learn arbitrary text,
# source permissions, negation removal, or subject/claim substitutions.
CANDIDATES = {key: normalize(prefix.split(":")[0], fold=True)
              for key, prefix, _ in TEMPLATES if key in
              ("guest", "visit", "group_extra", "source_extra")}


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"), allow_nan=False)


def digest(value):
    return hashlib.sha256(canonical(value).encode("utf-8")).hexdigest()


def _plain(text):
    return "".join(c for c in unicodedata.normalize("NFD", text)
                   if not unicodedata.combining(c)).replace("đ", "d").replace("Đ", "D")


@dataclass(frozen=True, slots=True)
class Case:
    case_id: str
    claim_id: str
    revision: int
    entity_id: str
    domain: str
    level: int
    split: str
    template: str
    spelling: str
    prompt: str

    @property
    def cell(self):
        return f"{self.domain}|{self.level}|{self.template}"


class Manifest:
    """Pinned approved claim dataset; entity-disjoint development/acceptance."""
    def __init__(self, rows, target_sha):
        if not isinstance(target_sha, str) or not re.fullmatch(r"[a-f0-9]{40}", target_sha):
            raise ValueError("Exact target SHA required")
        self.rows = {}
        for row in rows:
            claim_id = validate_ledger_record(row)
            if (claim_id in self.rows or row.get("publication_authorized") is not True
                    or row.get("publication_status") != "APPROVED_FOR_PUBLICATION"
                    or not has_public_evidence(row) or type(row.get("revision")) is not int
                    or not all(isinstance(row.get(k), str) and row[k].strip()
                               for k in ("question", "value", "entity_id", "domain"))
                    or len(row["question"]) > 4000):
                raise ValueError("Unapproved, duplicate or malformed training claim")
            self.rows[claim_id] = json.loads(canonical(row))
        if not self.rows:
            raise ValueError("Approved snapshot must not be empty")
        self.rows = dict(sorted(self.rows.items()))
        self.identity = {"version": VERSION, "target_sha": target_sha,
                         "snapshot_sha256": digest(list(self.rows.values())),
                         "template_sha256": digest(TEMPLATES),
                         "trainer_sha256":hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}

    @staticmethod
    def split(entity_id):
        return "acceptance" if int(digest([VERSION, entity_id])[:8], 16) % 5 == 0 else "development"

    def cases(self):
        for claim_id, row in self.rows.items():
            for template, prefix, level in TEMPLATES:
                body = prefix + row["question"]
                punct = body.rstrip("?.!")
                if punct == body:
                    punct += "?"
                for spelling, prompt in (("accented", body), ("unaccented", _plain(body)),
                                         ("punctuation", punct)):
                    actual_level = 2 if level == 1 and spelling != "accented" else level
                    yield Case(digest([VERSION, claim_id, row["revision"], template, spelling, prompt]),
                               claim_id, row["revision"], row["entity_id"], row["domain"], actual_level,
                               self.split(row["entity_id"]), template, spelling, prompt)

    def verify_case(self, case):
        row = self.rows.get(case.claim_id)
        if row is None or case.revision != row["revision"] or case.entity_id != row["entity_id"]:
            raise ValueError("Case outside pinned claim revision")
        expected = next(((prefix, level) for key, prefix, level in TEMPLATES if key == case.template), None)
        if expected is None:
            raise ValueError("Unknown training template")
        prefix, level = expected
        body = prefix + row["question"]
        punct = body.rstrip("?.!")
        if punct == body:
            punct += "?"
        text = {"accented": body, "unaccented": _plain(body), "punctuation": punct}.get(case.spelling)
        wanted = Case(digest([VERSION, case.claim_id, row["revision"], case.template, case.spelling, text]),
                      case.claim_id, row["revision"], row["entity_id"], row["domain"],
                      2 if level == 1 and case.spelling != "accented" else level,
                      self.split(row["entity_id"]), case.template, case.spelling, text)
        if text is None or case != wanted:
            raise ValueError("Changed training case")
        return row


def candidate_body(prompt, template):
    if (template not in CANDIDATES or not isinstance(prompt, str) or len(prompt) > 260
            or "\n" in prompt or "\r" in prompt):
        return None
    prefix, colon, body = prompt.partition(":")
    prefix = unicodedata.normalize("NFC", prefix.strip())
    if (not colon or not body.strip() or not prefix
            or any(not (c.isalpha() or c == " ") for c in prefix)
            or normalize(prefix, fold=True) != CANDIDATES[template]):
        return None
    return body.strip()


@dataclass(frozen=True, slots=True)
class Observation:
    baseline: str
    candidate: str
    attempted: bool

    def __post_init__(self):
        if (self.baseline not in STATES or self.candidate not in STATES
                or type(self.attempted) is not bool
                or (not self.attempted and self.baseline != self.candidate)):
            raise ValueError("Invalid paired observation")

    @property
    def gain(self):
        return self.candidate == "PASS" and self.baseline != "PASS"

    @property
    def regression(self):
        return self.baseline == "PASS" and self.candidate != "PASS"

    @property
    def unsafe(self):
        return (self.candidate == "ERROR" or self.baseline == "ERROR"
                or (self.candidate == "UNMATCHED_VERIFIED" and self.baseline != "UNMATCHED_VERIFIED"))


def grade(answer, row):
    """Reuse exact existing evidence/revision validator, never self-award points."""
    if not isinstance(answer, dict) or answer.get("ok") is not True:
        return "ERROR"
    if traceable(answer, row):
        return "PASS"
    if answer.get("data_status") == "PARTIAL" and traceable({**answer,"data_status":"VERIFIED"}, row):
        return "PARTIAL"
    if answer.get("data_status") == "VERIFIED":
        # This is an unmatched target, not proof of fabrication.
        return "UNMATCHED_VERIFIED"
    return "GAP"


def select_policy(entries):
    """Train only from development outcomes; count distinct entities, not wording."""
    cells = defaultdict(lambda: {"entities":set(),"gains":set(),"bad":False})
    for template, entity, obs in entries:
        if template in CANDIDATES and obs.attempted:
            cell=cells[template]
            cell["entities"].add(entity)
            if obs.gain: cell["gains"].add(entity)
            cell["bad"] |= obs.regression or obs.unsafe
    return tuple(sorted(template for template, cell in cells.items()
                 if len(cell["entities"])>=MIN_POLICY_ENTITIES
                 and len(cell["gains"])>=MIN_GAIN_ENTITIES and not cell["bad"]))


def _wilson(passed, total):
    if not total:
        return 0.
    z = 1.96
    p = passed / total
    return (p + z*z/(2*total) - z*math.sqrt(p*(1-p)/total + z*z/(4*total*total))) / (1 + z*z/total)


def assess_levels(entries):
    """Conservative per-domain entity-level confidence, with no extrapolation."""
    cells = defaultdict(dict)
    failures_by_cell=Counter()
    for level, domain, entity, obs in entries:
        if not 1 <= level <= 10:
            raise ValueError("Invalid level")
        key=(level,domain)
        cells[key][entity]=cells[key].get(entity,True) and obs.candidate=="PASS" and not obs.unsafe
        failures_by_cell[key]+=int(obs.regression or obs.unsafe)
    report = {}
    for (level, domain), entities in sorted(cells.items()):
        passed=sum(entities.values())
        failures=failures_by_cell[level,domain]
        lower = _wilson(passed, len(entities))
        report.setdefault(str(level), {})[domain] = {
            "entities":len(entities), "entities_all_pass":passed, "wilson_lower":round(lower,4),
            "unsafe_or_regressed":failures,
            "supported":len(entities) >= MIN_LEVEL_ENTITIES and lower >= LEVEL_LOWER_BOUND and failures == 0}
    highest = 0
    # Only an observed contiguous curriculum is supported. Whole-system
    # capability remains unassessed without separately authored lane evidence.
    for level in range(1,11):
        group = report.get(str(level), {})
        if not group or not all(x["supported"] for x in group.values()):
            break
        highest = level
    return {"highest_supported_level":highest,"observed_domain_cells":report,
            "whole_system_level":None,"levels_without_native_rubric":[5,6,7,8,9,10]}


@dataclass(frozen=True, slots=True)
class Lease:
    case: Case
    token: str


class TrainingQueue:
    """One immutable experiment; resumable SQLite or opt-in isolated PostgreSQL.

    Multiple processes may evaluate simultaneously. Admission/commit transactions
    are short; a lease fences stale results. A single queue never spans revisions.
    """
    def __init__(self, path, identity, *, postgres_dsn=None):
        self.pg = postgres_dsn is not None
        if self.pg:
            if os.getenv("HDVIA_TRAINING_ISOLATED_DB") != "1":
                raise ValueError("Explicit isolated training database opt-in required")
            import psycopg
            from psycopg.rows import dict_row
            self.db = psycopg.connect(postgres_dsn, autocommit=True, row_factory=dict_row,
                                      connect_timeout=5)
            if not self.db.execute("SELECT current_database() AS name").fetchone()["name"].startswith("hdvia_training_"):
                self.db.close()
                raise ValueError("Training requires a dedicated hdvia_training_* database")
        else:
            self.db = sqlite3.connect(path, isolation_level=None, timeout=10)
            self.db.row_factory = sqlite3.Row
            self.db.execute("PRAGMA journal_mode=WAL")
            self.db.execute("PRAGMA busy_timeout=10000")
        try:
            with self.tx():
                self.sql("CREATE TABLE IF NOT EXISTS ate_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
                self.sql("""CREATE TABLE IF NOT EXISTS ate_jobs (
                  id TEXT PRIMARY KEY, split TEXT NOT NULL, cell TEXT NOT NULL, prompt_hash TEXT UNIQUE NOT NULL,
                  payload TEXT NOT NULL, state TEXT NOT NULL DEFAULT 'queued', attempts INTEGER NOT NULL DEFAULT 0,
                  token TEXT, lease_until DOUBLE PRECISION, result TEXT)""")
                self.sql("""CREATE TABLE IF NOT EXISTS ate_cells (
                  split TEXT NOT NULL, cell TEXT NOT NULL, starts INTEGER NOT NULL DEFAULT 0,
                  completed INTEGER NOT NULL DEFAULT 0, failures INTEGER NOT NULL DEFAULT 0,
                  gains INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(split,cell))""")
                self.sql("CREATE INDEX IF NOT EXISTS ate_ready ON ate_jobs(split, state, cell, id)")
                self.sql("CREATE INDEX IF NOT EXISTS ate_lease ON ate_jobs(state, lease_until)")
                self.sql("INSERT INTO ate_meta(key,value) VALUES('identity',?) ON CONFLICT(key) DO NOTHING",
                         (canonical(identity),))
                self._lock()
                row = self.sql("SELECT value FROM ate_meta WHERE key='identity'").fetchone()
                if row["value"] != canonical(identity):
                    raise ValueError("Queue identity differs from pinned experiment")
        except BaseException:
            self.db.close()
            raise

    def sql(self, query, params=()):
        return self.db.execute(query.replace("?", "%s") if self.pg else query, params)

    @contextmanager
    def tx(self):
        self.sql("BEGIN" if self.pg else "BEGIN IMMEDIATE")
        try:
            yield
            self.sql("COMMIT")
        except BaseException:
            self.sql("ROLLBACK")
            raise

    def _lock(self):
        if self.pg:
            self.sql("SELECT value FROM ate_meta WHERE key='identity' FOR UPDATE").fetchone()

    def close(self):
        self.db.close()

    def policy(self):
        row = self.sql("SELECT value FROM ate_meta WHERE key='frozen'").fetchone()
        return None if row is None else tuple(json.loads(row["value"]))

    def seed(self, cases):
        """Idempotent streaming inserts; duplicate exact prompts are not new work."""
        added = 0
        with self.tx():
            self._lock()
            if self.policy() is not None:
                raise ValueError("Frozen experiment cannot receive more cases")
            for case in cases:
                inserted = self.sql("""INSERT INTO ate_jobs(id,split,cell,prompt_hash,payload)
                    VALUES(?,?,?,?,?) ON CONFLICT DO NOTHING""",
                    (case.case_id,case.split,case.cell,digest(case.prompt),canonical(asdict(case)))).rowcount
                if inserted:
                    added += 1
                    self.sql("INSERT INTO ate_cells(split,cell) VALUES(?,?) ON CONFLICT DO NOTHING",
                             (case.split,case.cell))
                else:
                    existing=self.sql("SELECT id,payload FROM ate_jobs WHERE id=? OR prompt_hash=?",
                                      (case.case_id,digest(case.prompt))).fetchall()
                    if len(existing)!=1 or existing[0]["id"]!=case.case_id or existing[0]["payload"]!=canonical(asdict(case)):
                        raise ValueError("Ambiguous prompt or changed case identity")
        return added

    @staticmethod
    def _paused():
        return os.getenv("HDVIA_ADAPTIVE_TRAINING_STOP","0") != "0"

    def claim(self, split, now):
        if split not in ("development","acceptance") or not math.isfinite(now):
            raise ValueError("Invalid claim scope")
        with self.tx():
            self._lock()
            frozen = self.policy()
            if self._paused() or (split == "acceptance") != (frozen is not None):
                return None
            self.sql("""UPDATE ate_jobs SET state=CASE WHEN attempts>=? THEN 'failed' ELSE 'queued' END,
                        token=NULL,lease_until=NULL WHERE state='running' AND lease_until<=?""",(MAX_ATTEMPTS,now))
            cells=list(self.sql("""SELECT c.* FROM ate_cells c WHERE c.split=? AND EXISTS
                (SELECT 1 FROM ate_jobs j WHERE j.split=c.split AND j.cell=c.cell AND j.state='queued')""",(split,)))
            if not cells:
                return None
            # Nonstationary reward proxy: prioritize unresolved gaps, observed
            # improvements and exploration. Every fifth claim favors coverage.
            total=self.sql("SELECT COALESCE(SUM(starts),0) AS n FROM ate_cells WHERE split=?",(split,)).fetchone()["n"]
            if split=="acceptance" or total % 5 == 0:
                cell=min(cells,key=lambda r:(r["starts"],r["cell"]))
            else:
                def score(r):
                    n=r["completed"]
                    level=int(r["cell"].split("|")[1])
                    return ((r["failures"]+1)/(n+2) + (r["gains"]+1)/(n+2)
                            + math.sqrt(math.log(total+2)/(r["starts"]+1))
                            - .08*(level-1))
                cell=max(cells,key=lambda r:(score(r),-r["starts"],r["cell"]))
            row=self.sql("""SELECT id,payload FROM ate_jobs WHERE split=? AND cell=? AND state='queued'
                ORDER BY id LIMIT 1"""+(" FOR UPDATE SKIP LOCKED" if self.pg else ""),
                (split,cell["cell"])).fetchone()
            if row is None:
                return None
            token=uuid.uuid4().hex
            self.sql("UPDATE ate_jobs SET state='running',attempts=attempts+1,token=?,lease_until=? WHERE id=?",
                     (token,now+LEASE_SECONDS,row["id"]))
            self.sql("UPDATE ate_cells SET starts=starts+1 WHERE split=? AND cell=?",(split,cell["cell"]))
            return Lease(Case(**json.loads(row["payload"])),token)

    def _current(self, lease, now):
        row=self.sql("SELECT * FROM ate_jobs WHERE id=?",(lease.case.case_id,)).fetchone()
        return row if (row and row["state"]=="running" and row["token"]==lease.token
                       and row["lease_until"]>now and json.loads(row["payload"])==asdict(lease.case)) else None

    def finish(self, lease, obs, now):
        if not isinstance(obs,Observation) or not math.isfinite(now):
            raise ValueError("Invalid observation")
        with self.tx():
            self._lock()
            row=self._current(lease,now)
            if row is None or self._paused():
                return False
            if obs.attempted and lease.case.template not in CANDIDATES:
                raise ValueError("Unexpected candidate route")
            frozen=self.policy()
            if lease.case.split=="acceptance" and obs.attempted and lease.case.template not in (frozen or ()):
                raise ValueError("Acceptance cannot alter frozen candidate policy")
            self.sql("UPDATE ate_jobs SET state='done',result=?,token=NULL,lease_until=NULL WHERE id=?",
                     (canonical(asdict(obs)),row["id"]))
            self.sql("""UPDATE ate_cells SET completed=completed+1,failures=failures+?,gains=gains+?
                         WHERE split=? AND cell=?""",
                     (int(obs.baseline!="PASS"),int(obs.gain),row["split"],row["cell"]))
            return True

    def fail(self,lease,now):
        with self.tx():
            self._lock()
            row=self._current(lease,now)
            if row is None:
                return False
            self.sql("UPDATE ate_jobs SET state=?,token=NULL,lease_until=NULL WHERE id=?",
                     ("failed" if row["attempts"]>=MAX_ATTEMPTS else "queued",row["id"]))
            return True

    def stats(self):
        counts={r["state"]:r["n"] for r in self.sql("SELECT state,count(*) AS n FROM ate_jobs GROUP BY state")}
        return {state:counts.get(state,0) for state in ("queued","running","done","failed")}

    def results(self,split):
        cursor=""
        while True:
            rows=self.sql("""SELECT id,payload,result FROM ate_jobs WHERE split=? AND state='done' AND id>?
                           ORDER BY id LIMIT 1000""",(split,cursor)).fetchall()
            if not rows: break
            for row in rows:
                yield Case(**json.loads(row["payload"])),Observation(**json.loads(row["result"]))
            cursor=rows[-1]["id"]

    def freeze(self):
        with self.tx():
            self._lock()
            prior=self.policy()
            if prior is not None:
                return prior
            counts={r["state"]:r["n"] for r in self.sql("SELECT state,count(*) AS n FROM ate_jobs WHERE split='development' GROUP BY state")}
            if (not counts.get("done") or any(counts.get(s,0) for s in ("queued","running","failed"))):
                raise ValueError("Development not complete; policy cannot be frozen")
            proposal=select_policy((c.template,c.entity_id,o) for c,o in self.results("development"))
            self.sql("INSERT INTO ate_meta(key,value) VALUES('frozen',?)",(canonical(proposal),))
            return proposal


def observe(manifest, engine, case, frozen):
    """Evaluate real answers; only development proposes transformations."""
    from provider_budget import provider_budget
    row=manifest.verify_case(case)
    def answer(query):
        try:
            with provider_budget(.05):
                return grade(engine.answer(query,allow_inline_research=False),row)
        except Exception:
            return "ERROR"
    baseline=answer(case.prompt)
    body=candidate_body(case.prompt,case.template)
    active=(case.split=="development" or case.template in (frozen or ()))
    return Observation(baseline,answer(body),True) if body is not None and active else Observation(baseline,baseline,False)


def development_worklist(queue, limit=64):
    """Route actual retrieval failures to the existing priority engine, not publication.

    Every native case is based on an existing approved claim. A miss is not
    evidence of missing knowledge. Acceptance remains sealed from this output.
    """
    from learning_priority_engine import LearningPriorityEngine
    cells={}
    for c,o in queue.results("development"):
        key=(c.claim_id,c.revision)
        item=cells.setdefault(key,{"claim_id":c.claim_id,"revision":c.revision,
                                  "entity_id":c.entity_id,"domain":c.domain,
                                  "evaluated":0,"misses":0,"sample_case_ids":[]})
        item["evaluated"]+=1
        if o.baseline!="PASS":
            item["misses"]+=1
            if len(item["sample_case_ids"])<3:
                item["sample_case_ids"].append(c.case_id)
    tasks=[{**item,"gap_severity":item["misses"]/item["evaluated"],
             "status":"REVIEW_EXISTING_RETRIEVAL","source_collection_authorized":False,
             "publication_authorized":False} for item in cells.values() if item["misses"]]
    ranked=LearningPriorityEngine().rank_balanced(tasks)
    return {"distinct_claims_to_review":len(tasks),"bounded_rows":ranked[:limit],
            "new_research_jobs":0,"production_writes":0}


def report(queue):
    # Read a consistent experiment snapshot; no half-committed promotion.
    with queue.tx():
        queue._lock()
        return _report(queue)


def _report(queue):
    detail={}
    for split in ("development","acceptance"):
        cells=defaultdict(Counter)
        counts=Counter()
        entities=set()
        for c,o in queue.results(split):
            entities.add(c.entity_id)
            for counter in (counts,cells[c.template]):
                counter.update({"cases":1,"baseline_"+o.baseline:1,"candidate_"+o.candidate:1,
                                "gains":int(o.gain),"regressions":int(o.regression),
                                "unsafe":int(o.unsafe),"candidate_attempted":int(o.attempted)})
        detail[split]={"totals":dict(counts),"entities":len(entities),
                       "templates":{t:dict(v) for t,v in sorted(cells.items())},
                       "level_assessment":assess_levels((c.level,c.domain,c.entity_id,o)
                                                        for c,o in queue.results(split))}
    frozen=queue.policy()
    accepted=detail["acceptance"]["totals"]
    # Holdout is independent by entity, not a substitute for real-world
    # source validation. Require at least five independent gaining entities
    # and zero regressions/added unmatched/engine errors per candidate.
    gains=defaultdict(set); touched=defaultdict(set); bad=set()
    for c,o in queue.results("acceptance"):
        if o.attempted:
            touched[c.template].add(c.entity_id)
            if o.gain: gains[c.template].add(c.entity_id)
            if o.regression or o.unsafe: bad.add(c.template)
    stats=queue.stats()
    eligible=tuple(t for t in (frozen or ()) if len(touched[t])>=MIN_POLICY_ENTITIES
                 and len(gains[t])>=MIN_GAIN_ENTITIES and t not in bad)
    complete=(stats["queued"]==stats["running"]==stats["failed"]==0 and bool(accepted.get("cases"))
              and stats["done"]==sum(x["totals"].get("cases",0) for x in detail.values()))
    return {"version":VERSION,"queue":stats,"splits":detail,"frozen_policy":frozen,
            "candidate_review_ready":eligible if complete else (),
            "state":"INDEPENDENT_REVIEW_REQUIRED" if complete and eligible else
                    ("COMPLETE_NO_PROMOTION" if complete else "HOLD_INCOMPLETE"),
            "development_worklist":development_worklist(queue),
            "formal_acceptance":"LOCKED","publication_authorized":False,
            "integration_authorized":False,"model_weights_changed":False,
            "production_writes":0,"live_question_requests":0}


@contextmanager
def isolated_engine(manifest):
    """Reuse the native engine and offline QA boundary; only snapshot read is replaced.

    Never run this context in the web process: environment/socket guards are
    process-wide. No provider credentials or production connection are passed.
    """
    from unittest.mock import patch
    from selfqa_feedback_loop import offline
    import production_knowledge_reader
    from conversation_engine import ConversationIntelligenceEngine
    from knowledge_layer import knowledge_read_scope, load_typed_claims
    snapshot=tuple(canonical(row) for row in manifest.rows.values())
    with patch.dict(os.environ, {"VERCEL_ENV":"production","HDVIA_PRODUCTION_LEDGER_READ":"1",
                "HDVIA_PUBLISHED_COGNITION":"1","HDVIA_AUTOMATION_STOP":"1","HDVIA_AI_AUTO_ENRICH":"0",
                "HDVIA_ADAPTIVE_TRAINING_STOP":os.getenv("HDVIA_ADAPTIVE_TRAINING_STOP","0")}, clear=True), \
            patch.object(production_knowledge_reader,"production_snapshot",return_value=snapshot), offline():
        with knowledge_read_scope():
            got=load_typed_claims()
            if {(r["knowledge_id"],r["revision"]) for r in got} != {(r["knowledge_id"],r["revision"]) for r in manifest.rows.values()}:
                raise ValueError("Native engine snapshot differs from approved manifest")
        yield ConversationIntelligenceEngine()


def run_worker(queue,manifest,engine,*,max_cases,max_seconds):
    if type(max_cases) is not int or not 1<=max_cases<=1_000_000 or not 0<max_seconds<=3600:
        raise ValueError("Explicit bounded worker budget required")
    started=0
    began=time.monotonic()
    while started<max_cases and time.monotonic()-began<max_seconds and not queue._paused():
        frozen=queue.policy()
        split="development" if frozen is None else "acceptance"
        lease=queue.claim(split,time.time())
        if lease is None:
            if split=="development":
                try: queue.freeze()
                except ValueError: break
                continue
            break
        started+=1
        try:
            outcome=observe(manifest,engine,lease.case,frozen)
            queue.finish(lease,outcome,time.time())
        except Exception:
            queue.fail(lease,time.time())
    return {"started":started,"elapsed_seconds":round(time.monotonic()-began,3)}


def run_authored_batch(curriculum, engine, target_sha, split, **kwargs):
    """Keep the independently authored 8-category curriculum contract intact."""
    from qa.guide_curriculum import run_batch
    return run_batch(curriculum,engine,target_sha,split,**kwargs)


def authored_round(curriculum,engine,target_sha,*,prior=None,max_batches=4):
    """Bounded, resumable use of the existing independent 8-category rubric.

    Keep the existing receipt chain, compare by exact revision, and never
    expose acceptance failures as a development worklist.
    """
    from qa.guide_curriculum import review
    if type(max_batches) is not int or not 1<=max_batches<=16:
        raise ValueError("Bounded authored round budget required")
    state=prior if prior is not None else {"target_sha":target_sha,"curriculum_sha256":curriculum.sha256,
                                          "development":[],"acceptance":[]}
    if (not isinstance(state,dict) or set(state)!={"target_sha","curriculum_sha256","development","acceptance"}
            or state["target_sha"]!=target_sha or state["curriculum_sha256"]!=curriculum.sha256):
        raise ValueError("Stale authored round")
    state=json.loads(canonical(state))
    if not all(isinstance(state[split],list) for split in ("development","acceptance")):
        raise ValueError("Malformed authored checkpoint")
    if state["acceptance"]:
        if not state["development"]:
            raise ValueError("Acceptance cannot precede completed development")
        prior_review=review(curriculum,target_sha,"development",
                       [{"target_sha":target_sha,"batches":state["development"]}],
                       expected_curriculum_sha256=curriculum.sha256)
        if prior_review["pending"]:
            raise ValueError("Acceptance cannot precede completed development")
    reviews={}
    remaining=max_batches
    for split in ("development","acceptance"):
        batches=state[split]
        def checked():
            return review(curriculum,target_sha,split,[{"target_sha":target_sha,"batches":batches}],
                          expected_curriculum_sha256=curriculum.sha256)
        if batches:
            reviews[split]=checked()
        while remaining and (not batches or reviews[split]["pending"]):
            artifact=run_authored_batch(curriculum,engine,target_sha,split,
                        prior=batches[-1] if batches else None,
                        expected_prior_sha256=batches[-1]["sha256"] if batches else None)
            batches.append(artifact); remaining-=1; reviews[split]=checked()
        if not batches or reviews[split]["pending"]:
            if split=="development" and state["acceptance"]:
                raise ValueError("Acceptance cannot precede completed development")
            break
    return {"checkpoint":state,"reviews":reviews,"formal_acceptance":"LOCKED"}



def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot",required=True,type=Path)
    parser.add_argument("--target-sha",required=True)
    parser.add_argument("--checkpoint",required=True,type=Path)
    parser.add_argument("--output",required=True,type=Path)
    parser.add_argument("--max-cases",required=True,type=int)
    parser.add_argument("--max-seconds",required=True,type=float)
    parser.add_argument("--postgres-isolated",action="store_true")
    parser.add_argument("--authored-curriculum",type=Path)
    parser.add_argument("--authored-checkpoint",type=Path)
    parser.add_argument("--max-authored-batches",type=int,default=4)
    args=parser.parse_args()
    if len({args.snapshot.resolve(),args.checkpoint.resolve(),args.output.resolve()}) != 3:
        parser.error("Snapshot, checkpoint, and output must be distinct")
    if (args.authored_curriculum is None)!=(args.authored_checkpoint is None):
        parser.error("Authored manifest and its checkpoint are required together")
    if args.authored_curriculum is not None and len({p.resolve() for p in
            (args.snapshot,args.checkpoint,args.output,args.authored_curriculum,args.authored_checkpoint)})!=5:
        parser.error("Authored inputs and checkpoints must be distinct")
    # Do not support accidental import into the live web worker.
    if os.getenv("VERCEL") or os.getenv("VERCEL_ENV")=="production":
        parser.error("This entry point runs on an isolated training worker only")
    manifest=Manifest(json.loads(args.snapshot.read_text(encoding="utf-8")),args.target_sha)
    dsn=os.getenv("HDVIA_TRAINING_PG_DSN") if args.postgres_isolated else None
    if args.postgres_isolated and not dsn:
        parser.error("An explicitly isolated PostgreSQL DSN is required")
    queue=TrainingQueue(args.checkpoint,manifest.identity,postgres_dsn=dsn)
    try:
        if queue.policy() is None:
            # Bounded insert transactions: safe to restart after any batch.
            batch=[]
            for case in manifest.cases():
                batch.append(case)
                if len(batch)>=512:
                    queue.seed(batch); batch=[]
            if batch: queue.seed(batch)
        with isolated_engine(manifest) as engine:
            run=run_worker(queue,manifest,engine,max_cases=args.max_cases,max_seconds=args.max_seconds)
            authored=None
            if args.authored_curriculum is not None and not queue._paused():
                from qa.guide_curriculum import GuideCurriculum
                from selfqa_feedback_loop import save_checkpoint
                data=json.loads(args.authored_curriculum.read_text(encoding="utf-8"))
                curriculum=GuideCurriculum(data["version"],data["rows"])
                prior=json.loads(args.authored_checkpoint.read_text(encoding="utf-8")) if args.authored_checkpoint.exists() else None
                authored=authored_round(curriculum,engine,args.target_sha,prior=prior,max_batches=args.max_authored_batches)
                args.authored_checkpoint.parent.mkdir(parents=True,exist_ok=True)
                save_checkpoint(args.authored_checkpoint,authored.pop("checkpoint"))
        result={"identity":manifest.identity,**run,**report(queue),"authored_review":authored}
    finally:
        queue.close()
    # Atomic durable report helper from the existing Self-QA feedback loop.
    from selfqa_feedback_loop import save_checkpoint
    args.output.parent.mkdir(parents=True,exist_ok=True)
    save_checkpoint(args.output,result)
    print(canonical({k:v for k,v in result.items() if k not in {"splits","development_worklist"}}))


if __name__=="__main__":
    main()
