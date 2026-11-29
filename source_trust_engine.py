"""Deterministic source trust policy used by acquisition/validation."""
DEFAULT_SCORES={"wikidata":.96,"wikimedia_commons":.94,"openstreetmap":.90,"nominatim_osm":.90,"openverse":.90}
def score(source_id, freshness=1.0, corroboration=0.0):
    base=DEFAULT_SCORES.get(str(source_id).lower(),.50)
    return round(max(0,min(1,.7*base+.2*float(freshness)+.1*float(corroboration))),3)
