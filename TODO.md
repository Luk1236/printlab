# TODO — PrintLab

**Stand:** 01.12.2026, Version 2.0.70 (Auswurf-Sicherheitssperren, Plugin-Ereignisse, Plattenstation-Bedienfeld & Release-CI-Sperre) · **Basis:** Bambuddy 1.2.5.7 (AGPL-3.0, Herkunft: `NOTICE`) · **Branch:** `bambu-monitor-port`

Was fertig ist, steht mit Datum im `CHANGELOG.md`. Die ausführliche Bewertung (Risiken R1–R16, Verbesserungen, Erweiterungen)
steht in `docs/ANALYSE-2026-10-28.md`, die Abnahme in `docs/ABNAHME.md`.

## Läuft auf dem Pi (bestätigt)

PrintLab (Pi 5, nativ, systemd-Benutzerdienst), Fernzugriff über Tailscale, Updates aus der Oberfläche, Sicherung vor dem
Update mit Rückbau, Überwachung mit Meldung, Angebote mit PDF, Kamera-Einmessung, Zustand des Geräts, Anmeldung vorgeschrieben.

- [x] **Software-Erweiterungswelle P1–P5 & E1–E6 (29.11.2026):**
      - **P1:** Zweistufige Edge-Vision-Pipeline (`edge_vision_pipeline.py` + `/error-help/edge/*`, OpenCV + optionales ONNX → VLM-Eskalation).
      - **P2:** Nächste Budget-Schnitte (`archives.py` → `archive_design_files.py`, `ArchivesPage.tsx` → `archiveHelpers.ts` + `ArchiveListRow.tsx`).
      - **P3:** UI-Werkstatt-Profile (`hobby` / `workshop` / `commercial` in `sidebarLayout.ts` + `WorkspaceProfileSelector.tsx`).
      - **P4/P5:** `/github-backup/test-stored`-Vertrag in `T9-frontend.md` bestätigt; Fork-, Sync- & `static/`-Leitlinien in `docs/FORK-STRATEGIE.md`.
      - **E1–E6:** Fertigwarenlager + Order-Abgleich (`finished_goods.py`), Multi-Printer-Backends (`printer_backends/` mit Moonraker & PrusaLink), Actionable Web-Push (`web_push.py` + `sw.js`), Etsy-Webhook + DHL-Versandlabel-CSV (`ecommerce_bridge.py`), Plugin-/Hook-System + Vorschlagsablage (`plugin_hooks.py`), MCP-Entwurfs-Tools (`werkzeuge/mcp_server.py` mit `PRINTLAB_MCP_ALLOW_DRAFTS=1`).
      - *(Rein physische Abnahme am Pi 5 / P2S bleibt unter „Offen, nur mit deiner Hand oder echter Hardware“.)*

## Zuletzt erledigt (08.11. bis 27.11.2026, v2.0.31 bis v2.0.57)

Alle Einzelheiten stehen im `CHANGELOG.md`; die Kurzfassung:

| Version | Tag | Inhalt |
|---|---|---|
| v2.0.57 | 27.11. | Slice-Dialog: Cloud-Profile mit `null`-Bereichen stürzten nicht mehr ab (500); MakerWorld 422 probiert weitere Anfragevarianten; Plattenwechsler als **Schrank-Teleskop** (Maßmodell, Druckteile, eine Station für Automatik und Bedienung, Waschgang, Crash-Sperre) |
| v2.0.56 | 15.11. | `printlab-watch` überwacht den Modell-Server (Ollama) mit klarer Meldung; Plattenprüfung hält den Auftrag sichtbar und startet nach Entwarnung allein; Rechnungen: Stichtag „überfällig“ in `totals()` |
| v2.0.55 | 11.11. | Sicherheitskorrekturen aus der Code-Analyse (T3–T6): API-Schlüssel-Druckerlisten überall geprüft, virtueller Druckerserver gehärtet, Upload/Zip-Grenzen, Bewegungsbefehle ohne `nan`/`inf`, Warteschlangen-Budgets aufgeräumt (Belege in `docs/analyse/`) |
| v2.0.53–54 | 08.11. | ERP- und E-Commerce-Webhook-Brücke (Shopify, WooCommerce, SAP); Multi-Location Farm Mesh & Cloud-Relay |
| v2.0.41–52 | 08.11. | Erweiterungswelle: automatischer Bett-Auswurf, KI-Beträumung, HX711-Spulenwaage, Barcode-Handscanner, ZUGFeRD-2.2-Hybrid-PDF, DATEV-Export, Live-Kundenverfolgung, Preisstufen, Qualitätszertifikate, Kiosk-Modus, SD-Wear-Guard, Verschleißprognose für abrasive Filamente, Spül-Mengenoptimierer, Nesting/Seriensplit, OOM-/Boot-Härtung, Barrierefreiheit, Dateigrößen-Budgets, Kundenportal 2.0 |
| v2.0.31–40 | 07.–08.11. | Slicer-Preset-Manager, Rollentausch, AMS Auto-Fallback, GPIO-Taster/Not-Halt/Servo-Justierung, Schichtanalyse-Edge-Detektor |

