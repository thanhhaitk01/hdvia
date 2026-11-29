from geo_temporal_intelligence import haversine_km, classify_temporal_change, freshness

def test_haversine_is_deterministic():
    a={'lat':16.0544,'lon':108.2022}; b={'lat':21.0278,'lon':105.8342}
    d=haversine_km(a,b)
    assert 600 < d < 700

def test_temporal_change():
    assert classify_temporal_change(None, {'x':1}) == 'NEW'
    assert classify_temporal_change({'x':1}, {'x':1}) == 'UNCHANGED'
    assert classify_temporal_change({'x':1}, {'x':2}) == 'CHANGED'

def test_freshness_unknown():
    assert freshness(None)['status'] == 'UNKNOWN'
