"""Relation identity fixtures only. They assert no real-world proximity."""
import pytest
from answer_recovery import select_nearby_relation
from knowledge_recognition import recognize
from selfqa_catalog import catalog
from selfqa_feedback_loop import offline
from test_reviewed_answer_scopes import answer_frozen, claim

PAIRS = [
  [
    15,
    "Đà Nẵng",
    "dst:da-nang",
    "Ngũ Hành Sơn",
    "rec:08d30c528b4011021a05"
  ],
  [
    53,
    "Hội An",
    "dst:hoi-an",
    "Làng gốm Thanh Hà",
    "rec:5e3ba532e22815136b0f"
  ],
  [
    91,
    "Huế",
    "dst:hue",
    "Cầu ngói Thanh Toàn",
    "poi:thanh-toan-covered-bridge"
  ],
  [
    129,
    "Hà Nội",
    "dst:ha-noi",
    "Làng gốm Bát Tràng",
    "poi:bat-trang-pottery-village"
  ],
  [
    167,
    "Hạ Long",
    "dst:ha-long",
    "Đảo Tuần Châu",
    "poi:tuan-chau-island"
  ],
  [
    204,
    "Đà Lạt",
    "dst:da-lat",
    "Hồ Tuyền Lâm",
    "poi:tuyen-lam-lake"
  ],
  [
    241,
    "Thành phố Hồ Chí Minh",
    "adm:79",
    "Địa đạo Củ Chi",
    "poi:local:cu-chi"
  ],
  [
    278,
    "Quảng Ngãi",
    "rec:447e8be38c9a259a1644",
    "Núi Thiên Ấn",
    "poi:thien-an-mountain-quang-ngai"
  ]
]


@pytest.fixture(params=PAIRS, ids=[f"request-{r[0]}" for r in PAIRS])
def example(request):
    number, place, eid, other, rid = request.param
    q = catalog()[number - 1]
    with offline():
        anchor, = recognize(q)["entities"]
        target, = recognize(other)["entities"]
        assert (anchor["name"], anchor["entity_id"]) == (place, eid)
        assert (target["name"], target["entity_id"]) == (other, rid)
        assert eid != rid and target["is_geographic"]
        item = claim("mock:pair", eid, place, "topic:01", "GEOGRAPHY",
                     f"Trong mô phỏng, {other} nằm gần {place}.")
        item.update(claim_scope="NEARBY_POI_RELATION", as_of="2025-01-17",
                    related_entity_id=rid, related_entity_name=other)
        item["provenance"][0]["related_entity_id"] = rid
        yield q, anchor, item


def test_dated_pair_retains_ids_and_source(example):
    q, anchor, item = example
    result = select_nearby_relation(q, anchor, lambda: [item])
    evidence, = result["knowledge_evidence"]
    assert evidence["entity_id"] == item["entity_id"]
    assert evidence["related_entity_id"] == item["related_entity_id"]
    assert evidence["as_of"] == item["as_of"]
    assert evidence["fact"] == item["value"]
    assert evidence["source_urls"] == item["sources"]


@pytest.mark.parametrize("mutation", [
    {"as_of": "2999-01-01"}, {"as_of": None}, {"as_of": "2025-02-31"},
    {"related_entity_id": "not:a:match"}, {"entity_id": "not:the:anchor"},
    {"status": "REVOKED"}, {"publication_authorized": False}, {"sources":[]},
    {"claim_scope":"OVERVIEW"}, {"revision": True},
])
def test_incomplete_pair_cannot_become_a_recommendation(example, mutation):
    q, anchor, item = example
    assert select_nearby_relation(q, anchor, lambda: [dict(item, **mutation)]) is None


def test_never_infer_directions_or_choose_between_two_claims(example):
    q, anchor, item = example
    clone = dict(item, knowledge_id="mock:other")
    assert select_nearby_relation(q, anchor, lambda: [item, clone]) is None
    assert select_nearby_relation(q+" Khoảng cách đường bộ?", anchor, lambda: [item]) is None
    assert select_nearby_relation(q+" Năm 2024?", anchor, lambda: [item]) is None


@pytest.mark.parametrize("text", [
    "{point} không nằm gần {anchor}.", "Chưa thể xác nhận {point} lân cận {anchor}.",
    "{point} có gần {anchor} không?", "{point} ở gần {anchor} là thông tin sai.",
])
def test_negative_or_uncertain_relationship_is_never_asserted(example, text):
    q, anchor, item = example
    item["value"] = text.format(point=item["related_entity_name"], anchor=item["entity"])
    assert select_nearby_relation(q, anchor, lambda: [item]) is None