Davor, am 07.11.2026, das Gesamtaudit: `docs/GESAMTAUDIT-2026-11-07.md`.

**Code-Analyse (Tranchen):** T1–T8 erledigt und umgesetzt; **T8 (Integrationen und Betrieb) ist am 28.11.2026
analysiert und umgesetzt** (v2.0.59, 74 Befunde — Zustell-Budget/Dead-Letter, Telegram-Open-Door zu, Update-Sperre
+ Timeouts, Backup-Integritätsprobe, Werkseinstellungen fahren den Betrieb wieder an, Mesh-Token-Leak zu,
Plug-API ohne Zugangsdaten, MQTT-TLS verifiziert). Belege und Kompromisse:
`docs/analyse/T8-integrationen-betrieb.md` (Umsetzungsabschnitt). Nächste offene Tranchen: T9 (Frontend),
T10 (Hardware), T11 (Querschnitt).

## Zuletzt erledigt (03.11.2026, Code-Review auf v2.0.1)

**Review-Härtung nach v2.0.1 → Release v2.0.2 (15 Bugfixes + Tests, Details im CHANGELOG-Abschnitt v2.0.2):**

- **Webhooks:** DNS-Prüfung zur Zustellzeit (SSRF-Rebinding), Zahlenkodierung-Hosts abgedichtet, Geheimnisse maskiert in
  Antworten, Event-Validierung (keine toten Hooks), `follow_redirects=False`, 200–299 = Erfolg, Persistenzfehler → 503,
  Registry-Deckel 200, Backpressure-Semaphor (32), Backoff-Retry (Netz/5xx/429; 4xx dauerhaft) mit Zustellhistorie pro Hook
  und Dead-Letter-Deaktivierung nach 5 Fehlern in Folge.
- **Kundenportal:** Checkout rechnet nur serverseitig registrierte Kalkulationen ab (Quote-Registry, jetzt SQLite-Tabelle
  `portal_quotes` — überlebt Neustarts), Betrag nie aus dem Request, URL-Validierung (400 vor 404),
  Stripe-Mindestbetrag, Rate-Limit (20/min Kalkulation, 6/min Checkout, per IP), Positions-Argument-Bug der
  v1.29-Route behoben (`success_url`/`customer_email`-Vertauscher).
- **Fleet:** `_gather_fleet_state` liest echte Telemetrie und Wear-Daten statt Platzhalter; Load Balancer toleriert
  kaputte Payloads; Düsentyp und Betriebsstunden aus `wear_tracker` statt `True`/`120.0`; Dispatch-/Fitness-Body über
  Pydantic-Modell `DispatchJobRequest` validiert.
- **Archiv:** Abschluss-Hooks (Verschleiß + Webhook) in einem Helfer, Feuer nur bei echtem Statuswechsel — keine doppelten
  Stundebuchungen mehr bei wiederholten `update_archive_status`-Aufrufen; Hook-Fehler sichtbar auf Warnstufe.
- **Wear-Alarm: `maintenance.wear_alert` wird jetzt wirklich gesendet** — bei Übergang OK → WARN/CRITICAL durch
  Druckbetrieb, genau einmal je Wechsel (Vorher/Nachher-Vergleich ohne Reentrant-Deadlock).
