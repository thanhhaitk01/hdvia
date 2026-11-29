"""Media selection policy: identity match + provenance + quality, never filename guessing."""
def rank_media(items, entity_id):
    ranked=[]
    for x in items or []:
        score=.0
        if x.get("entity_id")==entity_id: score+=.55
        if x.get("source_url"): score+=.15
        if x.get("license"): score+=.10
        if x.get("width",0)>=800 and x.get("height",0)>=600: score+=.10
        if not x.get("duplicate",False): score+=.10
        ranked.append((round(score,3),x))
    return [x for _,x in sorted(ranked,key=lambda z:z[0],reverse=True)]
