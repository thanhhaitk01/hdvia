"""Operator-only marketing tools. No import-time jobs or guest access."""
from functools import partial
from agent import ToolRegistry

ROLES = dict(enumerate((
    "market", "planner", "seo", "copy", "video", "visual",
    "community", "measurement", "policy", "social",
), 11))
PAGE_ID = "1616406891547198"
PAGE_URL = "https://www.facebook.com/HDVIA.VN/"


def tool(number):
    return "marketing." + ROLES[number]


def register(analyze, social):
    """Bind trusted local functions in a separate registry, never the tour registry."""
    registry = ToolRegistry()
    for number, role in ROLES.items():
        handler = social if number == 20 else partial(analyze, role)
        registry.register(tool(number), handler)
    return registry


def dispatch(registry, number, data, *, allowed):
    if type(number) is not int or number not in ROLES or type(data) is not dict:
        raise ValueError("invalid marketing request")
    if type(data.get("spend_vnd", 0)) is not int or data.get("spend_vnd", 0):
        raise ValueError("organic only")
    result = registry.execute(tool(number), allowed=allowed, data=data)
    return {**result, "number": number, "decision": "HOLD", "spend_vnd": 0,
            "publication_authorized": False, "execution_authorized": False}


def facebook_draft(registry, brief, *, allowed, rights="unknown"):
    """Review the exact text from 14 before handing a draft to 20."""
    copy = dispatch(registry, 14, brief, allowed=allowed)
    text = copy["report"]["drafts"]["facebook_group"]["text"]
    review = dispatch(registry, 19, dict(draft=text, rights=rights, spend_vnd=0),
                      allowed=allowed)
    draft = dispatch(registry, 20, dict(text=text, rights=rights), allowed=allowed)
    return {"copy": copy, "review": review, "draft": draft}


def page_input(registry, page_id, kind, data, *, allowed):
    """Accept only de-identified feedback or aggregate metrics for this Page."""
    if page_id != PAGE_ID:
        raise ValueError("wrong page")
    if kind == "feedback" and data.get("anonymized") is True:
        number = 17
    elif kind == "metrics":
        number = 18
    else:
        raise ValueError("unsupported or identifiable input")
    return dispatch(registry, number, data, allowed=allowed)