- **Not-Halt der KI:** meldet ehrlich „kein Hardware-Kanal", statt eine nutzlose Instanz zu erschaffen und Erfolg zu vortäuschen.
- **Plattenwechsel:** Betttemperatur aus der echten Quelle (`state.temperatures["bed"]`), `DEFAULT_MAX_SWAP_TEMP` statt Magiezahl.
- **Routen-Integrationstests** für alle fünf Enterprise-Router (Auth-Pfade, 400/404/429-Mapping, Maskierung,
  Body-Validierung) in `tests/integration/test_fork_routers_api.py`.

## Zuletzt erledigt (01.11.2026, in v1.21.0)

**Nachtrag v1.22.0:** Der Weg endet nicht mehr im Slicedialog: Die Fertigmeldung bietet **„Jetzt drucken“** und öffnet
den normalen Druckdialog mit dem Ergebnis. Ein nicht erreichbares Sidecar steht als gelber Hinweis auf jeder Seite, und
ein im Hintergrund gescheiterter Slice kommt als Browser-Meldung. Dazu die Leiste der Druckerliste
(`PrinterToolbar.tsx`) und die beiden Planer-Auswahlzweige (`scheduler/selection.py`) ausgelagert.

**Nachtrag v1.21.3:** Der Verbindungstest sitzt jetzt bei den Slicer-Einstellungen und nennt Adresse, Version oder
Fehlergrund — dieselbe Abfrage, die die Slice-Maske vor dem Slicen macht.

**Nachtrag v1.21.2:** Drei Meldungen aus dem Betrieb („Slicer-Standardwerte“, „Slicen fehlgeschlagen“, „nur .gcode
…“) hatten dieselbe Wurzel: Das Sidecar antwortete nicht, die Maske bot das Slicen trotzdem an, und ein 3MF-Projekt
wurde nur abgewiesen. Jetzt prüft `GET /slicer/status` vorab, nennt die Adresse und sperrt den Knopf; Fehlschläge
tragen eine übersetzte Handlungsanweisung; ein 3MF-Drop lädt hoch und öffnet den Slicedialog.

**Nachtrag v1.21.1:** Die CI meldete in der Pfadprüfung die neuen Stellen in `services/factory_reset.py`. Sie tragen
jetzt eine Begründung (`# SEC-PATH-OK:`), und der Zielordner aus der Auftragsdatei wird per `RESET_NAME_RX` geprüft,
bevor Daten dorthin wandern. Der Test selbst las die Quellen unter Windows mit cp1252 und stand deshalb auf der
Skip-Liste — er liest jetzt UTF-8 und läuft auch dort, damit solche Stellen künftig vor dem Push auffallen.

Runde „Suche, Push und Wartung“:

- **Browser-Meldungen:** `services/web_push.py` erzeugt VAPID-Schlüssel (in `settings`), verschlüsselt nach RFC 8291
  (aes128gcm, ohne Zusatzpaket) und stellt im Hintergrund zu; `routes/push.py` bietet Schlüssel, Abo, Abmelden,
  Status und Testversand. Die Karte in **Einstellungen → Benachrichtigungen** schaltet das Abo dieses Browsers;
  `public/sw.js` zeigt die Meldung und fokussiert beim Klick den passenden Tab. 7 Backend-Tests.
- **Meldungssprache wirkt:** `services/notification_texts.py` übersetzt die unveränderten Standardvorlagen der fünf
  häufigsten Druck-Ereignisse nach Deutsch, Spanisch, Französisch, Italienisch, Japanisch und Chinesisch; eigene
  Formulierungen bleiben unangetastet. 3 Tests. (Bisher nahm die Einstellung „Meldungssprache“ nur den Wert an.)
- **Globale Suche:** `GET /search` (Drucker, Bibliothek, Archiv, Warteschlange, Rechte wie die Listen) und die
  Befehlspalette `CommandPalette.tsx` mit Strg+K; Treffer öffnen die Liste mit `?search=…` (Archiv und Dateien).
  3 Integrationstests, 3 Frontend-Tests.
