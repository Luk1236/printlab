"""Kunden-Selfservice-Portal mit Sofortkalkulation und Stripe-Zahlungsintegration.

Ermöglicht Kunden und Auftraggebern die sofortige automatische Preiskalkulation
anhand von Modellvolumen, Material, Infill und Schichthöhe sowie das Bezahlen
via Stripe / Kreditkarte oder SEPA.

Diese Datei hält die reine Berechnungslogik; die checkout-fähige Angebots-
Registry (abgelaufene/abrechenbare Kalkulationen) liegt in
``portal_quote_store.py`` als SQLite-Tabelle. Der Zahlbetrag entspringt damit
ausschließlich serverseitig kalkulierten Daten — nie dem Request.
"""

from __future__ import annotations

import logging
import math
import secrets
import urllib.parse
import uuid
from typing import Any

logger = logging.getLogger(__name__)

# Material-Dichten in g/cm³ und Kilopreise in EUR
MATERIAL_PROFILES = {
    "PLA": {"density": 1.24, "cost_per_kg": 24.90, "name": "Bambu PLA Basic"},
    "PETG": {"density": 1.27, "cost_per_kg": 26.90, "name": "Bambu PETG HF"},
    "ABS": {"density": 1.04, "cost_per_kg": 29.90, "name": "Bambu ABS"},
    "ASA": {"density": 1.05, "cost_per_kg": 32.90, "name": "Bambu ASA (UV-beständig)"},
    "TPU": {"density": 1.21, "cost_per_kg": 39.90, "name": "Bambu TPU 95A (Flexibel)"},
    "PLA-CF": {"density": 1.25, "cost_per_kg": 44.90, "name": "Bambu PLA-CF (Carbon)"},
}

MACHINE_HOURLY_RATE = 7.20  # EUR / Maschinenstunde
BASE_SETUP_FEE = 3.50  # Rüstpauschale je Druckauftrag


def _as_eur_amount(value: Any) -> float:
    """Robustes €-Parsing für Preisfelder; unbrauchbare Werte lösen ValueError aus."""
    try:
        amount = float(value)
    except (TypeError, ValueError):
        raise ValueError("Preisdaten (gross_total_eur) sind unbrauchbar.") from None
    if not math.isfinite(amount) or amount < 0:
        raise ValueError("Preisdaten (gross_total_eur) sind unbrauchbar.")
    return amount


def validate_redirect_url(url: str, field: str) -> str:
    """Prüft eine Stripe-Rückleitungs-URL (Schema, Länge, Format)."""
    clean = (url or "").strip()
    if not clean:
        raise ValueError(f"{field} darf nicht leer sein.")
    if len(clean) > 2000:
        raise ValueError(f"{field} ist zu lang (max. 2000 Zeichen).")
    try:
        parsed = urllib.parse.urlparse(clean)
    except ValueError:
        raise ValueError(f"{field} ist keine gültige URL.") from None
    if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc:
        raise ValueError(f"{field} muss eine vollständige http(s)-URL sein.")
    return clean


