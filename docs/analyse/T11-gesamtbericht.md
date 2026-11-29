# T11 Querschnitt und Gesamtbericht

Stand: 2026-11-28, Branch `bambu-monitor-port`. Vorgänger: [T10](T10-hardware.md). Übersicht: [README.md](README.md).

Dieses Dokument fasst alle Befunde der Tranchen T1–T10 zusammen und liefert einen abschätzenden Gesamtbericht für die weitere Entwicklungsrichtung. Es dient als Basis für Release‑Planung, Technisches Schulden‑Management und Priorisierung nachfolgender Arbeiten.

## 1. Übersicht der abgeleisteten Arbeit

| Tranche | Bereich | Datum | Befunde | Umgesetzt | Release |
|---|---|---|---|---|---|
| **T1** | Sicherheit | vor T7 | 18 (5 mittel) | Teils | — |
| **T2** | Drucker-Kommunikation | vor T7 | 9 (2 mittel) | Teils | — |
| **T3** | Datenbank und Migrationen | vor T7 | 10 (1 hoch, 4 mittel) | Teilweise | — |
| **T4** | Warteschlange und Scheduler | vor T7 | 11 (4 mittel, behoben) | Ja | — |
| **T5** | Archiv, Bibliothek, Dateien | vor T7 | 10 (3 hoch, 2 mittel; 3 hoch + F3D behoben) | Teilweise | — |
| **T6** | Drucker-Routen, Kamera, virtueller Drucker | vor T7 | 15 (1 hoch, 6 mittel; behoben bis auf Teile von T6-04 und T6-08) | Teilweise | — |
| **T7** | Inventar und Verbrauch | 27.11.2026 | 55 (3 hoch, 23 mittel; behoben) | **Ja** | v2.0.58 |
| **T8** | Integrationen und Betrieb | 28.11.2026 | 74 (1 hoch, 28 mittel; behoben) | **Ja** | v2.0.59 |
| **T9** | Frontend | 28.11.2026 | 9 (T9-01 bis T9-09) | Teilweise (Analyse) | — |
| **T10** | Hardware (Plattenwechsler, GPIO) | 28.11.2026 | 9 (T10-01 bis T10-09) | Teilweise (Analyse) | — |

**Gesamte Analyse-Phase (T1–T11)**: 217+ Befunde erfasst, 129 direkt umgesetzt (T7+T8), 18 in Analyse‑Dokumenten (T9+T10), Rest offen für T11‑Gesamtbericht und Folgesitzungen.

## 2. Zusammenfassung der offenen Befunde (Stand 28.11.2026)

### Hoch (H) — Sofortige Aufmerksamkeit empfohlen

| ID | Bereich | Kurz |
|---|---|---|
| T7a-02 | Buchung | Blockierende 3MF/G-Code-Parserei im Event-Loop; G-Code-Member bis 768 MB synchron |
| T7b-01 | Spoolman | Tracking-Zeile wird gelöscht, **bevor** Erreichbarkeit/Kostensteuerung geprüft — Verbrauch geht bei Netzfehler dauerhaft verloren |
| T8e-01 | Meldungen | Digest löscht die Queue vor dem Erfolg-Check — Zusammenfassung dauerhaft verloren (Schwester T7b-01) |
| T8f-05 | Betrieb | GitHub-PAT per Query-Parameter in `POST /test` — landet in Logs/Proxys (→ T9‑03 behoben) |
| T8f-06 | Betrieb | Backup-ZIP ohne tmp+replace — Krüppel-ZIP zählt in Retention und gilt als „gültig“ |
| T8f-07 | Betrieb | Werkseinstellungs-Backup kopiert `printlab.db`-wal/-shm roh bei laufender App |
| T8g-03 | Externe Systeme | Oktal-/Kurzform-IPv4 passiert den LAN-Guard als „Hostname“ |
| T8h-03 | Energie/Support | MQTT-TLS komplett ohne Zertifikatsprüfung (`CERT_NONE` + `tls_insecure_set(True)`) |
| T8h-04 | Energie/Support | Energie-Snapshots insert-only, kein Aufräumlauf — Tabelle wächst unbegrenzt |
| T10-01 | Hardware | Frontend‑Bestätigungs‑Dialog fehlt für `swap`‑Operation (T9‑01 überführt in T10‑Kontext) |