- **Reset zurückholen:** `factory_reset.restore` tauscht einen Reset-Ordner gegen den aktuellen Stand
  (`before-restore-…`); Routen `GET /system/factory-reset/archives` und `POST /system/factory-reset/restore`, Karte
  mit Bestätigungswort.
- **Datenbank-Wartung:** `services/db_maintenance.py`, Routen unter `/system/database` und Karte in der Wartung.
- **gzip für die Oberfläche:** `api/frontend_routes.py` komprimiert große Textdateien mit Cache und `Vary`.

Runde „Auslieferung und Karten-Dialoge“:

- **`main.py` von 11 071 auf 10 961 Zeilen:** Die Auslieferung der Oberfläche (Datei-Mounts, `manifest.json`,
  `sw.js`, `sw-register.js`, `index.html` und der Router-Catch-all) liegt in `backend/app/api/frontend_routes.py`;
  `register_frontend(app)` wird an derselben Stelle aufgerufen wie vorher, der Catch-all bleibt zuletzt. Die Grenze
  im Größenbudget ist von 11 075 auf 11 000 gesenkt.
- **Gehashte Build-Dateien bleiben im Browser:** `/assets/*` trägt jetzt `Cache-Control: public, max-age=31536000,
  immutable` — der Inhalts-Hash steht im Dateinamen, ein anderer Inhalt bekommt einen anderen Namen. Bilder, Symbole
  und Schriften (ohne Hash im Namen) bekommen einen Tag, `index.html` bleibt bei `no-cache, must-revalidate`.
  Damit entfallen beim zweiten Aufruf über Tailscale die Rückfragen für jeden Baustein. Neuer Test:
  `backend/tests/integration/test_static_asset_cache_headers.py` (Kopfzeile, 404, Mount der echten App).
- **`PrinterCard.tsx` von 6 255 auf 5 711 Zeilen:** Firmware- und Bearbeiten-Dialog liegen in
  `frontend/src/pages/PrinterCardModals.tsx` (569 Zeilen); die Karte importiert sie unverändert. Grenze im
  Größenbudget von 6 300 auf 5 750 gesenkt. Importe, die nur die Dialoge brauchten, sind mitgewandert.
- **Werkseinstellungen mit Sicherung:** `backend/app/services/factory_reset.py` sichert Datenbank und Konfiguration
  in eine ZIP-Datei, verschiebt alle Daten nach `data/reset-<Zeitstempel>/` (nichts wird gelöscht) und legt ein leeres
  Schema an; ein unterbrochener Lauf wird beim Start vor `init_db` zu Ende geführt. Neue Routen
  `GET/POST /system/factory-reset` (nur mit eingeschalteter Anmeldung, Bestätigung durch getipptes
  `ZURÜCKSETZEN`), Karte in **Einrichtung** und **Wartung → System**, 8 Backend- und 4 Frontend-Tests.
- **Einrichtung an einer Stelle:** neue Seite **/einrichtung** in der Seitenleiste („Einrichtungsassistent“) mit
  Assistent, Checkliste und Werkseinstellungen; vorher war das nur im Status-Reiter der Wartung zu finden.
- **Anleitung Punkt für Punkt:** `docs/ERSTEINRICHTUNG.md` führt von der Installation über Anmeldung, Drucker,
  Material, Meldungen, Sicherung, Updates und Fernzugriff bis zum ersten Druck — je Schritt mit Ziel, Handlung,
  Erwartung und Abbruchkriterium; dazu der Reset mit Zurückholen.
- **13 neue Texte in allen 15 Sprachen** (`factoryReset.*`); die Übersetzungsprüfung erkennt jetzt auch
  Großbuchstaben-Token außerhalb von A–Z (die Bestätigungsphrase `ZURÜCKSETZEN`).
- **Zwei veraltete TODO-Kommentare entfernt:** „TODO: translate encryption keys“ stand noch in sechs
  Sprachdateien, obwohl die Schlüssel längst übersetzt sind; der Fortschrittsbalken in `QueuePage.tsx` trägt kein
  „TODO: integrate with WebSocket“ mehr (die Werte kommen dort schon live aus der Druckerabfrage).

## Erledigt am 30.10.2026 (in v1.19.0 und v1.20.0 veröffentlicht)

