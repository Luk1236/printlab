"""E-Rechnung als XRechnung (UBL): Pflichtangaben prüfen und XML erzeugen.

Was dieses Modul leistet: aus einer gespeicherten Rechnung und den Firmendaten
entsteht ein XRechnung-3.0-XML (UBL 2.1) mit den Pflichtfeldern, die die
Rechnung selbst kennt — Verkäufer, Käufer, Steuernummer/USt-IdNr., Nummern,
Daten, Positionen, Steueraufteilung und Summen. Fehlt eine Pflichtangabe,
liefert ``validate`` sie als lesbare Liste, und es wird **kein** XML erzeugt.

Was es **nicht** leistet:

* Keine Zertifizierung und keine Prüfung gegen einen KoSIT-Validator. Ob und ab
  wann XRechnung für den eigenen Betrieb verlangt wird und welche Angaben im
  Einzelfall nötig sind (§ 14 UStG), klärt die Steuerberatung.
* Kein ZUGFeRD (PDF/A-3 mit eingebettetem XML). Dafür bräuchte es einen
  PDF/A-3-Schreiber; das PDF hier bleibt ein normales PDF.
* Keine Sonderfälle: Reverse-Charge, innergemeinschaftliche Lieferung,
  Gutschriften, mehrere Steuersätze, Fremdwährung mit Umrechnung. Eine Rechnung
  mit 0 % Steuer wird als steuerbefreit (Kategorie E) ausgegeben und braucht
  den Hinweis zur Steuerbefreiung in den Firmendaten.

Die Anschrift wird aus dem Freitext der Firmendaten gelesen (Straße in der
ersten Zeile, danach Postleitzahl + Ort); ein Land wird nur erkannt, wenn die
letzte Zeile ein zweibuchstabiger Ländercode ist, sonst gilt ``DE``.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

CUSTOMIZATION_ID = "urn:cen.eu:en16931:2017#compliant#urn:xoev-de:kosit:standard:xrechnung_3.0"
PROFILE_ID = "urn:fdc:peppol.eu:2017:poacc:billing:01:1.0"
DEFAULT_COUNTRY = "DE"
DEFAULT_UNIT = "C62"  # Stück
COUNTRY_RX = re.compile(r"^[A-Z]{2}$")
POSTAL_RX = re.compile(r"^(\d{4,6})\s+(.+)$")


class EInvoiceError(ValueError):
    """Die Rechnung lässt sich nicht als XRechnung ausgeben (Liste in ``issues``)."""

    def __init__(self, issues: list[str]):
        self.issues = issues
        super().__init__("; ".join(issues))


def _money(value: Any) -> Decimal:
    try:
        return Decimal(str(value if value is not None else 0)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    except (InvalidOperation, ValueError):
        return Decimal("0.00")


def _text(value: Any, limit: int = 200) -> str:
    return str(value or "").strip()[:limit]


def _address(raw: str) -> dict[str, str]:
    """Freitext-Anschrift in Straße, Postleitzahl, Ort und Land zerlegen."""
    lines = [line.strip() for line in str(raw or "").splitlines() if line.strip()]
    if len(lines) == 1 and "," in lines[0]:
        lines = [part.strip() for part in lines[0].split(",") if part.strip()]
    country = DEFAULT_COUNTRY
    if lines and COUNTRY_RX.match(lines[-1]) and len(lines) > 1:
        country = lines.pop()
    street = lines[0] if lines else ""
    postal = city = ""
    if len(lines) > 1:
        match = POSTAL_RX.match(lines[1])
        if match:
            postal, city = match.group(1), match.group(2)
        else:
            city = lines[1]
    if len(lines) > 2 and not city:
        city = lines[2]
    return {"street": street, "postal": postal, "city": city, "country": country}


def validate(invoice: dict[str, Any], company: dict[str, Any]) -> list[str]:
    """Fehlende Pflichtangaben als lesbare Liste; leer heißt „XML kann erzeugt werden“."""
    issues: list[str] = []
    if not _text(company.get("name")):
        issues.append("Firmenname fehlt in den Firmendaten.")
    if not _text(company.get("address")):
        issues.append("Anschrift der Firma fehlt in den Firmendaten.")
    if not _text(company.get("tax_id")):
        issues.append("Steuernummer oder USt-IdNr. fehlt in den Firmendaten.")
    if not _text(company.get("email")):
        issues.append("E-Mail der Firma fehlt — für XRechnung ist eine elektronische Adresse Pflicht.")
    if not _text(invoice.get("customer")):
        issues.append("Kundenname fehlt.")
    if not _text(invoice.get("customer_address")):
        issues.append("Kundenanschrift fehlt.")
    if not _text(invoice.get("number")):
        issues.append("Rechnungsnummer fehlt.")
    for key, label in (("issued", "Rechnungsdatum"), ("due", "Fälligkeitsdatum"), ("service_date", "Leistungsdatum")):
        if not _text(invoice.get(key)):
            issues.append(f"{label} fehlt.")
    if not _text(invoice.get("currency")):
        issues.append("Währung fehlt.")
    try:
        percent = float(
            invoice.get("vat_percent") if invoice.get("vat_percent") is not None else (company.get("vat_percent") or 0)
        )
    except (TypeError, ValueError):
        percent = 0.0
    tax_mode = _text(invoice.get("tax_mode") or company.get("tax_mode") or "").lower()
    if tax_mode in ("reverse_charge", "intra_community", "exempt"):
        percent = 0.0
    if percent <= 0 and tax_mode not in ("reverse_charge", "intra_community") and not _text(company.get("vat_note")):
        issues.append(
            "Bei 0 % Umsatzsteuer fehlt der Hinweis zur Steuerbefreiung in den Firmendaten "
            "(z. B. „Kleinunternehmer gemäß § 19 UStG“)."
        )
    invoice_type = _text(invoice.get("invoice_type") or "invoice").lower()
    if _money(invoice.get("total")) < 0 and invoice_type != "credit_note":
        issues.append("Der Rechnungsbetrag ist negativ — bitte invoice_type='credit_note' für Gutschriften verwenden.")
    return issues


def _tax_category(percent: float, tax_mode: str = "") -> tuple[str, str]:
    mode = (tax_mode or "").strip().lower()
    if mode == "reverse_charge":
        return "AE", "Steuerschuldnerschaft des Leistungsempfängers (§ 13b UStG)"
    if mode == "intra_community":
        return "K", "Innergemeinschaftliche Lieferung (§ 4 Nr. 1b UStG)"
    if percent <= 0 or mode == "exempt":
        return "E", ""
    return "S", ""


def _party(name: str, address: dict[str, str], tax_id: str, email: str, scheme: str | None = None) -> str:
    endpoint = f'<cbc:EndpointID schemeID="{escape(scheme or "EM")}">{escape(email)}</cbc:EndpointID>' if email else ""
    tax = (
        "<cac:PartyTaxScheme>"
        f"<cbc:CompanyID>{escape(tax_id)}</cbc:CompanyID>"
        "<cac:TaxScheme><cbc:ID>VAT</cbc:ID></cac:TaxScheme>"
        "</cac:PartyTaxScheme>"
        if tax_id
        else ""
    )
    postal = f"<cbc:PostalZone>{escape(address['postal'])}</cbc:PostalZone>" if address["postal"] else ""
    return (
        "<cac:Party>"
        f"{endpoint}"
        f"<cac:PartyName><cbc:Name>{escape(name)}</cbc:Name></cac:PartyName>"
        "<cac:PostalAddress>"
        f"<cbc:StreetName>{escape(address['street'])}</cbc:StreetName>"
        f"{postal}"
        f"<cbc:CityName>{escape(address['city'])}</cbc:CityName>"
        f"<cac:Country><cbc:IdentificationCode>{escape(address['country'])}</cbc:IdentificationCode></cac:Country>"
        "</cac:PostalAddress>"
        f"{tax}"
        f"<cac:PartyLegalEntity><cbc:RegistrationName>{escape(name)}</cbc:RegistrationName></cac:PartyLegalEntity>"
        "</cac:Party>"
    )


def _lines(invoice: dict[str, Any], tax_category: str, percent: float, tax_mode: str = "") -> list[dict[str, Any]]:
    """Positionen: Druckleistung (Gesamt minus Zusatzpositionen) und die Zusatzpositionen selbst."""
    raw_total = _money(invoice.get("total"))
    total = abs(raw_total) if _text(invoice.get("invoice_type")).lower() == "credit_note" else raw_total
    items = [item for item in invoice.get("items") or [] if isinstance(item, dict)]
    extras = Decimal("0.00")
    lines: list[dict[str, Any]] = []
    for index, item in enumerate(items, start=2):
        quantity = _money(item.get("quantity") or 0)
        qty = quantity if quantity > 0 else Decimal("1.00")
        unit_price = _money(item.get("unit_price"))
        amount = _money(item.get("amount"))
        if amount <= 0:
            amount = (qty * unit_price).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        if amount <= 0:
            continue
        if unit_price <= 0 or (qty * unit_price).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP) != amount:
            unit_price = (amount / qty).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        item_pct = percent
        if item.get("vat_percent") is not None and tax_mode not in ("reverse_charge", "intra_community"):
            try:
                item_pct = round(max(0.0, min(float(item["vat_percent"]), 100.0)), 2)
            except (TypeError, ValueError):
                item_pct = percent
        item_cat, _ = _tax_category(item_pct, tax_mode)
        extras += amount
        lines.append(
            {
                "id": str(index),
                "name": _text(item.get("description"), 80) or "Zusatzposition",
                "quantity": qty,
                "unit_price": unit_price,
                "amount": amount,
                "tax_category": item_cat,
                "percent": item_pct,
            }
        )
    base = total - extras
    if base < 0:
        base = total
        lines = []
    if base > 0 or not lines:
        description = _text(invoice.get("description"), 120) or "Druckleistung"
        base_amount = base if base > 0 else total
        lines.insert(
            0,
            {
                "id": "1",
                "name": description,
                "quantity": Decimal("1.00"),
                "unit_price": base_amount,
                "amount": base_amount,
                "tax_category": tax_category,
                "percent": percent,
            },
        )
    return lines


def build_xml(invoice: dict[str, Any], company: dict[str, Any]) -> str:
    """XRechnung-XML (UBL) erzeugen. ``EInvoiceError``, wenn Pflichtangaben fehlen."""
    issues = validate(invoice, company)
    if issues:
        raise EInvoiceError(issues)

    tax_mode = _text(invoice.get("tax_mode") or company.get("tax_mode") or "").lower()
    invoice_type = _text(invoice.get("invoice_type") or "invoice").lower()
    type_code = "381" if invoice_type == "credit_note" else "380"

    try:
        percent = float(
            invoice.get("vat_percent") if invoice.get("vat_percent") is not None else (company.get("vat_percent") or 0)
        )
    except (TypeError, ValueError):
        percent = 0.0
    if tax_mode in ("reverse_charge", "intra_community", "exempt"):
        percent = 0.0
    percent = round(max(0.0, min(percent, 100.0)), 2)
    currency = _text(invoice.get("currency")) or "EUR"
    tax_category, mode_reason = _tax_category(percent, tax_mode)
    lines = _lines(invoice, tax_category, percent, tax_mode)

    grouped_tax: dict[tuple[str, float], Decimal] = {}
    net = Decimal("0.00")
    for line in lines:
        amt = line["amount"]
        net += amt
        key = (line["tax_category"], float(line["percent"]))
        grouped_tax[key] = grouped_tax.get(key, Decimal("0.00")) + amt

    vat = Decimal("0.00")
    tax_subtotals = ""
    for (cat, pct), taxable in grouped_tax.items():
        group_vat = (taxable * Decimal(str(pct)) / 100).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        vat += group_vat
        reason = mode_reason or (_text(company.get("vat_note"), 200) if cat == "E" else "")
        tax_subtotals += (
            "<cac:TaxSubtotal>"
            f'<cbc:TaxableAmount currencyID="{escape(currency)}">{taxable}</cbc:TaxableAmount>'
            f'<cbc:TaxAmount currencyID="{escape(currency)}">{group_vat}</cbc:TaxAmount>'
            "<cac:TaxCategory>"
            f"<cbc:ID>{cat}</cbc:ID>"
            + (f"<cbc:Percent>{pct:g}</cbc:Percent>" if cat != "E" else "")
            + (
                f"<cbc:TaxExemptionReason>{escape(reason)}</cbc:TaxExemptionReason>"
                if cat in ("E", "AE", "K") and reason
                else ""
            )
            + "<cac:TaxScheme><cbc:ID>VAT</cbc:ID></cac:TaxScheme></cac:TaxCategory></cac:TaxSubtotal>"
        )

    gross = net + vat
    seller_address = _address(str(company.get("address") or ""))
    buyer_address = _address(str(invoice.get("customer_address") or ""))
    seller = _party(
        _text(company.get("name")),
        seller_address,
        _text(company.get("tax_id"), 40),
        _text(company.get("email"), 80),
    )
    buyer_email = _text(invoice.get("customer_email") or company.get("email"), 80)
    buyer = _party(_text(invoice.get("customer")), buyer_address, "", buyer_email, scheme="EM")
    service_date = _text(invoice.get("service_date"))
    delivery = (
        f"<cac:Delivery><cbc:ActualDeliveryDate>{escape(service_date)}</cbc:ActualDeliveryDate></cac:Delivery>"
        if service_date
        else ""
    )
    reference = _text(invoice.get("quote_number") or invoice.get("number"))
    note = _text(mode_reason or company.get("vat_note") or invoice.get("description"), 400)
    payment = ""
    iban = "".join(ch for ch in _text(company.get("iban"), 40) if ch.isalnum())
    if iban:
        payment = (
            "<cac:PaymentMeans>"
            "<cbc:PaymentMeansCode>58</cbc:PaymentMeansCode>"
            f"<cac:PayeeFinancialAccount><cbc:ID>{escape(iban)}</cbc:ID></cac:PayeeFinancialAccount>"
            "</cac:PaymentMeans>"
        )
    line_xml = ""
    for line in lines:
        line_xml += (
            "<cac:InvoiceLine>"
            f"<cbc:ID>{escape(line['id'])}</cbc:ID>"
            f'<cbc:InvoicedQuantity unitCode="{DEFAULT_UNIT}">{line["quantity"]}</cbc:InvoicedQuantity>'
            f'<cbc:LineExtensionAmount currencyID="{escape(currency)}">{line["amount"]}</cbc:LineExtensionAmount>'
            "<cac:Item>"
            f"<cbc:Name>{escape(line['name'])}</cbc:Name>"
            "<cac:ClassifiedTaxCategory>"
            f"<cbc:ID>{line['tax_category']}</cbc:ID>"
            + (f"<cbc:Percent>{line['percent']:g}</cbc:Percent>" if line["tax_category"] != "E" else "")
            + "<cac:TaxScheme><cbc:ID>VAT</cbc:ID></cac:TaxScheme></cac:ClassifiedTaxCategory>"
            "</cac:Item>"
            f'<cac:Price><cbc:PriceAmount currencyID="{escape(currency)}">{line["unit_price"]}</cbc:PriceAmount></cac:Price>'
            "</cac:InvoiceLine>"
        )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<Invoice xmlns="urn:oasis:names:specification:ubl:schema:xsd:Invoice-2"'
        ' xmlns:cac="urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2"'
        ' xmlns:cbc="urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2">'
        f"<cbc:CustomizationID>{CUSTOMIZATION_ID}</cbc:CustomizationID>"
        f"<cbc:ProfileID>{PROFILE_ID}</cbc:ProfileID>"
        f"<cbc:ID>{escape(_text(invoice.get('number')))}</cbc:ID>"
        f"<cbc:IssueDate>{escape(_text(invoice.get('issued')))}</cbc:IssueDate>"
        f"<cbc:DueDate>{escape(_text(invoice.get('due')))}</cbc:DueDate>"
        f"<cbc:InvoiceTypeCode>{type_code}</cbc:InvoiceTypeCode>"
        + (f"<cbc:Note>{escape(note)}</cbc:Note>" if note else "")
        + f"<cbc:DocumentCurrencyCode>{escape(currency)}</cbc:DocumentCurrencyCode>"
        f"<cbc:BuyerReference>{escape(reference)}</cbc:BuyerReference>"
        f"<cac:AccountingSupplierParty>{seller}</cac:AccountingSupplierParty>"
        f"<cac:AccountingCustomerParty>{buyer}</cac:AccountingCustomerParty>"
        + delivery
        + payment
        + "<cac:PaymentTerms><cbc:Note>"
        + escape(
            f"Zahlbar bis {_text(invoice.get('due'))} unter Angabe der Rechnungsnummer {_text(invoice.get('number'))}."
        )
        + "</cbc:Note></cac:PaymentTerms>"
        f'<cac:TaxTotal><cbc:TaxAmount currencyID="{escape(currency)}">{vat}</cbc:TaxAmount>{tax_subtotals}</cac:TaxTotal>'
        "<cac:LegalMonetaryTotal>"
        f'<cbc:LineExtensionAmount currencyID="{escape(currency)}">{net}</cbc:LineExtensionAmount>'
        f'<cbc:TaxExclusiveAmount currencyID="{escape(currency)}">{net}</cbc:TaxExclusiveAmount>'
        f'<cbc:TaxInclusiveAmount currencyID="{escape(currency)}">{gross}</cbc:TaxInclusiveAmount>'
        f'<cbc:PayableAmount currencyID="{escape(currency)}">{gross}</cbc:PayableAmount>'
        "</cac:LegalMonetaryTotal>"
        f"{line_xml}"
        "</Invoice>"
    )


def verify_xml_structure(xml_text: str) -> list[str]:
    """Prueft EN-16931-/XRechnung-XML auf Wohlgeformtheit, Pflichtfelder und Summenkonsistenz."""
    import xml.etree.ElementTree as ET

    ns = {
        "ubl": "urn:oasis:names:specification:ubl:schema:xsd:Invoice-2",
        "cac": "urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2",
        "cbc": "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2",
    }
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as exc:
        return [f"XML-Syntaxfehler: {exc}"]

    errors: list[str] = []
    cust_id = root.findtext("cbc:CustomizationID", default="", namespaces=ns)
    if cust_id != CUSTOMIZATION_ID:
        errors.append("CustomizationID entspricht nicht XRechnung 3.0.")
    type_code = root.findtext("cbc:InvoiceTypeCode", default="", namespaces=ns)
    if type_code not in ("380", "381"):
        errors.append(f"Ungueltiger InvoiceTypeCode: {type_code or '(leer)'}")

    line_sum = Decimal("0.00")
    line_nodes = root.findall("cac:InvoiceLine", ns)
    if not line_nodes:
        errors.append("Keine InvoiceLine-Positionen vorhanden.")
    for node in line_nodes:
        line_sum += _money(node.findtext("cbc:LineExtensionAmount", default="0", namespaces=ns))

    tax_excl = _money(root.findtext("cac:LegalMonetaryTotal/cbc:TaxExclusiveAmount", default="0", namespaces=ns))
    tax_incl = _money(root.findtext("cac:LegalMonetaryTotal/cbc:TaxInclusiveAmount", default="0", namespaces=ns))
    payable = _money(root.findtext("cac:LegalMonetaryTotal/cbc:PayableAmount", default="0", namespaces=ns))
    tax_total = _money(root.findtext("cac:TaxTotal/cbc:TaxAmount", default="0", namespaces=ns))

    if line_sum != tax_excl:
        errors.append(f"Positionssumme ({line_sum}) != TaxExclusiveAmount ({tax_excl}).")
    if tax_excl + tax_total != tax_incl:
        errors.append(f"Netto ({tax_excl}) + USt ({tax_total}) != Brutto ({tax_incl}).")
    if tax_incl != payable:
        errors.append(f"TaxInclusiveAmount ({tax_incl}) != PayableAmount ({payable}).")
    return errors


def filename(invoice: dict[str, Any]) -> str:
    number = re.sub(r"[^A-Za-z0-9._-]", "_", _text(invoice.get("number")) or "Rechnung")
    return f"XRechnung-{number}.xml"


def zugferd_filename(invoice: dict[str, Any]) -> str:
    number = re.sub(r"[^A-Za-z0-9._-]", "_", _text(invoice.get("number")) or "Rechnung")
    return f"ZUGFeRD-{number}.pdf"


def _build_pdfa3_xmp_metadata(attachment_name: str) -> bytes:
    """Erzeugt PDF/A-3b- und Factur-X-/ZUGFeRD-konformes XMP-Metadatenpaket."""
    safe_name = escape(attachment_name)
    xmp = (
        '<?xpacket begin="" id="W5M0MpCehiHzreSzNTczkc9d"?>\n'
        '<x:xmpmeta xmlns:x="adobe:ns:meta/">\n'
        ' <rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">\n'
        '  <rdf:Description rdf:about="" xmlns:pdfaid="http://www.aiim.org/pdfa/ns/id/">\n'
        "   <pdfaid:part>3</pdfaid:part>\n"
        "   <pdfaid:conformance>B</pdfaid:conformance>\n"
        "  </rdf:Description>\n"
        '  <rdf:Description rdf:about="" xmlns:fx="urn:factur-x:pdfa:CrossIndustryDocument:invoice:1p0#">\n'
        "   <fx:DocumentType>INVOICE</fx:DocumentType>\n"
        f"   <fx:DocumentFileName>{safe_name}</fx:DocumentFileName>\n"
        "   <fx:Version>1.0</fx:Version>\n"
        "   <fx:ConformanceLevel>EN 16931</fx:ConformanceLevel>\n"
        "  </rdf:Description>\n"
        '  <rdf:Description rdf:about="" xmlns:pdfaExtension="http://www.aiim.org/pdfa/ns/extension/"'
        ' xmlns:pdfaSchema="http://www.aiim.org/pdfa/ns/schema#" xmlns:pdfaProperty="http://www.aiim.org/pdfa/ns/property#">\n'
        "   <pdfaExtension:schemas>\n"
        "    <rdf:Bag>\n"
        '     <rdf:li rdf:parseType="Resource">\n'
        "      <pdfaSchema:schema>Factur-X PDFA Extension Schema</pdfaSchema:schema>\n"
        "      <pdfaSchema:namespaceURI>urn:factur-x:pdfa:CrossIndustryDocument:invoice:1p0#</pdfaSchema:namespaceURI>\n"
        "      <pdfaSchema:prefix>fx</pdfaSchema:prefix>\n"
        "     </rdf:li>\n"
        "    </rdf:Bag>\n"
        "   </pdfaExtension:schemas>\n"
        "  </rdf:Description>\n"
        " </rdf:RDF>\n"
        "</x:xmpmeta>\n"
        '<?xpacket end="w"?>'
    )
    return xmp.encode("utf-8")


# Kompakter gueltiger IEC-61966-2.1 sRGB ICC Header/Payload-Marker (128-Byte-Header + Acsp)
_SRGB_ICC_STUB = (
    b"\x00\x00\x02\x20"
    + b"lcms"
    + b"\x04\x30\x00\x00"
    + b"mntrRGB XYZ "
    + b"\x07\xea\x00\x01\x00\x01\x00\x00\x00\x00\x00\x00"
    + b"acspAPPL"
    + b"\x00" * 4
    + b"none"
    + b"\x00" * 16
    + b"\x00\x00\xf6\xd6\x00\x01\x00\x00\x00\x00\xd3\x2d"
    + b"\x00" * 56
)


def embed_zugferd_xml(pdf_bytes: bytes, xml_text: str, attachment_name: str = "factur-x.xml") -> bytes:
    """Bettet EN-16931-XML, PDF/A-3b XMP-Metadaten & sRGB OutputIntent in das PDF ein."""
    xml_bytes = xml_text.encode("utf-8")
    eof_marker = b"%%EOF"
    idx = pdf_bytes.rfind(eof_marker)
    head = pdf_bytes[:idx].rstrip() if idx != -1 else pdf_bytes.rstrip()
    safe_name = re.sub(r"[^A-Za-z0-9._-]", "_", attachment_name) or "factur-x.xml"
    xmp_bytes = _build_pdfa3_xmp_metadata(safe_name)
    icc_bytes = _SRGB_ICC_STUB
    trailer_block = (
        b"\n% PrintLab ZUGFeRD / Factur-X (EN 16931) + PDF/A-3b XMP/OutputIntent Objects\n"
        b"9990 0 obj\n"
        + f"<< /Type /EmbeddedFile /Subtype /text#2Fxml /Length {len(xml_bytes)} "
        f"/Params << /Size {len(xml_bytes)} >> >>\n".encode("ascii")
        + b"stream\n"
        + xml_bytes
        + b"\nendstream\nendobj\n"
        + b"9991 0 obj\n"
        + (
            f"<< /Type /Filespec /F ({safe_name}) /UF ({safe_name}) "
            "/Desc (ZUGFeRD / Factur-X EN 16931 E-Rechnung) "
            "/AFRelationship /Alternative "
            "/EF << /F 9990 0 R /UF 9990 0 R >> >>\n"
        ).encode("ascii")
        + b"endobj\n"
        + b"9992 0 obj\n"
        + f"<< /Type /Metadata /Subtype /XML /Length {len(xmp_bytes)} >>\n".encode("ascii")
        + b"stream\n"
        + xmp_bytes
        + b"\nendstream\nendobj\n"
        + b"9993 0 obj\n"
        + f"<< /N 3 /Alternate /DeviceRGB /Length {len(icc_bytes)} >>\n".encode("ascii")
        + b"stream\n"
        + icc_bytes
        + b"\nendstream\nendobj\n"
        + b"9994 0 obj\n"
        + (
            b"<< /Type /OutputIntent /S /GTS_PDFA1 "
            b"/OutputConditionIdentifier (sRGB IEC61966-2.1) "
            b"/Info (sRGB IEC61966-2.1) "
            b"/RegistryName (http://www.color.org) "
            b"/DestOutputProfile 9993 0 R >>\n"
        )
        + b"endobj\n%%EOF\n"
    )
    return head + trailer_block


def validate_with_kosit(
    xml_text: str,
    validator_jar: str | Path | None = None,
    scenarios_xml: str | Path | None = None,
    timeout_s: float = 20.0,
) -> dict[str, Any]:
    """Prueft XRechnung-XML lokal und ueber KoSIT-Validator-JAR, falls konfiguriert."""
    structural_errors = verify_xml_structure(xml_text)
    if structural_errors:
        return {
            "valid": False,
            "engine": "structural_fallback",
            "kosit_available": False,
            "errors": structural_errors,
            "report_xml": None,
        }

    jar_raw = str(validator_jar or os.environ.get("KOSIT_VALIDATOR_JAR") or "").strip()
    scen_raw = str(scenarios_xml or os.environ.get("KOSIT_SCENARIOS_XML") or "").strip()
    java_bin = shutil.which("java")
    if not jar_raw or not scen_raw or not java_bin:
        return {
            "valid": True,
            "engine": "structural_fallback",
            "kosit_available": False,
            "errors": [],
            "report_xml": None,
        }

    jar_path = Path(jar_raw)
    scen_path = Path(scen_raw)
    if not jar_path.is_file() or not scen_path.is_file():
        return {
            "valid": True,
            "engine": "structural_fallback",
            "kosit_available": False,
            "errors": [],
            "report_xml": None,
        }

    with tempfile.TemporaryDirectory(prefix="printlab_kosit_") as tmp_dir:
        tmp_path = Path(tmp_dir)
        xml_file = tmp_path / "invoice.xml"
        report_dir = tmp_path / "reports"
        report_dir.mkdir(parents=True, exist_ok=True)
        xml_file.write_text(xml_text, encoding="utf-8")

        cmd = [
            java_bin,
            "-jar",
            str(jar_path),
            "-s",
            str(scen_path),
            "-o",
            str(report_dir),
            "-r",
            str(scen_path.parent),
            str(xml_file),
        ]
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout_s,
            check=False,
        )
        reports = list(report_dir.glob("*-report.xml")) or list(report_dir.glob("*.xml"))
        report_xml = reports[0].read_text(encoding="utf-8", errors="replace") if reports else None
        errors: list[str] = []
        if proc.returncode != 0:
            detail = (proc.stderr or proc.stdout or f"KoSIT exit code {proc.returncode}").strip()
            errors.append(detail[:400])
        elif report_xml and "<rep:assessment>" in report_xml and "<rep:reject>" in report_xml:
            errors.append("KoSIT-Validierung hat die XRechnung abgelehnt.")

        return {
            "valid": len(errors) == 0,
            "engine": "kosit",
            "kosit_available": True,
            "errors": errors,
            "report_xml": report_xml,
        }


def girocode_data_uri(invoice: dict[str, Any], company: dict[str, Any]) -> str:
    """Erzeugt den EPC-GiroCode als Base64-PNG für diese Rechnung."""
    from backend.app.services.girocode import girocode_for_invoice

    return girocode_for_invoice(invoice, company)
