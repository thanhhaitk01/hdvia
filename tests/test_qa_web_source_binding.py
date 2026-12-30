"""Synthetic signed QA packets only. No application, network or stored keys."""
import json

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from qa import reference_source_registry, selfqa_web_receipts as web
from release_integrity_signature import manifest, sign_manifest

SHA = "a" * 40
SOURCE = "https://whc.unesco.org/en/list/949"
OTHER = "https://whc.unesco.org/en/list/948"
BRIDGE = "https://example.invalid/bridge/"


@pytest.fixture
def packet(monkeypatch):
    monkeypatch.setattr(web, "catalog", lambda: ("original",))
    monkeypatch.setattr(web, "reference_catalog", lambda: [
        ("unesco-949", "My Son", ""), ("bridge", "Bridge", "")])
    monkeypatch.setitem(reference_source_registry.URLS, "bridge", BRIDGE)
    private = Ed25519PrivateKey.generate()

    def check(sources, case="unesco-949", state="ONLINE_VERIFIED", variant=None):
        question = {"unesco-949": "My Son", "bridge": "Bridge", "1": "original"}[case]
        row = dict(case_id=case, question_sha256=web.fingerprint(question), context_sha256=None,
                   variant_sha256=variant, observed_at="2026-12-26T05:00:00Z", latency_ms=25,
                   state=state, observation_sha256="b"*64, source_urls=sources, claim=None)
        raw = json.dumps(dict(version=1, web_sha=SHA, catalog_sha=web.CATALOG_SHA,
                              observations=[row])).encode()
        doc = manifest(SHA, {web.ARTIFACT: raw})
        return web.summarize(raw, doc, sign_manifest(doc, private),
                             trusted_key=private.public_key(), web_sha=SHA)
    return check


@pytest.mark.parametrize("url", [OTHER, SOURCE+"0", SOURCE+"?other=1",
                                 "https://example.invalid/list/949"])
def test_wrong_source_not_verified(packet, url):
    with pytest.raises(ValueError):
        packet([url])


def test_wrong_independent_reference(packet):
    with pytest.raises(ValueError):
        packet([SOURCE], case="bridge")


def test_wrong_variant_source(packet):
    with pytest.raises(ValueError):
        packet([OTHER], variant="c"*64)


@pytest.mark.parametrize("url", [SOURCE, SOURCE+"/"])
def test_matching_source(packet, url):
    result = packet([OTHER, url])
    assert result["references"]["ONLINE_VERIFIED"] == 1
    assert not result["deployment_authorized"] and result["formal_acceptance"] == "LOCKED"


def test_preserve_channels(packet):
    assert packet([BRIDGE], case="bridge")["references"]["ONLINE_VERIFIED"] == 1
    assert packet([], state="ONLINE_ANSWER_ONLY")["references"]["ONLINE_ANSWER_ONLY"] == 1
    assert packet([OTHER], state="RECHECK_FAILED")["references"]["RECHECK_FAILED"] == 1
    assert packet([OTHER], case="1")["originals"]["ONLINE_VERIFIED"] == 1
    assert packet([SOURCE], variant="c"*64)["references"] == {"PENDING": 2}


def test_pinned_source_registry_matches_the_content_grader():
    from qa.release_reference_cases import CASES
    from self_qa_loop import UNESCO_INSCRIPTION_CASES

    expected = {key: values[2] for key, values in UNESCO_INSCRIPTION_CASES.items()}
    expected.update({key: case.source for key, case in CASES.items() if case.source})
    assert expected["cat-ba-location"] == "https://cathai.haiphong.gov.vn/di-tich-lich-su-van-hoa/quan-dao-cat-ba-312495"
    assert len(expected) == 8 and reference_source_registry.URLS == expected
    assert all(url in reference_source_registry.allowed_urls(key) for key, url in expected.items())
