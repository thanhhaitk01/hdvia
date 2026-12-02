from continuous_tourism_intelligence import (
    KnowledgeObservation,
    TourismKnowledgeTimeMachine,
    TourismRouteDiscoveryBrain,
)


def obs(entity, claim, value, status="VERIFIED"):
    return KnowledgeObservation(
        entity_id=entity.lower().replace(" ", "_"),
        entity_name=entity,
        domain="TOURISM",
        claim_type=claim,
        value=value,
        source="wikipedia",
        observed_at="2026-12-02T00:00:00+00:00",
        confidence=0.9,
        status=status,
    )


def test_knowledge_time_machine_records_new_and_update():
    tm = TourismKnowledgeTimeMachine()
    first = tm.ingest([obs("Điểm X", "status", "đang hoạt động")])
    second = tm.ingest([obs("Điểm X", "status", "tạm đóng")])

    assert first[0].change_type == "NEW"
    assert second[0].change_type == "UPDATED"
    assert tm.current("điểm_x", "status").value == "tạm đóng"
    assert len(tm.history("điểm_x", "status")) == 2


def test_equivalent_value_is_not_a_change():
    tm = TourismKnowledgeTimeMachine()
    tm.ingest([obs("Đà Nẵng", "name", "Đà Nẵng")])
    changes = tm.ingest([obs("Đà Nẵng", "name", "Đà Nẵng")])
    assert changes == []


def test_route_discovery_finds_future_style_route_without_hardcoding_route_name():
    brain = TourismRouteDiscoveryBrain()
    rows = [
        obs(
            "Xuyên Việt",
            "route",
            {
                "origin": "Hà Nội",
                "destination": "Cà Mau",
                "stops": ["Huế", "Đà Nẵng", "TP.HCM"],
                "duration_days": 15,
                "transport": "road",
            },
        )
    ]
    routes = brain.discover(rows)
    assert len(routes) == 1
    assert routes[0].route_type == "xuyen_viet"
    assert routes[0].duration_days == 15


def test_route_variants_are_not_treated_as_same_route():
    brain = TourismRouteDiscoveryBrain()
    old = brain.discover([
        obs("Tuyến A", "route", {
            "origin": "Đà Nẵng",
            "destination": "Huế",
            "stops": ["Hội An"],
            "duration_days": 2,
            "transport": "road",
        })
    ])[0]
    new = brain.discover([
        obs("Tuyến A+", "route", {
            "origin": "Đà Nẵng",
            "destination": "Huế",
            "stops": ["Hội An", "Lăng Cô"],
            "duration_days": 3,
            "transport": "road",
        })
    ])[0]
    assert brain.classify_route_change(old, new) == "ROUTE_VARIANT"
