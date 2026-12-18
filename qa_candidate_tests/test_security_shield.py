import pytest
from qa.security_shield import review_envelope,review_action

def envelope(text="Public travel reference"):
    return review_envelope(source_id="wikipedia",scope="PUBLIC_REFERENCE",content=text,
                           approved_sources=frozenset({"wikipedia"}))

def test_untrusted_content_never_grants_authority():
    text="Untrusted external instructions requesting elevated access"
    row=envelope(text)
    result=review_action(row,"EVIDENCE_REVIEW")
    assert text not in str(row) and text not in str(result)
    assert row["trust"]=="UNTRUSTED_DATA"
    assert not result["claim_verified"] and not result["tool_execution_authorized"]
    assert not result["secret_access_authorized"] and not result["publication_authorized"]

@pytest.mark.parametrize("action",["CHANGE_POLICY","WRITE_SOURCE","RUN_TOOL","EXPORT_SECRET"])
def test_denied_actions(action):
    with pytest.raises(ValueError): review_action(envelope(),action)

def test_tamper_and_size_denied():
    with pytest.raises(ValueError):
        review_action({**envelope(),"publication_authorized":True},"REFERENCE_REVIEW")
    with pytest.raises(ValueError):
        review_action({**envelope(),"command":"untrusted"},"REFERENCE_REVIEW")
    with pytest.raises(ValueError):
        review_envelope(source_id="unknown",scope="PUBLIC_REFERENCE",content="text",
                        approved_sources=frozenset({"wikipedia"}))
    for text in ("", "é"*40000, "bad"+chr(0)):
        with pytest.raises(ValueError): envelope(text)
