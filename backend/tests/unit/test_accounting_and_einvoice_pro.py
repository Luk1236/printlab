"""Tests fuer erweiterte XRechnung-3.0-Funktionen, DATEV/lexoffice- & Versand-Exporte."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from backend.app.services.accounting_export import (
    generate_datev_csv,
    generate_lexoffice_csv,
    generate_shipping_csv,
)
from backend.app.services.einvoice import (
    build_xml,
    embed_zugferd_xml,
    validate_with_kosit,
    verify_xml_structure,
)

pytestmark = pytest.mark.unit

_COMPANY = {
    "name": "PrintLab Fertigung GmbH",
    "address": "Industriestr. 12\n80331 Muenchen\nDE",
    "tax_id": "DE123456789",
    "email": "billing@printlab.local",
    "vat_percent": 19,
    "iban": "DE89370400440532013000",
}


def _base_invoice(**overrides):
    data = {
        "number": "RE-2026-100",
        "issued": "2026-12-01",
        "due": "2026-12-15",
        "service_date": "2026-12-01",
        "currency": "EUR",
        "customer": "Musterkunde GmbH",
        "customer_address": "Marktplatz 5\n10115 Berlin\nDE",
        "total": 100.00,
        "description": "3D-Druck Kleinserie",
    }
    data.update(overrides)
    return data


def test_einvoice_supports_credit_note_reverse_charge_and_mixed_vat_with_verification():
    # 1. Gutschrift (381) mit negativem Gesamtbetrag
    credit_xml = build_xml(_base_invoice(invoice_type="credit_note", total=-45.00), _COMPANY)
    assert "<cbc:InvoiceTypeCode>381</cbc:InvoiceTypeCode>" in credit_xml
    assert verify_xml_structure(credit_xml) == []

    # 2. Reverse Charge (§ 13b UStG -> Steuerkategorie AE, 0 %)
    rc_xml = build_xml(_base_invoice(tax_mode="reverse_charge"), _COMPANY)
    assert "<cbc:ID>AE</cbc:ID>" in rc_xml
    assert verify_xml_structure(rc_xml) == []

    # 3. Innergemeinschaftliche Lieferung (K)
    eu_xml = build_xml(_base_invoice(tax_mode="intra_community"), _COMPANY)
    assert "<cbc:ID>K</cbc:ID>" in eu_xml
    assert verify_xml_structure(eu_xml) == []

    # 4. Gemischte Steuersaetze (19 % Basisleistung + 7 % Zusatzposition)
    mixed_xml = build_xml(
        _base_invoice(
            total=150.00,
            items=[{"description": "Handbuch / Doku", "quantity": 1, "unit_price": 50.00, "vat_percent": 7}],
        ),
        _COMPANY,
    )
    assert '<cbc:TaxAmount currencyID="EUR">22.50</cbc:TaxAmount>' in mixed_xml
    assert verify_xml_structure(mixed_xml) == []


def test_datev_lexoffice_and_shipping_exports():
    invs = [
        _base_invoice(number="RE-1", vat_percent=19, total_net=100, total_vat=19, total_gross=119),
        _base_invoice(number="GS-1", invoice_type="credit_note", total=-50, gross_amount_cents=-5000),
        _base_invoice(number="RE-RC", tax_mode="reverse_charge", total=200, gross_amount_cents=20000),
    ]
    datev = generate_datev_csv(invs, skr="SKR03")
    assert '"H";"EUR";"";"";"";"10000";"8400"' in datev
    assert '"S";"EUR";"";"";"";"10000";"8336"' in datev

    lex = generate_lexoffice_csv(invs)
    assert lex.startswith("\ufeff")
    assert "RE-1;Rechnung;" in lex
    assert "GS-1;Gutschrift;" in lex

    dhl = generate_shipping_csv([_base_invoice(weight_grams=650)], carrier="dhl")
    assert "Sendungsreferenz;Empfaenger;Strasse;PLZ;Ort" in dhl
    assert "RE-2026-100;Musterkunde GmbH;Marktplatz 5;10115;Berlin;DE" in dhl

    sendcloud = generate_shipping_csv([_base_invoice(weight_grams=650)], carrier="sendcloud")
    assert "order_number;name;street;postal_code" in sendcloud


def test_zugferd_pdfa3_xmp_and_kosit_validator(tmp_path):
    xml = build_xml(_base_invoice(), _COMPANY)
    pdf_in = b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\nendobj\n%%EOF\n"
    pdf_out = embed_zugferd_xml(pdf_in, xml)

    # Embedded EN-16931 XML + PDF/A-3b XMP + sRGB OutputIntent
    assert b"/Type /Filespec /F (factur-x.xml)" in pdf_out
    assert b"<pdfaid:part>3</pdfaid:part>" in pdf_out
    assert b"<pdfaid:conformance>B</pdfaid:conformance>" in pdf_out
    assert b"<fx:ConformanceLevel>EN 16931</fx:ConformanceLevel>" in pdf_out
    assert b"/Type /OutputIntent /S /GTS_PDFA1" in pdf_out
    assert b"sRGB IEC61966-2.1" in pdf_out

    # Structural fallback when KoSIT JAR is not configured
    fallback = validate_with_kosit(xml)
    assert fallback["valid"] is True
    assert fallback["engine"] == "structural_fallback"
    assert fallback["kosit_available"] is False

    # Configured KoSIT JAR invocation (mocked Java subprocess pass + reject)
    fake_jar = tmp_path / "validationtool.jar"
    fake_scen = tmp_path / "scenarios.xml"
    fake_jar.write_bytes(b"PK\x03\x04")
    fake_scen.write_text("<scenarios/>", encoding="utf-8")

    with (
        patch("backend.app.services.einvoice.shutil.which", return_value="java"),
        patch(
            "backend.app.services.einvoice.subprocess.run", return_value=MagicMock(returncode=0, stdout="OK", stderr="")
        ),
    ):
        ok_res = validate_with_kosit(xml, validator_jar=fake_jar, scenarios_xml=fake_scen)
        assert ok_res["valid"] is True
        assert ok_res["engine"] == "kosit"
        assert ok_res["kosit_available"] is True

    with (
        patch("backend.app.services.einvoice.shutil.which", return_value="java"),
        patch(
            "backend.app.services.einvoice.subprocess.run",
            return_value=MagicMock(returncode=2, stdout="", stderr="Schema error in BT-24"),
        ),
    ):
        bad_res = validate_with_kosit(xml, validator_jar=fake_jar, scenarios_xml=fake_scen)
        assert bad_res["valid"] is False
        assert bad_res["engine"] == "kosit"
        assert "Schema error in BT-24" in bad_res["errors"][0]