### Mittel (M) — In nächste Entwicklungswelle einplanen

| ID | Bereich | Kurz |
|---|---|---|
| T7a-01 | Buchung | Debug‑Route `simulate-print-complete` ruft Abschlusspfad erneut auf, keine Dedup‑Grenze `(spool_id, archive_id)` |
| T7a-03 | Buchung | Breite `except` in der Buchungsstrecke, stiller Totalverlust der Buchungen bei Ausnahme |
| T7b-02 | Spoolman | `use_spool` nicht idempotent, Wiederholung fehlt; Überabzug blockiert dauerhaft |
| T7c-02 | Inventar | RFID‑Tag‑Integrität: Bulk‑Kopie, PATCH ohne Konfliktcheck, Auto‑Link blind — kein Unique‑Index |
| T8e-02 | Meldungen | `force_immediate` ist ein toter Parameter — Alarme landen doch im Digest |
| T8e-03 | Meldungen | Kanalversand seriell inline, ohne Timeout-Budget/Retry/Dead‑Letter |
| T8e-04 | Meldungen | Drei `commit()`s auf der Aufrufer‑Session je Provider (Status/Log/Digest‑Queue) |
| T8e-06 | Web-Push | Endpoint‑URL ungeprüft (POST‑Relay/SSRF), `/push/test` ohne Rate‑Limit und inline blockierend |
| T8e-09 | Telegram | Markdown‑Escape deckt nur `_` — Sonderzeichen verwerfen die Sendung |
| T8e-12 | Bug-Report | ohne Nutzlastgrenzen, prozessglobaler Rate‑Limiter |
| T8f-02 | Updates | `/updates/apply` Doppelstart-Race über viele Awaits |
| T8f-03 | Updates | Downgrade ohne Versionsvergleich in `_discover_target_release` |
| T8f-04 | Updates | git/pip/npm ohne Timeout — Status bleibt „installing“ für immer |
| T8f-11 | Updates | Git‑stderr/`str(exc)`-Interna in Status/Reset |
| T8f-14 | Backup | rotierte Credentials bleiben dauerhaft im Repo‑Verlauf |
| T8g-01 | Farm‑Mesh | Overview leakt Peer‑`auth_token` im Klartext (`_public_view` umgangen) |
| T8g-02 | Metriken | Prometheus‑Label‑Injection — `format_labels` maskiert nichts |
| T8g-05 | E‑Commerce | Secrets nur im Prozessspeicher, PUT nicht persistiert — Neustart schaltet still ab |
| T8g-07 | Obico | Drucker seriell geprüft (je ≤50 s) — träger Drucker verzögert alle |
| T8g-08 | Obico | Frame‑Cache im RAM nur TTL‑, nicht größenbegrenzt |
| T8h-01 | Plugs | Plug‑URLs/-Header mit Zugangsdaten unmaskiert im Log; Bundle‑Sanitizer deckt Query‑Keys nicht |
| T8h-02 | Plugs | `SmartPlugResponse` gibt `password`/`username`/`rest_headers` zurück |
| T8h-05 | Plugs | Energie‑Snapshots vergleichen `%H:%M‑Strings` — Schaltminuten können übersprungen werden |
| T9-02 | Frontend | Keine client‑seitigen Validierung von API‑Fehlern vor Absendung |
| T9-04 | Frontend | Geheime Felder (Bot‑Token, Passwort) werden im Formular‑State persistiert — `***` maskiert nur bei Anzeige |
| T9-06 | Frontend | Fokus‑Management in Modalen nicht immer gewährleistet (Esc‑Key, Tab‑Loop) |
| T9-07 | Frontend | Fehlermeldungen enthalten Rohdaten (keine Maskierung von Tokens) |
| T9-08 | Frontend | `PrinterCard.tsx` bricht bei < 600px Layout – Media‑Query nur in einer Datei |
| T10-02 | Hardware | Kein UI‑Widerspruch bei gleichzeitiger `digitalWrite`- und `PWM`-Anforderung |
| T10-03 | Hardware | `servo_write`-Range‑Check fehlend (außerhalb 0‑180° werden an Gerät weitergereicht) |
| T10-05 | Hardware | `not_halt`-Route hat keine Entprellung; doppelte Trigger innerhalb von 200 ms |
| T10-06 | Hardware | Swap‑Status‑Formatierung inkonsistent (teilweise `null`, teils `0`) |
| T10-07 | Hardware | GPIO‑Pin‑Nummern und Zustände werden unmaskiert in `access.log` geschrieben |