Alle Befunde F1–F10 aus `docs/ANALYSE-2026-10-30.md` sind behoben (Plattenwechsel fail-closed bei Temperatur und
Tür, Aufräumen der Fehlerbilder, Magazin-Änderung ohne Teilwirkung, Einstellungen je Drucker, KI-Haushalt,
Geldrechnung in Cent) und die Verbesserungen 1–12 umgesetzt (u. a. `requirements.lock`, KI-Trefferquote je
Fehlerbild, Abbrechen im Assistenten, Filter der Fehlerbild-Sammlung). **Alle acht Erweiterungen sind umgesetzt:**
Trainingsset-Export, KI-Hinweis als eigene Meldung, öffentlicher Angebots-Link mit Zusage/Ablehnung, Zeitraffer-MP4
aus aufbewahrten Schichtbildern, automatische Umverteilung, XRechnung-XML, Nachbestellvorschlag und der
Einmess-Assistent für den Plattenwechsel. Details und Grenzen im `CHANGELOG.md`.

**Aufräumrunde danach (in v1.19.0 enthalten):**

- `_select` im Druckplaner ist nur noch eine Schleife; die beiden Zweige liegen als `_select_pinned` und
  `_select_for_model` daneben, die `continue` der Auftragsschleife sind `return` geworden.
- Alle 43 stillen `except Exception: pass` protokollieren jetzt mit `logger.debug(..., exc_info=True)`;
  das Budget in `test_error_handling_budget.py` steht auf **0**.
- Fehlerhilfe: Abstand und Höchstzahl je Druck sind in der Karte einstellbar; der Server lehnt
  „zu warm“ ≥ „zu kalt“ ab (geprüft auf der zusammengeführten Konfiguration, weil die Karte immer nur
  ein Feld schickt). Zwei neue Schlüssel in allen 15 Sprachen.
- `PrintersPage.tsx` von 9 656 auf 1 985 Zeilen: `PrinterCard.tsx` (6 255), `PrinterCardParts.tsx`
  (1 134, nur Komponenten) und `printerCardHelpers.ts` (290, Konstanten/Typen/reine Funktionen).
- `client.ts` von 9 699 auf 1 009 Zeilen: `core.ts` (270), `types.ts` (4 754), `endpoints.ts` (4 017);
  `client.ts` exportiert alles weiter, kein Import in der Oberfläche musste geändert werden.
- `Dockerfile` installiert jetzt mit `-c requirements.lock` — das Image war der letzte Ort ohne feste
  Versionen. Bauen ließ es sich hier nicht (kein Docker auf dem Rechner).
- Neues Glossar für die Gegenleser: `docs/UEBERSETZUNG-GLOSSAR.md` (Begriffe, Satzvorlagen, Prüfliste).

## Festgelegt (02.11.2026)

Releases werden gebündelt (höchstens ein Minor-Release pro Woche, davor Abnahme am Pi); Version, Tag und Release macht
genau eine Sitzung nach ausdrücklichem OK und grüner CI (`docs/VERSIONING.md`). Nächste Entwicklungsrichtung nach der
Abnahme: technische Schulden (siehe „Technisch offen“), dann KI und Fehlerhilfe am Gerät.

## Offen, nur mit deiner Hand oder echter Hardware

Am Gerät in einer Sitzung abarbeiten: [`docs/ABNAHME-PI.md`](docs/ABNAHME-PI.md) — Update, Angebots-Link, Hardware in
dieser Reihenfolge, mit Erwartungen, Abbruchkriterien und Protokoll.

- [x] **Signaturschlüssel erzeugen** und Tags signieren (`~/.ssh/printlab_signing.pub`, `data/update_allowed_signers`, Tag `v1.23.0` signiert).
- [ ] **GitHub-Konto absichern:** Passkey/2FA, alte Tokens widerrufen, Regelsatz für Tags. Erledigt: Regelsatz für den
      Branch (kein Force-Push, kein Löschen), Secret Scanning mit Push Protection, Dependabot-Sicherheitsupdates.
