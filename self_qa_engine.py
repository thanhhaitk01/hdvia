"""Pre-publication QA for learned tourism records."""
def validate(record):
    required=("entity_id","source","confidence")
    missing=[k for k in required if not record.get(k)]
    conf=float(record.get("confidence",0) or 0)
    return {"passed":not missing and 0<=conf<=1,"missing":missing,"confidence":conf}
