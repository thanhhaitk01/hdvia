"""Bounded, offline BM25 + character TF-IDF retrieval fused by RRF.

Search of approved claim text produces review leads only. It cannot determine
identity, entailment, source validity, publication, or a QA verdict. Original
questions/answer keys, IDs and source URLs are deliberately not search text.
"""
from collections import Counter, defaultdict
from dataclasses import dataclass
from math import log, sqrt

from knowledge_claims import has_public_evidence, latest_claims, validate_ledger_record, explicit_topic_id
from knowledge_recognition import normalize

_STOP = frozenset("gì nào vậy sao vì tại thế như là có của ở được hay và với trong những các một cho về đến khi trên không đã từng thì này đó từ để bao nhiêu ai đâu gì".split())
_STOP_PLAIN = frozenset(normalize(w, fold=True) for w in _STOP)
_MAX_QUERY = 1500
_MAX_TEXT = 4096


def _tokens(text, plain):
    stop = _STOP_PLAIN if plain else _STOP
    return [w for w in normalize(text, fold=plain).split() if w not in stop]


def _grams(words):
    # Pad each word; retain Vietnamese accents except for genuinely plain input.
    return Counter(w[i:i+3] for token in words if len(token) >= 2
                   for w in ("^" + token + "$",) for i in range(len(w) - 2))


@dataclass(frozen=True)
class ReviewLead:
    knowledge_id: str
    revision: int
    entity_id: str
    topic_id: str
    review_only: bool = True
    publication_authorized: bool = False


class _SparseIndex:
    def __init__(self, texts, *, plain):
        self.plain = plain
        self.size = len(texts)
        self.words = defaultdict(dict)
        self.grams = defaultdict(dict)
        self.length = {}
        self.norm = {}
        for key, text in texts.items():
            words = _tokens(text, plain)
            self.length[key] = len(words)
            for word, count in Counter(words).items():
                self.words[word][key] = count
            for gram, count in _grams(words).items():
                self.grams[gram][key] = count
        self.average = sum(self.length.values()) / max(1, self.size) or 1.0
        norms = defaultdict(float)
        for gram, postings in self.grams.items():
            idf = self._idf(len(postings))
            for key, count in postings.items():
                norms[key] += ((1 + log(count)) * idf) ** 2
        self.norm = {key: sqrt(value) for key, value in norms.items()}

    def _idf(self, df):
        return log(1 + (self.size - df + 0.5) / (df + 0.5))

    def rankings(self, query, eligible, depth):
        tokens = _tokens(query, self.plain)
        words = defaultdict(float)
        chars = defaultdict(float)
        for term in set(tokens):
            postings = self.words.get(term, {})
            idf = self._idf(len(postings))
            for key, tf in postings.items():
                if key not in eligible:
                    continue
                denominator = tf + 1.2 * (0.25 + 0.75 * self.length[key] / self.average)
                words[key] += idf * tf * 2.2 / denominator
        query_norm = 0.0
        for gram, count in _grams(tokens).items():
            postings = self.grams.get(gram, {})
            idf = self._idf(len(postings))
            weight = (1 + log(count)) * idf
            query_norm += weight ** 2
            for key, tf in postings.items():
                if key in eligible:
                    chars[key] += weight * (1 + log(tf)) * idf
        if query_norm:
            chars = {key: score / (sqrt(query_norm) * self.norm[key])
                     for key, score in chars.items() if self.norm.get(key)}
        # A shared single trigram is not a reasonable standalone candidate.
        chars = {key: score for key, score in chars.items() if score >= .12}
        def top(scores):
            return sorted(scores, key=lambda key: (-scores[key], key))[:depth]
        return top(words), top(chars)