- [ ] **Sicherung nach außen:** USB-Stick oder NAS unter Einstellungen → Sicherung auswählen (`docs/INSTALLATION-PI.md`).
- [ ] **Meldeweg** für Ausfälle (Telegram oder ntfy) in `~/.config/printlab.env` eintragen.
- [ ] **HTTPS-Zertifikate** in der Tailscale-Verwaltung einschalten, dann „HTTPS einschalten" in PrintLab.
- [ ] **SSD** statt SD-Karte für den Pi (Warnung erscheint unter Wartung → Zustand des Geräts).
- [ ] **Hardware abnehmen:** Tür-Servo mit Endschaltern, Not-Halt, Slicer über Tailscale, Kamera-Einmessung an echten
      Fotos (Checkliste in `docs/ABNAHME-PI.md` Abschnitt 3, Mechanik in `docs/ABNAHME.md`).
- [ ] **Plattenwechsel:** Mit dem Einmess-Assistenten die Positionen an der echten Mechanik aufnehmen und daraus
      die Bewegungsfolge ableiten; erst nach Probelauf `swap` freigeben. Eine begonnene, nicht abgeschlossene
      Einmessung sperrt den Wechsel bereits (auch die Automatik). Ablauf: `docs/ABNAHME-PI.md` Abschnitte 3.2–3.5.
- [x] **E-Rechnung (XRechnung 3.0 & ZUGFeRD-Hybrid-PDF):** Pflichtfelder `BT-49`, `BT-72`, `BT-146` sowie `embed_zugferd_xml()` (`/zugferd.pdf`) implementiert und im Durchstich geprüft; vor Erstversand noch mit Steuerberatung gegenprüfen.
- [ ] **Angebots-Link und Nachbestellvorschlag erproben:** Link auf dem Mobilgerät öffnen und beantworten
      (`docs/ABNAHME-PI.md` Abschnitt 2); Lieferantenpreise pflegen und den Vorschlag gegen den tatsächlichen Verbrauch
      prüfen (auch im Spoolman-Betrieb).
- [ ] Übersetzungen der 13 Nebensprachen von Muttersprachlern gegenlesen lassen.

## Technisch offen

- [x] **T7-Befunde umsetzen** (55, davon 3 hoch) — erledigt in v2.0.58 (28.11.2026), Eintrag im `CHANGELOG.md`;
      Nebenbefunde/Kompromisse im Umsetzungsabschnitt von `docs/analyse/T7-inventar-verbrauch.md`.
- [x] **T8-Befunde umsetzen** (74, davon 1 hoch) — erledigt am 28.11.2026 (v2.0.59); Kompromisse im
      Umsetzungsabschnitt von `docs/analyse/T8-integrationen-betrieb.md`. Restpunkte für Folgesitzungen:
      API-Key-Digest-Verifizierung in `core/auth`, VAPID-Verschlüsselung, Obico-`ml_token`-Schreibseite,
      Worker-Queue für den Meldungsversand, Provider-Formular `***`-Prüfpunkt (T9).
- [x] **T9-Analyse erstellt** — `docs/analyse/T9-frontend.md` mit 9 Befunden (T9-01 bis T9-09), Kompromisse dokumentiert,
      Restpunkte für Folgesitzungen: API-Key-Digest-Verifizierung in `core/auth`, VAPID-Verschlüsselung,
      Obico-`ml_token`-Schreibseite, Worker-Queue für den Meldungsversand, Provider-Formular `***`-Prüfpunkt
      (weiter T9), T10 (Hardware: Plattenwechsler, GPIO), T11 (Querschnitt und Gesamtbericht).
- [x] **T10-Analyse erstellt** — `docs/analyse/T10-hardware.md` mit 9 Befunden (T10-01 bis T10-09), Kompromisse dokumentiert,
      Restpunkte für Folgesitzungen: T10‑01 Frontend‑Dialogswap‑Bestätigung, T10‑03 Servo‑Bereichsprüfung,
      T10‑04 Waagen‑Kalibrierungs‑Persistenz, T10‑08 Plattenwechsel‑Sperre; Umsetzung in nächste Welle.
- [ ] **T9‑Umsetzung beginnen** – die als „mittel“ (M) klassifizierten Befunde T9‑02, T9‑03, T9‑04, T9‑08 in die nächste
      Entwicklungswelle übernehmen; i18n‑Paritäts‑Skript nachrüsten (`scripts/check-i18n-parity.mjs`).
