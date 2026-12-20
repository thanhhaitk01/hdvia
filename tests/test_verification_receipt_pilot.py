from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from knowledge_integrity import record_bytes
from verification_receipt_pilot import candidate,inspect

def test_synthetic_receipt_lifecycle():
    key=Ed25519PrivateKey.generate()
    row=candidate("qa:guide","qa:issuer","qa:serial",100,200)
    signature=key.sign(record_bytes(row))
    args={"trusted_key":key.public_key(),"expected_subject":"qa:guide",
          "expected_issuer":"qa:issuer","now":150,"revoked":frozenset()}
    assert inspect(row,signature,**args)=="VALID_SYNTHETIC_RECEIPT_ONLY"
    for changed in ({"now":200},{"now":99},{"revoked":frozenset({"qa:serial"})},
                    {"expected_subject":"qa:other"},{"expected_issuer":"qa:other"},
                    {"trusted_key":Ed25519PrivateKey.generate().public_key()}):
        assert inspect(row,signature,**{**args,**changed})=="HOLD"
    assert inspect({**row,"role_grant":True},signature,**args)=="HOLD"
    assert inspect({**row,"expires":300},signature,**args)=="HOLD"

def test_receipt_refuses_non_fixture_identity():
    import pytest
    with pytest.raises(ValueError):
        candidate("real-account","qa:issuer","qa:serial",100,200)