@pytest.mark.parametrize("text", [
    "{point} KHÔNG nằm gần {anchor}", "{point} khong nam gan {anchor}",
    "Không có bằng chứng cho thấy {point} ở gần {anchor}.",
    "Có lẽ {point} thuộc vùng lân cận {anchor}.",
    "Thông tin {point} gần {anchor} đã bị bác bỏ.",
    "{point} nằm cách xa {anchor}.", "Cần xác minh lại vị trí {point} so với {anchor}.",
])
def test_other_reasons_not_to_assert_proximity(example, text):
    q, anchor, item = example
    disputed = dict(item, value=text.format(point=item["related_entity_name"], anchor=item["entity"]))
    assert select_nearby_relation(q, anchor, lambda: [disputed]) is None
    assert select_nearby_relation(q, anchor, lambda: [disputed, item]) is None


def test_nearby_requires_relation_provenance(example):
    q, anchor, item = example
    source = item["provenance"][0]
    generic = dict(item, provenance=[{k:v for k,v in source.items() if k != "related_entity_id"}])
    other = dict(item, provenance=[dict(source, related_entity_id="other:place")])
    for invalid in generic, other:
        assert select_nearby_relation(q, anchor, lambda: [invalid]) is None


def test_nearby_keeps_valid_nouns():
    from answer_recovery import _nearby_relation_disputed
    assert not _nearby_relation_disputed(
        "Động Huyền Không nằm trong không gian Ngũ Hành Sơn.",
        "Ngũ Hành Sơn", "Động Huyền Không")
    assert not _nearby_relation_disputed(
        "Tài liệu nêu một ngôi chùa gần Sài Gòn trên chặng tham quan.",
        "Thành phố Hồ Chí Minh", "Địa đạo Củ Chi")


@pytest.mark.parametrize("statement", [
    "{a} ở gần {b}.",
    "Theo hồ sơ, {b} nằm trong vùng lân cận của {a}.",
    "{b} là một địa điểm gần {a}.",
    "{b} nằm ngay gần {a}!",
])
def test_explicit_proximity_retains_only_a_dated_reference(example, answer_frozen, statement):
    import unicodedata
    question, anchor, row = example
    text = statement.format(a=row["entity"], b=row["related_entity_name"])
    row["value"] = unicodedata.normalize("NFD", text.upper())
    result = select_nearby_relation(question, anchor, lambda: [row])
    assert result["knowledge_evidence"][0]["source_urls"] == row["sources"]
    final = answer_frozen(question, [row])
    assert final["data_status"] == "REFERENCE"
    assert final["knowledge_evidence"][0]["related_entity_id"] == row["related_entity_id"]


@pytest.mark.parametrize("statement", [
    "{b} ở xa hẳn về phía bắc của {a}.",
    "Vị trí của {b} gần {a} vẫn đang chờ đối chiếu.",
    "{b} nằm bên ngoài khu vực lân cận {a}.",
    "{b} là một địa điểm có giá trị về lịch sử.",
    "{b} nằm gần {a}. Nhận định này sau đó đã được thu hồi.",
    "Bản thảo ghi lại giả thuyết rằng {b} nằm gần {a}.",
    "{b} gần bến xe. Công viên Mẫu ở gần {a}.",
    "{b} nằm gần bến xe của {a}.",
    "{b} và {a} có tên trên cùng một bản đồ.",
    "Đường đi từ {b} tới {a} dài hai mươi ki-lô-mét.",
    "Đường {b} nằm gần {a}.",
    "{b} nằm gần {a} Đông.",
    "Gần đây, {b} và {a} đón nhiều du khách.",
    "{b} nằm gần {a} nếu đi theo cung đường mới.",
])
def test_exact_pair_must_be_affirmed_before_it_can_be_used(example, answer_frozen, statement):
    question, anchor, row = example
    text = statement.format(a=row["entity"], b=row["related_entity_name"])
    disputed = dict(row, value=text)
    assert select_nearby_relation(question, anchor, lambda: [disputed]) is None
    final = answer_frozen(question, [disputed])
    assert final["data_status"] == "UNKNOWN"
    assert not final["knowledge_evidence"] and not final["sources"]
    assert text not in final["answer"]