class ReviewIndex:
    """An immutable-by-interface index owned by one frozen review snapshot."""

    def __init__(self, rows, *, now, max_rows=5000):
        if type(max_rows) is not int or not 1 <= max_rows <= 5000:
            raise ValueError("Invalid review inventory bound")
        if now is None:
            raise ValueError("Review index needs a frozen instant")
        inventory = []
        seen = {}
        for row in rows:
            if len(inventory) >= max_rows:
                raise ValueError("Review inventory exceeds bound")
            key = validate_ledger_record(row)
            revision = row.get("revision")
            pair = (key, revision)
            if pair in seen and seen[pair] != row:
                raise ValueError("Conflicting review revisions")
            seen[pair] = row
            inventory.append(row)
        self._leads = {}
        self._event_years = {}
        texts = {}
        for key, row in sorted(latest_claims(inventory).items()):
            if (row.get("publication_authorized") is not True
                    or row.get("publication_status") != "APPROVED_FOR_PUBLICATION"
                    or type(row.get("revision")) is not int
                    or not isinstance(row.get("value"), str)
                    or not row["value"].strip()
                    or not has_public_evidence(row, now=now)):
                continue
            # No QA prompt, answer key, IDs, source URL or self-assigned topic labels.
            entity = row.get("entity")
            text = (entity if isinstance(entity, str) else "")[:256] + " " + row["value"][:_MAX_TEXT]
            self._leads[key] = ReviewLead(key, row["revision"], row["entity_id"], row["topic_id"])
            texts[key] = text
            year = row.get("event_year")
            if type(year) is int and 1 <= year <= 9999:
                self._event_years[key] = year
        if sum(map(len, texts.values())) > 2_000_000:
            raise ValueError("Review text inventory exceeds bound")
        self._indices = {plain: _SparseIndex(texts, plain=plain) for plain in (False, True)}
        # Semantic families are opt-in; the existing BM25/character review
        # paths do not pay the cost of building concept postings.
        self._concept_texts = texts
        self._concepts = {}

    @property
    def count(self):
        return len(self._leads)

    def search(self, query, *, limit=5, entity_ids=None, topic_ids=None, event_years=None, method="hybrid"):
        if (type(limit) is not int or not 1 <= limit <= 30
                or method not in {"hybrid", "bm25", "character", "conceptual"}):
            raise ValueError("Invalid review search parameters")
        if not isinstance(query, str) or len(query) > _MAX_QUERY:
            raise ValueError("Invalid bounded review query")
        # Context is a strict gate over reviewed metadata, not fuzzy evidence.
        # An explicitly requested event year is not an access/as_of date.
        if entity_ids is not None and (not isinstance(entity_ids,(set,frozenset,list,tuple))
                or len(entity_ids)>100 or any(not isinstance(e,str) or not e.strip() or len(e)>256 for e in entity_ids)):
            raise ValueError("Invalid entity scope")
        if topic_ids is not None and (not isinstance(topic_ids,(set,frozenset,list,tuple))
                or len(topic_ids)>100 or any(not explicit_topic_id(t) for t in topic_ids)):
            raise ValueError("Invalid topic scope")
        if event_years is not None and (not isinstance(event_years,(set,frozenset,list,tuple))
                or len(event_years)>100 or any(type(y) is not int or not 1<=y<=9999 for y in event_years)):
            raise ValueError("Invalid event-year scope")
        plain = normalize(query) == normalize(query, fold=True)
        eligible = (set(self._leads) if entity_ids is None else
                    {key for key, lead in self._leads.items() if lead.entity_id in entity_ids})
        if topic_ids is not None:
            eligible = {key for key in eligible if self._leads[key].topic_id in topic_ids}
        if event_years is not None:
            eligible = {key for key in eligible if self._event_years.get(key) in event_years}
        lexical, character = self._indices[plain].rankings(query, eligible, max(30, limit))
        if method == "bm25":
            result = lexical
        elif method == "character":
            result = character
        else:
            scores = defaultdict(float)
            rankings=[lexical,character]
            if method=="conceptual":
                from semantic_relation_graph import relation_concepts
                concepts=relation_concepts(query,plain=plain)
                if plain not in self._concepts:
                    self._concepts[plain]={key:relation_concepts(value,plain=plain)
                                           for key,value in self._concept_texts.items()}
                overlap={key:len(concepts & self._concepts[plain][key]) for key in eligible}
                rankings.append(sorted((key for key,value in overlap.items() if value),
                                       key=lambda key:(-overlap[key],key))[:max(30,limit)])
            for ranking in rankings:
                for i, key in enumerate(ranking, 1):
                    scores[key] += 1 / (60 + i)
            result = sorted(scores, key=lambda key: (-scores[key], key))
        return [self._leads[key] for key in result[:limit]]
