"""Unit-Tests fuer FIDO2 / WebAuthn Passkeys (CBOR, ES256 Registrierung, Assertion & Replay-Schutz)."""

from __future__ import annotations

import hashlib
import json
import struct

import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

from backend.app.services import webauthn_service

pytestmark = pytest.mark.unit


def _encode_cbor_uint(major: int, val: int) -> bytes:
    if val < 24:
        return bytes([(major << 5) | val])
    if val < 256:
        return bytes([(major << 5) | 24, val])
    return bytes([(major << 5) | 25]) + struct.pack(">H", val)


def _encode_cose_p256(public_key: ec.EllipticCurvePublicKey) -> bytes:
    nums = public_key.public_numbers()
    x = nums.x.to_bytes(32, "big")
    y = nums.y.to_bytes(32, "big")
    # CBOR Map(5): {1: 2 (EC2), 3: -7 (ES256), -1: 1 (P-256), -2: x, -3: y}
    return b"".join(
        [
            bytes([(5 << 5) | 5]),
            _encode_cbor_uint(0, 1),
            _encode_cbor_uint(0, 2),
            _encode_cbor_uint(0, 3),
            _encode_cbor_uint(1, 6),  # -7
            _encode_cbor_uint(1, 0),  # -1
            _encode_cbor_uint(0, 1),
            _encode_cbor_uint(1, 1),  # -2
            _encode_cbor_uint(2, len(x)) + x,
            _encode_cbor_uint(1, 2),  # -3
            _encode_cbor_uint(2, len(y)) + y,
        ]
    )


def test_cbor_decode_and_ec2_cose_key_roundtrip():
    priv = ec.generate_private_key(ec.SECP256R1())
    cose_bytes = _encode_cose_p256(priv.public_key())
    decoded = webauthn_service.cbor_decode(cose_bytes)
    assert decoded[1] == 2
    assert decoded[3] == -7
    assert decoded[-1] == 1
    pub = webauthn_service.cose_key_to_public_key(decoded)
    assert pub.public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
    ) == priv.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)


def test_webauthn_register_login_and_replay_protection(tmp_path):
    store = tmp_path / "passkeys.json"
    rp_id = "printlab.local"
    origin = "https://printlab.local"
    priv = ec.generate_private_key(ec.SECP256R1())
    spki = priv.public_key().public_bytes(
        serialization.Encoding.DER,
        serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    cred_id = webauthn_service.b64url_encode(b"cred-p256-001")

    reg_opts = webauthn_service.create_registration_options(user_id=7, username="lukas", rp_id=rp_id, store_file=store)
    reg_client = webauthn_service.b64url_encode(
        json.dumps({"type": "webauthn.create", "challenge": reg_opts["challenge"], "origin": origin}).encode("utf-8")
    )
    saved = webauthn_service.verify_registration(
        user_id=7,
        credential_id=cred_id,
        client_data_json_b64=reg_client,
        public_key_spki_b64=webauthn_service.b64url_encode(spki),
        label="MacBook Touch ID",
        expected_origin=origin,
        store_file=store,
    )
    assert saved["label"] == "MacBook Touch ID"
    assert len(webauthn_service.list_user_passkeys(7, store_file=store)) == 1

    # Valid assertion (signCount = 1)
    auth_opts = webauthn_service.create_authentication_options(rp_id=rp_id, store_file=store)
    client_bytes = json.dumps({"type": "webauthn.get", "challenge": auth_opts["challenge"], "origin": origin}).encode(
        "utf-8"
    )
    client_b64 = webauthn_service.b64url_encode(client_bytes)
    auth_data = hashlib.sha256(rp_id.encode("utf-8")).digest() + b"\x01" + struct.pack(">I", 1)
    signature = priv.sign(auth_data + hashlib.sha256(client_bytes).digest(), ec.ECDSA(hashes.SHA256()))

    uid = webauthn_service.verify_authentication(
        credential_id=cred_id,
        authenticator_data_b64=webauthn_service.b64url_encode(auth_data),
        client_data_json_b64=client_b64,
        signature_b64=webauthn_service.b64url_encode(signature),
        expected_origin=origin,
        store_file=store,
    )
    assert uid == 7

    # Replay with stale signCount = 1 must be rejected
    auth_opts_2 = webauthn_service.create_authentication_options(rp_id=rp_id, store_file=store)
    client_bytes_2 = json.dumps(
        {"type": "webauthn.get", "challenge": auth_opts_2["challenge"], "origin": origin}
    ).encode("utf-8")
    sig_2 = priv.sign(auth_data + hashlib.sha256(client_bytes_2).digest(), ec.ECDSA(hashes.SHA256()))
    with pytest.raises(ValueError, match="replay"):
        webauthn_service.verify_authentication(
            credential_id=cred_id,
            authenticator_data_b64=webauthn_service.b64url_encode(auth_data),
            client_data_json_b64=webauthn_service.b64url_encode(client_bytes_2),
            signature_b64=webauthn_service.b64url_encode(sig_2),
            expected_origin=origin,
            store_file=store,
        )

    assert webauthn_service.delete_user_passkey(7, cred_id, store_file=store) is True
    assert webauthn_service.list_user_passkeys(7, store_file=store) == []
