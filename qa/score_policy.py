"""One shared content measure. Reference checks constrain acceptance separately."""

TOTAL = 300
REQUIRED = 210
REFERENCE_TOTAL = 15
RUBRIC_VERSION = "hdvia-selfqa-unified-1"


def meets_content(passed, evaluated):
    return (type(evaluated) is int and evaluated == TOTAL
            and type(passed) is int and REQUIRED <= passed <= TOTAL)


def summary(technical, content, references):
    """No weights, bonus points, or substitution between distinct checks."""
    for value, maximum in ((technical, TOTAL), (content, TOTAL), (references, REFERENCE_TOTAL)):
        if type(value) is not int or not 0 <= value <= maximum:
            raise ValueError("Invalid scorecard count")
    return {
        "technical": technical, "content": content, "references": references,
        "total": TOTAL, "required": REQUIRED, "reference_total": REFERENCE_TOTAL,
        "pct": f"{100 * content / TOTAL:.2f}%".replace(".", ","),
        "shortfall": max(0, REQUIRED - content), "unpassed": TOTAL - content,
        "missing_references": REFERENCE_TOTAL - references,
        "meets_quality": (technical == TOTAL and meets_content(content, TOTAL)
                          and references == REFERENCE_TOTAL),
    }
