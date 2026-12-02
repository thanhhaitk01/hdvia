"""Deterministic source trust policy used by acquisition/validation."""
DEFAULT_SCORES={
    "wikidata":.96,"wikipedia":.95,"wikimedia_commons":.94,
    "openstreetmap":.90,"nominatim_osm":.90,"openverse":.90,
    "osrm":.88,"open_meteo":.88,"open_meteo_weather":.88,
    "open_meteo_geocoding":.90,"open_meteo_air_quality":.88,
    "open_meteo_marine":.88,"sunrise_sunset":.86,
}
def score(source_id, freshness=1.0, corroboration=0.0):
    base=DEFAULT_SCORES.get(str(source_id).lower(),.50)
    return round(max(0,min(1,.7*base+.2*float(freshness)+.1*float(corroboration))),3)