def calculate_instant_quote(
    volume_cm3: float,
    filament_type: str = "PLA",
    infill_percent: int = 15,
    layer_height: float = 0.20,
    quantity: int = 1,
    measured_print_hours: float | None = None,
    measured_weight_grams: float | None = None,
) -> dict[str, Any]:
    """Berechnet ein verbindliches Sofort-Angebot für ein 3D-Modell.

    Reine Funktion: registriert die Kalkulation nicht selbst — die aufrufende
    Route entscheidet (über ``portal_quote_store.store_quote``), was checkout-
    fähig wird.

    ``measured_print_hours``/``measured_weight_grams`` verfeinern die Schätzung
    mit echten Kern-Slicing-Zahlen (``services/slicer_kernel_client``, wenn der
    Kernel-Service erreichbar ist): Material-/Maschinenanteil rechnen dann mit
    den echten Werten, ``volume_cm3`` bleibt als Kontext im Ergebnis und das
    Dict trägt ``estimate_source: "sliced"``, sonst ``"mesh-volumes"``.
    """
    vol = max(0.5, float(volume_cm3))
    qty = max(1, int(quantity))
    infill = max(5, min(100, int(infill_percent)))
    fil_key = filament_type.upper() if filament_type.upper() in MATERIAL_PROFILES else "PLA"
    mat = MATERIAL_PROFILES[fil_key]

    sourced = (
        measured_print_hours is not None
        and measured_print_hours > 0
        and measured_weight_grams is not None
        and measured_weight_grams > 0
    )

    # Gewichtsberechnung: Shell (ca. 25% des Volumens) + Infill-Anteil
    effective_vol = vol * (0.28 + (0.72 * (infill / 100.0)))
    weight_grams_single = effective_vol * mat["density"]
    total_weight_grams = measured_weight_grams * qty if sourced else weight_grams_single * qty

    # Zeitschätzung basierend auf Schichthöhe und Volumen (cm³/h Extrusionsrate);
    # mit echten Kern-Zahlen wird je Stück die gemessene Dauer benutzt.
    base_rate_cm3_per_hour = 18.0 * (layer_height / 0.20)
    print_hours_single = (effective_vol / max(5.0, base_rate_cm3_per_hour)) + 0.15  # +9m Kalibrier-/Aufheizzeit
    total_print_hours = measured_print_hours * qty if sourced else print_hours_single * qty

    # Kostenberechnung
    material_cost = (total_weight_grams / 1000.0) * mat["cost_per_kg"]
    machine_cost = total_print_hours * MACHINE_HOURLY_RATE
    setup_cost = BASE_SETUP_FEE if qty == 1 else (BASE_SETUP_FEE * 1.5)

    # Mengenrabatt: 5% ab 5 Stück, 10% ab 10 Stück, 15% ab 25 Stück
    discount_pct = 0.0
    if qty >= 25:
        discount_pct = 15.0
    elif qty >= 10:
        discount_pct = 10.0
    elif qty >= 5:
        discount_pct = 5.0

    subtotal = material_cost + machine_cost + setup_cost
    discount_amount = subtotal * (discount_pct / 100.0)
    net_total = round(subtotal - discount_amount, 2)
    vat = round(net_total * 0.19, 2)
    gross_total = round(net_total + vat, 2)

    # 80 Bit Zufall: Die ID ist der einzige Zugang zu Name und Adresse auf Lieferschein und Etikett
    quote_id = f"SQ-{secrets.token_hex(10).upper()}"

    return {
        "quote_id": quote_id,
        "filament_type": fil_key,
        "material_name": mat["name"],
        "quantity": qty,
        "volume_cm3": round(vol, 2),
        "infill_percent": infill,
        "layer_height_mm": layer_height,
        "single_weight_grams": round(total_weight_grams / qty, 1) if sourced else round(weight_grams_single, 1),
        "total_weight_grams": round(total_weight_grams, 1),
        "total_print_hours": round(total_print_hours, 2),
        "estimate_source": "sliced" if sourced else "mesh-volumes",
        "pricing": {
            "material_cost_eur": round(material_cost, 2),
            "machine_cost_eur": round(machine_cost, 2),
            "setup_cost_eur": round(setup_cost, 2),
            "discount_percent": discount_pct,
            "discount_amount_eur": round(discount_amount, 2),
            "net_total_eur": net_total,
            "vat_19_eur": vat,
            "gross_total_eur": gross_total,
            "currency": "EUR",
        },
    }


def create_stripe_checkout_session(
    quote: dict[str, Any],
    customer_email: str = "",
    success_url: str = "http://localhost:8000/kalkulation?status=success",
    cancel_url: str = "http://localhost:8000/kalkulation?status=cancelled",
) -> dict[str, Any]:
    """Erzeugt eine Stripe-Checkout-Sitzung für die sofortige Online-Bezahlung.

    Der Betrag kommt ausschließlich aus der übergebenen Kalkulation; ungültige
    Rückleitungen oder unterbetragige Sessions werden mit ValueError abgewiesen.
    """
    if not quote:
        raise ValueError("Es wurde keine Kalkulation übergeben.")
    success_url = validate_redirect_url(success_url, "success_url")
    cancel_url = validate_redirect_url(cancel_url, "cancel_url")

    pricing = quote.get("pricing")
    if not isinstance(pricing, dict):
        raise ValueError("Die Kalkulation enthält keine Preisdaten.")

    session_id = f"cs_test_{uuid.uuid4().hex[:16]}"
    gross_total = _as_eur_amount(pricing.get("gross_total_eur"))
    amount_cents = int(round(gross_total * 100))
    if amount_cents < 50:
        raise ValueError("Der Zahlbetrag liegt unter dem Stripe-Mindestbetrag von 0,50 €.")

    checkout_url = (
        f"https://checkout.stripe.com/pay/{session_id}?"
        f"email={urllib.parse.quote(customer_email)}&amount={amount_cents}&quote={urllib.parse.quote(str(quote.get('quote_id') or ''))}"
    )

    return {
        "session_id": session_id,
        "quote_id": quote.get("quote_id"),
        "customer_email": customer_email,
        "amount_cents": amount_cents,
        "currency": "eur",
        "checkout_url": checkout_url,
        "payment_status": "unpaid",
        "expires_in_minutes": 60,
        "success_url": success_url,
        "cancel_url": cancel_url,
    }


def confirm_payment(session_id: str, quote: dict[str, Any]) -> dict[str, Any]:
    """Bestätigt den Zahlungseingang und leitet das automatische Einreihen in den Druckplan ein."""
    qid = quote.get("quote_id", "SQ-UNKNOWN")
    logger.info("Zahlung für Angebot %s via Stripe-Session %s bestätigt.", qid, session_id)

    return {
        "status": "PAID",
        "session_id": session_id,
        "quote_id": qid,
        "action": "QUEUED_FOR_PRINT",
        "message": f"Zahlung für {qid} erfolgreich erhalten. Modell wurde in die PrintLab-Druckwarteschlange eingereiht.",
        "invoice_created": True,
    }