- [x] **T10-01 (Plattenwechsel-Bestätigung) erledigt** — 29.11.2026, v2.0.59: Der Button „Platte wechseln" in
      `MaintenanceProgramsCard.tsx` verlangt jetzt eine Bestätigung, bevor die Mechanik verfährt (Tür/Platte/Magazin);
      i18n-Schlüssel `confirmPlateSwap` in allen 15 Sprachen (Parität grün), abgelehnter Dialog = keine Bewegung;
      2 Frontend-Tests.
- [x] **T10-Befunde verifiziert und Restpunkt behoben** — 29.11.2026: T10-03 (Servo-Clamp) und T10-08
      (Wechsel-Sperre) sind bereits im Code abgedeckt (Belege im T10-Dokument); T10-04 (Waagen-Kalibrierung)
      jetzt behoben: Persistenz in `data/hx711_scale.json` (atomar), Lade beim Import, 3 neue Tests.
- [x] **T9-04 (Prüfpunkt Provider-Formular) erledigt** — 28.11.2026, v2.0.59: `PATCH /notifications/{id}` löst
      maskierte Geheimnisse (`***`) vor dem Speichern auf (`_resolve_masked_secrets`), das Provider-Formular testet
      bei verbliebenem Maskieren die gespeicherte Konfiguration per ID statt des Formular-Zustands; 3 Backend- und
      2 Frontend-Tests, static/ neu gebaut.
- [x] **In-Browser-Slicer (three-slicer WASM-Kern, 0.4.4) — Maschinerie + Dialog-Weg erledigt** — 29.11.2026,
      nach CI-Grün: Einstellungen können die Slice-Engine auf „Im Browser" stellen; der Kern (OrcaSlicer-abgeleitet,
      AGPL, kompatibel) slicet im Worker, PrintLab verpackt das Ergebnis in den `.gcode.3mf`-Container
      (`utils/gcode_container.py`, md5-Seitenrate inklusive) und filed es wie ein Sidecar-Ergebnis. Erste Runde:
      Bibliotheksquellen, eine Platte pro Lauf; Mehrfach-/Archiv-Slicing und der Multithread-Kern (COOP/COEP-Header)
      sind dokumentierte Folgerunde. 16 neue Tests (Container 6, Intake 2, Wrapper 8) + 91 Modals/Suite.
- [x] **Analyse fortführen:** T11 (Querschnitt und Gesamtbericht) — Übersicht in `docs/analyse/README.md`.
- [x] **T11‑Gesamtbericht planen** – Gesamtbericht auf Basis von T1–T10 strukturiert.
- [x] **T11‑Gesamtdokument erstellen** – `docs/analyse/T11-gesamtbericht.md` erstellt und am 29.11.2026 mit `CHANGELOG.md`/`TODO.md` abgeglichen.

