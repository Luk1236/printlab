"""Registry der eigenen Router des Forks.

``main.py`` liegt am Zeilenbudget (``test_file_size_budget.py``); jedes neue
Router-Modul kommt hierher statt dorthin. ``register_fork_routers(app, prefix)``
bindet alle Router einmalig in der bisherigen Reihenfolge ein — die Endpunkte
ändern sich dadurch nicht (gleiche Pfade, gleiche Rechteprüfung).
"""

from fastapi import FastAPI

from backend.app.api.routes import (
    acceptance_route,
    accounting,
    assistant,
    auto_ejector_route,
    auto_requeue,
    auto_setup,
    auto_slice,
    build_plates_route,
    customer_portal_route,
    customer_tracking_route,
    customers,
    ecommerce_bridge_route,
    edge_vision_route,
    energy_tariff_route,
    error_help,
    external_backup_route,
    external_printers_route,
    failure_images,
    farm_mesh_route,
    fault_auto_ignore_route,
    finished_goods_route,
    first_layer_inspector,
    fleet,
    ha_discovery_route,
    hardware,
    hardware_scale_scanner,
    kiosk,
    layer_inspection,
    maintenance_flow_route,
    maintenance_wear,
    model_maker_route,
    monthly_report,
    plate_calibration,
    plate_clearance_route,
    plate_station_route,
    plate_tuning,
    plate_type_route,
    plate_wizard,
    plugins_route,
    print_insight_route,
    print_remainder_route,
    push,
    quality,
    queue_precheck_route,
    quote,
    quote_queue,
    quote_share,
    reorder,
    search,
    selftest,
    slice_calibration_route,
    spool_auto_fallback,
    spool_backup_route,
    timelapse_export,
    webhooks_outbound,
)