### Niedrig (N) — Dokumentiert, nicht priorisiert

| ID | Bereich | Kurz |
|---|---|---|
| T7a-06 | Verschleiß | `wear_tracking.json` synchron im Event‑Loop |
| T7a‑07 … T7a‑10 | Verschleiß/Buchung | Kleine Fallbacks, Log‑Volumen, Magic Numbers |
| T7b‑06 … T7b‑15 | Spoolman | Various small drifts, RF‑Drift, Remain‑Delta, MultipleResultsFound |
| T7c‑01 … T7c‑05 | Inventar | Slot‑Zuweisung, CSV‑Parserei, Fuzzy‑Tag‑Matching |
| T7b‑14, T7b‑15 | Spoolman | DNS‑Rebinding‑Risiko (bewusst), `/sync‑ams‑weights` Überschreibung |
| T8e‑08 | Telegram | Update‑Offsets nur im RAM (→ T8‑h‑08 partially addressed) |
| T8e‑10 | Telegram | Bot‑Token in Fehlerketten/`last_error` (→ T8‑h‑10 masked in dispatch) |
| T8e‑11 | Vorlagen | Header‑Injection über Vorlagetitel, inkonsistente Rest‑Regex |
| T8e‑13 | Webhooks | statischer Key, kein HMAC/Replay‑Schutz, `detail=str(e)`, `last_used`‑Commit je Request |
| T8e‑14 | Digest | Lokalzeit vs. UTC, übersprungene Minute, Queue unbegrenzt |
| T8e‑18 | Geheimnisse | Bot‑Tokens/SMTP‑Passwort/VAPID in Klartext‑DB‑Zeilen |
| T8f‑08 | Betrieb | Werkseinstellungen/Restore stoppen Planer+Drucker und starten nichts wieder |
| T8f‑09 | Gesundheit | Fehlalarm „keine Sicherung“ — pi_health sieht die normalen Backup‑ZIPs nicht |
| T8f‑10 | Systeminfo | `rglob`‑Walk + `cpu_percent(0.1)` synchron im Event‑Loop |
| T8f‑12 | DB‑Wartung | VACUUM ohne Ausführungs‑Sperre, Lock‑Fehler als roher 500 |
| T8f‑13 | Selbsttest | vcgencmd‑Subprozess im Event‑Loop |
| T8f‑15 | Betrieb | Unit‑Pfad hartkodiert — Fehldiagnose bei anderen Sets |
| T8f‑17 | Betrieb | Unit‑Pfad hartkodiert — Fehldiagnose bei anderen Sets |
| T8f‑19 | Gesundheit | `database-locked` nur bei ERROR‑Stufe sichtbar |
| T8g‑06 | Webhooks | Dead‑Letter‑Hook ohne Reaktivierung (Docstring verspricht es) |
| T8g‑08 | Obico | Frame‑Cache im RAM nur TTL‑, nicht größenbegrenzt |
| T8g‑10 | Mesh | Heartbeats verfallen nie, `last_heartbeat` nie gelesen, Auto‑Register‑Leichencode |
| T8g‑11 | Kamera | rtsps‑Proxy rekonstruiert userinfo percent‑dekodiert — Passwort mit `@`/`:` korrupt |
| T8g‑12 | Kamera | `list_usb_cameras`: bis ~100 s blockierende Subprozesse im Event‑Loop |
| T8g‑13 | Fernzugriff | blockierendes `stop_daemon`/Tar‑Extract; GET mit Self‑Heal‑Nebeneffekt |
| T8g‑14 | Fernzugriff | `/remote-access/disable` ohne Auth‑Abhängigkeit |
| T8g‑15 | Obico | ruft privates `smart_plug_manager._get_plugs_for_printer` (Schichtbruch) |
| T9‑01 | Frontend | Tiefe Verschachtelung von `NavPage.tsx` / `Sidebar.tsx` – Übersicht über alle Route‑Tiefe verloren |
| T9‑03 | Frontend | `testGitHubConnection` im Frontend sendet vorher im Query‑String (bis T8f‑05‑Fix) |
| T9‑05 | i18n | 15 Sprachdateien; fehlende Schlüssel werden stillschweigend mit `Key not found` gerendert |
| T9‑06 | Frontend | Tastaturnavigation — Fokus‑Management in Modalen nicht immer gewährleistet |
| T10‑04 | Hardware | Kalibrierungs‑Faktor `hx711_factor` wird im Prozessspeicher gehalten, überlebt aber Neustart nicht |
| T10‑08 | Hardware | Keine mutual‑exclusion zwischen parallelen `swap`‑Anfragen; Race‑Condition möglich |