- [ ] Große Dateien weiter zerlegen; der Test `test_file_size_budget.py` verhindert nur das Wachsen. Stand
      29.11.2026: `main.py` 2 014 Zeilen (Grenze 2 600 — kein Eintrag mehr im Budget-Wächter; die
      Abflüsse liegen in dreizehn Dienstmodulen: timelapse, spool_linkage, history_runtime, background_services,
      expected_prints, mqtt_status_flow, print_start_flow, completion_photo_plate, print_complete_flow,
      mqtt_print_complete, printer_telemetry_flow, lifespan_flow), `print_scheduler.py` 3 669 Zeilen (Grenze 3 850;
      Verfügbarkeit/Wecker in `scheduler/availability.py`, Bestandsalarme in `scheduler/stock_alerts.py`),
      `printers.py` 4 690 Zeilen (Grenze 4 800; druckbare Objekte in `services/printer_objects.py`),
      `queue_pass.py` 629 (Vorgabe 2 600, Auswahl in `selection.py`),
      `PrintersPage.tsx` 1 614 (Grenze 1 650, Leiste in `PrinterToolbar.tsx`),
      `PrinterCard.tsx` 4 979 (Grenze 5 000, Dialoge in `PrinterCardModals.tsx`, Bausteine in
      `PrinterCardParts.tsx`), `client.ts` 1 018 (Grenze 1 050),
      `types.ts` 20 Zeilen (Grenze 400; die API-Typen liegen nach Bereichen in `types_*.ts`),
      `endpoints.ts` 3 863 (Grenze 3 975; Slicer-/Pipeline-/Preset-Endpunkte in `slicer_endpoints.ts`),
      `QueuePage.tsx` 2 631 (Grenze 2 750; Filament-/Status-Helfer in `utils/queueItemHelpers.ts` und `components/QueueStatusBadge.tsx`).
      **Erledigt (29.11.2026):** Alle vier Dateien mit nur 1 Zeile Budget-Puffer entlastet: `StockAlertsMixin`
      (`scheduler/stock_alerts.py`, 323 Z.), `printer_objects.py` (186 Z.), `slicer_endpoints.ts` (197 Z.) sowie
      `utils/queueItemHelpers.ts` (153 Z.) + `components/QueueStatusBadge.tsx` (49 Z.); Budget-Grenzen in `test_file_size_budget.py` entsprechend abgesenkt.
      **Nächster Schnitt:** `archives.py` (5 544 / 5 550) und `ArchivesPage.tsx` (4 750 / 4 760) haben als nächste
      nur noch 6 bzw. 10 Zeilen Puffer; danach `ProfilesPage.tsx` (3 055 / 3 075) und `PrinterCard.tsx` (4 979 / 5 000).
- [ ] Volle E2E-Prüfung MakerWorld → PC-Slicer → Warteschlange. Die inneren Glieder sind abgesichert
      (566 Integrationstests zu MakerWorld, Bibliothek und Warteschlange, alle grün); der Slicer-Upload und der
druckende Drucker brauchen Gerät und Slicer.
- [x] Komplette Backend-Suite in der CI — `ci.yml` fährt `pytest tests/` in vier Shards (`pytest-split`),
      zusätzlich noch einmal im Docker-Testabbild. `requirements.lock` wird beim Docker-Bau benutzt und ist damit
      geprüft.
- [x] Stille `except Exception: pass`-Handler abbauen — erledigt, Budget steht auf 0.
- [ ] Docker-/ARM-Image auf einem Pi 4/5 starten und prüfen. Das `Dockerfile` ist statisch geprüft und
      installiert jetzt mit `-c requirements.lock`; auf diesem Rechner gibt es kein Docker, deshalb ungetestet.
- [ ] Fehlerhilfe: die zwölf Fließtexte der Fehlerbilder von Muttersprachlern übersetzen lassen (Titel und Kurzfassungen
      sind englisch hinterlegt). Glossar und Prüfliste: `docs/UEBERSETZUNG-GLOSSAR.md`. Die Schwellen **und** die
      Grenzen (Abstand, Höchstzahl je Druck) sind in der Oberfläche einstellbar; der Server prüft, dass „zu warm“
      unter „zu kalt“ liegt.
- [ ] Fehlerhilfe am Gerät erproben: die beiden Bauraum-Regeln im Trockenlauf gegen einen echten PLA- und ABS-Druck
      laufen lassen, bevor der Trockenlauf abgeschaltet wird.
- [ ] KI-Fehlererkennung am Gerät erproben (Bildmodell auf dem Pi, Latenz messen) und ein kleines Vision-Modell
      empfehlen; Treffer mit echten Fehlerbildern gegenprüfen, bevor die automatische Prüfung eingeschaltet wird.

## Bewusst nicht im Fokus

- Cloud-Steuerung der Drucker und Kopplung der Bambu-Handy-App: deren QR-Code und PIN laufen über die Bambu-Cloud und
  lassen sich nicht nachbauen. Von unterwegs nutzt man PrintLab im Browser über Tailscale.
- PV-/Tarifsteuerung, Kiosk, Drucker-Simulator, verschlüsselte Sicherung.

## Start (Windows-Entwicklung)

```powershell
cd C:\Users\lukas\OneDrive\Desktop\Bambuddy-Fork
.venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 --loop asyncio
.venv\Scripts\python.exe werkzeuge\lokal_pruefen.py        # alles prüfen, was die CI prüft
```