def register_fork_routers(app: FastAPI, prefix: str) -> None:
    """Bindet alle Fork-Router mit dem API-Präfix ein (Reihenfolge wie bisher)."""
    # Kamera-Einmessung (Monitor-Port P1): vier Plattenecken -> Plattenaufsicht.
    app.include_router(plate_calibration.router, prefix=prefix)
    # Spaghetti-/Abbruch-Erkennung (nur Warnung, nach Druckmitte).
    app.include_router(first_layer_inspector.router, prefix=prefix)
    app.include_router(layer_inspection.router, prefix=prefix)
    app.include_router(hardware.router, prefix=prefix)
    app.include_router(spool_auto_fallback.router, prefix=prefix)
    # Störungen, die ein Drucker von selbst übergehen darf.
    app.include_router(fault_auto_ignore_route.router, prefix=prefix)
    # Abnahme am eigenen Drucker und Sicherung auf USB-Stick oder NAS.
    app.include_router(acceptance_route.router, prefix=prefix)
    app.include_router(external_backup_route.router, prefix=prefix)
    # Eigene Druckplatten, auch Nachbauten.
    app.include_router(build_plates_route.router, prefix=prefix)
    # Ersatzrolle: welches Fach übernimmt, wenn eine Rolle leer wird.
    app.include_router(spool_backup_route.router, prefix=prefix)
    app.include_router(plate_tuning.router, prefix=prefix)
    # Falsche Druckplatte: eingelegte Platte merken, Auftrag passend neu slicen.
    app.include_router(plate_type_route.router, prefix=prefix)
    # Schrittverlauf des laufenden Drucks, Fehlertexte in der Sprache der Oberfläche.
    app.include_router(print_insight_route.router, prefix=prefix)
    app.include_router(assistant.router, prefix=prefix)
    app.include_router(auto_slice.router, prefix=prefix)
    # Kalibrierwerte aus den vier Testdrucken: eintragen, beim Slicen automatisch benutzen.
    app.include_router(slice_calibration_route.router, prefix=prefix)
    # Modell-Werkstatt: Teile aus Maßen oder einer Beschreibung erzeugen.
    app.include_router(model_maker_route.router, prefix=prefix)
    # Rest drucken: nach einem Abbruch nur den fehlenden oberen Teil.
    app.include_router(print_remainder_route.router, prefix=prefix)
    app.include_router(selftest.router, prefix=prefix)
    # Auto-Einrichtung: erledigt bei der Inbetriebnahme selbst, was ohne Zugangsdaten geht.
    app.include_router(auto_setup.router, prefix=prefix)
    app.include_router(failure_images.router, prefix=prefix)
    # Angebotskalkulator (Gewerbliches): Stundenlohn, Aufschlag, Energie.
    app.include_router(quote.router, prefix=prefix)
    # Monats-Report: Umsatz/Fertigung/Gewinn als Zahlenwerk und PDF.
    app.include_router(monthly_report.router, prefix=prefix)
    # Angebot → Warteschlange: verknüpfte Druckjobs eines Angebots neu einreihen.
    app.include_router(quote_queue.router, prefix=prefix)
    # Kunden-Stamm: Adressbuch für Angebote und Rechnungen.
    app.include_router(customers.router, prefix=prefix)
    # Fehlerhilfe: Fehlerbild-Bibliothek und optionale Gegenmaßnahmen.
    app.include_router(error_help.router, prefix=prefix)
    # Zeitraffer: aufbewahrte Schichtbilder als MP4 rendern.
    app.include_router(timelapse_export.router, prefix=prefix)
    # Automatische Umverteilung eines gescheiterten Auftrags (einmal, anderes Gerät).
    app.include_router(auto_requeue.router, prefix=prefix)
    # Nachbestellvorschlag aus Verbrauchsprognose, Lieferant und Preis.
    app.include_router(reorder.router, prefix=prefix)
    # Öffentlicher Angebots-Link mit Zusage/Ablehnung (Seite ohne Anmeldung).
    app.include_router(quote_share.router, prefix=prefix)
    # Einmess-Assistent für den Plattenwechsel (Messwerte, Sperre, Protokoll).
    app.include_router(plate_wizard.router, prefix=prefix)
    # Globale Suche für die Befehlspalette (Strg+K): Drucker, Bibliothek, Archiv, Warteschlange.
    app.include_router(search.router, prefix=prefix)
    # Browser-Meldungen: VAPID-Schlüssel, Abo, Testversand.
    app.include_router(push.router, prefix=prefix)

    # PrintLab v2.0 Enterprise & Infrastructure Erweiterungen
    app.include_router(fleet.router, prefix=prefix)
    app.include_router(maintenance_wear.router, prefix=prefix)
    app.include_router(ha_discovery_route.router, prefix=prefix)
    app.include_router(customer_portal_route.router, prefix=prefix)
    app.include_router(customer_tracking_route.router, prefix=prefix)
    app.include_router(webhooks_outbound.router, prefix=prefix)
    app.include_router(quality.router, prefix=prefix)
    app.include_router(accounting.router, prefix=prefix)
    app.include_router(kiosk.router, prefix=prefix)
    app.include_router(maintenance_flow_route.router, prefix=prefix)
    app.include_router(hardware_scale_scanner.router, prefix=prefix)
    app.include_router(auto_ejector_route.router, prefix=prefix)
    app.include_router(plate_clearance_route.router, prefix=prefix)
    app.include_router(ecommerce_bridge_route.router, prefix=prefix)
    app.include_router(farm_mesh_route.router, prefix=prefix)
    app.include_router(plate_station_route.router, prefix=prefix)
    app.include_router(edge_vision_route.router, prefix=prefix)
    app.include_router(finished_goods_route.router, prefix=prefix)
    app.include_router(external_printers_route.router, prefix=prefix)
    app.include_router(plugins_route.router, prefix=prefix)
    app.include_router(energy_tariff_route.router, prefix=prefix)
    app.include_router(queue_precheck_route.router, prefix=prefix)