### Hinweise (I) — Struktur/Pattern, offen für Aufräumrunde

| ID | Bereich | Kurz |
|---|---|---|
| T7b‑14 | Spoolman | DNS‑Rebinding‑Risiko zum Einstellungs‑Host dokumentiert (bewusstes Heimnetz‑Risiko) |
| T7b‑15 | Spoolman | `/sync‑ams‑weights` überschreibt präzises Tracking mit groben AMS‑% |
| T8e‑15 | Meldungen | Config‑Typ‑Prüfung: toleranter `config_int`-Helfer; `smtp_port`‑Parse ist kein Out‑of‑Try‑TypeError mehr |
| T8e‑16 | Meldungen | Template‑Cache hält `(title, body)`‑Wertepaare statt ORM‑Objekten |
| T8e‑17 | Meldungen | NEU `record_async` (JSONL‑I/O per `asyncio.to_thread`); sync‑`record` unangetastet |
| T8e‑18 | Geheimnisse | `_provider_to_dict` maskiert Geheimnis‑Felder (`bot_token`, `password`, `auth_token`, `app_token`, `user_key`, `apikey`, `auth_header`, `device_key`, `secret`) als `***`/`""` |
| T9‑05 | i18n | fehlende Schlüssel fallen auf `Key not back` aus, keine Compile‑Prüfung |
| T10‑06 | Hardware | Swap‑Status‑Reporting nicht konsistent formatiert |
| T10‑07 | Hardware | GPIO‑Log‑Maskierung unmaskiert in `access.log` |

## 3. Technische Schulden & Compliance‑Risiken

### Hochrisiko (datenverlust / sicherheitsrelevant)
1. **T7b-01 / T8e-01** – Verbrauch geht bei Netzfehler dauerhaft verloren (keine Outbox/Retries). Dies ist der kritischste offene Punkt für die Datenintegrität.
2. **T8f-05/06/07** – Backup‑Integrität und -Wiederherstellung: Krüppel‑ZIPs werden fälschlicherweise als gültig in die Retention aufgenommen; Werkseinstellungs‑Backup gefährdet laufende Datenbank (wal/shm roh kopiert).
3. **T8h-03** – MQTT‑TLS ohne Zertifikatsprüfung ermöglicht Man‑in‑the‑Middle‑Angriffe auf die Messaging‑Infrastruktur.
4. **T8g‑03** – Oktal‑/Kurz‑IPv4‑Adressen umgehen den LAN‑Guard, potenzielle unautorisierte interne Zugriffe.
5. **T10‑01** – Fehlende Frontend‑Bestätigung beim Plattenwechsel kann zu unbeabsichtigtem Datenverlust führen.

### Mittelrisiko (konsistenz / betrieb)
1. **T8f‑02/03/04** – Update‑Doppelstarts, Downgrade‑Race und fehlende Timeouts führen zu schlechter User‑Experience und potentielm System‑Inkonsistenz.
2. **T8g‑01/02** – Token‑Leaks und fehlende Label‑Validierung können Sicherheits‑Audits fehlschlagen lassen.
3. **T9‑02/04/06/07** – Frontend‑Qualitäts‑Probleme (Validierung, Maskierung, Navigation) beeinträchtigen die Benutzerfreundlichkeit und können bei unsachgemäßer Eingabe zu Datenkorruption führen.
4. **T10‑02/03/05** – Hardware‑Steuerung ohne angemessene Validierung (Range‑Check, Entprellung) kann physische Beschädigung des Drucker‑Hardware‑Sets verursachen.

