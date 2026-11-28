# T7 Inventar und Verbrauch

Stand: 2026-11-27, Branch `bambu-monitor-port`. Vorgänger: [T6](T6-drucker-routen-kamera-virtueller-drucker.md). Übersicht: [README.md](README.md).

Bereich: die beiden Bestandswelten **eigenes Inventar** (`inventory.py`, `usage_tracker`, Spool-Tag/Slot/CSV) und
die **Spoolman-Fernbestandsführung** (Proxy-Routen, Verbrauchsmeldung), dazu Verschleißzähler, Prognose und
Nachbestellung, Finanz-Budget/Wallet, die beiden Waagen (HX711-Simulation, SpoolBuddy echt) und der Handscanner.
Umfang der Tranche: rund 24.000 Zeilen in über 40 Dateien (Dienste + Routen + Schemata), nach Risiko gelesen.

**55 Befunde: 3 hoch, 23 mittel, 22 niedrig, 7 Hinweise.** Bis auf wenige Ausnahmen alle **gelesen** (Stufe A) mit
`Datei:Zeile`; die Reproduktionen (Nachstellen) sind bewusst der Umsetzung vorbehalten — die Tranche dokumentiert
Zustände, der Beleg steht in den Abschnitten. Die vier Teile sind getrennt nummeriert (T7a…T7d) und behalten
ihre Vorschläge (a.1 …, b.1 …, c.1 …, d.1 …); die Reihenfolge der Umsetzung steht am Ende.

## 0. Abdeckung (gesamter Bereich)

| Teil | Umfang | Stufen | Befunde | Draft-Quelle |
|---|---:|---|---:|---|
| A. Verbrauch/Verschleiß | 8 Kerndateien, 3.369 Zeilen (Kern) | A | 10 (1 H, 4 M, 3 N, 2 I) | verbrauch.md |
| B. Spoolman | 7 Dateien, 7.808 Zeilen | A | 15 (1 H, 7 M, 5 N, 2 I) | spoolman.md |
| C. Eigener Inventar | `inventory.py` 3.190 Zeilen/83 Funktionen/65 Endpunkte, 13 Dienste | A | 13 (4 M, 7 N, 2 I) | inventar.md |
| D. Beschaffung/Finanzen/Waage | 18 Dateien, 6.072 Zeilen | A, `finance.py` B + gezielt A | 17 (1 H, 8 M, 7 N, 1 I) | beschaffung.md |

## 1. Befundübersicht (alle Teile)

Schweregrade: **H** hoch (Datenverlust oder Erreichbarkeit im Betrieb), **M** mittel (Konsistenz, Fehlverhalten mit
Umweg, falsche Melldaten), **N** niedrig (Kleinigkeit, Drift, Codequalität), **I** Hinweis (Struktur/Muster).

| Nr. | Schwere | Bereich | Kurz |
|---|---|---|---|
| T7a-01 | M | Buchung | Debug-Route `simulate-print-complete` ruft Abschlusspfad erneut auf, keine Dedup-Grenze `(spool_id, archive_id)` |
| T7a-02 | **H** | Buchung | Blockierende 3MF/G-Code-Parserei im Event-Loop; G-Code-Member bis 768 MB synchron |
| T7a-03 | M | Buchung | Breite `except` in der Buchungsstrecke, stiller Totalverlust der Buchungen bei Ausnahme; Fremd-`commit` mitten in fremder Session |
| T7a-04 | M | Buchung | Read-Modify-Write-Race auf `spool.weight_used` (kein atomarer SQL-Akkumulator) |
| T7a-05 | M | Rechte | AMS-Historie: DELETE hinter Read-Permission, count/delete-TOCTOU |
| T7a-06 | N | Verschleiß | `wear_tracking.json` synchron im Event-Loop, Werte in wear_tracker und wear_predictor doppelt gepflegt |
| T7a-07 | N | Buchung | Magische Fallbacks (`label_weight or 1000`), `percent_used` als Integer |
| T7a-08 | N | Print-Log | DB-Schreiben im GET, Thumbnail-Pfad ohne Boundary-Check, naive UTC-Vergleiche |
| T7a-09 | I | Mappings | Mapping-Register als Modul-Dicts; Simulation nutzt `PRINTERS_CONTROL`; Verlust bei Retry |
| T7a-10 | I | Log | INFO-Logvolumen je Druck/Tray auf SD-Karte |
| T7b-01 | **H** | Spoolman | Tracking-Zeile wird gelöscht, **bevor** Erreichbarkeit/Kostensteuerung geprüft werden — Verbrauch geht bei Netzfehler dauerhaft verloren, kein Outbox/Retry |
| T7b-02 | M | Spoolman | `use_spool` nicht idempotent, Wiederholung fehlt; Überabzug blockiert dauerhaft |
| T7b-03 | M | Spoolman | Spoolman-Retries inline im MQTT-Ende-Handler verzögern die Abschlussverarbeitung |
| T7b-04 | M | Spoolman | SSRF-Guard-`ValueError` unbehandelt an 9 Stellen → 500 statt 400 |
| T7b-05 | M | Spoolman | Staler globaler Client ohne `base_url`-Abgleich — Writes landen nach URL-Wechsel am Alt-Host |
| T7b-06 | M | Spoolman | Sync-3MF/Zip-Parserei im Event-Loop beim Druckstart (Familie T5-05/T7a-02) |
| T7b-07 | M | Spoolman | ~120-zeiliger MQTT-Slot-Konfigurations-Zwilling (link vs. assign), historisch driftbelastet |
| T7b-08 | M | Spoolman | `find_spool_by_tag` ohne Cache — komplette Spool-Listung je Slot/Segment je Druckende |
| T7b-09 | N | Spoolman | Fehlerdetails mit Internas (`detail=str(e)`, `upstream_body`) |
| T7b-10 | N | Spoolman | 4xx/Decode-Fehler werden 3× wiederholt als „nicht erreichbar“ diagnostiziert; Queue-Lookup ohne Druckerfilter |
| T7b-11 | N | Spoolman | Remain-Delta-Pfad belastet nur Slot-Zuordnungen — RFID-Spulen ohne Slot bleiben unbelastet |
| T7b-12 | N | Spoolman | `scalar_one_or_none` ohne Druckerfilter → `MultipleResultsFound` bei Paralleldruck |
| T7b-13 | N | Spoolman | Magic Numbers verteilt (Retries, Tara 250 g, Dichte, TTL, Standardkosten) |
| T7b-14 | I | Spoolman | Restrisiko DNS-Rebinding zum Einstellungs-Host dokumentiert (bewusstes Heimnetz-Risiko) |
| T7b-15 | I | Spoolman | `/sync-ams-weights` überschreibt präzises Tracking mit groben AMS-% |
| T7c-01 | M | Inventar | Slot-Zuweisung nur im Hintergrundpfad gelockt; REST/RFID-Zuweisung daneben — Duplikate/lost update |
| T7c-02 | M | Inventar | RFID-Tag-Integrität: Bulk-Kopie, PATCH ohne Konfliktcheck, Auto-Link blind — kein Unique-Index |
| T7c-03 | M | Inventar | Fuzzy-Tag-Matching kann falsche Spule treffen; willkürliche Auswahl mit `.limit(100)` |
| T7c-04 | M | Inventar | CSV-Roundtrip: Export ohne BOM, Import nur UTF-8 — Excel/cp1252 bricht |
| T7c-05 | N | Inventar | CSV-Parserei synchron im Event-Loop (5-MB-Cap begrenzt Speicher, nicht Blockierzeit) |
| T7c-06 | N | Inventar | `replace_k_profiles` ohne Duplikatprüfung (Nachbarendpunkt hat sie) |
| T7c-07 | N | Inventar | FilamentColors-Sync: N+1 je Swatch, ungebundene Seiten-Loop, Hex ungeprüft |
| T7c-08 | N | Inventar | Tote Codezeile, vier Delete-Loops statt DELETE-Statements |
| T7c-09 | I | Inventar | Schichtbruch: Dienste importieren Route-Module/`main`; dreifache Kopien `_find_tray_in_ams_data` |
| T7c-10 | N | Inventar | `upsert_slot_preset` committet fremde Session und schluckt alle Fehler |
| T7c-11 | N | Inventar | `create_spool_from_tray`: unguarded `int()` — 500 bei Dezimalbrüchen aus MQTT |
| T7c-12 | N | Inventar | Spool-Löschen ohne Zuweisungs-/Archiv-Check — laufender Druck wird still entkoppelt |
| T7c-13 | I | Inventar | Kleinigkeiten: falscher Status, unbegrenzte `limit`, Doppel-Scan |
| T7d-01 | **H** | Waage/Scanner | Handscanner meldet Bestandsänderungen, die nicht stattfinden; erfindet Spooledaten |
| T7d-02 | M | Waage | HX711-Waage reine Simulation, als echte API inkl. „can_safely_print“ exponiert, nicht verdrahtet |
| T7d-03 | M | SpoolBuddy | Geräte ohne eigenes Geheimnis: `device_id` fälschbar, Waage/Tag/Status spoofbar |
| T7d-04 | M | SpoolBuddy | Backend-API-Key im Klartext in DB, per Heartbeat für INVENTORY_UPDATE-Rufende lesbar |
| T7d-05 | M | SpoolBuddy | SSH-Host-Key: Importfehler → Verifizierung ohne Meldung aus (`known_hosts=None`) |
| T7d-06 | M | SpoolBuddy | Blockierende Zip-/Datei-IO im Event-Loop (3MF je Queue-Start, Config, Keypair) |
| T7d-07 | M | Bestand | N+1: Spoolman `get_spool` je Slot, dazu erneut beim Materialaufbau (bis 2n HTTP je Queue-Start) |
| T7d-08 | M | Prognose | `delta_rate` unterschätzt Verbrauchsrate nach Baseline-Reset massiv → Fehlalarme fehlen |
| T7d-09 | M | Finanzen | Wallet-Abzug ohne Zeilensperre (TOCTOU, negatives Guthaben durch parallele Entnahmen) |
| T7d-10 | N | SpoolBuddy | Update-Trigger nicht atomar; Modul-Task-Referenz hält nur letzten Task |
| T7d-11 | N | SpoolBuddy | `_diagnostic_results` unbeschränkt, kein Aufräumen |
| T7d-12 | N | Prognose | Tagesbucketing auf UTC, Budget-Seite mit Zeitzone — Fenster verschieben sich |
| T7d-13 | N | Finanzen | float-Ledger neben Decimal; Budgetfenster doppelt implementiert |
| T7d-14 | N | Finanzen | `_calculate_partial_charge` fängt nur ValueError — TypeError lässt den Druckabschluss kippen |
| T7d-15 | N | SpoolBuddy | `write_config` ohne Lock, fixer Temporärname — verlorene Updates bei parallelen PUT |
| T7d-16 | N | Waage | Bestandsschreiben ohne Stabilitäts-/Plausibilitätsgrenze |
| T7d-17 | I | Querschnitt | Doppelte Modus-Prädikate, toter Parameter, Magic Numbers |

## Teil A. Verbrauch und Verschleiß (Buchung bei Druckabschluss)

### A. Abdeckung

Kernbereich dieser Tranche: 8 Dateien mit 3.369 Zeilen. Alle Kerndateien vollständig gelesen (Stufe A); Umfeld-Dateien (Aufrufer, Modelle, Hilfsfunktionen) gezielt nachgelesen, wo ein Befund Beleg brauchte.

| Datei | Zeilen | Funktionen (ca.) | Stufe | Was gelesen wurde |
|---|---:|---:|---|---|
| `services/usage_tracker.py` | 2.002 | 21 | **A** | vollständig (Zeile 1–2002) |
| `services/wear_tracker.py` | 306 | 7 | **A** | vollständig |
| `services/wear_predictor.py` | 142 | 5 | **A** | vollständig |
| `services/expected_prints.py` | 217 | 6 | **A** | vollständig |
| `services/quote_actuals.py` | 81 | 2 | **A** | vollständig |
| `api/routes/print_log.py` | 333 | 5 | **A** | vollständig |
| `api/routes/ams_history.py` | 137 | 3 | **A** | vollständig |
| `api/routes/maintenance_wear.py` | 151 | 5 | **A** | vollständig |
| Umfeld (gezielt, Stufe B): `models/spool.py`, `models/spool_usage_history.py` | 2 Dateien | — | B | Verbrauchsfelder und `SpoolUsageHistory` komplett |
| `utils/threemf_tools.py` (Teile), `utils/zip_limits.py` | — | — | B | `extract_plate_metadata_from_3mf` (938–1027), `extract_layer_filament_usage_from_3mf` (170–234), Grenzen (1–98) |
| `services/mqtt_print_complete.py` (Teile) | — | — | B | Verbrauchsbuchungs-Strecke 555–634 (Aufrufer von `on_print_complete`) |
| `services/archive.py` (Teile) | — | — | B | `_emit_lifecycle_hooks` 31–77, Aufrufstellen 1606–1656 (Verschleißbuchung) |
| `api/routes/printers.py` (Teile) | — | — | B | `debug/simulate-print-complete` 3520–3606 (Doppelbuchungs-Frage) |
| `api/routes/inventory.py` (Teile) | — | — | B | Usage-History-Routen 2495–2574, `weight_used`-Schreib-/Sync-Stellen 1635, 2733–2814 |
| `api/routes/quote.py` (Teile) | — | — | B | Ist-Kosten-Route 112–169 (Aufrufer von `quote_actuals`) |

Nachgestellt wurde nichts; alle Befunde sind **gelesen** mit `Datei:Zeile`. Die echte Datenbank blieb unberührt.

### B. High-Level-Überblick

