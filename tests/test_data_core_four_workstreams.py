import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from data_core import seed, graph_integrity_report, LearningPipeline, resolve_context
from data_core_bridge import DataCoreBridge
from copilot import CopilotEngine


def test_four_workstreams_core_graph_is_integrity_checked(synthetic_linked_graph):
    report=graph_integrity_report(seed())
    assert report["ok"] is True
    assert report["counts"]["administrative"]==34
    assert report["counts"]["destinations"]>=10
    assert report["counts"]["knowledge"]>=10
    assert report["counts"]["experiences"]>=10
    assert report["counts"]["market"]>=10
    assert len([r for r in seed()["market"] if r.get("status")=="ACTIVE" and r.get("demand_signal")!="DEMO_SEED"])>=10


def test_journey_bridge_uses_all_linked_domains_and_runtime_weather(synthetic_linked_graph):
    class C:
        def execute(self,q,params):
            import json
            rows=[{"payload_json":json.dumps(x)} for x in seed().get(params[0],[])]
            class R:
                def fetchall(self): return rows
            return R()
        def close(self): pass
    bridge=DataCoreBridge(lambda:C())
    result=bridge.enrich_journey({
        "places":[{"name":"Đà Nẵng"},{"name":"Hội An"},{"name":"Huế"}],
        "weather":{"Đà Nẵng":[{"date":"2026-11-24","code":0}],"Hội An":[{"date":"2026-11-24","code":61}],"Huế":[{"date":"2026-11-24","code":63}]},
        "risk_map":{"Đà Nẵng":{"level":"LOW"},"Hội An":{"level":"MEDIUM"},"Huế":{"level":"HIGH"}}
    })
    counts=result["data_core"]["counts"]
    assert set(result["data_core"]["destination_ids"])=={"dst:da-nang","dst:hoi-an","dst:hue"}
    assert counts["administrative"]>=2 and counts["knowledge"]>=3 and counts["experiences"]>=3 and counts["market"]>=3
    assert counts["weather_risk"]>=6
    assert any(x.get("forecast_type")=="LIVE_JOURNEY" for x in result["data_context"]["weather_risk"])


def test_acquisition_pipeline_stays_candidate_until_review():
    p=LearningPipeline()
    item=p.ingest(kind="knowledge",payload={"title":"Nguồn mới","place":"Huế","content":"Nội dung đủ dài để kiểm tra provenance và quy trình candidate của HDVIA.","source":"https://example.gov.vn/a"},source="https://example.gov.vn/a",source_type="OFFICIAL_GOVERNMENT")
    assert item["status"]=="CANDIDATE"
    checked=p.validate(item)
    assert checked["status"]=="VALIDATED"
    assert p.review(checked,approved=False,reviewer="admin@example")["status"]=="REJECTED"
    checked=p.validate(item)
    assert p.review(checked,approved=True,reviewer="admin@example")["status"]=="PUBLISHED"


def test_copilot_reads_context_instead_of_only_returning_generic_text(synthetic_linked_graph):
    graph=seed()
    assert len(graph["destinations"])>=10
    context=resolve_context(graph,journey_id="jny:da-nang-hoi-an-hue-4d")
    result=CopilotEngine().compose(user={"role":"GUIDE"},journey={"title":"Đà Nẵng Hội An Huế"},question="Tôi cần chuẩn bị gì?",data_context=context)
    assert result["context"]["data_core_linked"] is True
    assert result["context"]["data_core_counts"]["destinations"]==3
    assert "Đà Nẵng" in result["answer"]
    assert "Hội An" in result["answer"]
    assert "Huế" in result["answer"]
    assert result["context"]["destination_names"] == ["Đà Nẵng", "Hội An", "Huế"]
    assert any("thời tiết" in item.lower() for item in result["recommendations"])
    assert result["recommendations"]


def test_product_fit_is_not_measured_market_demand(synthetic_linked_graph):
    graph=seed()
    rows=[r for r in graph["market"] if r.get("segment")=="PRODUCT_FIT"]
    assert len(rows)>=10
    assert all(r["demand_signal"]=="NOT_MEASURED" and r["confidence"]=="REFERENCE_ONLY" for r in rows)
    assert all(r["status"]!="ACTIVE" for r in graph["market"] if r.get("demand_signal")=="DEMO_SEED")
    assert all(r.get("experience_kind")=="PLANNING_GUIDANCE_NOT_FIELD_REPORT" for r in graph["experiences"] if r.get("confidence")=="RULE_BASED")