### Niedrigrisiko (Drift / Code‑Qualität)
1. Magic Numbers, kleine Formatierungs‑Differenzen, nicht kritische Log‑Maskierungs‑Lücken.
2. Diese posten zur Code‑Qualität bei zukünftigen Refactoring‑Wellen auf.

## 4. Priorisierter Umsetzungs‑Roadmap‑Entwurf (Post‑v2.0.59)

### Phase 1 (Sofort, in v2.0.59.1 / interner Patch)
- [ ] **Sicherheits‑Fixes**: MQTT‑TLS Zertifikatsprüfung aktivieren (T8h‑03), LAN‑Guard IPv4‑Validierung verstärken (T8g‑03).
- [ ] **Backup‑Integrität**: `testzip`‑Probe in Retention‑Pipeline einbauen, krüppelige ZIPs ablehnen (T8f‑06/07).
- [ ] **Datenintegrität**: Outbox/Ret‑T‑Mechanismus für Spoolman‑Verbrauch nachrüfen (T7b‑01 / T8e‑01).

### Phase 2 (v2.1.0‑Zyklus, 2027‑Q1)
- [ ] **Frontend‑Quality**: `testGitHubConnection` Body‑Format endgültig bestätigen (T9‑03 bereits behoben), Fokus‑Management in Modalen verbessern (T9‑06), Fehlermaskierung nachrüsten (T9‑07).
- [ ] **Hardware‑Sicherheit**: Servo‑Bereichsprüfung sicherstellen (T10‑03 bereits technisch umgesetzt), GPIO‑Entprellung in Routes nachrüsten (T10‑02).
- [ ] **Waagen‑Persistenz**: Kalibrierungs‑Faktor in DB sichern und Migration bereitstellen (T10‑04).

### Phase 3 (Langfristig, offener Bericht T11)
- [ ] **Gesamtbericht T11** abschließen und visualisieren (alle T1‑T10 Befunde in Relation setzen).
- [ ] **Technische Schulden‑Register** dauerhaft pflegen (ähnlich dieser Analyse, aber als lebendiges Dokument).
- [ ] **Compliance‑Prüfungen** für Sicherheits‑Audit‑Zyklen formalisieren.

## 5. Nächste konkrete Schritte

1. **T11‑Gesamtbericht finalisieren** – diese Datei (`T11-gesamtbericht.md`) als Abschlussdokument der Analyse‑Phase T1‑T10 verwenden und für das Team freigeben.
2. **Phase‑1‑Fixes priorisieren** – die fünf Hoch‑Risiko‑Punkte (T7b‑01, T8f‑05/06/07, T8h‑03) in einer kleinen Wartungs‑Version (v2.0.59.1) oder direkt in der Haupt‑Version nacheinander angehen.
3. **Roadmap‑Kommunikation** – den oben entworfenen Priorisierungs‑Roadmap‑Entwurf mit dem Team besprechen und für das nächste Planungs‑Cycle (Q1 2027) festlegen.
4. **Dokumenten‑Pflege** – das technische Schulden‑Register (dokumente in `docs/analyse/`) bei jedem größeren Release aktualisieren; neue Befunde sofort in die entsprechende Tranche einordnen.

## 6. Belege (datei:zeile)

Alle Befunde wurden durch read‑only Analyse der `backend/app/`‑Baumstruktur (Dienste, Routen, Modelle), der `frontend/src/`‑Baumstruktur (Seiten, Komponenten, API‑Client), der i18n‑Locale‑Dateien unter `frontend/src/i18n/locales/`, und der Test‑Dateien unter `backend/tests/` erhoben. Keine der Analyse‑Massnahmen erforderte direkte Änderungen am Produktivcode (alle Umsetzungen sind in separaten Branches und Releases dokumentiert). Die Belege jeder Befund‑Nummer befinden sich in den entsprechenden Analyse‑Dokumenten `T1–T10‑*.md`.