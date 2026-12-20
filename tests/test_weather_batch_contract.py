from copy import deepcopy
from weather_batch_contract import batch_parameters,validate_batch
from weather_tour_analysis import FIELDS

POINTS=[{"id":"dn","lat":16.06,"lon":108.22},{"id":"hue","lat":16.46,"lon":107.59}]
DATE="2026-12-14"

def body():
    units={"time":"iso8601","temperature_2m_min":"°C","temperature_2m_max":"°C",
           "wind_speed_10m_max":"km/h","precipitation_probability_max":"%",
           "precipitation_sum":"mm","weather_code":"wmo code"}
    return [{"latitude":p["lat"],"longitude":p["lon"],"timezone":"Asia/Ho_Chi_Minh",
             "utc_offset_seconds":25200,"daily_units":units,
             "daily":{"time":[DATE],**{field:[0] for field in FIELDS.values()}}}
            for p in POINTS]

def test_batch_params_and_exact_scope():
    assert batch_parameters(POINTS)["latitude"]=="16.06,16.46"
    result=validate_batch(POINTS,body(),DATE)
    assert result["state"]=="BATCH_SHAPE_VALIDATED_NOT_LIVE"
    assert set(result["locations"])=={"dn","hue"}
    assert len(result["locations"]["dn"])==7
    assert result["locations"]["dn"][1]["provider_state"]=="ERROR"
    assert not result["live_verified"]

def test_batch_rejects_wrong_order_missing_timezone_and_units():
    for rows in (body()[::-1],body()[:1]):
        assert not validate_batch(POINTS,rows,DATE)["locations"]
    for key,value in (("timezone","UTC"),("utc_offset_seconds",0),("daily_units",{})):
        rows=body();rows[0][key]=value
        assert not validate_batch(POINTS,rows,DATE)["locations"]

def test_batch_ambiguous_grid_is_held():
    points=[POINTS[0],{"id":"nearby","lat":16.07,"lon":108.23}]
    rows=body();rows[1]["latitude"]=16.07;rows[1]["longitude"]=108.23
    assert not validate_batch(points,rows,DATE)["locations"]

def test_batch_invalid_coordinates():
    import pytest
    for lat in (True,float("nan"),91):
        with pytest.raises(ValueError):
            batch_parameters([{**POINTS[0],"lat":lat},POINTS[1]])
