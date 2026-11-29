# T11 Querschnitt und Gesamtbericht

Stand: 2026-11-29 (nach `v2.0.60` + Folgerunde bis `ef20e8356`), Branch `bambu-monitor-port`. Vorgänger: [T10](T10-hardware.md). Übersicht: [README.md](README.md).

Dieses Dokument fasst den Stand der Analyse-Tranchen T1–T10 zusammen und trennt die bereits umgesetzten Befunde sauber von den noch offenen Restpunkten. Es dient als gemeinsame Basis für Release-Planung, technisches Schulden-Management und Hardware-Abnahme.

## 1. Übersicht der Tranchen T1–T10

| Tranche | Bereich | Stand | Befunde | Umgesetzt / Verifiziert | Release |
|---|---|---|---|---|---|
| **T1** | Sicherheit | Teils Stufe B | 18 (5 mittel) | Teils | — |
| **T2** | Drucker-Kommunikation | überwiegend Stufe B (T2b offen) | 9 (2 mittel) | Teils | — |
| **T3** | Datenbank und Migrationen | `run_migrations` Stufe B+ | 10 (1 hoch, 4 mittel) | Teilweise | — |
| **T4** | Warteschlange und Scheduler | Kern Stufe A, Rest Stufe B (T4b offen) | 11 (4 mittel) | **Ja** | — |
| **T5** | Archiv, Bibliothek, Dateien | Uploads/Pfade Stufe A (T5b offen) | 10 (3 hoch, 2 mittel) | 3 hoch + F3D behoben, Rest teils | — |
| **T6** | Drucker-Routen, Kamera, virtueller Drucker | VP-Server Stufe A (T6b offen) | 15 (1 hoch, 6 mittel) | Behoben bis auf Teile von T6-04 / T6-08 | — |
| **T7** | Inventar und Verbrauch | überwiegend Stufe A | 55 (3 hoch, 23 mittel) | **Ja** (vollständig) | v2.0.58 |
| **T8** | Integrationen und Betrieb | überwiegend Stufe A | 74 (1 hoch, 28 mittel) | **Ja** (vollständig) | v2.0.59 |
| **T9** | Frontend | verifizierte Schwerpunkte (Vertiefung offen) | T9-03, T9-04, In-Browser-Slicer, Lazy-Split, Modal-Fokus | T9-03/04, Lazy-Split, `useFocusTrap` (Custom-Modals), i18n-Parität in CI **erledigt** | v2.0.59 / v2.0.60+ |
| **T10** | Hardware (Plattenwechsler, GPIO, Waage) | Stufe A (verifiziert 29.11.2026) | 9 (1 hoch, 3 mittel, 3 niedrig, 2 Hinweis) | T10-01 + T10-04 behoben; T10-03 & T10-08 am Code verifiziert | v2.0.59 / v2.0.60 |

## 2. Erledigte Hoch- und Mittelrisiken (v2.0.58–v2.0.60 + Folgerunde)

Alle in T7, T8 sowie die verifizierten Hoch-/Mittelpunkte aus T9/T10 sind umgesetzt (Details und Belege in `CHANGELOG.md`, `T7-inventar-verbrauch.md`, `T8-integrationen-betrieb.md`, `T9-frontend.md`, `T10-hardware.md`):

- **Inventar & Verbrauch (T7, v2.0.58):**
  - `T7a-01` / `T7a-02`: Doppelbuchungsschutz, `simulate-print-complete` nur noch unter `DEBUG=true` ohne Buchung, 3MF/G-Code-Parserei über `asyncio.to_thread` und zeilenweises Streaming.
  - `T7b-01` / `T7b-02`: Spoolman-Outbox in `active_print_spoolman` mit Retry/Backoff und idempotentem `use_spool_idempotent`.
  - `T7c-02`: Partieller Unique-Index für aktive RFID-Tags + Konfliktprüfung.
  - `T7d-03` (Folgerunde nach v2.0.60): SpoolBuddy-Geräte-Digest-Vergleich konstant-zeitlich über `hmac.compare_digest`.
- **Integrationen & Betrieb (T8, v2.0.59 + Folgerunde):**
  - `T8e-01`–`T8e-04`, `T8e-06`: Digest-Queue leert erst nach bestätigter Zustellung, `force_immediate` greift, 45-s-Kanalbudget mit Retry/Dead-Letter, Web-Push gegen SSRF-Guard geprüft, VAPID-Hauptschlüssel per `secret_codec` verschlüsselt (Folgerunde nach v2.0.60).
  - `T8f-02`–`T8f-07`: Update-Doppellauf-/Downgrade-Sperre (409) + 600-s-Timeout; GitHub-PAT im JSON-Body; Staged-Backup-ZIP mit `testzip`-Integritätsprobe; Werkseinstellungs-Backup via SQLite-Backup-API + Wiederanlauf von Planer/Druckern.
  - `T8g-01`–`T8g-05`, `T8h-01`–`T8h-05`: Farm-Mesh `_public_view` bereinigt, Prometheus-Labels maskiert, LAN-Guard erkennt Oktal-/Kurzform-IPv4, E-Commerce-Secrets persistent, `SmartPlugResponse` ohne Zugangsdaten, MQTT-TLS mit `CERT_REQUIRED`, Energie-Snapshot-Retention (180 Tage), Schaltplaner auf Tagesminuten umgestellt.
