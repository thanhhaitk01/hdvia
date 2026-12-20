import pytest
from journey_engine.engine import JourneyIntelligenceEngine

@pytest.mark.parametrize("rows,expected",[
    ([], "UNKNOWN"),
    ([{"code":1,"rain":10,"wind":10}], "UNKNOWN"),
    ([{"code":-1,"rain":80}], "HIGH"),
    ([{"code":None,"wind":52}], "HIGH"),
    ([{"code":True,"rain":10,"wind":10,"tmax":25}], "UNKNOWN"),
    ([{"code":"95","rain":10,"wind":10,"tmax":25}], "UNKNOWN"),
    ([{"code":999,"rain":10,"wind":10,"tmax":25}], "UNKNOWN"),
    ([{"code":95}], "HIGH"),
    ([{"code":1,"rain":10,"wind":10,"tmax":28}], "LOW"),
    ([{"code":1,"rain":10,"wind":10,"tmax":28},{"code":-1}], "UNKNOWN"),
    ([{"code":1,"rain":10,"wind":10,"tmax":36}], "MEDIUM"),
    ([{"code":1,"rain":float("nan"),"wind":10,"tmax":28}], "UNKNOWN"),
])
def test_forecast_risk_never_treats_missing_as_zero(rows,expected):
    e=JourneyIntelligenceEngine(weather_provider=lambda _:[],geocoder=lambda _:None)
    assert e.risk(rows)["level"]==expected
