"""WebAuthn / FIDO2 Passkey Service (Zero-Dependency auf Cryptography-Basis).

Unterstuetzt:
- RFC-8949 CBOR-Dekodierung fuer COSE-Schluessel (ES256 / RS256) & attestationObject
- Registrierung ueber navigator.credentials.create() (SPKI oder attestationObject)
- Assertion-Pruefung mit Challenge-TTL, rpIdHash, UP-Flag & SignCount-Replay-Schutz
- Atomare JSON-Persistenz im Datenverzeichnis (settings.base_dir)
"""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import os
import secrets
import struct
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, padding, rsa

from backend.app.core.config import settings

logger = logging.getLogger(__name__)

_CHALLENGE_TTL_SECONDS = 300.0
_LOCK = threading.RLock()
_CHALLENGES: dict[str, dict[str, Any]] = {}


def b64url_encode(raw: bytes) -> str:
    """Base64url ohne '=' Padding kodieren."""
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def b64url_decode(val: str) -> bytes:
    """Base64url mit optional fehlendem Padding dekodieren."""
    padded = val + "=" * (-len(val) % 4)
    return base64.urlsafe_b64decode(padded.encode("ascii"))


def _read_cbor_uint(data: bytes, offset: int, add_info: int) -> tuple[int, int]:
    if add_info < 24:
        return add_info, offset
    if add_info == 24:
        return data[offset], offset + 1
    if add_info == 25:
        return struct.unpack_from(">H", data, offset)[0], offset + 2
    if add_info == 26:
        return struct.unpack_from(">I", data, offset)[0], offset + 4
    if add_info == 27:
        return struct.unpack_from(">Q", data, offset)[0], offset + 8
    raise ValueError(f"Unsupported CBOR additional info: {add_info}")


def _decode_cbor_item(data: bytes, offset: int = 0) -> tuple[Any, int]:
    if offset >= len(data):
        raise ValueError("Unexpected end of CBOR input")
    initial = data[offset]
    offset += 1
    major = initial >> 5
    add_info = initial & 0x1F

    if major == 0:
        return _read_cbor_uint(data, offset, add_info)
    if major == 1:
        val, offset = _read_cbor_uint(data, offset, add_info)
        return -1 - val, offset
    if major == 2:
        length, offset = _read_cbor_uint(data, offset, add_info)
        end = offset + length
        if end > len(data):
            raise ValueError("Truncated CBOR byte string")
        return data[offset:end], end
    if major == 3:
        length, offset = _read_cbor_uint(data, offset, add_info)
        end = offset + length
        if end > len(data):
            raise ValueError("Truncated CBOR text string")
        return data[offset:end].decode("utf-8"), end
    if major == 4:
        count, offset = _read_cbor_uint(data, offset, add_info)
        arr = []
        for _ in range(count):
            item, offset = _decode_cbor_item(data, offset)
            arr.append(item)
        return arr, offset
    if major == 5:
        count, offset = _read_cbor_uint(data, offset, add_info)
        mapping: dict[Any, Any] = {}
        for _ in range(count):
            k, offset = _decode_cbor_item(data, offset)
            v, offset = _decode_cbor_item(data, offset)
            mapping[k] = v
        return mapping, offset
    if major == 7:
        if add_info == 20:
            return False, offset
        if add_info == 21:
            return True, offset
        if add_info in (22, 23):
            return None, offset
    raise ValueError(f"Unsupported CBOR major type: {major}")


def cbor_decode(data: bytes) -> Any:
    """Dekodiert ein einzelnes CBOR-Objekt nach RFC 8949."""
    val, _ = _decode_cbor_item(data, 0)
    return val