- **Frontend (T9, v2.0.59–v2.0.60+):**
  - `T9-03` (`testGitHubConnection` Body) & `T9-04` (`_resolve_masked_secrets` + ID-Testroute) behoben.
  - `SettingsPage.tsx` per `React.lazy` gesplittet (−23 % Einstiegs-Chunk).
  - `useFocusTrap` in `AddNotificationModal` und `AddSmartPlugModal` nachgezogen; i18n-Parität (`check-i18n-parity.mjs`) läuft bereits in der CI (`test:run`).
  - In-Browser-Slicer (`three-slicer` 0.4.4) inkl. Archiv-Wiederslicen, Multithread-Opt-in (`PRINTLAB_CROSS_ORIGIN_ISOLATION=1`) und sicherer Multi-Platten-Verweigerung abgeschlossen.
- **Hardware (T10, v2.0.59–v2.0.60):**
  - `T10-01`: Bestätigungsdialog (`confirmPlateSwap`, 15 Sprachen) am Button „Platte wechseln“ in `MaintenanceProgramsCard.tsx`.
  - `T10-03` & `T10-08`: Servo-Bereichsprüfung (`gpio_hardware.py:240,256`) und pro-Drucker-Swap-Mutex (`hardware_extension.py:288–298,420,461,613`) am Code verifiziert (kein Offenpunkt).
  - `T10-04`: Waagen-Kalibrierung atomar in `data/hx711_scale.json` persistiert.

## 3. Tatsächlich noch offen (Stand 29.11.2026)

### A. Software / Code-Analyse
1. **T9 Frontend-Vertiefung** ([`T9-frontend.md`](T9-frontend.md)):
   - Weitere UI-Verträge gegen T7/T8-Migrationsänderungen gegenprüfen (z. B. `/github-backup/test-stored`).
   - Vollständige Prüfung des Fokus-Managements über verbleibende Modale (Esc, Tab-Loop).
   - Design/Umsetzung der rollen-erhaltenden Vorschau im `SliceModal` aus `result.layers` (Container-Member `Metadata/plate_1.toolpaths`).
   - Verbleibende Entwurfs-Themen (clientseitige Validierung/Fehlermaskierung, `PrinterCard.tsx` unter `< 600 px`) am aktuellen Code gegenprüfen, bevor daraus Umsetzungstickets werden.
2. **T10 Hardware — bewusst zurückgestellte Niedrig-/Hinweis-Punkte** ([`T10-hardware.md`](T10-hardware.md)):
   - `T10-02` (gleichzeitige `digitalWrite`/PWM-Anforderung), `T10-05` (`not_halt`-Entprellung), `T10-06` (Swap-Status-Formatierung), `T10-07` (GPIO-Log-Maskierung), `T10-09` (HX711-Drift-Erkennung).
3. **T1–T6 Restpunkte & Vertiefungen** ([`README.md`](README.md)):
   - Teile von `T6-04` und `T6-08`; optionale Tiefenprüfungen `T2b`, `T4b`, `T5b`, `T6b`.
4. **Dateigrößen-Budget** (`backend/tests/unit/test_file_size_budget.py`):
   - `print_scheduler.py` (`stock_alerts`), `printers.py` (`printer_objects`), `endpoints.ts` (`slicer_endpoints`) und `QueuePage.tsx` (`utils/queueItemHelpers` + `QueueStatusBadge`) wurden am 29.11.2026 entlastet.
   - Nächste knappe Kandidaten: `archives.py` (5 544 / 5 550), `ArchivesPage.tsx` (4 750 / 4 760), `ProfilesPage.tsx` (3 055 / 3 075), `PrinterCard.tsx` (4 979 / 5 000).

### B. Betrieb, Infrastruktur & Hardware-Abnahme
1. **Hardware-Abnahme am echten Gerät** ([`docs/ABNAHME-PI.md`](../ABNAHME-PI.md), [`TODO.md`](../../TODO.md)):
   - Schrank-Teleskop-Plattenwechsler inkl. Einmess-Assistent, Tür-Servo mit Endschaltern, Not-Halt, Kamera-Einmessung, Fehlerhilfe-Trockenlauf (PLA/ABS), Ollama-Latenz auf dem Pi 5.
2. **Betrieb & Rechtliches:**
   - ARM-Docker-Image auf Pi 4/5 starten und verifizieren; GitHub-Konto-Absicherung, externes Backup-Ziel (`PRINTLAB_BACKUP_TARGET`), Tailscale-HTTPS, SSD statt SD-Karte.
   - Steuerrechtliche Prüfung von XRechnung 3.0 / ZUGFeRD 2.2 vor Erstversand; Gegenlesen der 13 Nebensprachen.

## 4. Priorisierte nächste Schritte

1. **T9-Restprüfung abschließen** — verbleibende UI-Endpunkt-Verträge und Modal-Fokus-Abdeckung prüfen, `SliceModal`-Layer-Vorschau entscheiden.
2. **Größenbudget weiter abbauen** — nächste Schnitte bei `archives.py` und `ArchivesPage.tsx` einplanen, bevor neue Features dort landen.
3. **Hardware-Abnahme auf dem Pi 5 durchführen** — `docs/ABNAHME-PI.md` am Gerät abarbeiten.
4. **Dokumentenpflege beibehalten** — neue Analysebefunde direkt mit `Datei:Zeile`-Beleg in die jeweilige Tranche eintragen und bei Umsetzung hier abhaken.

## 5. Belege

Alle Angaben stützen sich auf `CHANGELOG.md`, `TODO.md`, die Tranchen-Dokumente `T1`–`T10` unter `docs/analyse/` sowie den Abgleich mit `backend/tests/unit/test_file_size_budget.py` am 29.11.2026.
