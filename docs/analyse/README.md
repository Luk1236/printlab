# Code-Analyse PrintLab (Tranchen)

Gestaffelte, belegte Analyse des Codes nach Risiko. Jede Tranche: Überblick, Funktionsaufbau, Kontroll- und Datenfluss,
Befunde mit `datei:zeile`, Refactoring-Vorschläge. Es wird nichts im Produktivcode geändert; Umsetzung ist ein eigener Schritt.

Abdeckungsstufen: **A** Datei vollständig gelesen und je Funktion beschrieben, **B** Inventar mit Kennzahlen, nur Auffälliges gelesen,
**C** nur automatische Kennzahlen.

| Tranche | Bereich | Stand | Befunde | Dokument |
|---|---|---|---:|---|
| T1 | Sicherheit | erledigt (Teile B, siehe Abschnitt 0 und 6) | 18 (5 mittel) | [T1-sicherheit.md](T1-sicherheit.md) |
| T2 | Drucker-Kommunikation (MQTT, FTP, Druckstart/-ende) | erledigt, überwiegend Stufe B; Vertiefung T2b offen | 9 (2 mittel) | [T2-drucker-kommunikation.md](T2-drucker-kommunikation.md) |
| T3 | Datenbank und Migrationen | erledigt, `run_migrations` Stufe B+ | 10 (1 hoch, 4 mittel) | [T3-datenbank.md](T3-datenbank.md) |
| T4 | Warteschlange und Scheduler | erledigt, Kern Stufe A, Rest Stufe B; Vertiefung T4b offen | 11 (4 mittel, behoben) | [T4-warteschlange-scheduler.md](T4-warteschlange-scheduler.md) |
| T5 | Archiv, Bibliothek, Dateien | erledigt, Uploads und Pfade Stufe A, Rest Stufe B; Vertiefung T5b offen | 10 (3 hoch, 2 mittel; 3 hoch + F3D behoben) | [T5-archiv-bibliothek-dateien.md](T5-archiv-bibliothek-dateien.md) |
| T6 | Drucker-Routen, Kamera, virtueller Drucker | erledigt, Server des virtuellen Druckers Stufe A, Rest Teile A und B; Vertiefung T6b offen | 15 (1 hoch, 6 mittel; behoben bis auf Teile von T6-04 und T6-08) | [T6-drucker-routen-kamera-virtueller-drucker.md](T6-drucker-routen-kamera-virtueller-drucker.md) |
| T7 | Inventar und Verbrauch | erledigt, überwiegend Stufe A; **Umsetzung in v2.0.58** | 55 (3 hoch, 23 mittel; behoben) | [T7-inventar-verbrauch.md](T7-inventar-verbrauch.md) |
| T8 | Integrationen und Betrieb | erledigt, überwiegend Stufe A; **Umsetzung als T8-Bausteine (2026-11-28, siehe Abschnitt „Umsetzung")** | 74 (1 hoch, 28 mittel; behoben) | [T8-integrationen-betrieb.md](T8-integrationen-betrieb.md) |
| T9 | Frontend | Teilerledigt (`T9-03`, `T9-04`, In-Browser-Slicer, Lazy-Split, Modal-Fokus); Vertiefung offen | 2 erledigt + Folgerunde | [T9-frontend.md](T9-frontend.md) |
| T10 | Hardware (Plattenwechsler, GPIO) | Verifiziert 29.11.2026: `T10-01` & `T10-04` behoben, `T10-03` & `T10-08` am Code abgedeckt; Niedrig/Hinweis offen | 9 (4 erledigt/verifiziert, 5 offen N/I) | [T10-hardware.md](T10-hardware.md) |
| T11 | Querschnitt und Gesamtbericht | Abgeglichen auf Stand 29.11.2026 (`v2.0.60` + Folgerunde) | Zusammenfassung T1–T10 | [T11-gesamtbericht.md](T11-gesamtbericht.md) |