def cose_key_to_public_key(cose: dict[Any, Any]):
    """Wandelt eine COSE-Key-Map (ES256 / RS256) in ein Cryptography-PublicKey-Objekt um."""
    kty = cose.get(1)
    if kty == 2:  # EC2
        crv = cose.get(-1)
        x = cose.get(-2)
        y = cose.get(-3)
        if crv != 1 or not isinstance(x, bytes) or not isinstance(y, bytes):
            raise ValueError("Only P-256 (crv=1) EC2 COSE keys are supported")
        numbers = ec.EllipticCurvePublicNumbers(
            int.from_bytes(x, "big"),
            int.from_bytes(y, "big"),
            ec.SECP256R1(),
        )
        return numbers.public_key()
    if kty == 3:  # RSA
        n = cose.get(-1)
        e = cose.get(-2)
        if not isinstance(n, bytes) or not isinstance(e, bytes):
            raise ValueError("Invalid RSA COSE key parameters")
        numbers = rsa.RSAPublicNumbers(int.from_bytes(e, "big"), int.from_bytes(n, "big"))
        return numbers.public_key()
    raise ValueError(f"Unsupported COSE kty: {kty}")


def _extract_public_key_pem(spki_b64: str | None, attestation_object_b64: str | None) -> tuple[str, int]:
    """Extrahiert PEM Public Key und initialen SignCount aus SPKI oder attestationObject."""
    sign_count = 0
    pub_key = None

    if attestation_object_b64:
        att = cbor_decode(b64url_decode(attestation_object_b64))
        auth_data: bytes = att["authData"]
        if len(auth_data) < 55:
            raise ValueError("authData too short for attestedCredentialData")
        sign_count = struct.unpack_from(">I", auth_data, 33)[0]
        flags = auth_data[32]
        if flags & 0x40:  # AT flag
            cred_id_len = struct.unpack_from(">H", auth_data, 53)[0]
            cose_start = 55 + cred_id_len
            cose_map, _ = _decode_cbor_item(auth_data, cose_start)
            pub_key = cose_key_to_public_key(cose_map)

    if pub_key is None and spki_b64:
        pub_key = serialization.load_der_public_key(b64url_decode(spki_b64))

    if pub_key is None:
        raise ValueError("Missing public_key_spki or attestation_object")

    pem = pub_key.public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    ).decode("ascii")
    return pem, sign_count


def _store_path(store_file: Path | None = None) -> Path:
    if store_file is not None:
        return store_file
    return Path(settings.base_dir) / "webauthn_credentials.json"


def _load_credentials(store_file: Path | None = None) -> list[dict[str, Any]]:
    path = _store_path(store_file)
    if not path.is_file():
        return []
    raw = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(raw, list):
        return raw
    return []