- **Zweck:** Beim Druckstart wird ein Kontext (`PrintSession`): AMS-Restprozente, Spool-Zuweisungen, `ams_mapping`, `plate_id` — im Speicher und gespiegelt in `active_print_sessions` (Neustart-Mitte-Druck, `usage_tracker.py:266–330`). Beim Abschluss werden Gramm ermittelt (Pfad 1: 3MF-Slicer-Daten primär, Pfad 2: AMS-Rest%-Delta als Fallback) und auf `Spool.weight_used` gebucht, plus `SpoolUsageHistory`-Zeile und Kosten.
- **Verschleiß separat:** `wear_tracker.py` hält Betriebsstunden je Drucker in `wear_tracking.json` (atomar `tmp + replace`, 61–68); `archive.py:_emit_lifecycle_hooks` bucht Druckstunden je Abschluss. `wear_predictor.py` rechnet reine Vorhersagen (Preflight), bucht nichts.
- **Erwartete Drucke / Mappings:** `expected_prints.py` hält Modul-Dicts (`_print_ams_mappings`, `_print_plate_ids`, `_expected_prints`), die bei Abschluss von `mqtt_print_complete.py:563–576` gepoppt werden; TTL-Sweep (156–190) räumt nie gestartete Registrierungen ab.
- **Nachkalkulation:** `quote_actuals.py` ist eine reine Rechenfunktion über fertige Ist-Werte (Material/Energie aus dem Archiv, sonst geschätzt), aufgerufen aus `quote.py:112–149`.
- **Störfall-Historie:** Der Code ist von früheren Verbrauchsbugs durchsetzt (#2957 falscher 3MF-Donor, #1697 Multi-Plate, #1607 Positionsmapping, #2880/#3166 unmapped Slots, #1820 nicht gebuchte Rest%-Deltas) — die fixes sind gut begründet, aber die Pfadkaskade ist dadurch lang und schwer zu testen (siehe H).

### C. Kontroll- und Datenfluss (Verbrauchsbuchung)

```
MQTT Abschluss-Status (bambu_mqtt, _completion_triggered-Guard)
  └─ printer_manager._schedule_async → main.on_print_complete (mqtt_print_complete.py:55)
       ├─ ams_mapping: data["ams_mapping"] oder _print_ams_mappings.pop (563–566)
       ├─ Spoolman an? → get_setting("spoolman_enabled") (580–584)
       │    └─ nein → usage_tracker.on_print_complete (585–595, eigene Session)
       │         ├─ Session: _active_sessions.pop, sonst restore_session (686–696)
       │         ├─ PFAD 1 (primär): _track_from_3mf (751–769)
       │         │    ├─ 3MF-Beschaffung: Archiv-Datei → Bibliothek → Alt-Archiv
       │         │    │    (_donor_3mf_conflicts-Prüfung, 1087–1128)
       │         │    ├─ extract_filament_usage_from_3mf (1437)  ← sync, im Event-Loop
       │         │    ├─ Slot→Tray-Kaskade: print_cmd > queue > MQTT > Farbabgleich
       │         │    │    > tray_now > Position > slot_id-1 (1460–1837)
       │         │    ├─ fehlgeschlagene Prints: Per-Layer-Gcode (1607–1628)
       │         │    │    ← sync, gcode-Member bis 768 MB (zip_limits.py:25)
       │         │    ├─ Traywechsel-Split über tray_change_log (1647–1787)
       │         │    └─ je Segment/Slot: Spool laden, weight_used += g,
       │         │         SpoolUsageHistory anlegen (1734–1926)
       │         ├─ PFAD 2 (Fallback): Resta%-Delta für nicht per 3MF behandelte
       │         │    Trays (771–970), gleiche Buchung (913–960)
       │         ├─ commit beim 1. Ergebnis (972–973) → Archive-Kosten-Übernahme
       │         │    mit 2. commit (991–1011)
       │         └─ Archiv-Farben/-Materialien aus den gebuchten Spools (1962–1993)
       ├─ discard_session unbedingte Aufräumarbeiten (613–619)
       └─ Spoolman-Ist-Meldung (622–628)

Parallelpfad (Verschleiß): Archiv-Statuswechsel → archive._emit_lifecycle_hooks
  → wear_tracker.record_print_usage (sync, JSON) → Webhooks (31–77)
```

Race-Relevant: `_active_sessions`, `tray_change_log` (per-Drucker-`asyncio.Lock`, 341) und die Modul-Dicts aus `expected_prints.py` laufen gegen die `printer_manager`-Callbacks (eine Event-Loop) sowie die API-Route `printers.py:3522`, die denselben Abschlusspfad direkt aufruft.

### D. Funktionsaufbau (Kern)

| Funktion | Zweck | Rückgabe / Nebenwirkung |
|---|---|---|
| `on_print_start` (usage_tracker.py:498) | Resta%-, Zuweisungs-, Mapping-Startpunkt einfrieren | füllt `_active_sessions`, schreibt `active_print_sessions` |
| `persist_session` / `restore_session` / `record_tray_change` / `discard_session` (300–431) | Neustart-Spiegel + Wechsel-Log (`asyncio.Lock` je Drucker, 341) | eigene `commit()`s mitten in der Aufrufer-Transaktion (327, 354) |
| `on_print_complete` (665) | Deltas berechnen und buchen | `list[dict]` für WebSocket; 1–2 `commit()`; mutiert Spools/Archiv |
| `_track_from_3mf` (1329) | Pfad 1: Slicer-Gramm je Slot→Tray→Spool | bucht + History + Archiv-Color/Type-Adoption |
| `_resolve_3mf_fallback` / `_find_3mf_by_filename` (1131/1239) | 3MF-Donor finden, wenn Archiv-Datei fehlt | Name + Platten-Prüfung, `limit(3)`, sync `Path.exists()` |
| `_match_slots_by_color` / `_decode_mqtt_mapping` (163/27) | Mapping-Fallbacks ohne MQTT-Mapping-Feld | Listen globaler Tray-IDs oder `None` |
| Pfad-2-Loop (833–970) | Resta%-Delta-Fallback je Tray | bucht `delta% × label_weight` |
| `record_print_usage` (wear_tracker.py:172) | Druckstunden auf Düse/PTFE/Spindeln/Filter | JSON-Read-Modify-Write unter `threading.Lock`; `wear_alert`-Webhook bei Statuswechsel |
| `get_wear_overview` / `reset_wear_component` / `get_printer_wear` (71/272/294) | Lesen/Zurücksetzen der Zähler | JSON-Voll-Lesen je Aufruf |
| `predict_job_wear` (wear_predictor.py:61) | Preflight-Prognose | reine Berechnung, keine Buchung |
| `register/unregister_expected_print`, `_evict_stale_expected_prints` (expected_prints.py:64/111/156) | Modul-Dict-Register für Mapping/Platten/TTL | Dict-Mutation; 2-h-TTL im 15-Min-Sweep |
| `quote_actuals.compute` (21) | Ist-Kosten je Angebot | reine Funktion, NaN-Guard in `_num` (13–18) |
| Routen `print_log.py`, `ams_history.py`, `maintenance_wear.py` | Log lesen/löschen/editieren, Verschleiß- und AMS-History-API | siehe Befunde T7a-06, T7a-09 |

### E. Befunde

#### T7a-01 (M, gelesen) Doppelbuchung: Debug-Route ruft den kompletten Abschlusspfad erneut auf — ohne Dedup
`printers.py:3522–3567` (`debug/simulate-print-complete`) setzt die Archive-Keys in `_active_prints` (3551–3552) und ruft `await on_print_complete(printer_id, data)` (3565) mit `status="completed"` auf. Damit läuft auch die Verbrauchsstrecke (`mqtt_print_complete.py:585–595`) erneut. Die Session ist bis dahin längst weggeräumt (`mqtt_print_complete.py:613–619`), aber das spielt für die Buchung keine Rolle: `_track_from_3mf` findet über `archive_id` wieder die 3MF, das Mapping (falls in `data`/Queue-Item/Session-Rest) und bucht `weight_used` + `SpoolUsageHistory` ein **zweites** Mal — es gibt keinen Guard „für `archive_id`+`spool_id` existiert bereits eine History/Abbuchung“ (Buchungen: `usage_tracker.py:916–943`, `1734–1759`, `1889–1926` — nur `handled_trays` verhindert Dubletten *innerhalb* eines Aufrufs). Bei einem Druck mit 100 g Filament verdoppeln sich `weight_used` und der Log-Eintrag. Der MQTT-Guard `_completion_triggered` (bambu_mqtt) schützt vor doppelter MQTT-Meldung, aber diese Route bewusst nicht.
**Vorschlags-Verweis:** Dedup über `(spool_id, archive_id)`-Unique-Constraint in `spool_usage_history` bzw. Existenzprüfung vor `db.add(history)`; der Debug-Route einen Status wie `"simulated"` mitgeben, den der Tracker verwirft.

#### T7a-02 (H, gelesen) Blockierende 3MF-/G-Code-Parserei im Event-Loop
`on_print_complete` läuft als normaler Async-Callback (`mqtt_print_complete.py:588`) und ruft *synchron*:
- `extract_filament_usage_from_3mf(file_path, plate_id)` — `usage_tracker.py:1437`; delegates zu `_parse_plate_metadata_uncached` (threemf_tools.py:938–968), ein kompletter Zip-Parse in der Event-Loop (Cache mindert Wiederholung, nicht den Erstlauf).
- `extract_layer_filament_usage_from_3mf(file_path, plate_id)` — `usage_tracker.py:1616` (fehlgeschlagene/abgebrochene Prints) und `1666` (Tray-Split): liest das eingebettete G-Code-Member **komplett in den Speicher** (`threemf_tools.py:203`), Grenze dafür `.gcode`: **768 MB** (`zip_limits.py:25–26`), dann `.decode("utf-8")` und `parse_gcode_layer_filament_usage` über den ganzen String.
- sync-Dateisystem-Zugriffe: `candidate.exists()` in `usage_tracker.py:1182, 1216, 1279, 1307`; `file_path.stat()` im Cached-Parser.

Auf dem Ziel-Raspberry Pi 5 blockiert der Loop bei einer fehlgeschlagenen 200-MB-Plate-Gcode-Member-Parserei für **Sekunden bis Dutzende Sekunden** — in derselben Loop laufen MQTT-Verbindungen, WebSockets und der Scheduler. Der Code hat für genau solche Aufgaben `spawn_background_task` und Thread-Executor-Muster (archive.py:80–98 kopiert bewusst selbst, T5-Kontext).
**Vorschlags-Verweis:** `extract_layer_filament_usage_from_3mf`/`_parse_plate_metadata_uncached` per `asyncio.to_thread` aufrufen (die Aufrufstellen liegen in `async def`); G-Code-Layer-Abfrage auf gestreamtes Lesen (`extract_member_limited`-Stil, `zip_limits.py:79–94`) umbauen.

#### T7a-03 (M, gelesen) Buchungsstrecke schluckt Fehler breit; keine Rollback-/Wiederholungsstrategie; Fremd-Commits mitten in fremder Session
Drei Facetten:
1. Der Aufrufer wrappt die komplette Buchung in `try/except Exception → logger.warning` (`mqtt_print_complete.py:579–607`). Läuft `on_print_complete` bei z. B. `TypeError` in der Pfad-2-Loop (siehe T7a-07) gegen die Wand, sind die bis dahin im Session-Objekt angehäuften Spool-Änderungen nicht committed (erst `usage_tracker.py:972–973`) — die Session schließt uncommitted → **stiller Totalverlust** aller Buchungen dieses Drucks, nur eine Warnung im Log.
2. Innerhalb des Pfad-1-Splits werden Parse-Fehlschläge in leere Fallbacks gefallen (`usage_tracker.py:1627–1628, 1669–1670` — `except Exception: pass`) und der 3MF-Donor-Lookup in `logger.debug` (`1199–1200, 1291–1292, 1323–1324`): ein unlesbarer 3MF-Donor ist von „gab keine“ optisch nicht unterscheidbar.
3. `persist_session` (327) und `record_tray_change` (354) rufen `await db.commit()` auf der **Aufrufer-Session**: Wer in derselben Transaktion noch andere pending Objekte hat (z. B. die `on_print_start`-Wrapper), bekommt diese nebenbei mit-committed — Teil-Commit einer Transaktion, die der Besitzer für uncommitted hielt.
**Vorschlags-Verweis:** eigene Sessions (wie an Z. 587 schon üblich) für persist/record_tray_change; `except Exception as e: logger.exception` statt `pass`/`debug`; Buchungsschritt in Unit-Transaktion kapseln.

#### T7a-04 (M, gelesen) Read-Modify-Write-Race auf `spool.weight_used` (kein FOR UPDATE, kein SQL-Akkumulator)
Alle drei Abbuchungsstellen machen ORM-`read → in Python addieren → Attribut zuweisen` (`usage_tracker.py:923, 1739, 1904`: `spool.weight_used = (spool.weight_used or 0) + weight_grams`). Konkurrierende Schreiber gibt es mehrere: andere Druckabschlüsse (Tray-Split kann z. B. via Segment dieselbe Spool-Entität laden — innerhalb eines Aufrufs gesperrt durch `handled_trays`, aber zwei Drucker, die denselben Spool bedienen, sind nicht gesperrt; SQLite entschärft über das Write-Lock, garantiert serialisiert ist die Reihenfolge trotzdem nicht), die API-`weight_used`-Änderung (`inventory.py:1635–1636`), der Force-Sync aus den Live-Rest% (`inventory.py:2733–2814` überschreibt `weight_used` komplett) und der Spoolman-Pfad (`mqtt_print_complete.py:622–628`). Ein Abschluss, der zwischen Sync-Lesen und Sync-Schreiben committet, verliert seine Abbuchung.
**Vorschlags-Verweis:** `UPDATE spool SET weight_used = COALESCE(weight_used,0) + :g WHERE id = :id` (Atom-Akkumulator) für die drei Buchungsstellen — die History-Zeile bleibt der Dokumentations-Träger.

#### T7a-05 (M, gelesen) AMS-History-Rückbau: destruktives DELETE hinter *Read*-Permission, plus Zähl-Schreib-Diskrepanz
`ams_history.py:107–135`: `delete_old_history` verlangt `Permission.AMS_HISTORY_READ` (112) — dieselbe wie beim Lesen (44). Jeder Nutzer mit Leserecht kann die Sensorenmesshistorie eines beliebigen Druckers für einen Tag-Zeitpunkt löschen. Vergleich: `print_log.py` trennt klar READ / UPDATE / DELETE (183, 204, 273). Daneben: `count`-Abfrage (117–125) und `__table__.delete()` (127–134) sind zwei Statements (TOCTOU — die zurückgemeldete Zahl kann von der tatsächlich Gelöschten abweichen) und `__table__.delete()` umgeht die ORM-Ebene (hier harmlos, da kein Cascade auf ORM-Beziehungen, aber inkonsistent zum Stil).
**Vorschlags-Verweis:** eigene `AMS_HISTORY_DELETE`- bzw. `PRINTERS_UPDATE`-Permission; count+delete in eine Transaktion oder `rowcount` aus dem DELETE zurückgeben.

#### T7a-06 (N, gelesen) Verschleiß-Zähler: synchroner JSON-I/O im Event-Loop, Werte-Tabellen doppelt gepflegt
- `wear_tracker.py:51–68` liest/schreibt `wear_tracking.json` **synchron**; `record_print_usage` läuft unter globalem `threading.Lock` (210–235) und wird aus async Kontext gerufen (`archive.py:1656` → `_emit_lifecycle_hooks` → `archive.py:57`). Datei winzig, aber auf Pi-5-SD-I/O blockierend, und das Lock verlängert jeden Parallel-Leser (`get_printer_wear`, 296) um die Schreibdauer.
- Doppelt verwaltete Werte: `LIFESPANS`/`ABRASIVE_MULTIPLIERS` (`wear_tracker.py:27–48`) gegen `COMPONENT_NOMINAL_HOURS`/`ABRASIVE_FACTORS` (`wear_predictor.py:18–43`) — die Tabellen sind nicht identisch (`METAL: 4.5` und `PLA-GF/PETG-GF/PA-GF` fehlen im Tracker; `nozzle_stainless: 500` nur im Predictor, wird von `LIFESPANS`-Abruf im Overview nie geliefert, da `wear_tracker.py:94` nur zwei Düsentypen kennt, `wear_predictor.py:77` aber `nozzle_stainless` akzeptiert). Drift-Risiko beim nächsten Pflegefall.
- Positiv: atomares Schreiben (`tmp + replace`, 63–66), NaN/Inf-Abwehr (193–198), Statuswechsel-Webhook nur bei Übergang (238–241).
**Vorschlags-Verweis:** `wear_tracker`-I/O nach `to_thread`; die zwei Tabellen in ein gemeinsames Modul (z. B. `services/wear_catalog.py`) ziehen.

#### T7a-07 (N, gelesen) Magische Fallbacks und Einheiten-Abrundung in der Grammberechnung
- `usage_tracker.py:920`: `weight_grams = (delta_pct / 100.0) * spool.label_weight` — ungeschützt. Z. 1742/1907 dagegen: `spool.label_weight or 1000`. `label_weight` ist per Modell `Integer, default=1000` (`models/spool.py:28`), also praktisch nie NULL, aber **0** ist möglich → Pfad 2 bucht konsequent 0 g, stille. Die `or 1000`-Stellen fällen stattdessen still „1 kg angenommen“.
- `percent_used` ist `Integer` (`models/spool_usage_history.py:20`); bei Segment-Splits (`1742`) wird mit `round()`, bei Pfad 2 (`938`) mit dem int-`delta_pct` gespeichert — geringe Präzision für kleine Buchungen (< 0,5 % wird 0).
- Kostenrundung konsistent `round(..., 2)` (930, 1747, 1913); `total_cost`-Nacherfassung ungetrackter Gramm (`994–999`) schätzt mit `default_filament_cost` — dokumentiert (#1344), plausibel.
**Vorschlags-Verweis:** `label_weight`-Schutz an Z. 920 nachziehen (`or 1000`), ggf. die 1000 als benannte Konstante `DEFAULT_SPOOL_LABEL_WEIGHT`; `percent_used` → Float.

#### T7a-08 (N, gelesen) Print-Log: DB-Schreibzugriff im GET-Thumbnail, Pfad aus DB-Feld ohne Boundary-Check, Datumsfilter naive/UTC-Mischung
- `print_log.py:169–171`: der Thumbnail-GET **self-heals durch Schreiben** (`entry.thumbnail_path = None; await db.commit()`) — ein GET mit Nebeneffekt (harmlos, aber Cache-/Client-Wiederholungen können kollidieren), und der 404 nach dem Commit ist als Antwort für ein Bild schwerer abzugrenzen.
- `print_log.py:167`: `thumb_path = settings.base_dir / entry.thumbnail_path` ohne `..`-/`assert_under`-Prüfung — aktuell wird das Feld nur intern beschrieben, aber `PrintLogEntryUpdate` (Patch-Route) erlaubt es nicht, das ist der Grund, warum es hält (vgl. T5-Diskussion zu `file_path`). Ein Hinweis-Fund für ein zukünftiges Feld-Import-Feature.
- `get_print_log` filtert `created_at >= date_from` (91–95) mit client-geliefertem `datetime` (tz-aware oder naive) gegen `DateTime`-Spalten mit `server_default=func.now()` (UTC in SQLite) — ein `date_to` in Lokalzeit rutscht um die Offset-Stunden; nicht abgesichert.
**Vorschlags-Verweis:** `assert_under` auch hier; Datumsfilter-Semantik (UTC vs. lokal) festnageln und dokumentieren.

#### T7a-09 (I, gelesen) Debug-Route ist produktionsnah, Mapping-Register sind Modul-Dicts
- Die Simulationsroute (T7a-01) hängt hinter `PRINTERS_CONTROL` (3526) — das ist dasselbe Recht wie „Druck stoppen“; sie ist also kein exklusives Debug-Recht, obwohl sie echte Abbuchungen auslöst.
- `expected_prints.py:30–57`: `_expected_prints`, `_print_ams_mappings`, `_print_plate_ids`, `_print_cost_center_ids` sind Modul-Dicts ohne Lock — vertretbar in einer Event-Loop, aber `register_expected_print` überschreibt Varianten (75–105) ohne Kollisionserkennung; `on_print_complete` poppt `_print_ams_mappings` beim ersten Abschluss (`mqtt_print_complete.py:566`), ein zweiter Abschluss (Retry/Debug, T7a-01) verliert das Mapping in den Kaskaden-Fallbacks (Position/`slot_id-1`) — das ist der zweite Schaden der Simulationsroute.
**Vorschlags-Verweis:** Debug-Route in ein separates Debug-Router-Set mit eigenem Flag (`settings.debug_routes_enabled`, Default aus) verschieben.

#### T7a-10 (I, gelesen) Diagnose-Logvolumen je Druck auf INFO
`usage_tracker.py:575–597` (Print-Start: alle Trays + alle „map“-Keys) und `1850–1958` (je Slot je Segment) loggen auf INFO — bei Dauerbetrieb auf Pi-5-SD-Karten ein relevanter Schreibpegel, der die Support-Recherche eigentlich nicht mehr braucht (die Issues #1607/#1820/#2812 sind abgeschaltet).
**Vorschlags-Verweis:** diese Blöcke auf DEBUG senken, die Wegweise-Logs (`846–864`) bleiben INFO.

### F. Was gut gelöst ist

- **Neustart Mitte Druck:** `active_print_sessions`-Spiegel + `tray_change_log` mit per-Drucker-`asyncio.Lock` gegen JSON-Read-Modify-Write-Races (`usage_tracker.py:300–355`, Kommentar 337–340) — ein sorgfältig gedachtes Datenverlust-Szenario.
- **Donor-3MF-Prüfung:** `_donor_3mf_conflicts` mit Plattenvergleichen und dem bewussten Nicht-Ausschluss unlesbarer Varianten (`usage_tracker.py:1087–1128`) und dem `plate_N`-Stem-Gate (`_GENERIC_PLATE_STEM`, 1016–1056) — genau der Fehler, der sonst Stillverlust oder Fremdbuchung baut, ist abgedeckt und mit Issue-Nachweisen begründet.
- **Tray-Split geteilt mit Spoolman** über `utils.tray_split.compute_tray_split_grams` (1642–1683) mit ausdrücklicher Begründung, warum beide Backends identisch attributieren müssen.
- **wear_tracking.json wird atomar** geschrieben (tmp + `replace`, 63–66) — kein unvollständiges JSON nach Stromausfall; NaN/Inf-Eingaben werden abgewiesen (193–198); Hooks bei wiederholtem gleichem Statuswechsel dedupliziert (`archive.py:68–77`).
- **quote_actuals** ist eine kleine reine Funktion mit explizitem NaN-Guard (`quote_actuals.py:13–18`) und ehrlicher `estimated`-Markierung (29–49) — nichts schätzt unbemerkt.
- **Print-Log-Route** hat sauber getrennte Rechte (READ_ALL/OWN bis UPDATE_ALL/OWN, `print_log.py:63–68, 201–206, 270–275`), serverseitiges Sortieren mit Whitelist und NULLs-last/ID-Tiebreak (34–119) sowie den Fehler des „Feld vergessen“ dokumentiert (123–128).

### G. Refactoring-Vorschläge

1. **Dedup der Verbrauchsbuchung** über Unique `(spool_id, archive_id, print_name?)` in `spool_usage_history` oder Existenzprüfung vor jedem `db.add(history)` — schließt T7a-01 und die Mapping-Verlust-Variante von T7a-09 zusammen.
2. **Entblocken der 3MF-Verarbeitung:** `extract_layer_filament_usage_from_3mf` und `_parse_plate_metadata_uncached` per `asyncio.to_thread`, G-Code-Layer-Parse auf Streaming (`extract_member_limited`-Muster) — behebt T7a-02 in zwei Stellen statt in der ganzen Kaskade.
3. **Buchung in eigener Unit-of-Work:** `on_print_complete` kriegt eine Session, deren Commit nur die Buchungen enthält; `persist_session`/`record_tray_change` eigene Sessions; `logger.exception` statt `pass` in den Donor-Fallbacks (T7a-03).
4. **`weight_used` als SQL-Akkumulator** (`UPDATE ... + :g`) an den drei Buchungsstellen zusätzlich zur History-Zeile (T7a-04); Force-Sync aus `inventory.py` auf dieselbe Semantik umstellen (Differenz statt Überschreiben) oder die Überschreib-Semantik im Datenmodell dokumentieren (`weight_used_baseline` existiert dafür schon).
5. **Permission-Reinigung:** `AMS_HISTORY_DELETE`-Permission erstellen, count/delete-Kopplung über `rowcount` lösen (T7a-05).
6. **Ein gemeinsames Wear-Katalog-Modul** für Lebensdauern/Abrasivität (wear_tracker vs. wear_predictor) + `to_thread` für JSON-I/O (T7a-06).
7. **Einheiten-/Fallback-Hygiene:** `label_weight or 1000` an Z. 920, 1000 als benannte Konstante, `percent_used` → Float (T7a-07).
8. **Debug-Route hinter eigenem Flag** und für den Tracker als „simuliert“ markiert (T7a-01/T7a-09); Diagnose-Logs auf DEBUG (T7a-10).

### H. Offen (nicht gelesen)

- `services/spoolman_tracking.py` und `utils/tray_split.py` (nur Namen/Verweise gelesen) — die zweite Inventory-Backend-Hälfte: eigene Tranche der Verbrauchsanalyse verdient, inkl. der Force-Sync-Semantik in `inventory.py:2733–2814` nur in Ausschnitten.
- `api/routes/inventory.py` (Spool-CRUD, Archivierung, Locking-Logik 1635–1810) nur verbrauchsbezogen angelesen — volle Tranche in Teil B (Inventar).
- `services/bambu_mqtt.py` (5000+ Zeilen): `_completion_triggered`-Guard, Tray-Wechsel-Erkennung, `mapping`-Feld-Quellen nur indirekt über Kommentare verifiziert — die MQTT-Verlässlichkeit der Start-/Abschluss-Signale ist unbelegt.
- `main.py`-Wrapper um `on_print_start`/`on_print_complete` (Sitzungs-/FTP-Zusammenspiel, 830–1030) nur über Referenzen.
- `utils/threemf_tools.py` über die verbrauchsrelevanten Funktionen hinaus (Plate-Metadaten-Parse im Detail, `select_plate_gcode_name`).

## Teil B. Spoolman-Integration

### A. Abdeckung

Kern der Tranche sind zwei Dienste (HTTP-Client und Per-Print-Verbrauchsbuchung) und zwei Routenpakete (Sync-Proxy und Bestands-Proxy) plus der kleine Auto-Fallback. Gelesen habe ich nach **Stufe A** durchgehend — die Tranche ist klein genug, es blieb nichts auf Stufe B.

| Datei | Zeilen | Funktionen | Stufe | Was gelesen wurde |
|---|---:|---:|---|---|
| `services/spoolman.py` | 1.514 | ca. 45 | **A** | vollständig (Client inkl. Retry-Feldern, Extra-Field-Registrierung, `sync_ams_tray`, Filament-Resolver, globales Client-Singleton) |
| `services/spoolman_tracking.py` | 1.904 | ca. 20 | **A** | vollständig (`store_print_data`, `cleanup_tracking`, `report_usage` mit Pfad 1/2, Tray-Split, Partial-Usage, Kosten/Farbe/Typ-Überschreiben) |
| `api/routes/_spoolman_helpers.py` | 522 | 17 | **A** | vollständig (`_map_spoolman_spool`, Tare/Net/Preis, SSRF-Wrapper, Extra-Extractor) |
| `api/routes/spoolman.py` | 1.337 | 14 Routen | **A** | vollständig (status, connect, disconnect, sync, sync-all, spools read/un-/link, from-slot) |
| `api/routes/spoolman_inventory.py` | 2.322 | ~25 Routen + Helfer | **A** | vollständig (create/bulk/patch/delete/archive/restore/reset, bulk-*, weight, tag, slot-assignments, sync-ams-weights, filaments, presets, suppliers) |
| `api/routes/spool_auto_fallback.py` | 49 | 2 | **A** | vollständig |
| `services/spool_auto_fallback.py` | 160 | 4 | **A** | vollständig |
| Ebenfalls gelesen (Leseschnitte) | | | **A (Teile)** | `api/routes/_url_safety.py` (140, vollständig), `api/routes/settings.py:640-705` (Schreiben der Spoolman-Einstellungen), `services/mqtt_print_complete.py:580-645` (Aufrufer der Buchung), `services/print_start_flow.py:1020-1077` (Aufrufer des Print-Start-Trackings), `utils/threemf_tools.py` (nur Signaturen der drei `extract_*`-Funktionen) |

**Nicht gelesen** (siehe Abschnitt H): die Spoolman-Client-Nutzung in `inventory.py`/`spoolbuddy.py`/`location_service.py` (nur die Aufrufzeilen), die Schemata `schemas/spoolman.py`, die Tracking-Modelle (`models/active_print_spoolman.py`, `spoolman_slot_assignment.py`), die Teiler-Mathematik `utils/tray_split.py` und die `usage_tracker`-Helfer (`_decode_mqtt_mapping`, `_match_slots_by_color`, `_archive_colors_from_spools`, …), die tracking.py importiert.

**Webhook-Endpunkte für Spoolman existieren nicht**: gesucht (`spoolman.*webhook`, umgekehrte Richtung) — die Synchronisation ist rein pull-basiert (Routen) bzw. MQTT-getrieben. Es gibt also keinen eingehenden Fremd-Endpunkt, der die Webhook-Härtung aus früheren Tranchen bräuchte; das Webhook-„Gegenstück“ hier ist der ausgehende `SpoolmanClient`.

### B. High-Level-Überblick

- **Zwei getrennte Welten:** Der `SpoolmanClient` (`services/spoolman.py`) ist ein dünner, gut typisierter async-httpx-Client auf `Spoolman/api/v1`. Die Routen übersetzen zwischen PrintLabs `InventorySpool`-Form und Spoolmans Modell; ein globales Client-Singleton wird aus den Einstellungen initialisiert (`init_spoolman_client`, 1.494-1.513).
- **Verbrauch läuft über Per-Print-Tracking, nicht mehr über AMS-Sync:** Bei Druckstart speichert `store_print_data` (print_start_flow.py:1057) eine Zeile mit 3MF-Schätzwerten, Slot-Mapping, remain%-Schnappschuss und `tray_now_at_start` in `ActivePrintSpoolman`; bei Druckende bucht `report_usage` per `use_spool` (PUT `/spool/{id}/use`) und löscht die Zeile. Die manuellen AMS-Sync-Routen schreiben bewusst **keine** Gewichte mehr (`disable_weight_sync=True`, spoolman.py:369, 587).
- **Zwei Buchungswege bei Abschluss:** Pfad 1 = 3MF-Schätzung je Slot, aufgelöst über RFID-`extra.tag` oder lokale Slot-Zuordnung; Pfad 2 = remain%-Delta für nicht von Pfad 1 abgedeckte Slots (nur Slot-Zuordnung). Mittiger AMS-Backup-Wechsel wird über das `tray_change_log` je Segment gebucht (`_report_spool_usage_split_by_tray_changes`, 897-1044).
- **Archiv-Nachbearbeitung:** Bei Abschluss werden Farbe (#1494), Materialtyp (#2563) und Kosten (#2591) des Archivs aus den tatsächlich belasteten Spulen überschrieben — Kosten nur beim ersten Lauf, Farbe/Typ nicht bei Positions-Guessing (1.498-1.518).
- **Ort/URL:** Die Spoolman-Adresse liegt in den Einstellungen, wird beim Schreiben NICHT validiert (settings.py:682-683 schreibt `spoolman_url` direkt) und erst bei jedem Clientzugriff gegen den SSRF-Guard geprüft (`assert_safe_lan_service_url`, `_spoolman_helpers.py:87-98`).

### C. Kontroll- und Datenfluss (druckender Drucker → Verbrauchsbuchung → Spoolman)

```
Druckstart (queue / direkt / Bambu Studio / Druckerscreen)
  MQTT print-start → print_start_flow.py:1057  (try/except — blockiert Start nicht)
    │
    ├─ settings: spoolman_enabled?  ── nein → Ende (keine Spoolman-HTTP!)
    ├─ printer_state → ams_trays-Map + remain%-Schnappschuss (Zeile 451-456)
    ├─ 3MF sync geparsed (Z. 495-503, im Ereignis-Loop ← T7b-06)
    └─ ActivePrintSpoolman-Zeile (SQLite, commit Z. 552)
                                       │
Druck läuft                            │  tray_change_log (bambu_mqtt, Zustand)
                                       ▼
MQTT Ende-Event (mqtt_print_complete.py:622-641, inline awaited ← T7b-03)
  status=completed → report_usage(printer, archive)     sonst → cleanup_tracking
    │  Zeile lesen (1270-1275)
    │  Zeile LÖSCHEN + commit (1295-1297)  ← T7b-01: vor jedem externen Aufruf
    │  client holen (_get_spoolman_client_with_fallback, 1308)
    │        └─ health_check GET /api/v1/health (5/10 s Timeouts)
    │  Pfad 1: 3MF slot→tray (_resolve_global_tray_id)
    │        ├─ find_spool_by_tag (extra.tag, evtl. gesamt-Listung ← T7b-08)
    │        ├─ sonst Slot-Zuordnungstabelle (SQLite)
    │        └─ use_spool  PUT /spool/{id}/use {"use_weight": g}   ← T7b-02
    │  Pfad 2: remain%-Delta (nur Slot-Zuordnung, Z. 1652) → use_spool
    │  Archiv: cost / filament_color / filament_type überschreiben
    ▼
Spoolman (httpx.AsyncClient, follow_redirects=False, verify=True, 5/10 s, T7b-14)

Nebenwege (manuell, UI):
  POST /spoolman/sync{,-all}          → Metadaten + Slot-Map, KEIN Gewicht (Z. 369/587)
  POST /spoolman/inventory/sync-ams-weights → remaining aus AMS-% (Überschreiben ← T7b-15)
  PATCH /spoolman/inventory/spools/*  → create/patch/tare/tag via merge_spool_extra
                                        (Per-Spool-asyncio.Lock, pro Prozess)
```

### D. Funktionsaufbau (Kern)

| Funktion | Zweck | Rückgabe / Nebenwirkung |
|---|---|---|
| `SpoolmanClient._get_client` (spoolman.py:134-147) | pooled `httpx.AsyncClient`, `follow_redirects=False`, `verify=True`, Timeouts 5/10 s | Client |
| `get_spools` / `_get_with_retry` (177-263) | GET-Endpunkte mit 3 Versuchen, 0,5 s Pause, Client-Neuaufbau nach Verbindungsfehler | Liste; wirft `SpoolmanUnavailableError` |
| `use_spool` (896-917) | Verbrauch via PUT `/spool/{id}/use` | Antwort-JSON; 404→`NotFound`, 4xx→`ClientError`, sonst `Unavailable` |
| `merge_spool_extra` (794-800) | read-modify-write von `extra` unter `extra_lock(spool_id)` (WeakValue-Locks, 120) | aktualisierte Spule |
| `reset_spool_consumed_counter` (696-739) | Baseline in `extra["bambu_weight_used_baseline"]` statt `used_weight=0` (#2906) | aktualisierte Spule |
| `ensure_extra_field` / `_ensure_extra_fields` (1049-1148) | registriert Keys payload-getrieben, Listing einmal je Client (#2903/#2983) | bool; best-effort, nie wirft |
| `sync_ams_tray` (1.246-1.380) | AMS-Fach → Spool matchen (Tag) bzw. anlegen (RFID) oder per Slot-Hint updaten | Spule oder None |
| `_map_spoolman_spool` (helpers:327-521) | Spoolman→`InventorySpool`-Übersetzung inkl. Baseline-Folding, Preis je kg (#3194), Tag-Klassen (32/8-30 Hex) | `MappedSpoolFields` |
| `assert_safe_lan_service_url` (_url_safety.py:78-140) | SSRF-Guard für LAN-Dienste (loopback/RFC-1918 erlaubt, Schema/numerische IPs/Metadaten/Multicast blockiert) | wirft `ValueError` |
| `store_print_data` (tracking:410-573) | Print-Start-Schnappschuss + 3MF-Auslesen in Tracking-Zeile | DB-Zeile |
| `report_usage` (1252-1518) | Pfad 1 (3MF, + Tray-Split) und Pfad 2 (remain%-Delta), dann Archiv-Stempel | — |
| `_report_remain_delta_for_slots` (1564-1726) | `(start%−current%)·net_weight`, Spulen-Tausch/Swapping/Slot-Guards | Anzahl |
| `_PrintCost` / `_apply_spool_cost_to_archive` (735-764, 1729-1819) | je belasteter Spule zum Zeitpunkt der Buchung preisen, unpreisbare Gramm auf globalen Satz; nur Erstlauf | Archiv-Kosten |

### E. Befunde

Schweregrad: **H** hoch, **M** mittel, **N** niedrig, **I** Hinweis. Beleg: **gelesen** (Reproduktion war für diese Tranche nicht vorgesehen).

#### T7b-01 (H, gelesen) `report_usage` löscht den Verbrauchsnachweis, bevor Spoolman erreichbar sein muss — ein Netzfehler bei Druckende verliert die Buchung dauerhaft

In `report_usage` steht der Zeilen-Lösch-Commit an **tracking:1295-1297**:
```python
# Delete tracking row (we're done with it)
await db.delete(tracking)
await db.commit()
```
Erst danach (1303-1311) wird `spoolman_enabled` erneut gelesen und `_get_spoolman_client_with_fallback` aufgerufen, das bei fehlender Gesundheit `return None` liefert (619-643, »skipping usage reporting«, 640-641) — und `report_usage` steigt dann still mit bereits gelöschtem Nachweis aus. Derselbe Reihenfolgefehler existiert auch für den Schreibpfad selbst: schlägt `use_spool` in allen Slots fehl (Spoolman-Ausfall während der Buchung), ist die Zeile nicht mehr da — es gibt keine Outbox, keinen Zustand „unreported“, kein Retry bei nächstem Gelegenheit; ein Backend-Restart zwischen MQTT-Ende und Buchung hätte denselben Effekt.

`cleanup_tracking` (576-616) zeigt die richtige Reihenfolge vor: erst lesen (587-592), dann Teilverbrauch buchen (599-607), **dann** löschen (609-615). Auch der interne Inventar-Pfad nutzt eine persistente Sitzung (`discard_session` wird separat aufgerufen, mqtt_print_complete.py:609-619).

Konkret: Ein Druck, der beendet wird, während Spoolman gerade nicht antwortet, wird **nie** nachgebucht, und die Gramm-Information ist physisch weg (nur noch im 3MF-Neuaufruf, nicht im Slot-Mapping-Snapshot). Kostenseitig bleibt außerdem `_apply_spool_cost_to_archive` aus. Das ist die Konsistenz-/Race-Lücke der Tranche.

Vorschlag: **b.1**

#### T7b-02 (M, gelesen) `use_spool` ist nicht idempotent und wird ohne Wiederholung/Quittung gebucht — Fehler werden nur geloggt, Unterbuchung unaufgelöst

Der Verbrauchsschreiber ist ein nacktes PUT `/spool/{id}/use` ohne Idempotenz-Token (spoolman.py:896-917); Spoolman kennt keine Deduplication, ein wiederholter Aufruf verdoppelt die Gramm. PrintLab wiederholt deshalb bewusst nicht — gut gemeint, aber die Kehrseite hat niemand abgefangen:

- 3MF-Pfad: Alle drei Fehlerklassen werden nur als Warnung geloggt und der Slot verworfen (tracking:891-892); dasselbe im Split-Pfad (1035-1042) und im Detail-Partial-Pfad (1198-1212 via `_report_spool_usage_for_slots`).
- Remain-Delta-Pfad: `use_spool`-Fehler ebenfalls „silent-skip“ (1684-1690).

Ergebnis: Bei flüchtigem Netzfehler ist die Gramm-Zahl der Spule dauerhaft zu niedrig, und nichts im System merkt es (keine `spools_updated`-Anomalie-Warnung an die Oberfläche — nur `logger.warning`). Zusätzlich: überzieht eine Schätzung das vorhandene Restgewicht (Pfad 2 multipliziert grobe AMS-% mit Referenzgewicht, 1681), antwortet Spoolman — ohne `allow_negative` — mit 4xx; weil PrintLab das Feld nicht übergibt, bleibt die Spule in diesem Zustand „jeder spätere Verbrauch scheitert still“.

Der Kontrast zeigt, dass das Team das Problem kennt: `_raise_if_partial_failure` (inventory:245-259) macht Bulk-Schreibrouten laut, die Buchungspfade machen es still.

Vorschlag: **b.2**

#### T7b-03 (M, gelesen) Spoolman-Netzwerk mit Retries läuft inline im MQTT-Ende-Handler — langsamer Spoolman verzögert die Druckende-Verarbeitung um Sekunden bis Minuten

Der Ende-Handler wartet direkt: `await _report_spoolman_usage(printer_id, archive_id)` (mqtt_print_complete.py:625) bzw. `await _cleanup_spoolman_tracking(...)` (633). Innen hängt mindestens ein Health-Check (5 s Connect-Timeout, spoolman.py:138), bei Client-Neuanfang bis zu 3 GET-Versuche à 0,5 s Pause plus je-Timeout (179-220) und je Slot/Segment ein bis drei HTTP-Aufrufe mit 10 s Read-Timeout. Ein Spoolman, der nur langsam antwortet (Pi mit laufendem Druck, WLAN), hält die gesamte Callback-Kette — im selben Handler folgen danach Archiv-Finalisierung, Warteschlangen-Abgleich und die Ende-Benachrichtigungen — im ungünstigsten Fall über eine Minute an.

Der Druckstart ist dagegen sauber entkoppelt (kein Spoolman-HTTP, Aufruf in try/except, print_start_flow.py:1056-1067) — die Tranchen-Frage „blockiert der Druckstart?“ lautet also: **nein**, aber „blockiert das Druckende?“ lautet: **bei Ausfall ja, bis zum Timeout**.

Vorschlag: **b.3**

#### T7b-04 (M, gelesen) Neun Stellen initialisieren den Client, ohne den `ValueError` des SSRF-Guards zu fangen → HTTP 500 statt 400

`init_spoolman_client` wirft `ValueError`, wenn der Guard die URL beanstandet (spoolman.py:1.494-1.505 → `assert_safe_spoolman_url`). Abgefangen wird das in `get_spoolman_status` (133-138), in `connect_spoolman` (195-197) und in `_get_client` der Inventar-Routen (inventory:197-208) — überall mit korrektem 400. Nicht abgefangen:

- `spoolman.py:230` (sync), `464` (sync-all), `675` (get_spools), `700` (get_filaments), `737` (unlinked), `791` (linked), `847` (link), `1182` (unlink), `1246` (from-slot)
- `settings.py:682-683` schreibt `spoolman_url` ohnehin ungeprüft in die DB — der Guard läuft erst beim nächsten Zugriff.

Konsequenz: Wer eine (nun) verbotene URL speichert, bekommt auf Sync-/Abgleich-Routen einen nackten **500** (`ValueError` durch den Router), statt einer erklärbaren 400-Meldung — die Fehlerklasse ist bekannt, nur nicht an allen Aufrufen angeschlossen.

Vorschlag: **b.4**

#### T7b-05 (M, gelesen) Stale globaler Client und unserialisierter Client-Ersatz: Schreibaufrufe können nach einem URL-Wechsel weiter an die alte Adresse gehen

Die meisten Routen holen `client = await get_spoolman_client()` und initialisieren **nur bei `None`** (z. B. spoolman.py:226-232, 461-467, 672-677) — anders als `get_spoolman_status` (133) und `_get_client` (inventory:203-206), die `(client or base_url != url)` vergleichen. Nach `PUT /settings/spoolman` auf eine neue Adresse geht `sync_printer_ams` ohne Umweg über `/status` mit dem noch laufenden alten Client auf den **Alt-Host** schreiben. Dazu kommt, dass `init_spoolman_client` (1494-1505) den globalen Client ohne Sperre `close()`-t und ersetzt: zwei gleichzeitige Routenaufrufe (z. B. `sync-all` und ein Inventar-PATCH nach URL-Änderung) können den Client unter einem laufenden Request schließen. Auch das `_health_check_cache`-Modulglobal (inventory:88-89) mit URL-Eviction per Mitgliedschaftstest (212-213) ist anfangs- und race-anfällig, wenn auch im aktuellen Ein-URL-Betrieb harmlos.

Vorschlag: **b.5**

#### T7b-06 (M, gelesen) 3MF-/ZIP-Parsing synchron im Ereignis-Loop bei Druckstart (Gleiche Familie wie T5-05)

`store_print_data` ruft in einem `async def` die drei synchronen Extraktoren direkt auf (tracking:495-503: `extract_filament_usage_from_3mf`, `extract_layer_filament_usage_from_3mf`, `extract_filament_properties_from_3mf`; Signaturen ohne `async`, threemf_tools.py:971/170/237). Die letztgenannte lädt pro Schicht den G-Code-Header (`.gcode.3mf` kann einige MB fassen) und alles läuft als reines Zipfile/Regex/XML im Loop — auf dem Pi ein Vielfaches der Desktop-Werte von T5-05 (dort: 91 ms Parser je MB-Größe). Der Aufruf steht mitten im Druckstart-Fluss (print_start_flow.py:1057), also genau, wo MQTT- und Kamerarbeit parallel laufen. Kein `asyncio.to_thread`, keine Größenbeschränkung für das gelesene G-Code-Teil.

Vorschlag: **b.6**

#### T7b-07 (M, gelesen) Zwei ~120-zeilige Zwillingsblöcke für die MQTT-Slot-Konfiguration — die Drift ist historisch belegt

Der Tail nach dem Persistieren ist nahezu buchstabenidentisch an zwei Orten:
- `link_spool` (spoolman.py:940-1162): Material-Normalisierung (953-962), Farben-Alpha (964-966), Preset-Kaskade (983-1017), K-Profil-Auswahl (1036-1087), `ams_set_filament_setting` (1089-1099), `extrusion_cali_sel` (1101-1140).
- `assign_spoolman_slot` (inventory:1619-1858): dieselben Schritte in 1627-1705, 1730-1799, 1802-1842.

Der Kommentar in spoolman.py:975-982 beschreibt den Drift-Fall schon beim Namen („the same defect #1713 fixed on the assign path, in the function next door“). Genauso sind `sync_printer_ams` (212-445) und `sync_all_printers` (448-658) ~230 Zeilen Kopie mit nur drei Unterschieden (Druckerliste, Cache-Tupelbreite, Fehlerprefix). Bei so vielen fixen Issue-Referenzen in benachbarten Blöcken ist das nächste Versehen vorprogrammiert.

Vorschlag: **b.7**

#### T7b-08 (M, gelesen) `find_spool_by_tag` ohne Cache: ein kompletter Spoolman-Spool-Listing je Slot und Segment bei Abschluss

Die Signatur hat `cached_spools` als Parameter (spoolman.py:919-936), aber die Verbrauchspfade rufen sie ohne Cache auf — je Slot (tracking:830), je Split-Segment (969) und je Dichte-Lookup in `_report_partial_usage` (1187). Bei einem vierfarbigen Druck mit zwei Wechseln sind das bis zu ~8 volle `GET /spool`-Listungen (3 Versuche je) in Sekunden, auf dem Pi spürbar; bei Tausendern von Spulen jeweils auch ein paar MB JSON. Der Sync-Pfad zeigt, dass das Muster existiert (spoolman.py:293-298 „fetch all spools once“).

Vorschlag: **b.8**

#### T7b-09 (N, gelesen) Fehlertexte geben Interna und Fremdsystem-Rohdaten preis

- `connect_spoolman`: `detail=str(e)` (spoolman.py:200) und Sync-Routen `detail=f"...: {str(e)}"` (303, 494) leiten rohe `httpx`-Ausnahmen (Host, Protokolldetails) an die Oberfläche durch — Muster aus T5-06.
- `_translate_spoolman_errors` (inventory:232-240) gibt bei 502 `upstream_body` aus — bestückt mit `e.response.text[:500]` (spoolman.py:522-523, 562-565), also Spoolman-Interiorkürzeln im API-Response der PrintLab-UI. Für den eigenen LAN-Spoolman vertretbar, aber ein Muster, das bei Nicht-LAN-Deployment mitgeht.
- `use_spool` baut den `SpoolmanClientError` **ohne** `response_text` (spoolman.py:906-910) — dort, wo die Diagnose am nützlichsten wäre (z. B. „remaining would go negative“), fehlt sie.

Vorschlag: **b.9**

#### T7b-10 (N, gelesen) Breite `except`-Klassen mit Fehldiagnose-Risiko und Wiederholung von unwiederholbarem

`get_spools`/`_get_with_retry` fangen alle `Exception` und wiederholen dann auch offensichtlich nicht-transiente Fehler (4xx, JSON-Decode) mit 0,5 s Pause (spoolman.py:207-220, 249-262) und werfen schließlich `SpoolmanUnavailableError("Cannot reach Spoolman")` — ein 401/402 des (potentiell mit API-Key abgesicherten) Spoolman wird als „not reachable“ diagnostiziert (Routen antworten 503, spoolman.py:235). `get_filaments`/`create_vendor`/… (271-273 etc.) mappen ebenso jede Exception auf "Cannot reach" — ein Client-Fehler wird als Netzproblem reportet. Die Trennung `_request_spool`/`_request_filament` (489-571) zeigt, wie es korrekt aussieht; die älteren GET-Methoden sind einfach nicht auf Niveau gezogen.

Vorschlag: **b.4 bzw. b.10** (gemeinsam mit dem Muster)

#### T7b-11 (N, gelesen) Remain-Delta-Pfad löst Spulen ausschließlich über die lokale Slot-Zuordnungstabelle

`_report_remain_delta_for_slots` holt die Spulen-ID nur via `_resolve_spool_id_via_slot_assignment` (tracking:1652-1660) — ein RFID-`extra.tag`-Treffer ohne Slot-Zeile wird hier nicht mehr belastet (im Gegensatz zu Pfad 1, 829-842). Dokumentiert als bewusstes Design („#1459“-Kommentar 647-654), für den Anwender aber unintuitiv: Eine per NFC verknüpfte Spule kann für Prints **ohne 3MF** unbelastet bleiben, mit 3MF aber korrekt gebucht werden — abhängig vom 3MF vorhanden-sein, nicht von der Verknüpfung. Hinweis-Ebene.

#### T7b-12 (N, gelesen) Warteschlangen-Lookup in `store_print_data` ohne Drucker-Filter — `MultipleResultsFound` bei doppeltem Druck desselben Archivs

Die Queue-Recherche filtert nur auf `archive_id == … AND status == "printing"` und liest mit `scalar_one_or_none()` (tracking:484-489) — ohne `printer_id` in der WHERE. Läuft dasselbe Archiv gleichzeitig auf zwei Druckern (reprint + parallel), wirft der Lookup `MultipleResultsFound`; der Aufrufer schlürft das als `logger.warning` (print_start_flow.py:1066) und die Tracking-Zeile des zweiten (eigentlich: beider) Starts fehlt. Zufallskonstellation, aber genau der Konstellation, in der Spoolman-Buchung für Prints an zweiter Stelle ohnehin die wichtigste ist.

Vorschlag: **b.10** (Filter ergänzen)

#### T7b-13 (N, gelesen) Magic Numbers und Defaults ohne Bündelung

Verteilt über die Tranche: 3 Versuche / 0,5 s (spoolman.py:179-180, 224-225), `SPOOLMAN_FALLBACK_TARE = 250.0` (helpers:148), PLA-Defaultdichte in `_get_material_density` (spoolman.py:322-347, 1.24), Health-TTL 30 s (inventory:88-89), globaler Standard-Kostensatz 25.0 (tracking:1791-1793), `MAX`-Grenzen für Spulen-/Fachnummern (Schema-Felder 315-447). Lesbar und kommentiert, aber es gibt kein `constants`/Settings-Anbindung für das Retry-/Timeout-Profil, so dass Feinjustierung ein Code-Ändern ist — auf dem Pi ist gerade der Retry/Timeout-Mix T7b-03.

#### T7b-14 (I, gelesen) SSRF/URL-Bewertung (Restrisiko, dokumentiert)

Das URL-Handling ist eine der gelösten Stellen dieser Tranche (siehe F). Was verbleibt, ist im Guard selbst dokumentiert: symbolische Hostnamen werden **nicht über DNS aufgelöst** („deliberately… no DNS check“, _url_safety.py:105-132), das ist ein bewusster TOCTOU-Kompromiss. Konkret bleibt: Ein Hostname, der zur Laufzeit auf `169.254.169.254` o. ä. bindet, wird in den HTTP-Request durchgereicht — „DNS-Rebinding“ auf Cloud-Metadaten ist gegen den Guard allein nicht abgefangen, nur die beiden **literale** Hostnamen (`metadata.google.internal`, _url_safety.py:48-53) und die IP-Literale. Redirects sind abgeschaltet (spoolman.py:139, `follow_redirects=False`) und der Client sendet kein Auth/Secret/URL-Parameter (Spoolman hat das hier auch nicht), so dass „Klartext-Geheimnisse“ nicht anfallens. Auf einem Pi-Heimnetz, wo PrintLab selbst im RFC-1918 sitzt, ist das ein bewusst eingegangenes, dokumentiertes Risiko — Hinweis, kein Befund-Defekt (der Fehler würde erst greifen, wenn PrintLab außerhalb des Heimnetzes mit Cloud-Zugang deployt würde).

Vorschlag: **b.11** (Optional-Verbesserung)

#### T7b-15 (I, gelesen) `/sync-ams-weights` überschreibt `remaining_weight` mit der groben AMS-Prozentangabe

Die manuelle Route (inventory:1420-1544) rechnet `round(label_weight * remain% / 100, 1)` und PATCHt dieses Werte (1519-1522). AMS-% ist rundungsfehlerbehaftet (±1 % ≈ ±10 g je 1000-g-Spule) und driftet wie oben dokumentiert („AMS estimate drifts upward“, tracking:1638-1640) — ein Aufruf verreibt also die genauere 3MF-Buchung des letzten Drucks. Es ist eine nutzerinitiierte, auf dem Button dokumentierte Aktion; Hinweis, kein Fehler.

### F. Was gut gelöst ist

- **URL-/SSRF-Handling**: `follow_redirects=False`, `verify=True`, feste, getaktete `httpx.Timeout`s, Pooled limits (spoolman.py:136-146) — genau die Webhook-Härtungserwartungen aus früheren Tranchen, angewandt im ausgehenden Client. Guard geteilt (`_url_safety.py`), mit begründeter LAN-Ausnahme und getesteter numerische-IP-/Mapped-IPv6-Abdeckung; `_get_client` (inventory:193-208) prüft bei jedem Clientzugriff frisch.
- **Konsistenz-Design Pfad 1/2**: `handled_global_tray_ids` wird **vor** der Spulen-Auflösung markiert (tracking:958, 1451-1460), damit kein Slot doppelt gebucht wird; der Restpfad überspringt Spulen-Tausch (1630-1634), nicht am Print beteiligte Slots (1269-Guard, `_print_used_tray_keys`, 1521-1561) und unbekanntes remain (1615-1624). Der Guard gegen Positions-Guessing ist mit `mapping_is_guess` (1371-1378) laut und schreibt in dem Fall keine Archiv-Farbe/Typ (1498-1504).
- **Buchung und Kosten zusammen**: Preisen unmittelbar nach gelungener Buchung (885-890), unpreisbare Gramm gegen den globalen Satz abfedern (1748-1795), nur beim Erstlauf schreiben (1800-1804). `#2591` ist sauber gelöst.
- **Per-Spool-Locks für read-modify-write**: `merge_spool_extra`/`reset_spool_consumed_counter` teilen sich `extra_lock` (spoolman.py:716-717, 794-800), mit dem dokumentierten Deadlock-Hinweis, dass man nicht doppelt verschachteln darf (spoolman.py:1194-1198); Update-Route PATCHt Tag-Entfernung innerhalb des Locks mit Frisch-Holung (inventory:912-921).
- **Extra-Fields payload-getrieben registriert**: `_ensure_extra_fields` (spoolman.py:1113-1148) holt das „vergessene Registrierung“-Problem (#2903/#2983/#1357) von der Wurzel; die Unterscheidung Listing-`None`/`set()` (1019-1047) ist sorgfältig.
- **Verbrauchs-Mapping in `_map_spoolman_spool`** — die „Restgewicht/verbraucht/baseline“-Ableitung (#2906/#1390) ist mit Kommentar 387-426 und Klammern (`max`/`min`) robust gegen negative und von Hand gesetzte Werte; `_safe_*`-Helfer (108-144) filtern NaN/Inf/bool sauber heraus, bevor JSON-Schreibpfade erreicht werden.
- **Auth überall**: jede Route nutzt `RequirePermissionIfAuthEnabled` mit passender Permission (spoolman.py:106, 160, 205, 216, 451, 664, 689, 726, 780, 836, 1171, 1231; inventory:459-2320 alle; spool_auto_fallback.py:19, 41) — inkl. SETTINGS_UPDATE für connect/disconnect und Trennung FILAMENTS_* (sync) vs. INVENTORY_* (Bestand).
- **Antwort-Validierung**: `_map_spoolman_spool` validates `id` hart (helpers:335-343), malformed Spools werden übersprungen statt die Liste zu brechen (inventory:476-481), Filament-Liste normalisiert mit ID/0-g-Filter (2053-2096); Schema-Grenzen sind vernünftig gesetzt (`label_weight ≤ 100_000`, `weight_used ≤ label_weight`, Tag-Regexe, Feldlänge, 315-447) — negative Gramm/riesige Mengen sind über die UI-Schreibpfade nicht möglich.
- **Auto-Add kann abgeschaltet werden** und die Oberfläche zeigt dann den Übergang „+ Add to inventory“ (spoolman.py:1302-1312, create_spool_from_slot als nutzerseitiger Ausgang).

### G. Refactoring-Vorschläge

1. **b.1 (T7b-01):** In `report_usage` die Zeile erst nach erfolgreichem Client-Bezug (und idealerweise nach den Buchungen) löschen — oder besser: die Zeile mit einem `reported`/`pending`-Flag versehen und bei Buchungsläufen durch einen kleinen periodischen Job wieder aufnehmen. Minimum: die Reihenfolge aus `cleanup_tracking` (lesen→buchen→löschen) übernehmen; ein reiner Versatz des Lösch-Commits hinter `client.fetch`-Schritt (1295 → 1312) behebt bereits den häufigsten Fall (Offline bei Ende → Zeile bleibt, `spools_updated = 0`, Job rettbar).
2. **b.2 (T7b-02):** Fehlerklassen aus `_report_*` nicht still machen: bei `use_spool`-Fehler die Slot-Gramm in eine kleine Persistenztabelle `spoolman_unreported_usage` (printer/archive/slot/grams/Zeit) schreiben und von einem Periodiker/der nächsten Sync nachholen; zusätzlich `use_weight`-Schreibpfad gegen `remaining_weight` begrenzen (`min(g, max(0, remaining - used))`), damit die Spulen nicht ins Negative driftet und alle späteren Buchungen durch 4xx sterben.
3. **b.3 (T7b-03):** Spoolman-Arbeit am Druckende aus dem MQTT-Handler auslagern — `asyncio.create_task(report_usage(...))` mit eigener Fehlerprotokollierung (wie andernorts im Projekt üblich) oder `asyncio.to_thread`-Wrapper für Client-Holung; alternativ die Retry-Zeit bei der Buchung auf 1 Versuch begrenzen und dem b.2-Nachholer die Wiederholungen überlassen.
4. **b.4 (T7b-04):** `init_spoolman_client`-Callstellen auf die `_get_client`-Hilfsfunktion aus `spoolman_inventory.py` vereinheitlichen (oder `ValueError` an 9 Stellen in 400 übersetzen). Parallel: `spoolman_url` beim Schreiben in settings.py einmal gegen den Guard prüfen, sofern nicht leer (guard-Verhalten ist idempotent und kostet nichts).
5. **b.5 (T7b-05):** Globalen Client hinter eine kleine `get_or_init_client(url)`-Hilfsfunktion legen, die `base_url`-Abgleich + Lock (`asyncio.Lock`) um init/close macht; damit ist auch das `_health_check_cache`-Modulglobal verschwindbar.
6. **b.6 (T7b-06):** Die drei Sync-Extraktoren in `store_print_data` via `asyncio.to_thread` ausführen (Muster aus Bibliothek-Upload T5-05, dort PDF-Vorschau schon so); damit ist auch T7b-13-Timeout-Druck im Loop entlastet.
7. **b.7 (T7b-07):** Den MQTT-Slot-Konfigurations-Tail (spoolman.py:940-1162 / inventory:1619-1858) in einen gemeinsamen Service-Helfer ziehen (`configure_slot_for_spool(db, printer_id, ams, tray, spool_map, user, current=...)`), inkl. der K-Profil-Kaskade; analog sync/sync-all auf einen Kern mit Drucker-Liste reduzieren.
8. **b.8 (T7b-08):** In `report_usage`/`_report_partial_usage` einmal `get_all_spools()` (oder `_get_with_retry("/spool")`) ziehen und `cached_spools=` an alle `find_spool_by_tag`-Aufrufer durchreichen; die Funktion ist als Parameter bereits dafür gebaut.
9. **b.9 (T7b-09):** Fehlertexte sanieren — 503-Detail nur `type(e).__name__` (oder generisch „Spoolman nicht erreichbar“) + Detail in Log; `SpoolmanClientError` für `use_spool` mit `response_text[:500]` füllen.
10. **b.10 (T7b-10/T7b-12):** In `get_spools`/`_get_with_retry` die Retry-Klasse auf `(httpx.ReadError, httpx.RemoteProtocolError, httpx.ConnectError)` beschränken (Muster existiert im Verzweigungsblock) und httpx-Status-4xx als `SpoolmanClientError` durchreichen; in `store_print_data` die Queue-Query um `.where(printer_id == printer_id)` ergänzen.
11. **b.11 (T7b-14):** Optional, nur wenn PrintLab irgendwo außerhalb eines Heimnetzes läuft: Symbolische Hostnamen einmalig (beim Setzen der URL) per `getaddrinfo` auflösen und IP-Klassen prüfen, inkl. des dokumentierten TOCTOU-Fensters über kurze DNS-Cache-TTL; für den Pi-Heimnetz-Betrieb unverändert lassen.

### H. Offen (nicht gelesen)

- Die Spoolman-Client-Benutzung außerhalb der Tranchendateien: `inventory.py` (interne Spul-Routen, nur Import/Aufrufzeile 623), `spoolbuddy.py` (75-110), `location_service.py` (`maybe_sync_spoolman_locations`), `lifespan_flow.py:181`, `mqtt_status_flow.py:1205` — die dortigen Aufrufkonventionen (Locks, Guards) wurden nicht gelesen.
- `services/slot_unlink_grace.py` und `services/spool_linkage.py` (nur Namenszitat), `tag_conflict.py` — Verhalten der Unlink-Gnadenfrist unklar.
- `utils/tray_split.py::compute_tray_split_grams` (Segmentmathematik hinter dem Split-Pfad) und die `usage_tracker`-Helfer (`_decode_mqtt_mapping`, `_match_slots_by_color`, `_archive_colors_from_spools`, `_archive_types_from_spools`, `_spool_color_to_hex`) — die Buchungslogik wurde nur über deren Rückgabewerte beurteilt.
- Die Tracking-Modelle (`models/active_print_spoolman.py`, `spoolman_slot_assignment.py`, `spoolman_k_profile.py`), einschließlich JSON-Serialisierung und Indizes der `ActivePrintSpoolman`-Tabelle.
- `backend/tasks`/Startup-Jobs, die `ActivePrintSpoolman` leeren oder migrieren (falls vorhanden) — Persistenz-/Migrationsverhalten der Tracking-Tabelle über Versionen hinweg ist aus den Diensten allein nicht beurteilbar.
- `schemas/spoolman.py`, `schemas/supplier.py`, `schemas/spool.py` sowie Frontend-Nutzung der Routen — UI-Verträge außerhalb dieser Tranche.

## Teil C. Eigener Inventar (Spools, Slots, Tags, CSV)

### A. Abdeckung (ehrlich)

Gelesen nach Risiko: die komplette Route (83 Funktionen, 65 Endpunkte auf 3.190 Zeilen) und alle Stufe-A-Dienste vollständig; die Slot-Helfer als Inventar.

| Datei | Zeilen | Funktionen | Stufe | Was gelesen wurde |
|---|---:|---:|---|---|
| `api/routes/inventory.py` | 3.190 | 83 | **A (Teile), B (Rest)** | **Stufe A gelesen:** CSV-Import/Export (Z. 1.401–1.502), Spool-CRUD inkl. Bulk (Z. 1.562–1.883), K-Profiles/Lieferanten/Preset-Replace (Z. 1.889–2.045), Assignments (Z. 2.051–2.369), Tag-Linking (Z. 2.375–2.493), Usage-Löschen (Z. 2.709–2.722), AMS-Gewichtssync (Z. 2.728–2.820), `create_spool_from_slot` (Z. 3.105–3.190), Farb-/Spool-Katalog-CRUD, Reset, Bulk-Delete (Z. 503–1.264), Locations/Suppliers (Z. 597–964), Farben-Sync (Z. 1.266–1.375), Helper (Z. 2.823–2.836). **B (Inventar):** Shopping-List, SKU-Settings, Stats-Endpunkte (Z. 2.523–3.096 nur überflogen — Lesepfade, keine Schreibpfade außer Status-Update geprüft) |
| `services/spool_csv.py` | 623 | 16 | **A** | vollständig |
| `services/spool_tag_matcher.py` | 681 | 7 | **A** | vollständig |
| `services/spool_linkage.py` | 501 | 5 | **A** | vollständig |
| `services/spool_filament_preset.py` | 127 | 4 | **A** | vollständig |
| `services/spool_assignment_notifications.py` | 225 | 7 | **A** | vollständig |
| `services/color_catalog_lookup.py` | 158 | 5 | **A** | vollständig |
| `services/inventory_mode.py` | 42 | 1 | **A** | vollständig |
| `services/material_number.py` | 75 | 3 | **A** | vollständig |
| `services/tag_conflict.py` | 40 | 1 | **A** | vollständig |
| `services/slot_unlink_grace.py` | 144 | 8 | **A** | vollständig (Grace-State, gehört funktionell zum Unlink) |
| `services/slot_kprofile.py` | 189 | 2 | **B** | vollständig gelesen, Inventar + Auffälligkeiten |
| `services/slot_nozzle.py` | 179 | 6 | **B** | vollständig gelesen, Inventar |
| `services/slot_preset_writer.py` | 170 | 3 | **B** | vollständig gelesen, Auffälligkeiten (T7c-10) |
| `services/ams_slot_presence.py` | 60 | 1 | **B** | vollständig gelesen |

Extern nachgelesen (nicht bestandteil der Tranche, nur Beleg): `models/spool.py:85–99` (Kaskaden), `models/spool_assignment.py:15–16` (`ondelete="CASCADE"`), `models/spool_usage_history.py:15–18`, `schemas/spool.py:128–163, 194–195` (SpoolBulkCreate), `main.py:221–225` (Lock-Fassade).

### B. High-Level-Überblick

- **Zweck:** Das eingebaute Inventar verwaltet Spools als eigene Tabelle (`spool`), dazu Stammdaten (Spool-/Farb-/Lieferanten-Katalog, Lagerorte), RFID-Tag-Verknüpfung, Slot-Zuweisungen (`spool_assignment`) und CSV-Roundtrip. Parallel existiert Spoolman-Modus; `inventory_mode.py` entscheidet je Lesung, welche Slot-Tabelle „zählt“ (`inventory_mode.py:27–42`).
- **Besonderheit:** Die Route ist die größte der Codebase und mischt drei Ebenen: HTTP-Schemas/Katalog-CRUD, MQTT-Slot-Konfiguration (`apply_spool_to_slot_via_mqtt`, Z. 122–402) und Bestandsbuchhaltung. Kein Dateischreiben auf der Platte — alle Datenpfade laufen über die Datenbank; der CSV-Import ist der einzige Upload, und der ist mit 5 MB begrenzt und gestückelt gelesen (`inventory.py:116, 1458–1465`).
- **Slot-Logik:** Vier Schreibpfade konkurrieren um dieselbe `spool_assignment`-Zeile: manueller Assign (Z. 2116), manueller Unassign (Z. 2337), RFID-Auto-Assign (`spool_tag_matcher.auto_assign_spool:499`) und der Background-Unlink aus `on_ams_change` (`spool_linkage._unlink_stale_assignments:35`). Nur der Unlink-Pass hält seit #3186 einen je-Drucker-Lock — alle anderen nicht (T7c-01).
- **Verweis-Integrität:** ORM-Kaskaden räumen auf (`models/spool.py:85–99`), `spool_assignment.spool_id` hat `ondelete="CASCADE"` — Spool löschen hinterlässt keine toten Zuweisungszeilen. Dafür kann man einen laufenden Druck „trockenlegen“, ohne dass etwas widerspricht (T7c-12).
- **Tag-Datenmodell:** `tag_uid`/`tray_uuid` haben **keinen** Unique-Index; drei Schreibpfade (link-tag mit Konfliktprüfung, PATCH ohne, Bulk-Copy ohne, Auto-Link ohne) liefern unterschiedliche Garantien (T7c-02).

### C. Kontroll- und Datenfluss

#### C1. Spool anlegen (REST)

```
POST /inventory/spools
  INVENTORY_UPDATE → prepare_internal_spool_payload(db, …)      [validate: Ort, Kategorie, Normierung]
  → apply_material_number_inheritance(db, payload)              [material_number.py:57 SELECT neueste Zeile]
  → Spool(**payload) → db.add → db.flush()
  → apply_supplier_inheritance(db, spool)                       [Lieferanten-Donor-Zeilen]
  → db.commit() → broadcast("inventory_changed") → Nach-SELECT mit Eager-Loads (Z. 1583)
```

Bulk (`POST /spools/bulk`, Z. 1588) macht dasselbe, aber `quantity` ≤ 100 (`schemas/spool.py:163`) — und kopiert **jedes** Feld samt `tag_uid`/`tray_uuid` in alle Kopien (Z. 1603–1606) → T7c-02.

#### C2. CSV-Import (der einzige Schreibweg mit Dateikonsum)

```
POST /inventory/spools/import?dry_run=
  INVENTORY_UPDATE → file.size-Precheck → while chunk := await file.read(64 KB):  ← begrenzt, MAX_CSV_IMPORT_BYTES = 5 MB
  → parse_and_validate(bytes, db)          ← SYNCHRON im Event-Loop: csv.reader + Zeilenvalidierung + Farbauflösung
       UTF-8-sig dekodieren (spool_csv.py:311) → Header-Normalisierung → je Zeile:
       SpoolCreate-Gate, Gewichtsbounds, Farbkatalog in Memory (Z. 338), Dup-Warnung (Z. 538), Lieferanten namentlich (Z. 510–526)
  → dry_run=true: ImportPreview zurück, nichts geschrieben
  → sonst: nur Zeilen mit status=="valid" → Spool(**row.spool) + flush + SpoolSupplier-Zeilen
  → EIN commit() für die ganze Datei (inventory.py:1493–1494) + broadcast
  Rückgabe: ImportResult mit error_rows
```

Kein Formel-Injektionsproblem: Export präfixiert `=+ -@ \t \r`-Zellen mit `'` (`spool_csv.py:573–583`), Import strippt exakt das zurück (`:586–598`).

#### C3. Slot-Zuweisung — vier Konkurrenten auf einer Zeile

```
Manuell:  POST /inventory/assignments
            Spool-Lookup (archiviert → 400) → Live-Tray-State lesen (fingerprint, tray_exist_bits via spool_present)
            → alte Zeile (printer,ams,tray) SELECT+DELETE+FLUSH → neue SpoolAssignment → commit (Z. 2186–2210)
            → slot_unlink_grace.forget_slot
            → apply_spool_to_slot_via_mqtt (außer slot definitiv leer, Z. 2268–2270)
                 preset-Kaskade (spool_filament_preset) → resolve_slicer_filament → ams_set_filament_setting
                 → extrusion_cali_sel (K-Profil oder cali_idx=-1) → register_assignment_verification
                 → upsert_slot_preset_for_spool  ← macht EIGENES db.commit() UND frisst alle Errors (slot_preset_writer.py:78, 79–86)
            → pending_config-Flag → broadcast

RFID:     MQTT-Handler (on_ams_change) → get_spool_by_tag (fuzzy, T7c-03) → auto_assign_spool
            → gleiche SELECT+DELETE+FLUSH-Sequenz OHNE Lock (spool_tag_matcher.py:536–557)
            → nur extrusion_cali_sel (ams_set_filament_setting bewusst NICHT, Z. 560–564)
            → upsert_slot_preset_for_spool (commit im Hintergrundpfad)

Unlink:   on_ams_change → _unlink_stale_assignments  ← UNTER dem je-Drucker-Lock (spool_linkage.py:49)
            fingerprint-Vergleiche, Tray-gefolgt-Checks, Grace (slot_unlink_grace:120 s),
            delete → commit → broadcast pro Slot
```

#### C4. Spool löschen

```
DELETE /inventory/spools/{id}            ← kein Check: zugewiesen? archiviert? im Druck?
  db.delete(spool) → ORM-Kaskade k_profiles/assignments/supplier_links (models/spool.py:85–99)
  DB-Kaskade spool_usage_history (spool_usage_history.py:15) → commit → broadcast
Bulk:  SELECT … WHERE id IN (…) → jede Zeile einzeln db.delete → commit (Z. 1814–1830)
```

### D. Funktionsaufbau (Kern)

| Baustein | Wo | Zweck | Nebenwirkung / Rückgabe |
|---|---|---|---|
| `apply_spool_to_slot_via_mqtt` | `inventory.py:122` | Slot per MQTT konfigurieren (Preset, Setting-ID, K-Profil, Kalibrierung) | MQTT-Kommandos, Verifikationsregistrierung, Slot-Preset-Zeile; `True`=publiziert |
| `import_spools_csv` / `export_spools_csv` | `inventory.py:1429, 1401` | CSV-Roundtrip | N-Zeilen Spools in **einer** Transaktion; Export als Bytes im Speicher |
| `parse_and_validate` | `spool_csv.py:301` | CSV parsen/validieren, nie schreiben | `ImportPreview` mit je-Zeile-Status |
| `create_spool_from_tray` / `find_matching_untagged_spool` / `get_spool_by_tag` / `auto_assign_spool` | `spool_tag_matcher.py:52, 270, 404, 499` | RFID-Erkennung: Spool aus Tray-Daten erzeugen, ungetagten Doppelgänger finden, Tag-Lookup, Auto-Zuweisung | Spool-Zeile, evtl. Tag-Überschreiben (`link_tag_to_inventory_spool:371`), `SpoolAssignment`, MQTT |
| `_unlink_stale_assignments` / `_expire_spoolman_empty_slots` / `_recheck_held_unlinks` | `spool_linkage.py:35, 398, 481` | Automatisches Entknüpfen von Slots, deren Spool weg ist — mit Grace-Fenster | `DELETE`-Zeilen, Fingerprint-Updates, Broadcasts |
| `slot_unlink_grace` | `slot_unlink_grace.py:54–105` | In-Memory-Holds `(printer, scope, ams, tray, spool)` → first/last seen | Recheck-Task je Drucker |
| `resolve_slot_nozzle` / `flow_matches` | `slot_nozzle.py:160, 75` | Extruder + Dünnendurchmesser + Flow je Slot (einmal gemessen, ein Ort) | `SlotNozzle` |
| `resolve_spool_preset` / `_pick` | `spool_filament_preset.py:100, 41` | Preset-Kaskade (Modell+Düse → Modell → Spool) | `(filament, name)` |
| `upsert_slot_preset_for_spool` | `slot_preset_writer.py:89` | Anzeigepreset je Slot pflegen | DB-Zeile, **eigenes commit()**, Exceptions geschluckt |
| `notify_missing_spool_assignments_on_print_start/complete` | `spool_assignment_notifications.py:112, 192` | Warnung, wenn der Druck Mapping-Slots ohne Zuweisung nutzt bzw. Debit schiefging | WS + Anbieter-Notification |
| `resolve_bambu_color` / `product_line_rank` / `best_product_line_match` | `color_catalog_lookup.py:34, 100, 145` | Hex+Sub-Brand → Farbname; Linie aus Filament-Namen bewerten | `CatalogColor` / dict |
| `apply_material_number_inheritance` | `material_number.py:57` | Materialnummer vom zuletzt berührten Geschwister-Spool erben | payload ergänzt |
| `tag_already_linked` | `tag_conflict.py:24` | strukturierte 409 mit Träger-Spool-ID | HTTPException |

### E. Befunde

Schweregrad: **H** hoch, **M** mittel, **N** niedrig, **I** Hinweis. Alle **gelesen**, Beleg `datei:zeile` (Pfade relativ zu `backend/app/`).

#### T7c-01 (M, gelesen) Slot-Zuweisung: nur der Background-Unlink hält den je-Drucker-Lock — Assign/Unassign/RFID-Auto-Assign laufen daneben

Seit #3186 serialisiert `_unlink_stale_assignments` sich selbst mit `_rt()._get_ams_assignment_lock(printer_id)` (`spool_linkage.py:49`); die Lock-Fassade existiert in `main.py:221–225`. Die drei anderen Schreibpfade auf `spool_assignment` nehmen sie **nicht**:

- `assign_spool`: SELECT → DELETE alte Zeile → flush → INSERT (`inventory.py:2187–2208`), ohne Lock;
- `unassign_spool`: DELETE (`inventory.py:2346–2358`), ohne Lock;
- `auto_assign_spool` (RFID-Pfad, läuft bei Druckstart/Traywechsel): identische SELECT+DELETE+INSERT-Folge (`spool_tag_matcher.py:536–557`), ohne Lock.

Typische Race: während ein AMS-Push den Unlink-Pass durchläuft (der eine `async_session` und die Lock-Zeit belegt), legt das REST-UI dieselbe (printer, ams, tray)-Zeile neu an — der Unlink-Pass hat die alte Zeile bereits geladen und löscht daraufhin die **neue** Zuweisung weg, oder zwei Pfade fügen zwei Zeilen für denselben Slot ein. Zwei Zeilen zur Folge haben dann `scalar_one_or_none()`-500s an jeder Lesestelle, u. a. `assign_spool:2194` selbst, `slot_kprofile.py:79–87`, `spool_tag_matcher.py:543`. Es gibt auch keinen Unique-Index auf `(printer_id, ams_id, tray_id)`, der das auffangen würde.

Vorschlag: c.1.

#### T7c-02 (M, gelesen) RFID-Tags: eine ID, vier Schreibpfade, keine Unique-Constraint — Bulk-Create und PATCH erzeugen Duplikate

`link_tag_to_spool` prüft sauber gegen aktive Spools und räumt Archivierte auf (`inventory.py:2434–2480`) — der Kommentar dort gesteht selbst, dass „neither column has a unique index, PATCH /spools/{id} writes them with no conflict check, and POST /spools/bulk copies a single payload — tag included — into every row“ (`:2429–2434`). Konkret:

- `SpoolBulkCreate` erbt `tag_uid`/`tray_uuid` aus `SpoolBase` (`schemas/spool.py:128–129`); `bulk_create_spools` wendet **denselben** payload bis zu 100-mal an (`inventory.py:1603–1606`) → bis zu 100 Spools tragen dieselbe RFID-Identität.
- `PATCH /spools/{id}` nimmt `tag_uid`/`tray_uuid` unbehindert an (`inventory.py:1630–1645`).
- Der RFID-Auto-Link `link_tag_to_inventory_spool` schreibt `tag_uid`/`tray_uuid` ohne jede Konfliktprüfung („Update slicer preset if not already set“ prüft nur `slicer_filament`, Tags überschreibt es blind; `spool_tag_matcher.py:377–381`).
- `replace_k_profiles`-Nachbarproblem ist hier nicht — aber dieselbe Inkonsistenz (T7c-06).

Folge: `get_spool_by_tag` löst Duplikate mit `ORDER BY id`-First (`inventory.py:1540–1543`, `spool_tag_matcher.py:417–420`) — Verbrauchsbuchung und Slot-Erkennung treffen eine willkürliche Auswahl; der 409-Mechanismus aus `tag_conflict.py` greift nur im link-tag-Pfad, sonst 500/Stillstand.

Vorschlag: c.2.

#### T7c-03 (M, gelesen) Fuzzy-Tag-Vergleich kann den falschen Spool treffen (Suffix- und Erstzeichen-Varianz)

`get_spool_by_tag` im Service fällt bei exaktem Fehlschlag auf LIKE-Suffix-Suche über bis zu 100 Kandidaten und akzeptiert außer „eine Seite ist Suffix der anderen“ auch **gleiche Länge, abweichendes Erstzeichen** (`spool_tag_matcher.py:470–494`, beide Varianten loggen selbst „first-char variance“). Auf einem Bestand, in dem UIDs aus demselben Reader-Format stammen (identische Länge!), entscheidet damit ab Zufallsreihenfolge ein *einziges falsches Erstzeichen nichts*, während zwei echte Tags der Form `A45012F…`/`B45012F…` kollidieren. Verbrauchs-Buchungen (`usage_tracker` löst über dieselbe Lookup-Familie) können dann auf dem falschen Spool landen, ohne WARN außer der „variance“-Logzeile. Kein Grenzwert, wie viele Kandidaten wirklich normalisiert werden — `.limit(100)` verlagert das Problem nur.

Vorschlag: c.3.

#### T7c-04 (M, gelesen) CSV-Encoding-Roundtrip bricht am Excel-CP1252-US: Export ohne BOM, Import nur UTF-8

Export schreibt `output.getvalue().encode("utf-8")` **ohne BOM** (`spool_csv.py:570`). Excel (Windows) liest eine BOM-lose Datei als ANSI/cp1252 → alle Umlaute (Farb-/Notizspalten) werden beim bloßen Ansehen und Speichern verunstaltet. Der Import akzeptiert ausschließlich `utf-8-sig` und sonst Abbruch mit „File is not valid UTF-8 text.“ (`spool_csv.py:310–313`) — ein Anwender, der die exportierte Datei in Excel einmal berührt hat, kann sie nicht wieder importieren. Die Diagnose des Fehlers nennt nicht das Encoding. Ein Export als `utf-8-sig` (ein Byte-Präfix) behebt beide Seiten.

Vorschlag: c.4.

#### T7c-05 (N, gelesen) Synchrones CSV-Parsen im Ereignisloop — die 5-MB-Grenze begrenzt den Speicher, nicht die Blockierzeit

Der Import ist korrekt gestückelt gelesen (`inventory.py:116, 1458–1465`; der Precheck via `file.size` fehlt nicht). Danach läuft aber `parse_and_validate` **als synchroner Funktionskörper in `async def`**: `csv.reader` über bis zu 5 MB, je Zeile Pydantic-Gate + Farbauflösung gegen hunderte Katalogzeilen (`spool_csv.py:315–354, 338`). Auch `serialize` (Export, `:557–570`) blockiert. Auf dem Pi sind das einige hundert Millisekunden Loop-Stand pro MB (vgl. T5-05-Messung: vergleichbare CPU-Arbeit). Kein Sicherheitsproblem, aber bei 5 MB spürbar für parallele MQTT-Verarbeitung. Der Docstring sagt weiter, die Route rufe die Funktion „once for the dry-run preview … and again on confirm“ an (`spool_csv.py:9–12`) — die Route ruft sie **einmal** auf und persistiert aus dem Preview-Ergebnis (`inventory.py:1465–1477`); der Beschreibungstext ist veraltet.

Vorschlag: c.5.

#### T7c-06 (N, gelesen) `replace_k_profiles` fehlt die Duplikat-Validierung, die der Nachbar-Endpoint hat

`replace_filament_presets` lehnt Duplikate auf (printer_model, nozzle_diameter) mit 422 ab, **bevor** sie löscht, und landet die Deletes per flush vor den Inserts gegen die UNIQUE-Constraint (`inventory.py:2014–2034`). `replace_k_profiles` direkt daneben prüft nichts (`inventory.py:1900–1928`): Ein Payload mit zwei Profilen für denselben Drucker/Düse/Extruder wird anstandslos persistiert; die Auswahl im Assign-Pfad nimmt dann „exact_kp oder first fallback“ (`inventory.py:261–277`, `spool_tag_matcher.py:579–591`) und wählt willkürlich. Kein UNIQUE-Constraint am Modell rettet hier (im Gegensatz zu `SpoolFilamentPreset`).

Vorschlag: c.6.

#### T7c-07 (N, gelesen) FilamentColors-Sync: SELECT je Zeile (N+1), unbegrenzte Seiten, Hex ohne Validierung, breite except

`sync_from_filamentcolors` (SSE, `inventory.py:1266–1375`): je Swatch ein eigener `SELECT` gegen den Farbkatalog (`:1321–1329`) — bei ~600+ Swatches der Seite genau das N+1-Muster, das `spool_csv._load_color_catalog` bewusst vermieden hat (`spool_csv.py:194–202`). Die Seiten-Loop läuft ungebunden bis keine `results` mehr kommen (`:1289–1357`); es gibt zwar keine Eingabegröße, aber eine lange SSE-Session hält eine Verbindung offen. Eingehende `hex_color` werden nur mit führendem `#` versehen und geuppercased (`:1317–1318, 1337`), **nicht** gegen das Muster `_HEX_COLOR_PATTERN` (Z. 449) validiert, das die CRUD-Route erzwingt — der Sync ist also der eine Pfad, der kaputte Hex-Werte in die Tabelle schreiben kann, die `/colors/map` dann per `len(key) != 6` stillschweigend überspringt (`:1027–1029`). Der Endpunkt braucht `INVENTORY_UPDATE` und erzeugt pro Seite einen Commit — OK; das breite `except Exception` liefert nur „Unexpected error“ (`:1371–1373`).

Vorschlag: c.7.

#### T7c-08 (N, gelesen) Tote Codezeile und DELETE-in-Loop statt DELETE-Statement

- `reset_spool_catalog` führt `await db.execute(select(SpoolCatalogEntry))  # ensure table loaded` **auf** dem Ergebnis nichts macht (Z. 585) und selektiert die Tabelle dann gleich erneut (`:587`) — ein Relikt.
- Mehrere Bulk-Deletes loopen ORM-Deltes statt eines `delete()`-Statements: Spool-Katalog (`:571–576`), Farb-Katalog (`:1127–1132`), Spool-Bulk-Delete (`:1821–1827`), Usage-History-Clear (`:2718–2720`) — bei 100er-Batches sind das 100 Einzel-DELETEs. `clear_shopping_list` macht es richtig mit `delete(...).returning(...)` (`:3093`). Kein Halb-Zustand: alle in einer Transaktion mit einem Commit am Ende.

Vorschlag: c.8.

#### T7c-09 (I, gelesen) Schichtbruch: Services importieren Route-Module (und `main`) — dokumentiert, aber strukturell

Der Unlink-Pass holt sich fast alles dynamisch über `importlib` aus `backend.app.main` plus `_find_tray_in_ams_data` aus der Routendatei (`spool_linkage.py:23–27, 52, 92, 121, 202`); `spool_tag_matcher` importiert `_BUILTIN_FILAMENT_NAMES` aus `api.routes.cloud` (`:185–189, 388`) und `_find_tray_in_ams_data` aus `inventory.py` (`:521`); `inventory_mode` importiert `get_setting` aus `routes.settings` (`inventory_mode.py:36`); `slot_unlink_grace` registriert den Recheck per Callback zurück nach unten (`spool_linkage.py:501`). Alles **bewusst** so (Docstrings sagen es), aber: das Inventar-Domainwissen liegt jetzt im HTTP-Layer, ein Test muss Route-Module laden, um Service-Logik zu prüfen, und die Route-Datei wächst nur weiter (3.190 Zeilen). Ein `services/tray_lookup.py`-Auslagerung würde `spool_linkage`, `spool_tag_matcher` und `inventory.py` gleichzeitig entlasten (vgl. `_find_tray_in_ams_data` ist dreifach implementiert: `inventory.py:2826`, `spool_assignment_notifications.py` über Global-ID, `spool_linkage` über `_rt().`-Bezug).

Vorschlag: c.9.

#### T7c-10 (N, gelesen) `upsert_slot_preset` committet fremde Session und schluckt alle Fehler

Der Hilfshilfer macht `await db.commit()` auf der **Aufrufer-Session** (`slot_preset_writer.py:78`) und fängt `except Exception` (`:79–86`). Beim HTTP-Assign ist das harmlos (Assignment bereits committet, Z. 2208). Im RFID-Hintergrundpfad ist es ein stiller Vorzeitig-Commit: `auto_assign_spool` flushed Spool/Assignment (`spool_tag_matcher.py:548–557`), dann kommt der Preset-Upsert und committet **beides schon einmal**, obwohl der aufrufende MQTT-Handler danach weitere Schritte (Spool-Verfeinerungen, `link_tag_to_inventory_spool`) an derselben Session ausführen will — schlägt einer hiervon fehl, ist die Zuweisung bereits persistent, und die Rollback-Absicht des Oberpfades bleibt leer. Der Fehler-Schluckboden ist „Soft-fails“ dokumentiert (`:43–44`) — aber ein db-commit-Fehler, der still unterging, verfälscht den Folgestatus der Session (abgebrochene Transaktion wird weitergenutzt).

Vorschlag: c.10.

#### T7c-11 (N, gelesen) `create_spool_from_tray` kann an MQTT-Daten scheitern, die „normale“ Werte tragen

`label_weight = int(tray_data.get("tray_weight", 1000))` (`spool_tag_matcher.py:69`): `tray_weight` kommt unverdünnt aus dem AMS-Report. Sendet Firmware einen Dezimalbruch („1000.5“) oder String mit Einheit, wirft `int()` einen `ValueError` mitten in der RFID-Auto-Add-Pipeline (im Gegensatz zu `remain_pct`, das hier drei Zeilen später sicher gecastet wird, `:196–199`). `create_spool_from_slot` (REST, `inventory.py:3158`) leitet denselben Wert durch — ein 500 statt einer sauberen Fehlermeldung. Analog liest `nozzle_min/max` (`:67–68, 232–233`) auch unverdünnt.

Vorschlag: c.11.

#### T7c-12 (N, gelesen) Spool-Löschen erlaubt „trockenlegen“ eines laufenden Drucks nebenbei

`delete_spool` und `bulk_delete_spools` prüfen weder `archived_at` noch laufende Zuweisungen (`inventory.py:1648–1663, 1814–1830`). Die Kaskaden räumen korrekt auf (`models/spool.py:85–99`, `spool_usage_history.py:15`) — aber genau dadurch verschwindet die `spool_assignment` still, während ein Druck läuft: der Verbrauchs-Debit am Druckende findet keine Zuweisung mehr, und der Nutzer erhält bestenfalls die #2812-Completion-Notification (`spool_assignment_notifications.py:192–225`), nicht aber eine Antwort am Lösch-Button, die vor der Folge warnt. Archiv (Soft-Delete, Z. 1666) existiert als sicherer Weg — UI entscheidet, Backend nicht.

Vorschlag: c.12.

#### T7c-13 (I, gelesen) Kleinigkeiten

- `clear_spool_usage_history` antwortet `{"status": "cleared"}` auch für unbekannte Spool-IDs (kein 404, `inventory.py:2709–2722`; der Nachbar `get_spool_usage_history` prüft, `:2510–2512`).
- `limit`-Parameter von Usage-Endpunkten unbegrenzt (`:2502, 2694`) — „limit=1000000“ lädt die ganze History in den Speicher; kein CAP.
- `_load_settings_map` lädt die **gesamte** Settings-Tabelle, um einen Schlüssel zu lesen (`inventory.py:600–602`), und in `update_location` zweimal pro Request (`:739, 763`).
- `_spool_counts_for_locations` fällt auf interne Zählung, wenn der Spoolman-Call scheitert, **ohne** das Ergebnis zu kennzeichnen — der UI-Zähler zeigt dann still interne Zahlen in Spoolman-Ansicht (`inventory.py:632–655`).
- `reset_spool_catalog`/`reset_color_catalog` löschen auch Custom-Zeilen (das ist „reset“ ok, aber die Wörter „Delete all“ mit anschließendem Seeding sind die einzige Absicherung, `inventory.py:587–594`). Beide Route-Sets haben korrekt `INVENTORY_UPDATE`.

### F. Was gut gelöst ist

- **Der CSV-Import ist der disziplinierteste Upload des Backends:** Größe-Precheck **und** gestückeltes Lesen mit 64-KB-Chunks gegen 5 MB (`inventory.py:116, 1458–1465`), zwei Phasen mit Dry-Run, die **gesamte** Persistenz in **einer** Transaktion (`:1470–1494`), valide Zeilen mit demselben `SpoolCreate`-Gate validiert wie das Formular (`spool_csv.py:480–496`), Farbkatalog/Lieferanten/Einmal-Warnungen gegen N+1 vorbereitet (`:194–236, 518–522`).
- **CSV-Injection ist an beiden Enden gelöst:** Export präfixiert, Import macht die exakte Umkehrung ohne Quote-Akkumulation (`spool_csv.py:573–598`) — selten so sauber.
- **Tag-Konflikt 409 ist strukturiert und klientverwertbar** (`tag_conflict.py:24–40`), und der Link-Pfad liest Duplikate bewusst mit `first()` statt `scalar_one_or_none()`, weil die 500-Form als 503 „Auth“ fehldeutete (`inventory.py:2426–2445`).
- **Verweis-Integrität per Kaskade konsequent durchgesetzt** (Spool, Assignment, K-Profiles, Usage-History, Lieferanten-Links — `models/spool.py:85–99` u. a.): kein toter Referenz-Zustand.
- **Unlink mit Grace-Fenster und Recheck** (`slot_unlink_grace.py`) verhindert das #3186-Verlustmuster („ein Push löscht den Bestand“) und behandelt „wieder normal gelesen“ als Widerruf (`settle`, `:97–105`); `forget_slot` verhindert, dass ein eigener frischer Assign durch eine alte Uhrzeit gelöscht wird (`:85–94`).
- **Düsen-/K-Profile-Resolution zentral** statt sieben Kopien (`slot_nozzle.py`) mit einmaliger Messentscheidung im Modul-Docstring (`:26–35`), und die K-Profil-Suche filtert im Python-Flow so, dass NULL-Flow nicht hart abweist (`slot_kprofile.py:104–107`, `slot_nozzle.flow_matches:75–95`).
- **Modus-Wechsel zerstört nichts mehr:** `inventory_mode` liest, **löscht nie**, schlägt bei Lesefehler auf eingebautes Inventar zurück (`inventory_mode.py:27–42`); Leser (K-Profil-Suche `slot_kprofile.py:65–87`, Notification `spool_assignment_notifications.py:147`) wählen explizit eine Tabelle statt zu unionieren.
- **Alle 65 Endpunkte der Route haben explizite Rechte-Abhängigkeiten**, und die zwei bewusst offenen Farbnamen-Routen (`/colors/map`, `/colors/by-material`) haben das mit Begründung dokumentiert (`inventory.py:984–1011, 1188–1205`).

### G. Refactoring-Vorschläge

1. **c.1 → T7c-01:** Den je-Drucker-Zuweisungs-Lock aus `main._get_ams_assignment_lock` in einen Dienst schieben, den auch `assign_spool`/`unassign_spool` (REST) und `auto_assign_spool` (RFID) nutzen — oder wenigstens die vier Schreibpfade auf eine gemeinsame „Upsert oder überspringe wenn belegt“-SQL-Anweisung (Upsert mit `(printer_id, ams_id, tray_id)`-Unique-Index) vereinheitlichen.
2. **c.2 → T7c-02:** `tag_uid`/`tray_uuid` aus `SpoolBulkCreate`-Anwendung entfernen (nur der erste/die Kopien leer — Kopien ohne Identität) bzw. für beide Spalten einen partiellen Unique-Index auf aktive Zeilen einführen; PATCH `/spools/{id}` durch dieselbe Konfliktprüfung wie `link_tag_to_spool` schicken; `link_tag_to_inventory_spool` vor dem Überschreiben gegen `tag_conflict` prüfen.
3. **c.3 → T7c-03:** Die Suffix-/Erstzeichen-Varianz auf explizit deklarierte „Alias“-Fälle begrenzen (nur, wenn *kein* exakter Kandidat existiert und der Kandidatenraum klein ist: alle Kandidaten normalisieren, keine willkürliche `ORDER BY`-Auswahl); Erstzeichen-Varianz nur anwenden, wenn der Bestand keine zwei Spools unter dem Resultat hätte (Kollisions-Check vor der Rückgabe).
4. **c.4 → T7c-04:** Export als `utf-8-sig` schreiben (BOM), Import optional cp1252-Fallback mit Warnung in die Preview („File is not UTF-8 — parsed as cp1252“), bzw. die Fehlermeldung um das vermutete Encoding ergänzen.
5. **c.5 → T7c-05:** `parse_and_validate` über `asyncio.to_thread` ausführen (die DB-Auflösung vorher geschieht schon, danach liegt kein I/O an); denselben Weg für `serialize` im Export. Docstring in `spool_csv.py:9–12` auf den Ein-Aufruf-Fix korrigieren.
6. **c.6 → T7c-06:** `replace_k_profiles` die 422-Duplikatprüfung von `replace_filament_presets` geben (Schlüssel `(printer_id, extruder, nozzle_diameter, nozzle_type)`), bevor gelöscht wird; ggf. UNIQUE-Constraint am Modell.
7. **c.7 → T7c-07:** Farb-/Spool-Katalog vor dem Sync einmal laden (wie `spool_csv._load_color_catalog`), Hexwerte gegen `_HEX_COLOR_PATTERN` prüfen und kaputte Zeilen als `skipped` zählen; Seiten-Loop mit einer Obergrenze (z. B. 20 Seiten) absichern.
8. **c.8 → T7c-08:** `reset_spool_catalog`-Deadcode-Zeile (Z. 585) weg; die vier Delete-Loops auf `delete(Model).where(...)`-Statements (Muster `clear_shopping_list`, Z. 3093).
9. **c.9 → T7c-09:** `_find_tray_in_ams_data` und die AMS-Format-Normalisierung (einmal pro Modul kopiert: `inventory.py:2826–2836`, `spool_linkage.py:92, 494–495`, `spool_tag_matcher.py:523–530`, `spool_assignment_notifications.py:44–76`) in `services/tray_lookup.py` ziehen; `main`-Fassade`_rt()` nur für den Lock belassen, Rest als echte Imports.
10. **c.10 → T7c-10:** `upsert_slot_preset` soll **nicht** selbst committen — Aufrufer-committen (wie alle anderen Helfer) und den Error-Schluck auf `IntegrityError`/speziell einschränken; zumindest aber nach `close()`/`rollback()` der Session, statt sie abgebrochen weiterzugeben.
11. **c.11 → T7c-11:** Numerische Tray-Felder (`tray_weight`, `nozzle_temp_min/max`) beim Empfang defensiv casten (Muster `remain_pct`, Z. 196–203) und bei Unlesbarem auf None fallen.
12. **c.12 → T7c-12:** `delete_spool`/`bulk_delete_spools` prüfen `spool_id` in `spool_assignment` (bzw. aktive Zuweisung) und antworten 409 mit Hinweis auf Archiv — oder akzeptieren es explizit (Flag „force“), sodass die UI die Folge benennen kann.
13. **c.13 → T7c-13:** Kleinigkeiten bündeln: 404 in `clear_spool_usage_history`, `limit`-CAPs (z. B. 500), Settings-Lookup über Schlüssel-Parameter statt Ganztabellen-Scan.

### H. Offen (nicht gelesen)

- `inventory.py` Z. 2.523–3.096 teilweise nur überflogen: `/stats/suppliers`, `/stats/material-numbers` (Z. 2.523–2.689 — Rechte-Checks und Joins gelesen, Aggregationslogik nicht auf Korrektheit geprüft), SKU-Settings und die komplette Shopping-List-CRUD (Z. 2.842–3.096 — Schreibpfade nicht auf Transaktionsregeln untersucht).
- `usage_tracker.py` und `spoolman_tracking.py` (Verbrauchsbuchung im Druckablauf) — Teil A/B der Tranche, nicht hier.
- `spoolman.py` / `spoolman_inventory.py` (Spoolman-Modus) — eigene Tranche.
- MQTT-interne Aufruffer (`bambu_mqtt`, `printer_manager`, `on_ams_change`-Handler in `main.py` selbst) — nur über die Belegstellen berührt; die Lock-Erzeugung (`_get_ams_assignment_lock`) habe ich nicht im Original gelesen, nur die Fassade (`main.py:221–225`).
- `slot_preset_writer`-Anzeige-Kette im Frontend (`PrintersPage.tsx`), `ams_label.py`-Modell.
- Tests (`test_route_auth_coverage.py`, CSV-Importer-Tests) — nicht geöffnet, Rechte-Abdeckung nur aus den Routendefinitionen selbst abgeleitet.

## Teil D. Prognose, Beschaffung, Finanzen, Waage, SpoolBuddy

### A. Abdeckung

Nach Risiko gelesen, nicht gleichmäßig. Alle Pfade unter `backend/app/`.

| Datei | Zeilen | Funktionen | Stufe | Was gelesen wurde |
|---|---:|---:|---|---|
| `services/filament_deficit.py` | 815 | 22 | **A** | vollständig |
| `services/filament_requirements.py` | 226 | 4 | **A** | vollständig |
| `services/stock_forecast.py` | 284 | 9 | **A** | vollständig |
| `services/reorder_proposal.py` | 359 | 10 | **A** | vollständig |
| `api/routes/reorder.py` | 46 | 3 | **A** | vollständig |
| `services/finance_budget.py` | 298 | 8 | **A** | vollständig |
| `services/finance_billing.py` | 293 | 3 | **A** | vollständig |
| `services/finance_balance.py` | 87 | 6 | **A** | vollständig |
| `services/finance_defaults.py` | 68 | 1 | **A** | vollständig |
| `services/print_cost_estimate.py` | 170 | 6 | **A** | vollständig |
| `services/supplier_links.py` | 106 | 5 | **A** | vollständig |
| `services/spoolbuddy_ssh.py` | 357 | 7 | **A** | vollständig |
| `api/routes/spoolbuddy.py` | 1.477 | 33 | **A (Geheimnisse/Schreiben), B (Struktur)** | gelesen: Ze. 1–1477 vollständig (Geräte-, NFC-, Waage-, Kalibrier-, System-, Diagnose-, Update-, SSH-Endpunkte, Watchdog); Struktur quer gegen `schemas/spoolbuddy.py` (189 Z.) geprüft |
| `services/spool_scale_hx711.py` | 155 | 7 | **A** | vollständig |
| `services/handheld_scanner.py` | 138 | 2 | **A** | vollständig (nicht in der Tranche gelistet, aber die Service-Seite des Waage-/Scanner-Routers) |
| `api/routes/hardware_scale_scanner.py` | 140 | 7 | **A** | vollständig |
| `api/routes/finance.py` | 1.053 | 39 | **B (Struktur/Rechte), gezielt A** | Struktur: alle 39 Routen auf Permission-Annotierung geprüft. Gezielt gelesen: Fenster-/Budget-Helfer (Z. 72–225), Wallet-Anpassung inkl. Abhebe-Prüfung (Z. 228–414), Ledgernsicht (Z. 416–498), Löschen/Bearbeiten/manuelle Belastung (Z. 501–634), Ein-/Auszahlung (Z. 684–757), Ledger-Rebuild (Z. 760–781) |
| `schemas/spoolbuddy.py`, `core/permissions.py` (Stichproben), `utils/money.py`, `services/inventory_mode.py`, `utils/threemf_tools.py` (Z. 838–968), `models/spool.py` (Stichprobe) | — | — | **A (nur Bezugsstellen)** | gelesen für Befundbelege |

Nachgestellt: nichts. Alle Befunde stehen auf gelesenen Zeilen. Das echte System blieb unberührt.

### B. High-Level-Überblick

- **Verbrauchs-Freisage (Dispatch-Pfad):** `compute_deficit_for_queue_item` ist die einzige Quelle der Wahrheit für „reicht das Filament?" — Route `POST /print-queue/start` und Scheduler rufen sie gegen den Live-Bestand. Requirements kommen aus der 3MF (`slice_info.config`), Restmengen aus interner Verwaltung (`label_weight − weight_used`) oder live aus Spoolman; mit AMS-Filament-Backup wird pro (Materialfarbe, Extruderseite) gepoolt statt je Slot geprüft (filament_deficit.py:762–808).
- **Prognose/Beschaffung:** `stock_forecast` ist reine Arithmetik ohne Datenbank — gewichtete Tagesrate (30-Tage-Halbwertszeit), Nachbestellpunkt `rate × Lieferzeit + Sicherheitsbestand`, Fallback `delta_rate` über Spulenalter. `reorder_proposal` übersetzt „noch 6 Tage" in „n Rollen, Lieferant X, ~Y €": Bestellmenge auf ganze Rollen aufgerundet, Preis aus `SpoolSupplier`-Notierungen. Konfiguration als JSON-Datei (`reorder_proposal.json`), getrennte Rechte `INVENTORY_FORECAST_READ/WRITE`.
- **Finanzen:** Budgetprüfung mit Zeitzonen-festem Monatsfenster (`finance_budget`), Idempotenz über `billing_run_id` mit Savepoint-Kollisionsauflösung (`finance_billing`), eine kanonische Definition des persönlichen Saldos (`finance_balance`). Geld wird überwiegend mit `float` gerechnet; nur die Bestellkostenschätzung nutzt die `Decimal`-Utility `money()`.
- **Waage:** Zwei völlig verschiedene Waagen nebeneinander — die **HX711-Pi-Waage** (`spool_scale_hx711`) ist reine Simulationsdaten ohne Hardware-Anbindung, und der **Handscanner** (`handheld_scanner`) ist ein Stub, der Erfolge meldet, ohne etwas zu persistieren (T7d-01, T7d-02). Die **SpoolBuddy-Waage** dagegen ist echt: Der Daemon meldet Gewichte per HTTP, Bestand wird intern oder in Spoolman aktualisiert.
- **SpoolBuddy:** Geräte melden sich über Heartbeat und fragen Pending-Kommandos ab (NFC-Tag schreiben, Tara, Kalibrierung, Reboot, `.env`-Konfiguration). Updates laufen über SSH vom Backend aus (asyncssh, TOFU-Host-Key, `git fetch`/`pip`/`systemctl restart` auf dem Geräte-Pi) — die Kommandos sind statisch, Zweig und Pfad werden `shlex`-quoting-gesichert injiziert.

### C. Kontroll- und Datenfluss

**1) Bestandsabgleich → Nachbestellvorschlag**

```
GET /reorder/proposals (INVENTORY_FORECAST_READ)
  └─ reorder_proposal.generate(db)
       ├─ Modusfrage: spoolman_owns_assignments(db)  ← Setting "spoolman_enabled"
       ├─ [Spoolman]  _load_spoolman(): get_all_spools (HTTP), Mapping-Helfer
       │              history = {}   (Spoolman besitzt die Historie)
       ├─ [intern]    _load_internal(db): Spools (nicht archiviert)
       │              + SpoolSupplier/Supplier-Notierungen → meta[sid].quotes
       │              + _usage_history(db, 5000): letzte 5000 Verbrauchszeilen
       ├─ FilamentSkuSettings je SKU (Lieferzeit, Reserve, Snooze)
       └─ stock_forecast.forecast_all(spools, history, ..., utcnow_naive())
              ├─ Gruppierung je SKU = (material, subtype, brand, color_name)
              ├─ rate: history_rate (≥2 Tage, exp(-λ·Alter)), sonst delta_rate
              ├─ reorder_point = rate·lead + Z95·σ·√lead + Nutzerreserve
              └─ alerts:  Vorratsbruch ⟺ days_remaining ≤ lead
                          Nachbestellung ⟺ days_until_rop ≤ 0 (exklusiv)
       └─ build_proposals: nur fällige SKUs → order_quantity
              (needed = rate·(lead+coverage) − rest → auf Rollen aufgerundet,
               min. 1 Rolle, min. min_order_grams)
              → _cheapest_price (günstigste Notierung, sonst eigene kg-Kosten)
              → money() (Decimal, ROUND_HALF_UP)
   ┌─ Fehlerpfade: Spoolman nicht erreichbar → RuntimeError → 503 (reorder.py:43–46)
   └─ PUT /reorder/config (INVENTORY_FORECAST_WRITE) → write_config:
        merge → tmp-Datei → os.replace (atomar, aber ohne Lock, T7d-15)
```

*Bestandsabgleich beim Druckstart* (dieselbe Tranche, eigener Pfad):

```
compute_deficit_for_queue_item (Route und Scheduler)
  ├─ disable_filament_warnings? → nichts prüfen
  ├─ 3MF auflösen → extract_filament_requirements (Sync-Zip, T7d-06)
  ├─ ams_mapping → je Slot interne Zuordnung oder Spoolman-Zuordnung
  ├─ Live-Restmenge: Spoolman get_spool je Slot (N+1, T7d-07)
  ├─ Backup AUS → Defizit je Slot (rest < benötigt)
  └─ Backup AN → Pool je (Materialfarbe, Extruderseite) über ALLE Rollen
                 des Druckers; Defizit nur wenn Pool < Gesamtbedarf
```

**2) SpoolBuddy-Wiegung, NFC und Update**

```
SpoolBuddy-Pi (Daemon)                             Druckraum-UI (WebSocket)
      │                                                     ▲
 POST /spoolbuddy/devices/register (INVENTORY_UPDATE)       │ spoolbuddy_online
      ├── Gerätefelder inkl. ip_address überschrieben (T7d-03)
      └── hängt ssh_public_key an die Antwort
 POST /devices/{id}/heartbeat ──► last_seen/Status; liefert pending_command
      └── und pending_*_payload — dort steht u. U. ein API-Key (T7d-04)
 POST /scale/reading ─────► ws_manager.broadcast ───────────┤ spoolbuddy_weight
 POST /scale/update-spool-weight ──► interne Spule: weight_used aus
      │     weight_grams − core_weight            (keine Stability-Prüfung, T7d-16)
      └── Spoolman-Modus: update_spool(remaining_weight) (SSRF-Guard vorab)
 POST /nfc/write-tag  ──► pending_write_payload = ndef_data_hex (queued)
 POST /nfc/write-result ──► Spoolman-Feld extra.tag (Duplikat-Tags räumen)
      │                         oder lokale Spool-Verknüpfung
 POST /devices/{id}/system/command ──► Whitelist {reboot, shutdown,
      │     restart_daemon, restart_browser} → pending_command (nur online)
 POST /devices/{id}/update (INVENTORY_UPDATE) ──► Prüfung update_status,
      └── Task perform_ssh_update(device_id, ip):
            gespeicherten Host-Key aus DB holen → asyncssh.connect (TOFU)
            → git fetch/checkout/reset → pip install → sudo systemctl restart
            → jedem Schritt: DB-Status + WebSocket-Fortschritt
```

### D. Funktionsaufbau (Kern)

| Funktion / Route | Zweck | Rückgabe / Nebenwirkung |
|---|---|---|
| `filament_deficit.compute_deficit_for_queue_item` | Fehlmengen je Slot beim Queue-Start | Liste `FilamentDeficit` oder `[]` („nichts zu prüfen" bei fehlender 3MF/Mapping, offline-Spoolman, Warnungen aus) |
| `filament_deficit.build_slot_materials` | Alle belegten Slots eines Druckers mit Restmenge + Anzeige-Identität | `SlotMaterial`-Liste; nicht bestimmte Slots entfallen stumm |
| `filament_requirements.extract_filament_requirements` | `used_grams` je Slot aus der 3MF, plattengefiltert, Rack/Nozzle-Annotation | `[]` statt Fehler bei unlesbarer Datei |
| `stock_forecast.forecast_all` / `history_rate` / `delta_rate` | Nachbestellpunkt je SKU aus Verbrauch | `ForecastMap`; `None`-Raten = „nicht genug Daten" |
| `reorder_proposal.generate` / `order_quantity` / `build_proposals` | Vorschlagsliste, Rollenrundung, Preis | dict mit proposals; RuntimeError → 503 |
| `reorder_proposal.read_config` / `write_config` | JSON-Konfiguration (coverage, min_order) | validierte Werte; schreibt via tmp + `replace` |
| `finance_budget._get_budget_window_start_utc` | Monatsfenster-Start UTC aus Reset-Tag (1–31, gegen Kurzwörter geklemmt) und Zeitzone | aware UTC-Datetime |
| `finance_budget.validate_print_budget` | Budgetgrenze gegen Verbrauch + aktive Reservierungen | wirft 400/403/404; `CostCenter`-Zeile mit `with_for_update` gesperrt |
| `finance_billing.apply_print_charge_for_archive` | Idempotente Abbuchung (voll/proportional) | True nur für neue Transaktion; Savepoint gegen Race; verbraucht Reservierung |
| `finance_billing._calculate_partial_charge` | Partialdruck-Anteil aus tatsächlich/planned Gramm | (Betrag, Begründung); 0 € ohne Planungsdaten statt Schätzung |
| `finance_balance.calculate_personal_balance` / `sync_personal_wallet_balance` | Kanonischer persönlicher Saldo aus Ledger | gerundet; Wallet-Zeile synchronisiert |
| `print_cost_estimate.estimate_queue_source_cost` | Serverseitige Kostenschätzung aus 3MF-Verbrauch × kg-Preis (Rollenzuordnung oder Fallback-Preis) | float oder `None`; Cache über `threemf_tools` |
| `supplier_links.apply_supplier_inheritance[_to_batch]` | Lieferantendaten von Produktschwester-Rolle erben | fügt `SpoolSupplier`-Zeilen an, `is_purchase_source` bewusst false |
| `spoolbuddy_ssh.perform_ssh_update` | 6-stufiges SSH-Update (Echo→fetch→checkout→pip→daemon→Kiosk) | DB/WS-Fortschritt; Host-Key TOFU mit DB-Ablage |
| `spool_scale_hx711.*` | Tara, Kalibrierung, Nettogewicht, Preflight | **immer Simulationszustand** (`_state`-dict), kein GPIO-Code |
| `handheld_scanner.process_barcode_input` / `assign_spool_to_printer_slot` | Barcode-Klassifikation / Slot-Zuweisung | **nur konstante Antwortobjekte**, keine Persistenz |
| `api/routes/spoolbuddy.py` (33 Handler) | Gerätelebenszyklus, NFC, Waage, Kalibrierung, Systembefehle, Diagnose, Update, SSH-Public-Key | je Route `INVENTORY_READ/UPDATE` bzw. `SETTINGS_READ` (Public-Key) |

### E. Befunde

Schweregrad: **H** hoch, **M** mittel, **N** niedrig, **I** Hinweis. Alle Befunde: **gelesen**.

#### T7d-01 (H, gelesen) Handscanner-Endpunkte melden Bestandsschreibvorgänge, die nicht stattfinden — Stub-Daten als Erfolg

`POST /hardware/scanner/assign-spool-to-slot` verspricht „Verknüpft eine gescannte Spule direkt mit dem Ziel-Drucker und AMS-Slot" (hardware_scale_scanner.py:130–140), hat `PRINTERS_CONTROL` als Berechtigung und gibt `"success": True`, `"status": "LOADED"` zurück — aber die dahinterliegende Funktion klemmt nur den Slot, loggt und baut ein dict (handheld_scanner.py:115–138). Es existiert **kein** Datenbankzugriff: Weder eine Spool-Zuordnung noch eine Existenzprüfung von Drucker oder Spule. Ein Client, der die Antwort ernst nimmt, zeigt eine nicht vorhandene Belegung als geladen an — das ist ein falscher Schreiberfolg (Integrität), kein harmloser Platzhalter.

`POST /hardware/scanner/scan` (Z. 118–127) liefert für viele Eingaben **erfundene** Bestandsdaten als Fakten: `spool_id` plus `"material": "PLA Basic", "remaining_grams": 780.0` (handheld_scanner.py:31–44), für rein numerische Codes immer `PETG, Black, 920 g` (Z. 92–105) — unabhängig davon, was die Spule mit dieser ID real enthält; und die „order_update"-Antwort behauptet eine Statusänderung auf `PACKED` (Z. 79–89), die ebenfalls niemand speichert.

Beide Router sind tatsächlich aktiv eingebunden (`fork_routers.py:104`). Der Preflight-Endpunkt der Stubs erzeugt zusätzlich eine Sicherheitsentscheidungs-Schnittstelle, siehe T7d-02.

Vorschlag: d.1.

#### T7d-02 (M, gelesen) HX711-Waage: Simulation als Hardware-API exponiert, inklusive Druckfreigabe-Verneinung („can_safely_print")

`spool_scale_hx711.py` hat keine Hardware-Anbindung: `read_raw_gross_weight` gibt den simulierten Zustand zurück (Z. 93–96), `is_hardware_available` steht im Modulzustand auf `False` und wird **nirgends** gesetzt (Z. 32–39; kein GPIO-Import im Modul). Dennoch exponiert der Router Status mit `"is_simulated"` feld (Z. 62–67), Tara, Kalibrierung, `read-spool` und — kritisch — `POST /scale/verify-preflight` mit `"can_safely_print": bool` (Z. 102–112).

Drei Teilprobleme:
1. Die API behauptet Messungen, die immer dieselbe Simulationsrolle (750 g PLA + 230 g Bambu-Körper) beantworten; Tara/Kalibrierschreibvorgänge landen in einem ungesicherten Modul-dict ohne Persistenz oder Lock (Z. 32–39, 63–90) — bei mehreren gleichzeitigen Anfragen unsichtbar inkonsistent, nach Neustart verloren.
2. `verify_job_filament_preflight` ist laut Modul-Docstring für „Preflight-Prüfungen vor dem Druckstart" gedacht (Z. 3–5), sitzt aber **nicht** im Dispatch-Pfad (grep: einzige Aufrufer sind der Router und `tests/unit/test_scale_and_scanner.py`). Solange das so bleibt, ist es nur irreführend; sobald es jemand verdrahtet, genehmigt/verweigert es Drucke auf Simulationsdaten. Die echte Fehlmengenprüfung läuft über `filament_deficit` (Datenbank/Spoolman), nicht über die Waage.
3. `calibrate_scale` ohne `raw_reading` ist eine No-op-Schleife: `reading = factor·known` → `new_factor = factor` — der Endpoint behauptet eine erfolgte Eichung, die nichts geändert hat (Z. 75–90).

Vorschlag: d.2.

#### T7d-03 (M, gelesen) SpoolBuddy-Geräte haben kein eigenes Geheimnis — Gerät und Angreifer sind durch dieselbe Berechtigung nicht zu unterscheiden

Alle Geräte-Endpunkte authentifizieren nur über generische Benutzer-/API-Berechtigungen (`INVENTORY_UPDATE` auf register/heartbeat/tag/scale/write-result/command-result, Register additionally `INVENTORY_UPDATE`; spoolbuddy.py:177–181, 280–285, 376–381, 534–537, 651–655, 859–862, 1177–1183, 1280–1285, 1414–1419). Kein Endpunkt prüft ein Gerät-Secret; die Identität ist ausschließlich die mitgeschickte `device_id` (max. 50 Zeichen, schemas/spoolbuddy.py:11). Konsequenzen bei gehaltenem `INVENTORY_UPDATE` (bzw. bei abgeschalteter Authentifizierung generell — `RequirePermissionIfAuthEnabled`):

- `_is_online`, An-/Abmeldezyklen, `nfc_ok/scale_ok`, `system_stats` lassen sich für fremde Geräte überschreiben (`register_device` ersetzt alle Felder, 189–222; `heartbeat` nimmt die behauptete IP an, 302–309).
- Waage: `scale_reading` prüft nicht einmal die Existenz des Geräts und broadcastet jede behauptete Gewichtsangabe (859–874); `update-spool-weight` überschreibt mit `weight_grams` den realen Bestand (`weight_used`, 900–916 bzw. Spoolman `remaining_weight`, 933–937) — ein manipulierter Wert landet direkt in der Nachbestellketten-Arithmetik (T7-Wirkung).
- Kommandokanal: `heartbeat` liefert `pending_command` und Payloads an jeden, der die `device_id` kennt (313–336); `report_update_status` kann Update-Zustände fälschen. Reboot/Shutdown sind damit von jedem `INVENTORY_UPDATE`-Inhaber gegen beliebige Geräte auslösbar (1141–1174) — der Kommentar in Z. 1146–1153 rechtfertigt die Berechtigung abwärts vom Kiosk, adressiert aber nicht die Identitätslücke.

Vorschlag: d.3.

#### T7d-04 (M, gelesen) Backend-API-Key als Geheimnis im Klartext-Payload — über den Heartbeat-Kanal jederzeit lesbar

`queue_system_config_update` legt `backend_url` **und** `api_key` (ein Geheimnis, das der Daemon als Zugangspass-Setting ins Device-`.env` schreibt) als JSON in `pending_system_payload` in der Datenbank ab (spoolbuddy.py:1124–1132). Ausgeliefert wird dieser Payload — erneut, solange der Daemon ihn nicht quittiert hat — per Heartbeat an jeden Aufrufer mit `INVENTORY_UPDATE` für die passende `device_id` (313–336 plus 361–370; Antwortmodell `pending_system_payload`, schemas/spoolbuddy.py:77–87). Das ist derselbe Berechtigungssatz wie T7d-03, aber eine Auswirkungsstufe schlimmer: jeder `INVENTORY_UPDATE`-Inhaber (bzw. jeder nichtauthentifizierte Caller, wenn Auth aus ist) kann damit die API-Keys exfiltrieren, die auf den Geräten konfiguriert sind — u. U. mit breiteren Rechten als seine eigenen (Privilegien-Eskalation). Zwar läuft nichts ins Log (`logger.info("Queued system config update …")` ohne Payload, Z. 1134), aber Ablage im Klartext und Rückkanal bleiben; die in Z. 774–776 gepflegte Regel „voller Fehlertext nur serverseitig" gilt hier nicht.

Vorschlag: d.4.

#### T7d-05 (M, gelesen) SSH-Host-Key-Verifizierung: Fallback still auf „keine Prüfung" — inklusive sudo-Schritte

Grundriss ist korrekt: TOFU — erster Connect mit `known_hosts=None` und Schlüsselablage (spoolbuddy_ssh.py:170–175, 265–272), danach Verifizierung gegen die Datenbank (218–229, `HostKeyNotVerifiable` wird erkannt, 176–178). Die Lücke: Schlägt das Importieren des abgelegten Schlüssels fehl (`ValueError/TypeError/asyncssh.Error`), setzt der Code `known_hosts = None` **und läuft weiter** (273–282). Alle folgenden Schritte — `git fetch/checkout/reset`, `pip install --upgrade`, `sudo /usr/bin/systemctl restart …` (286–348) — bauen dann Verbindungen ohne Host-Key-Verifizier­ung auf, während der Status „updating" zeigt. Ein Fehler wird geloggt (276–281), aber die Ausführung fährt fort, obwohl die eigene Konvention „TOFU erst speichern, dann verifizieren" hier gebrochen ist.

Zusatzrisiko im Kontext: Das Verbindungsziel `ip_address` stammt aus der Datenbank und ist über Heartbeat/Registrierung von jedem `INVENTORY_UPDATE`-Inhaber schreibbar (T7d-03) — der SSH-Client verbindet so auch in die falsche Richtung (das Ziel-Command-Set bleibt statisch, dadurch bleibt es bei Verbindungs-/TOFU-Angriffsfläche, nicht bei Injektion).

Vorschlag: d.5.

#### T7d-06 (M, gelesen) Blockierende Zip-/Datei-IO im Event-Loop auf dem Dispatch- und Schätzpfad

- `compute_deficit_for_queue_item` (async) ruft `source_path.exists()` (filament_deficit.py:614) und `extract_filament_requirements(...)` (Z. 626) synchron auf — die Extraktion öffnet die ganze 3MF als Zip und parst XML (`filament_requirements.py:52–110`), plus einen zweiten Zip-Durchlauf für Rack-Annotierung (Z. 133). Das passiert **bei jedem** Queue-Start (Route und Scheduler, Module-Docstring Z. 9–11) im Ereignis-Loop eines Ein-Prozess-Servers auf dem Pi.
- `estimate_queue_source_cost` ruft `extract_plate_metadata_from_3mf` ebenfalls synchron (print_cost_estimate.py:34, 119–122) — dort abgefedert durch den Metadaten-Cache mit mtime-Schlüssel (`threemf_tools.py:938–968`), aber ein Cache-Miss im Event-Loop ist genau so blockierend, und bei `plate_id=None` (Legacy-Zweig) wird das **ganze** `.//filament`-Set durchlaufen.
- `read_config`/`write_config` machen synchronen Datei-IO (Pfad-Join, `read_text`, `write_text`, `replace`, reorder_proposal.py:47–81) und werden aus async-Routen (`reorder.py:22–34`) direkt gerufen.
- SSH-Keypair: `get_public_key`/`get_or_create_keypair` lesen/schreiben synchron (`read_text`, `write_bytes`, spoolbuddy_ssh.py:54–98) im Heartbeat-Hot-Path (spoolbuddy.py:351–360).

Vorschlag: d.6.

#### T7d-07 (M, gelesen) N+1-Fetches auf dem Spoolman-Dispatch-Pfad: derselbe Spool zweimal pro Queue-Start

Im Spoolman-Zweig von `compute_deficit_for_queue_item` wird je Requirement ein eigener DB-Select auf die Slot-Zuordnung plus ein eigener `get_spool`-HTTP-Abruf gemacht (filament_deficit.py:682–717). In Phase 3 wird dann `build_slot_materials` gerufen, das — gleicher Modus — **erneut** alle Zuordnungen und erneut je Spool ein `get_spool` ausführt (Z. 498–539). Ergebnis: für n belegte Slots bis zu 2n Spoolman-Abrufe + n+1 DB-Selects pro einzel­nem Startversuch, obwohl ein einziger `get_all_spools`/`build_slot_materials`-Durchlauf die Daten vollständig enthält. Auf kastrierten Netzwerken (Spoolman im LAN, Pi-CPU) verlängert das jede Warteschlangenauslösung linear, und die doppelte Restmengen-Logik (Z. 521–531 vs. 708–717) ist schon jetzt zweimal kopiert — Drift-Risiko. Für den Backup-Pool-Anteil (Phase 3) ist der zweite Abruf sogar redundant: Die Resolved-Rows enthalten bereits Identität, Rest und Extruder (Z. 744–756).

Vorschlag: d.7.

#### T7d-08 (M, gelesen) Prognose: `delta_rate` unterschätzt die Rate nach „Verbrauch zurücksetzen" massiv

`delta_rate` bildet `Σ(consumed_g) / Alter der ältesten Spule`, wobei consumed_g seit `weight_used_baseline`, das Alter aber ab `created_at` der Spule läuft (stock_forecast.py:164–185). Der Kommentar verweist auf #1390 — „Reset usage to 0" lasse die Prognose neu beginnen —, das trifft aber nur für den `history_rate`-Zweig (Baseline-0-Spulen werden aus der Historie ausgeschlossen, Z. 198–205). Für die Fallback-Rate bleiben: kleiner Zähler (Verbrauch seit Reset), großer Nenner (Alter ab Kaufdatum, evtl. Monate). Beispiel: eine 3 Monate alte Spule, vor 2 Tagen zurückgesetzt mit seitdem 50 g Verbrauch → 0,8 g/Tag statt ~25 g/Tag → Nachbestellpunkt nahe null, `days_remaining` enorm, **kein** Vorgarnachbestell-Alarm über Wochen. Da der Fallback laut Module-Docstring in Spoolman-Art-Betrieb (keine eigene Historie) sogar der Normalfall ist (Z. 164–170), betrifft das eine Hauptstrecke.

Vorschlag: d.8.

#### T7d-09 (M, gelesen) Wallet-Ein-/Auszahlung: Saldoprüfung ohne Schreibsperre (TOCTOU)

`_create_wallet_adjustment` liest `wallet.balance` ohne `with_for_update` (finance.py:349–360), prüft `new_balance < 0` **vor** Insert, committed erst am Ende. Zwei gleichzeitige `POST /finance/users/{id}/withdraw` mit ausreichender Deckung lesen beide denselben Saldo, bestehen beide die Prüfung und schreiben beide — das Ledger-Endsaldo wird beim `sync_personal_wallet_balance`-Aufruf (Z. 391, `calculate_personal_balance` als Ledger-Summe) negativ, die Prüfung ist übersprungen. Dasselbe Muster beim Kostenstellen-Zweig (`func.sum` + Prüfung, Z. 364–376). Im Kontrast dazu sperrt `validate_print_budget` die Kostenstellen-Zeile korrekt (`with_for_update`, finance_budget.py:173). Das Ganzkonto bleibt theoretisch auch für Einzahlungen von beliebigem Betrag offen — `WalletAdjustmentRequest.amount` hat nur `gt=0`, keine Obergrenze (schemas/finance.py:58–61).

Vorschlag: d.9.

#### T7d-10 (N, gelesen) Update-Trigger: Prüfung/Setzen nicht atomar, Task-Referenz hält nur die letzte

`trigger_daemon_update` prüft `device.update_status == "updating"` und setzt danach `pending` mit commit dazwischen — zwei parallele POSTs können beide durch die Prüfung und je einen SSH-Update-Task erzeugen (spoolbuddy.py:1366–1371; Schreibvorgangs-Task startet danach unkoordiniert, spoolbuddy_ssh.py:191 ff.). Zusätzlich hält die Modulvariable `_ssh_update_task` **nur** die zuletzt gestartete Referenz (Z. 1383) — der GC-Schutz gilt nicht für parallel laufende Tasks anderer Geräte (wobei `perform_ssh_update` selbst mit breitem except abschließt, Z. 355–357, sodass praktisch nichts hängen bleibt, aber der Kommentar „prevent GC cancellation" hält der Absicht nach nicht stand).

Vorschlag: d.10.

#### T7d-11 (N, gelesen) `_diagnostic_results`: unbeschränktes Modul-dict ohne Aufräumen

Ergebnisse landen im Modul-Globale `_diagnostic_results[(device_id, diag)]` (spoolbuddy.py:55, 1296–1301). `queue_diagnostic` entfernt den Eintrag (1243), aber `unregister_device` (260–277) und `register_device` räumen nie auf — bei langlaufenden Fächern mit wechselnden `device_id`s wächst das dict unbeschränkt (Ausgabe bis 10 000 Zeichen je Eintrag, schemas/spoolbuddy.py:185–189). Nach Neustart sind Diagnoseergebnisse weg, ohne dass das UI das über einen Endpunkt erfährt.

Vorschlag: d.11.

#### T7d-12 (N, gelesen) Prognose-Tagesbucketing auf UTC — lokaler Nachtdruck verschiebt Tagesraten

`history_rate` summiert pro **UTC-**Kalendertag (stock_forecast.py:140–154); der Kommentar nennt UTC-Tag als bewusste Wahl. Für eine Installation in einer von UTC verschiedenen Zeitzo­ne bedeutet das: Drucke am späten Abend/über Mitternacht verteilen sich auf zwei UTC-Tage mit verdünnter Rate, und der „Tag"-Anker der altersgewichteten Beobachtungen (Mitternacht UTC, Z. 152) driftet gegenüber der lokalen Zeitachse. Die Budgetrechnung hat genau dieses Problem kanonisch gelöst (Zeitzonen-Setting, `finance_budget.py:52–71`) — die Prognose hat dieselbe Einstellung nicht angeschlossen. `delta_rate` ist davon unabhängig korrekt (Duration statt Kalender).

Vorschlag: d.12.

#### T7d-13 (N, gelesen) Finanzen: float-Ledger neben einer Decimal-Utility; Fensterlogik doppelt implementiert

- Geldbeträge sind durchgängig `float` (`WalletTransaction.amount`, Salden, `func.sum`, `validate_print_budget`-Vergleich mit `available` und `requested`, finance_budget.py:207–212; `_calculate_partial_charge` mit `round(charge, 2)`, finance_billing.py:102–106; `calculate_personal_balance` mit `round(..., 2)`, finance_balance.py:63). Die Codebase hat für Aufträge/Beschaffung schon die richtige Utility (`utils/money.py`: Decimal mit `ROUND_HALF_UP`), die im gesamten Finanzpfad **nur** in `reorder_proposal.build_proposals` benutzt wird (Z. 162). Einzelchargen bleiben konsistent (Kaufmännisches Runden an den Übergängen), aber Summendifferenzen im Cent-Bereich bei langen Ledgern sind strukturell möglich — der `rebuild`-Mechanismus (`repair_wallet_ledger_internal`) kompensiert Anzeige-, nicht Rechenfehler.
- `_get_budget_window_start_utc` existiert **zweimal** mit abweichendem Code: `finance.py:76–119` (mit `_clamp_day`, Z. 72–73) und `finance_budget.py:38–71` — semantisch gleich, aber Drift-fähig; `finance.py` importiert seinerseits aus `finance_budget` (Reserved-Map-Wrapper Z. 178–182), d. h. die Voraussetzung für eine Konsolidierung ist da.

Vorschlag: d.13.

#### T7d-14 (N, gelesen) `_calculate_partial_charge` fängt nur `ValueError`

Der Fallback liest `filament_planned` aus `archive.extra_data` ungeprüft per `float(...)` (finance_billing.py:91–94) und den Nutzungs-Tupel ebenfalls (Z. 79–84). Ein `TypeError` (z. B. `extra_data.filament_grams_total` ist Liste/dict, oder `filament_usage` wird mit Nicht-Zahlen übergeben) entwandert den try-Block (110–112), läuft durch `apply_print_charge_for_archive` (fängt dort nur SQLAlchemyError/ValueError, Z. 288–293) in jeden Aufrufer der Druckabschließung — eine Charge bleibt unangelegt statt als „0 €, unzureichende Daten" zu enden. Kontrast zur Clamp-Logik direkt daneben: `filament_ratio` ist sauber auf [0,1] geclippt und Teilung durch 0 ist ausgeschlossen (Z. 98–103).

Vorschlag: d.14.

#### T7d-15 (N, gelesen) `write_config` ohne Lock; fester tmp-Pfad; stiller Default-Fall

`write_config` geht über eine feste `.tmp`-Datei und `replace` — atomar gegen Leser (reorder_proposal.py:78–80), aber ohne Lock: Zwei gleichzeitige `PUT /reorder/config` konkurrieren um denselben tmp-Namen und um `read_config` als Merge-Basis, verlorene Updates sind möglich (letzte-Schreiber-gewinnt, tolerabel, aber der Merge macht es unsichtbar). `read_config` behandelt korrupte JSON-Werte via Defaults (Z. 49–65) — gut, aber `history_limit` ist nicht konfigurierbar und wird still überschrieben (Z. 66). Rate-Begrenzung ist für diesen Konfig-Pfad nicht nötig; der `PUT` schreibt bei jedem Aufruf, auch wenn sich nichts ändert.

Vorschlag: d.15.

#### T7d-16 (N, gelesen) `update-spool-weight`: keine Stability-/Plausibilitäts-Schranke auf dem Bestandspfad

Der Waage-Lesepfad broadcastet ein `stable`-Flag (schemas/spoolbuddy.py:109–113), aber der Bestandsschreibpfad `update-spool-weight` hat **kein** Stability-Feld (Z. 116–118) und keine Gegenprobe gegen den bisherigen `weight_used`. Eine noch schwingende Messung (Benutzer löst zu früh aus, Tara gerade neu gesetzt) überschreibt `spool.weight_used` bzw. Spoolman `remaining_weight` direkt (spoolbuddy.py:900–916, 933–937). Der Plausibilitätshinweis existiert nur als 250-g-Tara-Fallback (Spoolman-Modus, 922–932) und ein harte Obergrenze 100 kg (`le=100_000`, schemas 118). Damit wird die Nachbestellprognose (Teil A dieser Tranche) unmittelbar mit unsicheren Messwerten gespeist.

Vorschlag: d.16.

#### T7d-17 (I, gelesen) Doppelte Modus-Prädikate, tote Parameter, Magic Numbers — gesammelt

- `filament_deficit._is_spoolman_mode` (Z. 162–170) dupliziert `inventory_mode.spoolman_owns_assignments` (inventory_mode.py:27–42) — der Docstring dort räumt drei weitere private Kopien ein (`print_scheduler`, `inventory`) und schildert die Absicht (Import-Zyklus). Konsistent heute, aber jede Änderung der Semantik (z. B. URL-Prüfung) muss an vier Stellen nachgezogen werden.
- `perform_ssh_update` nimmt einen `install_path`-Parameter, den kein Aufrufer übergibt (`spoolbuddy.py:1383` ruft zweistellig) — toter Pfad (spoolbuddy_ssh.py:191, 205).
- Magic Numbers sind durchgehend **benannt und dokumentiert** (Z_95, Halbwertszeit, Fallback-Rate: stock_forecast.py:33–46; DEFAULTS/Grenzen: reorder_proposal.py:31–38; OFFLINE-Threshold: spoolbuddy.py:50–52), mit einer Ausnahme: das `max(100.0, …)`-Spulen-Minimum in `order_quantity` (reorder_proposal.py:93) ist kommentarlos, und der Spoolman-Tara-Fallback „250 g" liegt nur als String im Log-Kontext (spoolbuddy.py:926–932). Kein Handlungsbedarf jenseits dieser zwei Stellen.

Vorschlag: d.17.

### F. Was gut gelöst ist

- **Zeitzonen-Arithmetik im Budget-Fenster**: Monatsreset mit Tag-1–31-Validierung, Klemmen gegen Kurzwörter (`calendar.monthrange`), Zeitzonen-Fallback UTC, korrekter Vormonats-Rückweg — `finance_budget.py:38–71` (und funktionsgleich in `finance.py:76–119`). Keine naive `day == 1`-Assumption.
- **Billing-Idempotenz** ist vorbildlich durchdacht: `billing_run_id` vor dem Druckauslösen persistiert, Duplikat-Erkennung vor und im Insert, Kollisionsart zwischen legitimer Wiederholung, Fremd-Run und Constraint-Fehler sauber getrennt, Savepoint schützt den Aufrufer-Commit (finance_billing.py:174–275). Gelöschte (voided) Charges erzeugen Tombstones nach `print_run_id` (finance.py:529–534) — ein entfern­ter Posten kann per verzögertem Duplikat nicht wiederauferstehen.
- **Division guards in der Prognose**: `total_weight == 0 → None`, `age_days < 1 → None`, `rate > 0` vor floor-Division, Spulengröße auf 100 g geklemmt (stock_forecast.py:157, 183–184, 228–230; reorder_proposal.py:93–99). Keine einzige Stelle der Tranche kann durch 0 teilen.
- **Keine Kommando-Injection beim SSH**, trotz dynamischen Inhalts: Branch aus `.git/HEAD` (kann theoretisch beliebigen Text enthalten) und Installationspfad sind konsequent `shlex.quote`-gesichert, alle Befehle sind feste Templates (spoolbuddy_ssh.py:207–208, 286–302). Die sudo-Whitelist-Kommandos gehen aus dem Backend-Kontext hinaus, nicht aus Eingaben.
- **Bestellvorschlag rechnet Geld korrekt**: `Decimal(str(x))`-Konversion und `money()` mit `ROUND_HALF_UP` statt `round()`, Beträge erst am Ende als float (reorder_proposal.py:162, utils/money.py:30–37).
- **Grobe Datenbehandlung auf dem Dispatch-Pfad**: falsch typisierte Spoolman-Felder kosten eine Slot-Pool-Zugehörigkeit, nie den Druckstart (`except` mit begründetem `BLE001`-Kommentar, filament_deficit.py:386–411); „nicht bestimmbar" heißt explizit kein Defizit erzeugen (Z. 467–469, 739–742).
- **Konfigurations-/Zustandswriter atomar**: `tmp + os.replace` (reorder_proposal.py:78–80); 3MF-Metadaten über mtime+-size-keyed LRU-Cache mit Lock (`threemf_tools.py:938–968`).
- **Rechteprüfung als Standard**: jede Route in `reorder.py`, `spoolbuddy.py`, `finance.py`, `hardware_scale_scanner.py` trägt eine explizite Berechtigung inkl. begründeter Abweichungskommentare (spoolbuddy.py:1146–1153, 1342–1349); Pydantic-Grenzen konsequent gesetzt (alle Schemas der Tranche).
- **Exklusivitätslogik der Alerts** (Vorratsbruch ≠ Nachbestellung) und Fallback-Kette (Historie → Baseline-Delta → konstante 5 g/Tag-Annahme) sind in der Prognose sauber getrennt und testgepinnt gegen die Frontend-Arithmetik (Module-Docstring stock_forecast.py:1–23).

### G. Refactoring-Vorschläge

1. **d.1 (T7d-01)** Die beiden Scanner-Endpunkte entweder real implementieren (`assign_spool_to_printer_slot` → `SpoolAssignment`-Write gegen `printer_id`/`spool_id`-Existenzprüfung) oder deaktivieren: Route auf 501/404, Docstring auf „kein Effekt" — niemals `"success": True` ohne Persistenz. `process_barcode_input` darf ohne Datenzugriff klassifizieren (`action_type` + geparste ID), aber keine Bestandsfakten (`material`, `remaining_grams`) mehr ausgeben.
2. **d.2 (T7d-02)** HX711-Pfad entweder mit echter Hardware (spidev/gpiod — genau die Pakete, die `perform_ssh_update` auf den SpoolBuddy-Pi spielt, spoolbuddy_ssh.py:315) füllen oder den Endpunkt hinter `is_hardware_available` abschalten (409 „nicht eingerichtet"). `verify-preflight` aus der öffentlichen API nehmen oder als reines Simulationsflag mit sichtbarer `is_simulated`-Bedingung im Verdict.
3. **d.3 (T7d-03)** Geräte-Pairing mit Geheimnis: Bei `register_device` (authentifiziert) ein Gerätesecret erzeugen und zurückgeben; `heartbeat`, `tag-*`, `scale/*`, `*-result` validieren dann `X-Device-Secret` gegen `SpoolBuddyDevice.device_secret` (Hash in DB). Bis dahin: `scale/reading`-Route mindestens auf Existenzprüfung des Geräts.
4. **d.4 (T7d-04)** API-Key nie im Heartbeat spiegeln: `pending_system_payload` nach erstem Ausliefern löschen (einmalige Zusicherung, wie `pending_command` bei `write_tag`), `api_key` nur setzen (Schreibpfad) und in DB als Hash/letzte 4 Zeichen aufbewahren; Heartbeat liefert `has_pending_config` statt Payload.
5. **d.5 (T7d-05)** Bei Host-Key-Importfehler den Update-Task **abbrechen** (`_update_progress("error", …)`, `return`) statt `known_hosts = None`. Zusätzlich: Host-Key-Datenbankeintrag als `(ip, key)`-Paar oder Fingerprint-Ausgabe im Update-Status, damit ein IP-Wechsel sichtbar ist.
6. **d.6 (T7d-06)** `extract_filament_requirements` und `read/write_config` an den aufrufenden Stellen mit `asyncio.to_thread(...)` anfassen (Dispatch-Pfad: einmalig pro Queue-Start ist kein Aufwand); SSH-Keypair-IO idem. Dadurch bleibt der Event-Loop auch bei großen 3MFs reagierend.
7. **d.7 (T7d-07)** `compute_deficit_for_queue_item` auf `build_slot_materials` aufspannen (ein Abruf), Requirements dort gegen das Resultat mappen; im Spoolman-Zweig `get_all_spools` einmal laden und per ID nachschlagen statt `get_spool` je Slot. Entfernt die doppelte Restmengen-Logik (Z. 521–531 vs. 708–717).
8. **d.8 (T7d-08)** Bei `weight_used_baseline > 0` ein Baseline-Zeitstempel persistieren (neues Column bei Reset-Schreibpfad) und `delta_rate` das Alter ab Reset statt ab `created_at` berechnen lassen; ohne Zeitstempel aus der Fallback-Rate Spulen mit aktivem Baseline-Wert ausgrenzen (so wie `history_rate` es schon tut).
9. **d.9 (T7d-09)** `_create_wallet_adjustment`: `with_for_update` auf die `UserWallet`-Zeile (analog `validate_print_budget`) und Kostenstellen-Summe im selben Sperrenfenster; alternativ bedingtes Update (`UPDATE wallet SET … WHERE balance >= :amt`) als Saldowächter. Optional Obergrenze auf `WalletAdjustmentRequest.amount`.
10. **d.10 (T7d-10)** Update-Trigger atomar machen (`UPDATE spoolbuddy_device SET update_status='pending' WHERE device_id=… AND update_status != 'updating'` und Zeilenanzahl als Schranke) und Task-Referenzen als `dict[int, Task]` je Gerät statt einer Modulvariablen.
11. **d.11 (T7d-11)** `_diagnostic_results` mit LRU-Cap (z. B. 100 Einträge) und Pops in `unregister_device`; alternativ persistieren und UI über Neustart-Verlust informieren.
12. **d.12 (T7d-12)** Tagesbucketing der Prognose an die bestehende Budget-Zeitzonen-Einstellung koppeln (`finance_budget_reset_timezone` als optionaler Parameter in `history_rate`) — reine Arithmetik-Änderung, Panel kann nachziehen.
13. **d.13 (T7d-13)** (a) `_get_budget_window_start_utc` einmalig aus `finance_budget` exportieren und die Kopie in `finance.py:76–119` entfernen (Import existiert schon). (b) Auf Sicht: Finanzledger auf Decimal umstellen (Column-Wechsel + Rebuild), Zwischenschritt ist mindestens, Summenvergleiche (`validate_print_budget`, `_create_wallet_adjustment`) über `money()` zu runden statt rohe float-Summen zu vergleichen.
14. **d.14 (T7d-14)** In `_calculate_partial_charge` `except` um `(ValueError, TypeError)` erweitern und als `0.0, "[…: unusable filament data]"` enden lassen (gleiche Semantik wie Z. 98–99).
15. **d.15 (T7d-15)** `write_config` in `asyncio.Lock` (Modul-Scope) und eindeutigen tmp-Namen (`.tmp.{os.getpid()}.{uuid}`) oder direkt `tempfile`-Replace; verhindert konkurrierende Schreiber bei parallelen PUTs.
16. **d.16 (T7d-16)** `UpdateSpoolWeightRequest` um `stable: bool = False` erweitern (Daemon sendet es ohnehin auf dem Lesepfad) und unstabile Messwerte mit 409 ablehnen; optional Deltaschwelle über bisheriges `last_scale_weight` (Spule, spoolbuddy.py:905–908).
17. **d.17 (T7d-17)** Modus-Prädikate konsolidieren: `filament_deficit._is_spoolman_mode` auf `inventory_mode.spoolman_owns_assignments` zurückschrauben (das Modul ist bewusst importzyklussicher — Service-Modul, kein Route-Modul); toten `install_path`-Parameter entfernen oder verwenden; `max(100.0, …)`-Mindestspulgröße benennen.

### H. Offen (nicht gelesen)

- `api/routes/print_queue.py` und `print_scheduler.py`/`scheduler/watchdog.py` nur als Aufrufer-Kontext gestreift (Release-/Reservierungs-Semantik mit `print_archive_id`-Fallback bei `finance_billing.py:136–140, 211–215, 285` — ob Reservierungen unterschiedlicher Quellen mit gleicher `print_archive_id` sich konsumieren können, hängt davon ab, was `print_queue` als `print_archive_id` übergibt; die Aufruferstellen waren nicht Teil der Tranche und sind ungelesen).
- `core/database.repair_wallet_ledger_internal` (Grundlage des Ledger-Rebuilds in `finance.py:501–505, 585–587, 629–631`) — Korrektheit der Rebuild-Reihenfolge unbestätigt.
- `services/spoolman.py` (Client-Implementierung SSRF/Merge-Semantik), `api/routes/_spoolman_helpers.py` (`spoolman_net_weight`, `_safe_float`, `spoolman_tare`) — nur als schwarze Box konsumiert.
- `services/spool_tag_matcher.py`, `services/opentag3d.py` (NFC-Kodierung) — nur Aufrufstellen gelesen.
- `api/routes/finance.py` Z. 784–1053 nur Struktur/Permissions (Kostenstellen-CRUD, Budgets, Mitglieder, Löschen), keine tiefe Lektüre von Lösch-/Umsortier-Semantik (`delete_cost_center`).
- `frontend/src/components/ForecastPanel.tsx` und `tests/unit/test_stock_forecast_2955.py` / `test_scale_and_scanner.py` — Gleichheit Prognose/Frontend sowie Stub-Tests nicht geprüft.
- `backend/app/models/spoolbuddy_device.py` (Spalten-/Default-Details hinter der Route) und `schemas/finance.py` vollständig.
- `services/local_time.py` (`utcnow_naive`-Semantik gegenüber SQLite/Zeitzonen-Speicherung) — nur als Aufrufer angenommen.


## 2. Empfohlene Reihenfolge der Umsetzung

*(Umgesetzt am 28.11.2026 in v2.0.58 — Status je Befund im Abschnitt „Umsetzung" am Dateiende.)*

1. **T7b-01** (H): Tracking-Zeile erst nach der Buchung löschen (Outbox-Stil: Zeile bleibt bis bestätigter
   Meldung, Statusfeld statt Löschung, Retries hinter dem Handler).
2. **T7d-01/T7d-02** (H/M): Handscanner und HX711-Waage degradieren oder verdrahten — bis dahin Schalter der
   simulierten Endpunkte hinter der Konfiguration, keine Erfolgsfälschung, „can_safely_print“ im Dispatch abschalten.
3. **T7a-02/T7b-06/T7d-06** (H/M, eine Familie): alle 3MF/G-Code/Zip-Parsereien aus dem Event-Loop
   (`asyncio.to_thread` bzw. gestreamtes Lesen wie `zip_limits.extract_member_limited`).
4. **T7a-01 + T7a-04** zusammen: Dedup `(spool_id, archive_id)` und atomare `weight_used`-Akkumulation (SQL).
5. **T7c-01/T7c-02** (M): Locking/Unique-Index für Slot- und Tag-Zuordnung, danach T7b-08 (Cache).
6. **T7d-03/T7d-04/T7d-05** (M): SpoolBuddy-Gerätegeheimnis, API-Key-Verschlüsselung, SSH-Hostkey-Verifizierung
   fail-closed.
7. Rest der M-Befunde (T7a-03/T7a-05, T7b-02 bis T7b-07, T7c-03/T7c-04, T7d-07 bis T7d-09).
8. N- und I-Befunde in einer Aufräumrunde (Konstanten, Logging, toter Code, Duplikate).

## 3. Tests, die vor der Umsetzung geschrieben werden sollten

Kernset (Details je Befund in den Teilabschnitten; Vorschläge a.1 …, b.1 …, c.1 …, d.1 …):

- **Buchung:** Dedup-Test (zwei Aufrufe `on_print_complete` für dieselbe `archive_id` → dieselbe `weight_used`),
  Race-Test (zwei konkurrierende Abschlüsse derselben Spule → Summe stimmt), „Spoolman nicht erreichbar“-Test
  (Tracking-Zeile überlebt, Retry hebt sie ab).
- **Handscanner/Waage:** Test „Scan-Schalter aus“ → Endpunkte melden 503 statt Erfolg; „can_safely_print“ ohne
  echte Hardware → nie `true`.
- **SpoolBuddy:** „Gerät ohne Geheimnis → 401“, „Backend-API-Key im Heartbeat nicht sichtbar“.
- **Event-Loop-Latenz:** Leistungstest mit gestreamtem G-Code-Layer-Lesen auf einem 200-MB-Member wie in T5-05.

## Umsetzung (2026-11-28, v2.0.58)

Alle 55 Befunde umgesetzt (T7a-01…T7a-10, T7b-01…T7b-15, T7c-01…T7c-13, T7d-01…T7d-17); rund 90 neue Tests,
komplette Backend-Suite grün. Umsetzungsberichte je Baustein stehen in den Sitzungsbotschaften; die wichtigsten
Entscheidungen und Kompromisse:

- **T7b-01 (Outbox):** `active_print_spoolman` trägt `report_state` (`recording`/`pending`), `report_attempts`,
  `report_error`, `report_last_started_at`, `reported_keys` (Migration in `core/database.py`). Die Zeile bleibt bis
  zur bestätigten Buchung; Retry (`retry_pending_reports`) mit Backoff 60 s → 30 min, Übernahme beim nächsten
  Druckstart bzw. -abschluss desselben Druckers (kein eigener periodischer Job); nach 8 Versuchen wird verworfen, mit
  Warnung. Abgebrochene Drucke (`cleanup_tracking`) bleiben Best-Effort; ein Crash vor der Buchung hinterlässt eine
  `recording`-Zeile (historisches Verhalten), der Spoolman-seitige Note-Schlüssel deckt Doppel-Abzüge ab.
- **T7a-01 (Dedup):** Prozess-Guard statt DB-Unique — geteilte Archive (#1378) und Traywechsel-Segmente buchen je Lauf
  legitim mehrfach; ein Unique `(spool_id, archive_id)` würde das kippen. Ergänzender Nicht-eindeutiger Index
  `ix_spool_usage_history_spool_archive` fürs Abfrage-Muster.
- **T7a-02 (Parserei):** `iter_member_lines` streamt das G-Code-Member zeilenweise mit Größe-Deckel; alle 3MF-/G-Code-
  Extraktoren und die Zip-Parse-Donor-Kaskade laufen per `asyncio.to_thread`. Gleiches Muster auf dem Dispatch- und
  SpoolBuddy-Pfad (T7b-06, T7d-06).
- **T7c-02 + Nebenfund:** Partieller Unique-Index `uq_spool_tag_uid_active` (nur aktive Zeilen, `tag_uid NOT NULL`,
  archivierte Spulen behalten den Tag bis zum nächsten link-tag). Dabei stellte sich heraus, dass `spool.archived_at`
  **nie** eine Migrations-Erklärung bekommen hatte — nachgezogen (Spalte + Duplikat-Aufräumung + Index).
- **T7b-15 (Sync-AMS):** Beide Varianten (`/inventory/sync-ams-weights` und `/spoolman/inventory/sync-ams-weights`)
  sind Report-only: ohne `apply=true` wird nur `would_sync` gemeldet; die interne Variante überschreibt präzise
  gelernte Spulen nie (`blocked_precise_tracking`). Frontend-Freistellen: keine UI-Aufrufstelle vorhanden.
- **T7d-01/-02 (Stubs):** Schalter `scanner_stub_enabled` und `scale_stub_enabled` (Standard aus, Route-Paar
  `GET/PUT /settings/hardware-simulation`); angeschaltete Antworten tragen `simulated: true` im Body und Protokoll;
  `can_safely_print` nur mit echter Hardware möglich.
- **T7d-03/-04 (SpoolBuddy):** `device_secret_hash` (Migration), Übergangsschalter
  `spoolbuddy_legacy_devices_allowed`; der Backend-API-Key wandert beim ersten Heartbeat auf einen Digest (Klartext
  bleibt im Geräte-`.env` betriebsfähig, Umgewandelt-Protokoll). Restrisiko offen: vollständige Digest-Verifizierung
  braucht einen Follow-up in `core/auth` (Key liegt dort bcrypt).
- **T7d-08 (Prognose):** Baseline-Reset nutzt die kürzere (Reset-nahe) Spanne, sofern die lokale Historie sie hergibt;
  ohne lokale Historie fällt die Kaufdatum-Spanne ein (dokumentiert, `rate_note` trägt den Grund).
- **Dateigrößen-Budget:** Die Finance-Migrationshelfer wanderten in `core/migrations_finance.py`
  (aufgerufen über `run_migrations`); `core/database.py` 6.177 Zeilen unter der 6.350-Grenze.
- **Verhaltensänderungen, die sichtbar sind:** debug/Druckabschluss-Simulation bucht nichts mehr (T7a-01);
  Fuzzy-Mehrfachtreffer weisen ab statt falsch zuzuordnen (T7c-03); Spool-Löschen mit Zuweisung verlangt
  `force` (T7c-12); AMS-Weight-Sync schreibt erst mit `apply` (T7b-15); 502-Antworten tragen keinen
  `upstream_body` (T7b-09).
