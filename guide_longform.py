"""Long-form historical chapter planning, using only selected evidence.

A chapter is a topical narrative role, never a claim that a historical
event occurred, that two facts are causally connected, or that a whole
era is covered. Explicit time anchors within history are ordered by the
existing chronology planner; unanchored facts stay unanchored.
"""
POLICY = "EVIDENCE_HISTORICAL_CHAPTERS_V1"
CHAPTERS = (
    ("SETTING", ("overview","topic:01","topic:02","topic:03","topic:04","topic:05","topic:06","topic:07","topic:08","topic:10")),
    ("HISTORICAL_DEVELOPMENT", ("topic:09","topic:11","topic:12","topic:13","topic:15")),
    ("COMMUNITIES_AND_LIVELIHOODS", ("topic:17","topic:31","topic:28","topic:29","topic:30")),
    ("BUILT_AND_SPIRITUAL_HERITAGE", ("topic:16","topic:27","topic:20","topic:21")),
    ("LIVING_CULTURE", ("topic:18","topic:19","topic:22","topic:23","topic:24","topic:25","topic:26")),
    ("LEGACY_AND_PRESENT", ("topic:35","topic:36","topic:40")),
)
CHAPTER_IDS = tuple(s for s,_ in CHAPTERS)+("OTHER_REQUESTED",)
BROAD_FACETS = ("overview","topic:01","topic:09","topic:17","topic:31/migration","topic:16","topic:27","topic:20","topic:18","topic:25","topic:26","topic:36")
# Optional stable narrative facets supplement a genuinely broad long-form
# request only when this exact entity has eligible reviewed records. Never
# expand into numerical/deep/operational facets or borrow an adjacent place.
AVAILABLE_BROAD_FACETS = (
    "topic:02", "topic:04", "topic:05", "topic:06", "topic:08",
    "topic:10", "topic:11", "topic:12", "topic:13", "topic:15",
    "topic:19", "topic:21", "topic:22", "topic:23", "topic:24",
    "topic:29",
)

def available_broad_facets(entity_id, index):
    """Only plan exact reviewed, non-relational subject/facet pairs."""
    from knowledge_claims import has_public_evidence
    return tuple(facet for facet in AVAILABLE_BROAD_FACETS
                 if any(row.get("entity_id") == entity_id
                        and row.get("topic_id") == facet
                        and not row.get("related_entity_id")
                        and has_public_evidence(row)
                        for row in index.get((entity_id, facet), ())))

FACET_CHAPTER = {f:s for s,facets in CHAPTERS for f in facets}

def chapter(facet):
    return FACET_CHAPTER.get(facet.split("/",1)[0],"OTHER_REQUESTED") if isinstance(facet,str) else "OTHER_REQUESTED"

def longform_enabled(seconds, mode, output_format, style, subject_count, foreign=False):
    return (type(seconds) is int and 1800<=seconds<=3600 and mode in {"GENERAL","ON_COACH","ON_SITE"}
            and output_format=="SPOKEN" and style in {"STORY","VIVID"} and subject_count==1 and not foreign)

def topic_rank(facet, original_rank):
    return CHAPTER_IDS.index(chapter(facet)), original_rank

def chapter_profile(body, traces, *, requested_facets, target_seconds):
    """Reconstruct chapter coverage and actual words without padding."""
    if not isinstance(body,list) or not isinstance(traces,list) or not traces:
        return None
    chapters=[]
    for t in traces:
        if not isinstance(t,dict): return None
        idx=t.get("answer_line_index")
        if type(idx) is not int or idx%2 or not 2<=idx<=2*len(body): return None
        ch=chapter(t.get("facet"))
        if not chapters or chapters[-1]["role"]!=ch:
            if chapters and CHAPTER_IDS.index(ch)<=CHAPTER_IDS.index(chapters[-1]["role"]): return None
            chapters.append({"role":ch,"claim_count":0,"evidence_paragraph_units":0,"facets":[]})
        item=chapters[-1]
        item["claim_count"]+=1
        item["evidence_paragraph_units"]+=len(body[idx//2-1].split())
        if t["facet"] not in item["facets"]: item["facets"].append(t["facet"])
    shown={c["role"] for c in chapters}
    requested={chapter(f) for f in requested_facets}
    return {"policy":POLICY,"target_seconds":target_seconds,"chapters":chapters,
            "requested_chapters_not_rendered":[c for c in CHAPTER_IDS if c in requested-shown],
            "unrepresented_chapters":[c for c in CHAPTER_IDS[:-1] if c not in shown],
            "editorial_quality_verified":False,"historical_completeness_verified":False,
            "actual_speaking_time_verified":False}