def _save_credentials(records: list[dict[str, Any]], store_file: Path | None = None) -> None:
    path = _store_path(store_file)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(".json.tmp")
    tmp_path.write_text(json.dumps(records, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp_path, path)


def _prune_expired_challenges() -> None:
    now = time.monotonic()
    expired = [k for k, v in _CHALLENGES.items() if v["expires_at"] <= now]
    for k in expired:
        _CHALLENGES.pop(k, None)


def list_user_passkeys(user_id: int, store_file: Path | None = None) -> list[dict[str, Any]]:
    """Listet Passkeys eines Benutzers (ohne oeffentlichen Roh-PEM-Dump)."""
    with _LOCK:
        creds = _load_credentials(store_file)
        return [
            {
                "credential_id": c["credential_id"],
                "label": c.get("label") or "Passkey",
                "sign_count": c.get("sign_count", 0),
                "transports": c.get("transports") or [],
                "created_at": c.get("created_at"),
                "last_used_at": c.get("last_used_at"),
            }
            for c in creds
            if int(c.get("user_id", -1)) == int(user_id)
        ]


def delete_user_passkey(user_id: int, credential_id: str, store_file: Path | None = None) -> bool:
    """Entfernt einen eigenen Passkey des Benutzers."""
    with _LOCK:
        creds = _load_credentials(store_file)
        remaining = [
            c
            for c in creds
            if not (int(c.get("user_id", -1)) == int(user_id) and c.get("credential_id") == credential_id)
        ]
        if len(remaining) == len(creds):
            return False
        _save_credentials(remaining, store_file)
        return True


def create_registration_options(
    user_id: int,
    username: str,
    rp_id: str,
    rp_name: str = "PrintLab",
    store_file: Path | None = None,
) -> dict[str, Any]:
    """Erstellt WebAuthn Creation-Options und merkt die Challenge (TTL 5 Min)."""
    challenge = b64url_encode(secrets.token_bytes(32))
    with _LOCK:
        _prune_expired_challenges()
        _CHALLENGES[challenge] = {
            "kind": "register",
            "user_id": int(user_id),
            "rp_id": rp_id,
            "expires_at": time.monotonic() + _CHALLENGE_TTL_SECONDS,
        }
        existing = [
            {"type": "public-key", "id": c["credential_id"], "transports": c.get("transports") or ["internal"]}
            for c in _load_credentials(store_file)
            if int(c.get("user_id", -1)) == int(user_id)
        ]

    return {
        "rp": {"id": rp_id, "name": rp_name},
        "user": {
            "id": b64url_encode(str(user_id).encode("utf-8")),
            "name": username,
            "displayName": username,
        },
        "challenge": challenge,
        "pubKeyCredParams": [
            {"type": "public-key", "alg": -7},  # ES256 (P-256)
            {"type": "public-key", "alg": -257},  # RS256
        ],
        "timeout": 60000,
        "attestation": "none",
        "excludeCredentials": existing,
        "authenticatorSelection": {
            "residentKey": "preferred",
            "userVerification": "required",
        },
    }


def _consume_challenge(
    client_data_json_b64: str, expected_kind: str, expected_type: str, expected_origin: str | None
) -> dict[str, Any]:
    client_raw = b64url_decode(client_data_json_b64)
    client_data = json.loads(client_raw.decode("utf-8"))
    if client_data.get("type") != expected_type:
        raise ValueError(f"Unexpected WebAuthn ceremony type: {client_data.get('type')}")

    challenge = str(client_data.get("challenge") or "")
    with _LOCK:
        _prune_expired_challenges()
        entry = _CHALLENGES.pop(challenge, None)

    if not entry or entry.get("kind") != expected_kind:
        raise ValueError("Invalid or expired WebAuthn challenge")

    if not expected_origin:
        raise ValueError("WebAuthn origin could not be determined")
    if client_data.get("origin") != expected_origin:
        raise ValueError(f"Origin mismatch: expected {expected_origin}, got {client_data.get('origin')}")

    return entry


def verify_registration(
    user_id: int,
    credential_id: str,
    client_data_json_b64: str,
    attestation_object_b64: str | None = None,
    public_key_spki_b64: str | None = None,
    label: str = "Passkey",
    transports: list[str] | None = None,
    expected_origin: str | None = None,
    store_file: Path | None = None,
) -> dict[str, Any]:
    """Prueft Registrierungs-Ceremony und speichert Credential atomar."""
    entry = _consume_challenge(client_data_json_b64, "register", "webauthn.create", expected_origin)
    if int(entry.get("user_id", -1)) != int(user_id):
        raise ValueError("WebAuthn challenge was issued for another user")
    public_key_pem, sign_count = _extract_public_key_pem(public_key_spki_b64, attestation_object_b64)

    now_iso = datetime.now(timezone.utc).isoformat()
    record = {
        "credential_id": credential_id,
        "user_id": int(user_id),
        "label": (label or "Passkey").strip()[:80] or "Passkey",
        "public_key_pem": public_key_pem,
        "sign_count": sign_count,
        "transports": transports or [],
        "created_at": now_iso,
        "last_used_at": None,
    }
    with _LOCK:
        existing = _load_credentials(store_file)
        if any(c.get("credential_id") == credential_id and int(c.get("user_id", -1)) != int(user_id) for c in existing):
            raise ValueError("Passkey credential is already registered to another user")
        creds = [c for c in existing if c.get("credential_id") != credential_id]
        creds.append(record)
        _save_credentials(creds, store_file)

    return {
        "credential_id": record["credential_id"],
        "label": record["label"],
        "sign_count": record["sign_count"],
        "transports": record["transports"],
        "created_at": record["created_at"],
    }


def create_authentication_options(
    rp_id: str,
    username: str | None = None,
    user_id: int | None = None,
    store_file: Path | None = None,
) -> dict[str, Any]:
    """Erstellt WebAuthn Request-Options fuer die Passkey-Anmeldung."""
    challenge = b64url_encode(secrets.token_bytes(32))
    with _LOCK:
        _prune_expired_challenges()
        _CHALLENGES[challenge] = {
            "kind": "login",
            "user_id": user_id,
            "username": username,
            "rp_id": rp_id,
            "expires_at": time.monotonic() + _CHALLENGE_TTL_SECONDS,
        }
        creds = _load_credentials(store_file)

    allow_credentials = [
        {"type": "public-key", "id": c["credential_id"], "transports": c.get("transports") or ["internal"]}
        for c in creds
        if user_id is None or int(c.get("user_id", -1)) == int(user_id)
    ]
    return {
        "challenge": challenge,
        "timeout": 60000,
        "rpId": rp_id,
        "allowCredentials": allow_credentials,
        "userVerification": "required",
    }


def verify_authentication(
    credential_id: str,
    authenticator_data_b64: str,
    client_data_json_b64: str,
    signature_b64: str,
    expected_origin: str | None = None,
    store_file: Path | None = None,
) -> int:
    """Prueft WebAuthn Assertion und gibt die verifizierte user_id zurueck."""
    entry = _consume_challenge(client_data_json_b64, "login", "webauthn.get", expected_origin)
    rp_id = entry["rp_id"]
    auth_data = b64url_decode(authenticator_data_b64)
    if len(auth_data) < 37:
        raise ValueError("Invalid authenticatorData length")

    expected_rp_hash = hashlib.sha256(rp_id.encode("utf-8")).digest()
    if not secrets.compare_digest(auth_data[:32], expected_rp_hash):
        raise ValueError("RP ID hash mismatch")

    flags = auth_data[32]
    if not (flags & 0x01):  # UP flag (User Present)
        raise ValueError("Authenticator did not verify user presence")
    # Passkey-Login ersetzt Passwort + 2FA nur mit Benutzerverifikation (PIN/Biometrie) am Authenticator.
    if not (flags & 0x04):  # UV flag (User Verified)
        raise ValueError("Authenticator did not verify the user (PIN or biometrics required)")

    new_sign_count = struct.unpack_from(">I", auth_data, 33)[0]

    with _LOCK:
        creds = _load_credentials(store_file)
        match = next((c for c in creds if c.get("credential_id") == credential_id), None)
        if match is None:
            raise ValueError("Unknown passkey credential")
        if entry.get("user_id") is not None and int(match.get("user_id", -1)) != int(entry["user_id"]):
            raise ValueError("Passkey does not belong to the requested user")

        stored_count = int(match.get("sign_count", 0))
        if (stored_count > 0 or new_sign_count > 0) and new_sign_count <= stored_count:
            raise ValueError("Passkey signCount replay detected")

        pub_key = serialization.load_pem_public_key(match["public_key_pem"].encode("ascii"))
        client_hash = hashlib.sha256(b64url_decode(client_data_json_b64)).digest()
        signed_payload = auth_data + client_hash
        signature = b64url_decode(signature_b64)

        try:
            if isinstance(pub_key, ec.EllipticCurvePublicKey):
                pub_key.verify(signature, signed_payload, ec.ECDSA(hashes.SHA256()))
            elif isinstance(pub_key, rsa.RSAPublicKey):
                pub_key.verify(signature, signed_payload, padding.PKCS1v15(), hashes.SHA256())
            else:
                raise ValueError("Unsupported public key algorithm")
        except InvalidSignature as exc:
            raise ValueError("Invalid WebAuthn signature") from exc

        match["sign_count"] = new_sign_count
        match["last_used_at"] = datetime.now(timezone.utc).isoformat()
        _save_credentials(creds, store_file)
        return int(match["user_id"])
