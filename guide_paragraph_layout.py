"""Group adjacent verified evidence lines into readable paragraphs."""
POLICY = "VIVID_PARAGRAPH_GROUPS_V1"

def pack_layout(lines, report):
    if report.get("style") != "VIVID" or report.get("format") not in {"SPOKEN", "ARTICLE"}:
        return lines, report
    traces = report.get("rendered_claims", [])
    if len(traces) < 2:
        return lines, report
    limit = 85 if report["format"] == "SPOKEN" else 120
    removed = set()
    count = 1
    total = len(lines[traces[0]["answer_line_index"]].split())
    for left, right in zip(traces, traces[1:]):
        i, j = left["answer_line_index"], right["answer_line_index"]
        words = len(lines[j].split())
        same = (left.get("entity_id") and left["entity_id"] == right.get("entity_id")
                and left.get("content_class") != "FOLKLORE" and right.get("content_class") != "FOLKLORE"
                and (left.get("facet") == right.get("facet")
                     or (right.get("composition_operation") == "VIVID_REVIEWED_CAUSE_CHAIN"
                         and right.get("causal_chain_from") == left.get("value_sha256"))))
        if (same and j == i + 2 and lines[i+1] == "" and count < 3 and total + words <= limit
                and not right.get("vivid_context_bridge") and not right.get("interpretive_cue")):
            removed.add(i+1)
            count += 1
            total += words
        else:
            count, total = 1, words
    if not removed:
        return lines, report
    mapping, packed = {}, []
    for i, line in enumerate(lines):
        if i not in removed:
            mapping[i] = len(packed)
            packed.append(line)
    out = dict(report)
    for key in ("rendered_claims", "source_reference_trace"):
        out[key] = [{**t, "answer_line_index": mapping[t["answer_line_index"]]}
                    for t in report.get(key, [])]
    out["paragraph_layout"] = {"policy": POLICY, "joined_boundaries": len(removed),
                                "evidence_blocks": len(traces)-len(removed)}
    return packed, out

def unpack_layout(answer, report):
    """Invert actual soft breaks, then verify the full layout reproducibly."""
    layout = report.get("paragraph_layout")
    if layout is None:
        return answer, report, True
    if not isinstance(layout, dict) or layout.get("policy") != POLICY:
        raise ValueError("invalid layout")
    lines = answer.splitlines()
    traces = report.get("rendered_claims")
    if not isinstance(traces, list) or any(not isinstance(t, dict) for t in traces):
        raise ValueError("invalid traces")
    indices = [t.get("answer_line_index") for t in traces]
    if (any(type(i) is not int or not 2 <= i < len(lines) or not lines[i] for i in indices)
            or indices != sorted(set(indices))):
        raise ValueError("invalid indices")
    restore = {j for i,j in zip(indices, indices[1:]) if j == i+1}
    if not restore or len(restore) != layout.get("joined_boundaries"):
        raise ValueError("invalid boundaries")
    original, mapping = [], {}
    for i, line in enumerate(lines):
        if i in restore:
            original.append("")
        mapping[i] = len(original)
        original.append(line)
    out = dict(report)
    out.pop("paragraph_layout")
    for key in ("rendered_claims", "source_reference_trace"):
        rows = report.get(key, [])
        if not isinstance(rows, list) or any(not isinstance(t, dict)
                or type(t.get("answer_line_index")) is not int
                or t["answer_line_index"] not in mapping for t in rows):
            raise ValueError("invalid references")
        out[key] = [{**t, "answer_line_index": mapping[t["answer_line_index"]]} for t in rows]
    packed, check = pack_layout(original, out)
    return "\n".join(original), out, packed == lines and check == report
