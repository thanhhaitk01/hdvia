"""OpenTelemetry SDK pilot: real offline knowledge operations, no export backend."""
import json
import os
from pathlib import Path

def run():
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import SimpleSpanProcessor
    from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
    from opentelemetry.sdk.resources import Resource
    from knowledge_claims import read_packaged_ledger
    from knowledge_integrity import merkle_root
    from knowledge_layer import exact_place_claims
    exporter=InMemorySpanExporter()
    # No global provider, auto-instrumentation, HTTP exporter, or env resource attributes.
    provider=TracerProvider(resource=Resource({"service.name":"hdvia-isolated-qa"}))
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    tracer=provider.get_tracer("hdvia.qa")
    try:
        with tracer.start_as_current_span("knowledge.qa"):
            with tracer.start_as_current_span("ledger.read"):
                rows=read_packaged_ledger("data/warehouse/validated_knowledge.jsonl")
            with tracer.start_as_current_span("ledger.integrity"):
                root=merkle_root(rows)
                if len(root)!=64:
                    raise RuntimeError("Invalid root")
            with tracer.start_as_current_span("knowledge.retrieval"):
                facts=exact_place_claims(["Hội An"])
                if not facts:
                    raise RuntimeError("No packaged claims retrieved")
            with tracer.start_as_current_span("authority.metadata_review"):
                from official_authority_review import review_task
                authority=review_task({"entity_id":"adm:46","domain":"CULTURE"})
                if not authority["accepted_metadata_count"] or not authority.get("integrity"):
                    raise RuntimeError("Official metadata handoff unavailable")
        spans=exporter.get_finished_spans()
        parent=next(s for s in spans if s.name=="knowledge.qa")
        children=[s for s in spans if s.name!="knowledge.qa"]
        if (len(children)!=4 or any(s.parent.span_id!=parent.context.span_id or
                s.context.trace_id!=parent.context.trace_id for s in children)):
            raise RuntimeError("Trace correlation failed")
        return {"scope":"OFFLINE_OPENTELEMETRY_SDK_PILOT",
                "spans":[{"name":s.name,"duration_ms":(s.end_time-s.start_time)/1e6}
                         for s in spans],
                "trace_correlated":True,"official_metadata_count":authority["accepted_metadata_count"],
                "export_backend":"NONE_IN_MEMORY_ONLY",
                "user_data_exported":False,"external_calls":0,
                "publication_authorized":False}
    finally:
        provider.shutdown()

def main():
    report={**run(),"target_sha":os.environ["GITHUB_SHA"]}
    root=Path("performance-evidence")
    root.mkdir(parents=True,exist_ok=True)
    (root/"otel-pilot.json").write_text(json.dumps(report,sort_keys=True,indent=2)+"\n",encoding="utf-8")
    print("OTEL_PILOT "+json.dumps(report,sort_keys=True))

if __name__=="__main__":
    main()
