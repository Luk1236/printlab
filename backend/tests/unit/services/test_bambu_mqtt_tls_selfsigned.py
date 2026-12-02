"""The printer's MQTT broker uses a self-signed Bambu device certificate.

Regression (v2.0.59-v2.0.70): T8h-03 switched the printer client to
``CERT_REQUIRED``. No system trust store holds Bambu's device CA, so every TLS
handshake to port 8883 failed before the login was sent. The printer never came
online, and because no CONNACK arrived, nothing said why — the connection
diagnostic only showed the generic "reachable, but not connected".

The test builds the SSL context exactly as ``BambuMQTTClient.connect`` does and
runs a real handshake against a local server with a self-signed certificate.
"""

import datetime
import socket
import ssl
import threading
from unittest.mock import MagicMock, patch

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

from backend.app.services import bambu_mqtt
from backend.app.services.bambu_mqtt import BambuMQTTClient

pytestmark = pytest.mark.unit


def _self_signed_pair(tmp_path):
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "22E8BJ000000000")])
    now = datetime.datetime.now(datetime.UTC)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "BBL Device CA (test)")]))
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(days=1))
        .not_valid_after(now + datetime.timedelta(days=1))
        .sign(key, hashes.SHA256())
    )
    cert_path = tmp_path / "printer.crt"
    key_path = tmp_path / "printer.key"
    cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    key_path.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    return cert_path, key_path


def _client_context() -> ssl.SSLContext:
    """The context BambuMQTTClient.connect hands to paho."""
    fake_paho = MagicMock()
    with patch.object(bambu_mqtt.mqtt, "Client", return_value=fake_paho):
        BambuMQTTClient(ip_address="127.0.0.1", serial_number="22E8BJ000000000", access_code="12345678").connect()
    fake_paho.tls_set_context.assert_called_once()
    return fake_paho.tls_set_context.call_args.args[0]


def test_client_context_does_not_require_a_trusted_printer_certificate():
    ctx = _client_context()
    assert ctx.verify_mode == ssl.CERT_NONE
    assert ctx.check_hostname is False
    assert ctx.minimum_version == ssl.TLSVersion.TLSv1_2


def test_handshake_succeeds_against_a_self_signed_printer_broker(tmp_path):
    cert_path, key_path = _self_signed_pair(tmp_path)
    server_ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    server_ctx.load_cert_chain(cert_path, key_path)

    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen(1)
    listener.settimeout(5)
    port = listener.getsockname()[1]
    server_error: list[BaseException] = []

    def serve():
        try:
            conn, _ = listener.accept()
            with server_ctx.wrap_socket(conn, server_side=True):
                pass
        except BaseException as exc:  # noqa: BLE001 - reported to the test thread
            server_error.append(exc)

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    try:
        client_ctx = _client_context()
        with (
            socket.create_connection(("127.0.0.1", port), timeout=5) as raw,
            client_ctx.wrap_socket(raw) as tls,
        ):
            assert tls.version() in ("TLSv1.2", "TLSv1.3")
    finally:
        thread.join(timeout=5)
        listener.close()
    assert not server_error
