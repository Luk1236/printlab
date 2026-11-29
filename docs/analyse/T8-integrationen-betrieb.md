># T8 Integrationen und Betrieb

Stand: 2026-11-28, Branch `bambu-monitor-port`. Vorgänger: [T7](T7-inventar-verbrauch.md). Übersicht: [README.md](README.md).

Bereich: alles, was PrintLab mit der Außenwelt und sich selbst verbindet — Meldungskanäle (Notification-Service,
E-Mail, Telegram, Web-Push, eingehende Webhooks), Ablagekörperten (GitHub-Backup/Restore, lokale Sicherung,
Werkseinstellungen, DB-Wartung), Updates-Route und Update-Guard, Gesundheit/Selbsttests, ausgehende Webhooks und
Farm-Mesh, Orca-Cloud/E-Commerce/Connected Apps, Home Assistant, Fernzugriff, externe Kamera, Obico, Prometheus-
Metriken sowie Smart-Plugs (Tasmota/REST/MQTT), MQTT-Relay und das Support-Bundle.
Umfang: 73 Dateien mit rund 31.700 Zeilen (Dienste + Routen), nach Risiko gelesen, überwiegend Stufe A.

**74 Befunde: 1 hoch, 28 mittel, 32 niedrig, 13 Hinweise.** Alle **gelesen** (Stufe A) mit `datei:zeile`; Themen,
die T1 (Sicherheit) und v2.0.55 (Webhook-Härtung) bereits abdeckt, werden nicht doppelt gemeldet.

## 0. Abdeckung (gesamter Bereich)

| Teil | Umfang | Stufen | Befunde |
|---|---|---|---:|
| E. Meldungen/Alarme | 18 Dateien, ~5.600 Zeilen | A | 18 (7 M, 8 N, 3 I) |
| F. Betrieb | 19 Dateien, ~7.800 Zeilen | A (updates/system A-Teile + B) | 19 (1 H, 9 M, 7 N, 2 I) |
| G. Externe Systeme | 20 Dateien, ~7.400 Zeilen | A | 21 (6 M, 9 N, 6 I) |
| H. Energie/Support | 9 Dateien, ~4.700 Zeilen | A, mqtt_relay B-Teile | 16 (6 M, 8 N, 2 I) |

## 1. Befundübersicht (alle Teile)

| Nr. | Schwere | Bereich | Kurz |
|---|---|---|---|
| T8e-01 | M | Meldungen | Digest löscht die Queue vor dem Erfolg-Check — Zusammenfassung dauerhaft verloren (Schwester T7b-01) |
| T8e-02 | M | Meldungen | `force_immediate` ist ein toter Parameter — Alarme landen doch im Digest |
| T8e-03 | M | Meldungen | Kanalversand seriell inline, ohne Timeout-Budget/Retry/Dead-Letter |
| T8e-04 | M | Meldungen | Drei `commit()`s auf der Aufrufer-Session je Provider (Status/Log/Digest-Queue) |
| T8e-05 | M | E-Mail | `send_email` synchron im Event-Loop — der #2572-Fix erfasst nur die erste Strecke |
| T8e-06 | M | Web-Push | Endpoint-URL ungeprüft (POST-Relay/SSRF), `/push/test` ohne Rate-Limit und inline blockierend |
| T8e-07 | M | Telegram | leeres `allowed_chat_ids` autorisiert alle Chats — `/stop` unauthentifiziert |
| T8e-08 | N | Telegram | Update-Offsets nur im RAM — alte Befehle/Klicks nach Neustart wiederholt |
| T8e-09 | N | Telegram | Markdown-Escape deckt nur `_` — Sonderzeichen verwerfen die Sendung |
| T8e-10 | N | Telegram | Bot-Token in Fehlerketten/`last_error`; nur der Poller redigiert |
| T8e-11 | N | Vorlagen | Header-Injection über Vorlagetitel, inkonsistente Rest-Regex |
| T8e-12 | N | Bug-Report | ohne Nutzlastgrenzen, prozessglobaler Rate-Limiter |
| T8e-13 | N | Webhooks (einh.) | statischer Key, kein HMAC/Replay-Schutz, `detail=str(e)`, `last_used`-Commit je Request |
| T8e-14 | N | Digest | Lokalzeit vs. UTC, übersprungene Minute, Queue unbegrenzt |
| T8e-18 | N | Geheimnisse | Bot-Tokens/SMTP-Passwort/VAPID in Klartext-DB-Zeilen, `config`-Abfrage unmaskiert |
| T8f-01 | **H** | Betrieb | lokale Sicherung/Restore: Copy-/ZIP-I/O und `read_bytes()` synchron im Event-Loop |
| T8f-02 | M | Updates | `/updates/apply` Doppelstart-Race über viele Awaits |
| T8f-03 | M | Updates | Downgrade ohne Versionsvergleich in `_discover_target_release` |
| T8f-04 | M | Updates | git/pip/npm ohne Timeout — Status bleibt „installing“ für immer |
| T8f-05 | M | Backup | GitHub-PAT per Query-Parameter in `POST /test` — landet in Logs/Proxys |
| T8f-06 | M | Backup | Backup-ZIP ohne tmp+replace — Krüppel-ZIP zählt in Retention und gilt als „gültig“ |
| T8f-07 | M | Backup | Werkseinstellungs-Backup kopiert `printlab.db`-wal/-shm roh bei laufender App |
| T8f-08 | M | Betrieb | Werkseinstellungen/Restore stoppen Planer+Drucker und starten nichts wieder |
| T8f-09 | M | Gesundheit | Fehlalarm „keine Sicherung“ — pi_health sieht die normalen Backup-ZIPs nicht |
| T8f-10 | M | Systeminfo | `rglob`-Walk + `cpu_percent(0.1)` synchron im Event-Loop |
| T8f-11 | N | Updates | Git-stderr/`str(exc)`-Interna in Status/Reset |
| T8f-12 | N |DB-Wartung | VACUUM ohne Ausführungs-Sperre, Lock-Fehler als roher 500 |
| T8f-13 | N | Selbsttest | vcgencmd-Subprozess im Event-Loop |
| T8f-14 | N | Backup | rotierte Credentials bleiben dauerhaft im Repo-Verlauf |
| T8f-15 | N | Selbsttest | `locked()`-Race lässt zwei Läufe zu |
| T8f-16 | N | Restore | git-Restore ignoriert `metadata.version` |
| T8f-17 | N | Betrieb | Unit-Pfad hartkodiert — Fehldiagnose bei anderen Sets |
| T8f-19 | N | Gesundheit | `database-locked` nur bei ERROR-Stufe sichtbar |
| T8g-01 | M | Farm-Mesh | Overview leakt Peer-`auth_token` im Klartext (`_public_view` umgangen) |
| T8g-02 | M | Metriken | Prometheus-Label-Injection — `format_labels` maskiert nichts |
| T8g-03 | M | URL-Safety | Oktal-/Kurzform-IPv4 passiert den LAN-Guard als „Hostname“ |
| T8g-04 | M | Tokens | Orca-/Obico-Tokens im Klartext in `users`/`settings`, obwohl `secret_codec` existiert |
| T8g-05 | M | E-Commerce | Secrets nur im Prozessspeicher, PUT nicht persistiert — Neustart schaltet still ab |
| T8g-07 | M | Obico | Drucker seriell geprüft (je ≤50 s) — träger Drucker verzögert alle |
| T8g-06 | N | Webhooks | Dead-Letter-Hook ohne Reaktivierung (Docstring verspricht es) |
| T8g-08 | N | Obico | Frame-Cache im RAM nur TTL-, nicht größenbegrenzt |
| T8g-09 | N | HA | Sensor-Create ohne `IntegrityError`-Rückstop |
| T8g-10 | N | Mesh | Heartbeats verfallen nie, `last_heartbeat` nie gelesen, Auto-Register-Leichencode |
| T8g-11 | N | Kamera | rtsps-Proxy rekonstruiert userinfo percent-dekodiert — Passwort mit `@`/`:` korrupt |
| T8g-12 | N | Kamera | `list_usb_cameras`: bis ~100 s blockierende Subprozesse im Event-Loop |
| T8g-13 | N | Fernzugriff | blockierendes `stop_daemon`/Tar-Extract; GET mit Self-Heal-Nebenwirkung |
| T8g-14 | N | Fernzugriff | `/remote-access/disable` ohne Auth-Abhängigkeit |
| T8g-15 | N | Obico | ruft privates `smart_plug_manager._get_plugs_for_printer` (Schichtbruch) |
| T8h-01 | M | Plugs | Plug-URLs/-Header mit Zugangsdaten unmaskiert im Log; Bundle-Sanitizer deckt Query-Keys nicht |
| T8h-02 | M | Plugs | `SmartPlugResponse` gibt `password`/`username`/`rest_headers` zurück |
| T8h-03 | M | Plugs | MQTT-TLS komplett ohne Zertifikatsprüfung (`CERT_NONE` + `tls_insecure_set(True)`) |
| T8h-04 | M | Plugs | Energie-Snapshots insert-only, kein Aufräumlauf — Tabelle wächst unbegrenzt |
| T8h-05 | M | Plugs | Scheduler vergleicht `%H:%M`-Strings — Schaltminuten können übersprungen werden |
| T8h-06 | M | Support | Log-I/O synchron im Event-Loop (Bug-Report, Logansicht) |
| T8h-07 | N | Plugs | Auto-Off-Fehlschlag lässt `auto_off_pending` hängen — Überraschungs-Off bei Neustart |
| T8h-08 | N | Plugs | Schalten ohne Rate-Limit; REST-`toggle` read-then-act-TOCTOU |
| T8h-09 | N | Plugs | MQTT-Topics ohne Wildcard-Guard/Payload-Limit, Parse unter globalem Lock |
| T8h-10 | N | Plugs | Plug-Create: falscher 400 bei langsamem Broker |
| T8h-11 | N | Plugs | Tasmota-Scan: `from_ip`/`to_ip` akzeptiert aber ignoriert; Sweep hinter Read-Permission |
| T8h-12 | N | Plugs | Temp-Off protokolliert alle 10 s auf INFO; `utcnow`-Default veraltet |
| T8h-13 | N | Support | Diagnose-Probes mit `verify=False` ohne URL-Guard |
| T8h-15 | N | Plugs | Auto-Off friert Plug-Credentials zur Schedule-Zeit ein |

*(Rest der N-/I-Befunde: siehe Teilabschnitte — Details und Beleg stehen dort.)*

## 2. Empfohlene Reihenfolge der Umsetzung

1. **T8f-01** (H): Sicherung/Restore/ZIP komplett durch `asyncio.to_thread` (Familie: T5-05, T7a-02, T8e-05, T8h-06,
   T8g-12, T8f-10, T8f-13 — ein Muster, ein Durchlauf).
2. **Geheimnisse/Token-Auskunft**: T8g-01 (Mesh-Overview), T8h-02 (Plug-Response), T8f-05 (PAT per Query),
   T8e-18/T8g-04 (Klartext-Digests → `secret_codec`), T8h-01 (Log-Maskierung).
3. **Telegram-Open-Door T8e-07** + T8e-06 (Web-Push-Guard) — beide kleinen M mit hohem Schadensraum.
4. **Update-Zustandsautomat T8f-02/-03/-04** (Lock + Versionsvergleich + Timeout).
5. **Persistenz-Korrektheit**: T8e-01 (Digest-Queue-Reihenfolge), T8e-04, T8g-05 (E-Commerce-Persistenz),
   T8f-07 (Checkpoint vor Kopie), T8f-06 (tmp+replace), T8h-04 (Retention).
6. **Plugs**: T8h-03 (TLS-Verify), T8h-05 (Scheduler-Zeitlogik).
7. N- und I-Befunde in den Aufräumrunden der Teile.

## 3. Tests, die vor der Umsetzung geschrieben werden sollten

- Mesh-Overview: Peer mit Token → Antwort enthält `has_auth_token`, aber keinen Token-Wert.
- `SmartPlugResponse`: kein `password`/`username`/Header-Wert in der JSON-Antwort.
- `POST /github-backup/test` mit Token im Body (nicht Query) → funktioniert; Query-Form → 422.
- Telegram mit leerer Chat-Liste → Befehl wird abgewiesen; mit Liste → nur erlaubte Chats.
- Digest: Zustellfehler lässt die Queue bestehen; Retry liefert die Zusammenfassung.
- `updates/apply` zweifach parallel → genau ein Lauf, zweiter 409.
- Werkseinstellungen: danach läuft der Planer/Drucker-Verbindungen wieder (kein „App halbtot“).
- Backup-ZIP: Abbruch hinterlässt keine „gültig“ scheinende Datei in der Retention.
- Energie-Retention: ältere als X Tage werden gelöscht, Tabelle wächst nicht unbeschränkt.

## Umsetzung (2026-11-28, v2.0.59)

Alle 74 Befunde umgesetzt (T8e-01…18, T8f-01…19, T8g-01…21, T8h-01…16); rund 130 neue und angepasste Tests,
`notification_dispatch.py` (neu) und `update_runner.py` (neu) als Auszüge. Die wichtigsten Entscheidungen und
Kompromisse:

- **Zustell-Maschinerie** (`notification_dispatch.py`): 45-s-Budget je Kanal, ein Retry mit Backoff nur bei
  5xx/429/Netz, Dead-Letter (5 Fehlsendungen in Folge → Anbieter deaktiviert), Digest-Queue bleibt bis zur
  bestätigten Zustellung bestehen (T8e-01), `force_immediate` wirkt wieder (T8e-02).
- **Telegram**: leere Freigabeliste weist jeden Befehl/Klick ab (T8e-07); Update-Offsets atomar auf der Platte
  (T8e-08); Token nie in `last_error` (T8e-10).
- **Eingehende Webhooks** (`webhook.py`): optionales HMAC-Secret (Bootstrap `GET /webhook/signature-secret`,
  Setzen macht es zur Pflicht, ±5-min-Fenster, konstant-zeitiger Vergleich), Payload-Deckel 64 KB,
  `last_used`-Commit nur an POST-Routen (T8e-13).
- **Betrieb**: Backup-ZIPs mit Staged-Bereich + Integritätsprobe (Krüppel-ZIPs zählen nicht als Sicherung),
  SQLite-Backup-API statt roher DB-Kopie (wal/shm nie mit), Werkseinstellungen/Restore fahren Planer und
  Drucker-Verbindungen wieder an, Update-Doppellauf → 409, Downgrade → 409 (bestätigbar via
  `allow_downgrade=true`), git/pip/npm mit 600-s-Timeout (`update_runner.py`), GitHub-PAT nur noch im JSON-Body
  (Frontend umgestellt), Restore verweigert Sicherungen aus neueren Versionen.
- **Externe Systeme**: Mesh-Overview filtert über `_public_view` (kein `auth_token`), Prometheus-Labels maskiert
  und namensgeprüft, LAN-Guard erkennt Oktal-/Kurz-IPv4, Orca-/Obico-Tokens verschlüsselt via `secret_codec`
  (Klartext-Bestand beim Lesen migriert), E-Commerce-Konfiguration persistiert (`persisted`-Feld),
  Webhook-Dead-Letter reaktivierbar, Obico parallel (Semaphore 3) mit 90-s-Budget, Mesh-Heartbeat-Verfall
  (30 min → `STALE`), rtsps-Userinfo korrekt re-encodiert, USB-Kamerassuche entblockt, `/remote-access/disable`
  authentifiziert, Discovery nur aus lokalen Netzen mit Dauerdeckel, DB-Metriken als `gauge`.
- **Energie/Support**: `SmartPlugResponse` trägt keine Zugangsdaten mehr (leere Werte im PATCH = unverändert),
  MQTT-TLS prüft Zertifikate (`CERT_REQUIRED`, Opt-out bewusst via `mqtt_tls_insecure`), Plug-URLs
  logmaskiert (`mask_url`) und Support-Bundle mit Query-Credential-Maskierung, Energie-Retention (180 Tage,
  Stunden-Lauf), Scheduler auf Tagesminuten mit Wrap- und Catch-up-Cap (Feuert je Schaltzeitpunkt einmal **je
  Tag** — der alte Key feuerte überhaupt nur einmal), Auto-Off ohne eingefrorene Credentials (nur Plug-ID),
  Rate-Limit (10/min je Plug) + idempotentes REST-Toggle, Wildcard-MQTT-Topics abgewiesen, Payload-Deckel 64 KiB,
  Tasmota-Scan mit wirksamem IP-Filter und CONTROL-Permission.
- **Migrationen**: `users.orca_cloud_refresh_token` auf PostgreSQL bedingungsweise auf VARCHAR(512) geweitet
  (verschüsselte Tokens sind länger als 128), Unique-Index `uq_printer_ha_sensor_entity` auf
  `(printer_id, entity_id)` mit Duplikat-Räumer (`printer_ha_sensors`).
- **Frontend**: `testGitHubConnection` sendet PAT/Repo/Provider im JSON-Body; Frontend-Tests prüfen den Body;
  `static/` neu gebaut.

## Bewusste Kürzungen (dokumentiert)

- Kanalversand bleibt am Aufrufer-Kontext (Queue-Due/Rechnungen erwarten das Ergebnis); Budget begrenzt die
  Wartezeit, eine Worker-Queue bleibt offen.
- `/push/test` läuft awaitend (aiosqlite-Verbindungen sind Loop-gebunden); Schutz durch die je-Anrufer-Limite.
- API-Key-Digest-Verifizierung (Follow-up aus T7) und VAPID-Verschlüsselung bleiben dokumentierte Restpunkte.
- Obico-`ml_token`-Schreibseite liegt in `settings.py` und schreibt weiter Klartext; die Leseseite migriert beim
  ersten Lesen.
- Provider-Formular im Frontend erhält maskierte Geheimnisse — ein ohne Berührung gespeichertes Formular darf
  `***` nicht zurückschreiben. **Erledigt (T9-04, 28.11.2026):** `PATCH /notifications/{id}` löst maskierte
  Geheimnisse auf den gespeicherten Klartext auf (`_resolve_masked_secrets`); der Formular-Testversand nutzt bei
  verbliebenem Maskieren die gespeicherte Konfiguration per ID.

## Teil E. Meldungen und Alarme

### A. Abdeckung

| Datei | Zeilen | Funktionen/Kern | Stufe | Was gelesen wurde |
|---|---:|---:|---|---|
| `services/notification_service.py` | 2.956 | ~60 | **A** | vollständig (1–2956): Client/Timeouts, Quiet Hours, Template-Render, alle `_send_*`-Kanäle, `_send_to_provider(s)`, Log/Status/Digest-Queue, Scheduler, alle `on_*`-Ereignisfunktionen (Start/Complete/Confirm/Queue/Stock/AMS/HA/Billing) |
| `services/notification_utils.py` | 145 | 4 | **A** | vollständig (Escape, Cloudflare-Erkennung, URL-Guard, opaque Failure, Beispielbild-Cache) |
| `services/notification_texts.py` | 82 | 2 | **A** | vollständig (7 Sprachen `en/de/es/fr/it/ja/zh-CN`, `localized_default`) |
| `services/alert_channels.py` | 151 | 8 | **A** | vollständig (JSON-Datei + ENV-Vorrang, Token-/Chat-/ntfy-Validierung, send mit anonymen Fehlern) |
| `services/email_service.py` | 689 | ~10 | **A** | vollständig (`render_template`, `get/save_smtp_settings`, `send_email`, alle Mailbausteine, `send_user_print_notification`) |
| `services/web_push.py` | 211 | 9 | **A** | vollständig (VAPID-Erzeugung/JWT, RFC-8291-Verschlüsselung, `send/deliver/broadcast/schedule/test_delivery`) |
| `services/telegram_bot_commands.py` | 598 | 8 | **A** | vollständig (Status/Live-Foto/Pause/Resume/Licht/Stop inkl. Callback-Query, Chat-Whitelist) |
| `services/telegram_reactions.py` | 432 | ~10 | **A** | vollständig (Poller-Lifecycle, getUpdates-Offsets, Fehleraufnahme am Provider, Reaction→Verdict, Edit-Bestätigung, Prune) |
| `services/announcements.py` | 481 | ~14 | **A** | vollständig (Feed-Download mit Größenlimit, Ed25519-Verifikation, Serial-Monotonie, Entry-Desinfektion, Read-State, Hintergrund-Loop) |
| `services/bug_report.py` | 142 | 2 | **A** | vollständig (Rate-Limit, Relay-POST, drei Persistenz-Zweige) |
| `services/audit_log.py` | 126 | 3 | **A** | vollständig (JSONL-Anfügen, Legacy-Migration, Kappung, Lesen) |
| `api/routes/notifications.py` | 615 | ~15 Routen | **A** | vollständig — Schreibpfade (Teil A): Provider-CRUD/Testversand, `app-message` mit Ratenlimite; Lesestatistik (Teil B): `/logs`, `/logs/stats`, `/logs` DELETE, `/photos/{filename}` |
| `api/routes/notification_templates.py` | 189 | 5 | **A** | vollständig (Listen/Variablen/Update/Reset/Preview) |
| `api/routes/bug_report.py` | 121 | 5 | **A** | vollständig (start/stop-Logging, submit, status) |
| `api/routes/announcements.py` | 65 | 2 | **A** | vollständig (Sichtbarkeitslogik, Liste, mark-read) |
| `api/routes/webhook.py` | 389 | 5 Routen | **A** | vollständig (queue/add, start, stop, cancel, status, queue — Rechte, Job-/Statusformate) |
| Umfeld (Stufe B, gezielt für Belege): `utils/notification_photos.py` (104, vollständig), `api/routes/push.py` (126, vollständig), `core/auth.py:1646–1759` (`get_api_key`, `check_webhook_permission`/`_WEBHOOK_PERMISSION_EQUIVALENT`), `core/auth.py:181` (`check_webhook_permission`-Fortsetzung über Z. 1760 hinaus gelesen), `api/routes/plate_tuning.py:121`, `app/api/routes/hardware.py:39` (audit_log-Aufrufer) | | | B | |

Nicht gelesen / nur Schnittstellen: `models/notification.py` (nur `TelegramPendingVerdict`-Verwendung, Modelldefinition), `print_confirmation.one_tap_url/apply_outcome_verdict` (über Verwendungen erschlossen), `core/websocket.ws_manager.broadcast`, `support.py`-Helfer (`_get_recent_sanitized_logs`), `camera`-Aufrufe in `telegram_bot_commands`, Schemata `schemas/notification*.py`.

### B. High-Level-Überblick

- **Ein Kern, neun Kanäle:** `NotificationService` (Singleton, `notification_service.py:2956`) löst ein Ereignis über `_get_providers_for_event` (1336) in `NotificationProvider`-Zeilen auf (Booleans je Ereignis, optional Druckerfilter) und ruft `_send_to_provider` (1134) je Kanal. Vorlagen-Titel/Body kommen aus `NotificationTemplate` (DB, editierbar) und werden per `str.replace`-Renderer (135–142) gefüllt; unveränderte Standardvorlagen werden für 5 Zusatzsprachen übersetzt (`notification_texts.localized_default`, `notification_service.py:203–210`).
- **Zwei Zusatzwege neben den Kanälen:** Browser-Push wird bei **jedem** Versand zusätzlich per `web_push.schedule` als eigener Hintergrund-Task rausgeschickt und blockiert nicht (1421–1425); der Daily-Digest ist keine Alternative, sondern eine **Zusatz**-Kopie — jede Meldung wird sofort gesendet *und* zusätzlich in `NotificationDigestQueue` gelegt (1415–1417, 1465–1474), wenn der Provider Digest-Modus hat.
- **Telegram ist zwei verschiedene Sachen:** der Meldungssender (`_send_telegram*`, konfigurierter Provider) und ein Poller pro Bot-Token (`telegram_reactions.py:96`), der ausschließlich ausgehend (`getUpdates`, Long-Polling 50 s, `telegram_reactions.py:36`) läuft und `message_reaction`-Ergebnisse (#3046), Textbefehle und Button-Kallbacks verarbeitet. Ein Bot, ein Konsument — Provider, die sich einen Bot teilen, teilen einen Task (99–109).
- **Vier Nebentüren:** (1) `/webhook/*` — eingehend, authentifiziert über statische API-Keys (kein HMAC); (2) `POST /notifications/app-message` — Meldungen fremder Apps in denselben Kanalstrom, per-Caller-Ratenlimite 20/60 s (`notifications.py:459–480`); (3) Bug-Report → Relay mit GitHub-PAT außerhalb der Installation (`bug_report.py:1`); (4) maintainer-Ankündigungen — pull-signed Feed von GitHub-RAW mit Ed25519-Verifikation und monotonem Serial (`announcements.py:88–119`), im Fork standardmäßig aus (`announcements.py:49–50`).
- **Geheimnisse an vier Orten:** Provider-`config`-JSON mit Bot-Token/SMTP-Key in der DB (`notifications.py:162`), SMTP-Settings in der Settings-Tabelle (`email_service.py:102–144`), VAPID-Privatschlüssel ebenfalls Settings (`web_push.py:66–72`), und separat die `alert_channels.json` (0o600, tmp+replace, Oberfläche bekommt nie den Wert — `alert_channels.py:108–117`).

### C. Kontroll- und Datenfluss (ein Meldungsereignis → Kanäle)

```
Ereignisquelle (MQTT-Ende, AMS-Loop, Queue-Scheduler, Inventarprognose, HA-Sensor, App-POST …)
  │  Aufrufer hält i. d. R. eine offene Session mit pending Writes (#2770)
  ▼
NotificationService.on_<event> (z.B. on_print_complete, 1617)
  ├─ _get_providers_for_event (1336)   ← no_autoflush: kein Flush/SQLite-Write-Tx vor dem Senden
  ├─ _build_message_from_template (184)
  │    ├─ _get_template (115)          ← Modul-Cache; keine Vorlage → Fallback "str(variables)" (193–196)
  │    ├─ localized_default (notification_texts.py:70) ← nur exakt unveränderte Defaults
  │    └─ _render_template (135–142)   ← str.replace je Variable; Rest-Platzhalter rausregex't
  └─ _send_to_providers (1400)
       ├─ web_push.schedule (1425)     ← eigener Task, sofort zurück (web_push.py:197–201)
       └─ _send_to_providers_with_results (1438)  ← SERIELL je Provider (1453–1507)
            ├─ _send_to_provider (1134)
            │    ├─ Quiet Hours? → (skipped als Erfolg) (1151–1153)
            │    ├─ confirm-Ereignis: Kanal-Buttons/Reaktionen (ntfy actions 1188–1191,
            │    │   Telegram verdict mode 1232–1264, Pushover/Bark deep-link)
            │    ├─ Kanalaufruf (ntfy/pushover/telegram/email/discord/webhook/HA/bark/callmebot)
            │    │    ├─ _assert_safe_provider_url für benutzerdefinierte Hosts (362–370, 888–897, 302–304)
            │    │    ├─ _opaque_http_failure: Body bleibt im Log, nicht in der Antwort (utils:85–110)
            │    │    └─ Telegram: markdown-escape (572), Buttons-Fallback ohne Buttons (615–625),
            │    │       Reaktions- prompt → TelegramPendingVerdict + confirm_token (685–702)
            │    └─ _get_or_build_photo_url (1086) ← Dateiname (192 Bit) ist das einzige Credential
            ├─ _queue_for_digest (1465–1474 → 2805)   ← commit auf AUFRUFER-Session (2826)
            ├─ _update_provider_status (1475 → 1334)  ← commit
            └─ _log_notification (1476–1486 → 1395)   ← commit; Fehler nur Warnverlustfreihaltung

Nebenläufig: digest_scheduler-Loop (2943, alle 60 s)
  check_and_send_digests (2902) → providers mit daily_digest_time == "HH:MM" (Lokalzeit, 2906+2919)
  send_digest (2831): Queue lesen → Body bauen → senden → LOG → Queue LÖSCHEN + commit (2892–2895)
                      ← Reihenfolge: Löschen VOR dem Erfolg-Check (2897)   ← T8e-01

Nebenläufig je Bot-Token: TelegramReactionPoller._run (213)
  prune_stale (7-Tage-TTL) → getUpdates (offset im RAM) → message_reaction → prompt_is_live (81)
      → apply_outcome_verdict → pending.delete → commit → editMessageText/Caption (378)
  message/cmds → handle_telegram_message (telegram_bot_commands.py:327)   ← Whitelist-Guard 342
```

### D. Funktionsaufbau (Kern)

| Funktion | Zweck | Rückgabe / Nebenwirkung |
|---|---|---|
| `_get_client` (notification_service.py:62) | gepoolter httpx-Client, 30 s gesamt / **5 s connect** (#2770: connect darf SQLite-Busy-Timeout nicht überdauern) | Client; kein Retry/Limit je Versand |
| `_send_to_providers_with_results` (1438) | Kanäle **sequenziell** abarbeiten + Log/Status/Digest je Provider | `[(ok, error)]`; je Provider bis zu 3 Commits (s. T8e-04) |
| `_render_template` (135) | `{var}`-Replace, Rest-`{[a-z_]+}` wird entfernt | str; Werte können spätere Platzhalter füllen (T8e-11) |
| `_send_email` (704) | MIMEMultipart-Bau + `asyncio.to_thread(smtplib)` mit 30-s-Timeout (796–821) | `(bool, str)`; Inline-Foto nur wenn Vorlage `{finish_photo_url}` enthält (745) |
| `_send_telegram_message` (539) | sendPhoto/sendMessage, Markdown, Buttons + Fallback ohne Buttons, liefert `result` für Reaktionsverknüpfung zurück (629–630) | `(ok, status, Message-dict)` |
| `_send_telegram_confirm_request` (632) | Verdict-Modus buttons/reactions/both; speichert `TelegramPendingVerdict` nur bei **live** confirm_token (677–702) | `(ok, status)`; eigener commit (696) |
| `_send_webhook` (872) | generic/slack-Formate, Auth-Header, base64-Foto, SSRF-Guard (895) | `(bool, str)` |
| `_get_or_build_photo_url` (1086) | Foto per `save_notification_photo` (to_thread, 1124) unter 192-Bit-Dateinamen, URL über `external_url` | URL oder None; `photo_cache` teilt den Write über Provider |
| `send_digest` / `check_and_send_digests` / `_digest_scheduler_loop` (2831/2902/2943) | Daily-Digest-Queue abholen, gruppieren, senden, Queue löschen; 60-s-Loop mit Minute-Guard | löscht Queue **vor** Erfolg-Check (T8e-01) |
| `web_push.ensure_keys` (56) | VAPID-Schlüsselpaar erzeugen/lesen (Settings-Tabelle) | `(private, public)`; Race ungeprüft |
| `web_push.send/deliver` (132/168) | RFC-8291-Verschluss + RFC 8292-JWT-Header (TTL 3600, 91–94), Failure-Counter, Abo-Löschen nach 5 (43) | `(sent, failed)`; je Abo eigener 10-s-Client (139) |
| `web_push.schedule` (197) | Broadcast als Hintergrund-Task, Druckpfad wartet nicht | Task in `_running`-Set |
| `telegram_reactions._run/poll_once` (213/237) | Long-Polling 50 s, Backoff 1→60 s, 409/401/404-Cool-down 300 s + Fehler am Provider (320–334) | `"ok"/"conflict"/"rejected"` |
| `handle_telegram_message` (telegram_bot_commands.py:327) | Chat-Whitelist (342), Befehle status/live/pause/resume/light/stop(+confirm) | sendet direkt; keine Ratenlimite je Chat |
| `announcements.refresh/verify_feed/apply_payload` (349/92/291) | Feed holen (512-KB-Cap, 64), Ed25519-Verifikation, Serial monoton, Einträge desinfiziert (243–271), alte Zeilen + Read-Marker löschen (314–315) | Anzahl; Fehler = letzte gute Liste bleibt (362–370) |
| `bug_report.submit_report` (30) | Rate-Limit 5/h prozessweit (20–27), Relay-POST 60 s, Persistenz je Ausgang | dict; keine Warteschlange für Fehlgeschlagene |
| `audit_log.record` (72) | JSONL-Anfügen unter `threading.Lock`, Kappen alle 250 Zeilen, Legacy-Migration (34–53) | entry; OSError nie aufsteigend |

### E. Befunde

Schweregrad: **H** hoch, **M** mittel, **N** niedrig, **I** Hinweis. Beleg: **gelesen**.

##### T8e-01 (M, gelesen) Daily-Digest: Queue wird gelöscht, **bevor** der Send-Erfolg feststeht — fehlgeschlagene Zusammenfassung dauerhaft verloren
`send_digest` sendet (2879), loggt (2882–2890), löscht dann **unbedingt** alle Queue-Entries und committet (2892–2895); erst danach (2897–2900) wird `success` ausgewertet und der Fehlschlag nur geloggt. Ein Kanalausfall im Zustellmoment (dasselbe 30-s-Timeout-Fenster wie der Regelversand) verliert damit die komplette Tageszusammenfassung physisch — kein „unreported“-Zustand, kein Retry, kein Dead-Letter. Das ist strukturell derselbe Reihenfolgefehler wie T7b-01 (Spoolman-Nachweis vor der erreichbarkeitsabhängigen Buchung löschen); `cleanup_tracking` zeigte dort die richtige Reihenfolge vor. Zusätzlich: die Queue ist nicht begrenzt (`_queue_for_digest`, 2817–2827, ohne Cap/Verfall) — bei stillliegendem Scheduler wächst sie unbegrenzt.
**Vorschlags-Verweis:** e.1

##### T8e-02 (M, gelesen) `force_immediate` ist ein toter Parameter — Alarme landen entgegen der Absicht im Daily-Digest
Viele Alarmfunktionen übergeben `force_immediate=True` mit ausdrücklichen Kommentaren „Alarms always send immediately, bypassing digest mode“ (z. B. `on_ams_humidity_high` 2129/2142, `on_ams_drying_suspended` 2200–2202, `on_ams_temperature_high` 2164, `on_ha_sensor_alert` 2339, `on_ams_ht_*` 2240/2276) und übergeben den Wert an `_send_to_providers` (z. B. 2151, 2227, 2362, 2400). Aber: `_send_to_providers` (1400–1411) nimmt `force_immediate` nur entgegen und **reicht es nicht weiter** — `_send_to_providers_with_results` (1438–1449) hat den Parameter nicht, und `_queue_for_digest`-Gate (1465) prüft nur `daily_digest_enabled`. Konsequenz: Jeder „sofort“ markierte Alarm erzeugt zusätzlich einen Digest-Eintrag → der Alarm kommt doppelt (sofort + in der Tageszusammenfassung), und die Codekommentare beschreiben ein Verhalten, das es nicht gibt.
**Vorschlags-Verweis:** e.2

##### T8e-03 (M, gelesen) Kanalversand seriell und inline im Aufrufer-Kontext — kein Timeout-Budget, kein Retry-Pfad
`_send_to_providers_with_results` arbeitet Provider nacheinander ab (1453–1507); jeder Kanal hat bis zu 30 s Read-Timeout (76) plus Foto-Upload, ein Provider-Fehler ist kein Abbruch, aber auch **kein Wiederholungsversuch**: Fehlschlag = `logger.warning` + `last_error` (1475–1491), danach weg. Bei N aktivierten Kanälen wartet der Aufrufer bis ~N×30 s — und die Aufrufer sind genau die heiklen Pfade: Druckabschluss (`on_print_complete`, 1617–1721), Alarmloops, Queue-Scheduler. Das ist die Notification-Analogie zu T7b-03 (dort repariert, hier nicht); kein Queue/Worker-Entkoppeln (außer Web-Push, 1421–1425), kein Dead-Letter für „sendete gerade nicht“.
**Vorschlags-Verweis:** e.3

##### T8e-04 (M, gelesen) Bis zu drei Commits auf der **Aufrufer**-Session pro Provider und Ereignis
Je Versand-Iteration committet der Service die fremde Session dreimal: `_update_provider_status` (1475 → 1334), `_log_notification` (1476–1486 → 1395) und — wenn Digest aktiv — `_queue_for_digest` (1465–1474 → 2825–2826). Das ist dieselbe Familie wie T7a-03 (3): der Besitzer der Session hat pending Writes (AMS-Loop macht `db.add(history)` und committet erst nach den Alarmen, siehe Doku 1344–1353) und bekommt diese Nebenbei-Commit-halbiert. Der `no_autoflush`-Guard (1366) verhindert das Flushen, nicht das Commiten.
**Vorschlags-Verweis:** e.4

##### T8e-05 (M, gelesen) Zweite E-Mail-Strecke sendet synchronen smtplib im Event-Loop — der #2572-Fix wurde nicht auf alle Aufrufer angewandt
`notification_service._send_email` wurde für #2572 sorgfältig entschärft: 30-s-Timeout an jedem Verbund und `await asyncio.to_thread(_blocking_send)` (796–821, Kommentare 785–795 nennen „a stuck relay freezes every other coroutine“). Dieselbe Konstruktion existiert aber unfixt in `email_service.send_email` (177–264, `smtplib.SMTP(_SSL)` mit **10 s** Timeout) und wird von `send_user_print_notification` (602) direkt aus `async def` ohne `to_thread` aufgerufen (677–686) — ebenso die Welcome/Reset-Strecken aus dem Auth-Pfad. Ein sich langweilender Relay blockiert hier den Loop bis zum Timeout.
**Vorschlags-Verweis:** e.5

##### T8e-06 (M, gelesen) Web-Push: Abo-Endpoint komplett ungeprüft (POST-zu-beliebigem-Host), `/push/test` ohne Ratenlimite und inline blockierend
`SubscribeRequest.endpoint` nimmt jeden String 10–500 Zeichen (push.py:31–33); `web_push.send` POSTet verschlüsselte Daten dorthin (139–144) **ohne** Aufruf eines URL-Guards — alle übrigen benutzerkonfigurierten Ziele laufen durch `_assert_safe_provider_url` (ntfy 369, webhook 895, Bark 302), der Push-Endpoint als drittes, von Nutzern beeinflussbares Ziel nicht. Mit Auth aus ist das für jeden Netzteilnehmer ein Post-Relay auf interne Dienste (Body opaque, aber Status-/Timing-Kanal, T1-Härtungsfamilie). Dazu: `POST /push/test` (push.py:102–106) ruft `deliver` synchron in der Route auf — N Abos × je 10-s-Timeout (139) in einem Request, ohne Ratenlimite; die `SubscriptionKeys`-Längen-Checks (67–68) sind gut, reichen aber nicht als Endpoint-Validierung.
**Vorschlags-Verweis:** e.6

##### T8e-07 (M, gelesen) Telegram-Befehle: leere `allowed_chat_ids`-Menge autorisiert **alle** Chats
Die Befehlsfreigabe ist `if allowed_chat_ids and chat_id not in allowed_chat_ids` (telegram_bot_commands.py:342; Kallback-Pfad 460). Die Allowlist entsteht in der Poller-Sync nur für Provider mit **Token *und*** Chat (telegram_reactions.py:159–163: `if tok and cid`); ein Provider mit Bot-Token, aber leerer/gelöschter `chat_id` erzeugt ein leeres Set → der Guard wird übersprungen und *jeder Chat* kann `/stop` (inkl. `stop_confirm` 581–598), `/pause`, `/resume` ausführen. Betroffen ist der Weg über den Reaktions-Poller, der `message`-Updates nur bearbeitet, wenn er läuft; ein Reaktions-/Both-Provider mit vergessener Chat-ID genügt. Kein Fallback auf „zumindest der konfigurierte Meldungs-Chat“.
**Vorschlags-Verweis:** e.7

##### T8e-08 (N, gelesen) Telegram-Offsets nur im RAM — Nach Neustart werden bis 24 h alte Updates erneut ausgeführt
`_offsets` ist ein Instanz-Dict ohne Persistenz (telegram_reactions.py:106, 249–250, 285). Ohne Offset liefert `getUpdates` alle unverbestätigten Updates wieder (Telegram hält sie bis 24 h) — Verdict-Reaktionen sind doppelt geschützt (`prompt_is_live` 81–93 plus `apply_outcome_verdict`-Verbrauch des Tokens), aber **Befehle und Button-Kallbacks nicht** (telegram_bot_commands.py:327/447): ein `/stop` mit ausstehender `stop_confirm`-Klick-Nachricht kann nach einem Neustart einen zum Unzeitpunkt nicht mehr gewollten Druck stoppen. Der Code kennt das Problem für Verdicts und löst es dort sauber — nur der Befehlspfad hat kein Idempotenz-Ablaufdatum.
**Vorschlags-Verweis:** e.8

##### T8e-09 (N, gelesen) Markdown-Escape deckt nur `_` ab — Drucker-/Dateinamen mit `*`, `` ` ``, `[` brechen den Telegram-Versand
`telegram_markdown_escape` ersetzt nur Unterstriche nach der ersten Zeile (notification_utils.py:17–27). Namen/Dateinamen mit `*`, eckigen Klammern oder Backticks landen in `parse_mode="Markdown"`-Bodies (notification_service.py:572–604;telegram_bot_commands.py:105–109, 212–235 mit ``` `file_name` ``` in Backticks) → Telegram verwirft die sendungsweite Nachricht mit 400 (606–613). Der Buttons-Fallback (615–625) rettet nur den Buttons-Fall. Ein unglücklich benannter Drucker/File macht die Telegram-Strecke dann dummerweise still.
**Vorschlags-Verweis:** e.9

##### T8e-10 (N, gelesen) Bot-Token läuft in Fehlerketten und `last_error` mit; der Poller vermeidet es, der Sender nicht
Telegram-URLs sind `https://api.telegram.org/bot{token}/…` (579, 592), Fehlertexte enthalten Roh-Responses (609, 613) und httpx-Verbindungsfehler enthalten die URL. Über `_send_to_provider`-`logger.exception` (1319) bzw. den Versand-Wrapper (1493) und den Rückgabepfad `str(e)` in Test-Response/`last_error` (264, 1475–1491, 608–611) landet der Token so in Logs und Status-Feldern des Provider-Managements. `telegram_reactions.py` hat exakt dafür `_bot_label` mit Kommentar „the secret part“ (76–78) und loggt nur das — der Meldungssender zieht das Muster nicht nach. (Der Empfänger dieser Texte ist i. d. R. der Token-Besitzer; das Risiko ist Log-Weiterlesung im Mehrbetreiber-Betrieb.)
**Vorschlags-Verweis:** e.10

##### T8e-11 (N, gelesen) Template-Hygiene: Subject/To ungeschützt in RFC-822-Köpfe, inkonsistente Restregex, Wert→Platzhalter-Substition
1) `msg["Subject"]`, `msg["From"]`, `msg["To"]` werden aus Vorlagen-/Konfigwerten ohne Zeilenumbruch-Validierung gesetzt (notification_service.py:751–753, 779–782; email_service.py:206–208, 219–223) — ein Newline im editierbaren Vorlagetitel ist klassische Header-Injection; das Recht dafür ist bewusst ein eigenes (`NOTIFICATION_TEMPLATES_UPDATE`), aber kein Guard existiert. 2) Der Rest-Platzhalter-Regex ist `[a-z_]+` (notification_service.py:141) gegen `[a-zA-Z0-9_]+` (email_service.py:88, preview 183 `[a-z_]+`) — gemischte Platzhalter bleiben im notification_service als sichtbare `{X_y}`-Bruchstücke stehen. 3) Replace-Reihenfolge (137–139): ein Variablenwert, der `{printer}` o. ä. enthält, wird vom späteren Replace ebenfalls substituiert — kosmetische Kreuzinjektion aus Drucker-/Dateinamen.
**Vorschlags-Verweis:** e.11

##### T8e-12 (N, gelesen) Bug-Report: beliebig große Nutzlast zum Relay, prozessglobaler Rate-Limiter
`BugReportRequest.description`/`screenshot_base64`/`debug_logs` haben keine Größen-/Längengrenzen (api/routes/bug_report.py:26–31) und gehen unverkleinert als JSON an das Relay (services/bug_report.py:53–64, 60-s-Timeout); `support_info["recent_logs"]` kommt direkt aus dem Client (111–112). Der Rate-Limit ist 5/h über die **ganze Installation** in einem Modul-List (services/bug_report.py:15–27) — kein Reset bei Neustart, kein per-Benutzer-Key; hinter dem submit steht `SETTINGS_READ` (routes:103), ein sehr weites Recht. Ein fehlgeschlagener Report persistiert mit Status (68–94), aber ohne Wiederaufnahme — Verlust ist bewusst, Größe ist das Thema.
**Vorschlags-Verweis:** e.12

##### T8e-13 (N, gelesen) Eingehende `/webhook`-Routen: statischer Bearer-Key ohne Signatur/Replay-Schutz, `detail=str(e)`, `last_used`-Commit je Aufruf
Authentifizierung ist ausschließlich ein statischer API-Key aus Header (auth.py:1646–1701) — kein HMAC über Body/Timestamp, keine Nonce: Der Header-Wert ist ein Replay-fähiges Geheimnis abfangbar im LAN. `get_api_key` committet `last_used` bei **jedem** Request (auth.py:1694–1695, auch GET-Status-Route). `webhook_stop_print`/`cancel` geben `detail=str(e)` an den Client durch (webhook.py:243, 273 — T5-06-Muster). Die Rechte-Schraubung ist dafür ordentlich: `check_webhook_permission` mappet grobe Flags auf moderne Permissions (auth.py:1747–1759) und `created_by_id=api_key.user_id` attributiert Queue-Einträge (147). Payload-Größe: unbegrenzt (kein Cap im Schema).
**Vorschlags-Verweis:** e.13

##### T8e-14 (N, gelesen) Digest-Fenster nutzt Lokalzeit, Minute kann übersprungen werden, Queue unbegrenzt
`check_and_send_digests` vergleicht `datetime.now().strftime("%H:%M")` (Lokalzeit, 2906) gegen `daily_digest_time` (2919), während Queue-`created_at` UTC (`_queue_for_digest` 2817–2826, Digest-Formatierung `created_at.strftime` 2871) nutzt — auf dem Pi mit Sommerzeit wandern die Digest-Eintrag-Zeiten. Der Minute-Guard `_last_digest_check` (2909–2911) schützt nur die Wiederholung: Hängt der Loop-Zyklus einmal über eine Minute (z. B. langer Digest-Versand nach T8e-03), ist die genaue `HH:MM`-Trefferminute vorbei → Digests erst am nächsten Tag; die Provider-Queue sammelt weiter (kein Cap/Alter).
**Vorschlags-Verweis:** e.14

##### T8e-15 (I, gelesen) Provider-`config` als untypisiertes JSON: Validierung streut über den ganzen Service
`config` wird zeilenweise mit `.get(…).strip()`/`int(…)`-Defaults konsumiert (z. B. ntfy 362–370, E-Mail 725–734, Telegram 553–570, HA 1006–1067). `int(config.get("smtp_port", 587))` (726) liegt **vor** dem `try`-Block der Sendefunktion (747) — ein nichtnumerischer Port ist im Regelversand nur „irgendeine fehlgeschlagene Notification“, im Testversand durch den Wrapper gefangen (262–264). Kein Schema je Provider-Typ: Jede Änderung eines Feldes heißt alle Kanäle durchsehen. Positiv kontrastiert: `alert_channels.py` validiert an zwei Stellen mit Regex und benannten Fehlern (101–107).
**Vorschlags-Verweis:** e.15

##### T8e-16 (I, gelesen) `_template_cache` hält ORM-Objekte über Session-Grenzen
Der Cache nimmt die ORM-Objekte der jeweiligen Aufrufer-Session (123–133) und ist nur global löschbar (2437–2439, von der Template-Route aufgerufen, 130/162). Lesen eines abgelaufenen Attributs auf der detached Instanz hängt an der Session-Konfiguration (`expire_on_commit`) — funktioniert heute, aber der Cache merkt sich, **wessen** Session das Objekt geliefert hat. Ein Session-unabhängiger Dict-Cache (event_type → (title, body)) wäre gleich effizient und unkritisch.
**Vorschlags-Verweis:** e.16

##### T8e-17 (I, gelesen) `audit_log.record`: synchroner JSONL-I/O mit globalem Lock aus async Routen
`record` öffnet die Datei und kappet sie ggf. synchron unter `threading.Lock` (92–101) und wird aus async Routenpfaden gerufen (z. B. plate_tuning.py:121, hardware.py:39, remote_access.py:52–134). Auf Pi-SD-I/O ein (kleines) T7a-06-Muster; das Lock verlängert außerdem `entries`-Lesezugriffe um Schreibdauer. Umfang winzig (einzeilige Append), deshalb Hinweis, kein Befund.
**Vorschlags-Verweis:** e.17

##### T8e-18 (N, gelesen) Sendungs-Geheimnisse im Klartext: SMTP-Passwort, Bot-Tokens, VAPID-Privatschlüssel in DB-Zeilen
SMTP-Passwort als `Settings`-Zeile (email_service.py:170–171), Bot-Tokens/Keys im `NotificationProvider.config`-JSON (notifications.py:162), VAPID-Privatschlüssel in Settings (`web_push.py:66–72`) — dieselbe Klasse wie T7d-04 (Backend-API-Key in DB. Konsequenz: generische Settings-/Provider-Lese-Kanäle liefern die Werte zurück; `list_notification_providers` gibt `config` komplett zurück, inkl. Tokens, an jeden mit `NOTIFICATIONS_READ` (notifications.py:59, 144–148) — kein Feld-Masking wie in `alert_channels.status` (63–73), das bewusst Geheimnisse nie zurückgibt.
**Vorschlags-Verweis:** e.18

### F. Was gut gelöst ist

- **Ankündigungen sind vorbildlich gehärtet:** Ed25519-Signatur über kanonisches JSON mit Key-Rotation-Möglichkeit (announcements.py:55–57, 88–119), monotoner Serial verhindert Rollbacks (299–301), Größen-/Längenlimits auf Feed und jeden Text (64–67, 214–230), Link-Whitelist mit Host-Suffix-Prüfung und Port-Schema-Schecks (188–199), Read-Marker-Löschung vor der Announcement-Löschung wegen SQLite-FK (313–315), Download gestreamt mit Cap (339–346), und alles im Fork aus-by-default (49–50).
- **Foto-URLs als Einmal-Capability:** Der Dateiname (192 Bit) ist das einzige Credential, die Route akzeptiert nur exakt generierbare Formen und ein 3-Tage-Fenster (notification_photos.py:39–49, 87–104); `_get_or_build_photo_url` vermeidet bewusst Kamerasession-Tokens (1095–1101) und teilt den Write über Provider eines Sends (1106–1108, 1129–1131).
- **_opaque_http_failure schließt die SSRF-Reflexion:** Der Antwort-Body benutzerkonfigurierbarer Ziele bleibt im Debug-Log (notification_utils.py:85–110) statt in der API-Antwort; die Begründungs-Kommentare (86–99) nennen den exakten Missbrauch, und die Grenze „harter Provider (Telegram/Pushover) darf roh“ ist sauber gezogen. Der Bark-„HTTP-200-Body-ist-Fehler“-Fall wird erkannt (330–343).
- **#2770-Verständnis als Muster:** `no_autoflush` mit ausführlicher Begründung an Provider- und Template-Lookup (115–129, 1336–1368) und der 5-s-connect-Timeout mit #2770-Beleg (64–78) — die SQLite-Schreibsperr-Problematik ist hier real verstanden und strukturell adressiert.
- **Telegram-Verdict-Flow:** Der Poller loggt bot-safe (`_bot_label`, 76–78), die Reaction-Gültigkeit ist exakt an den confirm_token des Prompt-Sendekontexts gebunden (`prompt_is_live`, 81–93), `pending`-Zeilen haben TTL+Prune (43–44, 423–429), Fehler des Edit-Schritts stürzen den Verdict nicht (378–421), und permanent konfigurierte Poll-Fehler (409/401/404) werden statt stumper Wiederholung am Provider sichtbar gemacht (255–275, 320–334).
- **Chat-ID-Formate und ntfy-UTF-8-Köpfe:** Header-Bytes statt str-Zwang mit Begründung (405–427, #3139-Kommentar 385–389) — beides bewusste Details statt Zufall.
- **app-message-Ratenlimite** mit per-Caller-Key und deque-Fenster (`notifications.py:459–480`) gegen Kanalflut von verbundenen Apps.
- **alert_channels** trennt Geheimnis-Speicherung (0600, tmp+replace, ENV-Vorrang), Oberflächen-Ansicht ohne Werte (68–73) und anonymisierte Fehler (126, 148–151) — kleines Modul, komplett richtig.

### G. Refactoring-Vorschläge

1. **Digest-Sendereihenfolge:** Queue-Entries erst nach bestätigtem Erfolg (oder als Markierung `sent_at`) löschen; Fehlerfall = Verbleib + Zähler; Cap/Verfall auf `NotificationDigestQueue` (T8e-01, 01-Schwester T7b-01).
2. **`force_immediate` wirklich implementieren:** Param in `_send_to_providers_with_results` durchreichen und `daily_digest_enabled and not force_immediate` als Queue-Gate — oder den Parameter löschen und die Kommentare korrigieren (T8e-02).
3. **Kanalversand entkoppeln:** Send-Result-Erzeugung in einen dedizierten Worker/Queue mit per-Send-Timeout-Budget (z. B. gesamt ≤ 30 s), Web-Push-Muster (1421–1425) verallgemeinern; Fehlschlag-Metadata bleibt an derselben Stelle (T8e-03).
4. **Commit-Hygiene:** `_update_provider_status`/`_log_notification`/`_queue_for_digest` auf eigene Sessions (Muster `async_session()` aus `send_digest` 2835) — die drei Commits pro Provider verschwinden (T8e-04).
5. **email_service nachziehen:** `send_email`-Aufrufe an den async Schnittstellen per `asyncio.to_thread`, Timeout 10→30 s konsistent zum anderen Pfad (T8e-05).
6. **Push-Endpoint-Guard:** `_assert_safe_provider_url`-Gegenstück (ohne LAN-Sperre) auf `endpoint` im `/push/subscribe` + `send`; `/push/test` hinter Ratenlimite und `deliver` backgrounden (T8e-06).
7. **Telegram-Whitelist-Fallback:** Leere `allowed_chat_ids` = Poller-Task nicht starten (oder Fehler am Provider wie `_record_error` — Muster existiert, telegram_reactions.py:320) statt „alle dürfen“; zusätzlich `chat_id` als Pflichtfeld im Telegram-Provider-Schema (T8e-07, 08).
8. **Command-Idempotenz:** Offset bei jedem Update sofort persistiert (kleine Settings-Zeile) oder Updates nach Zeitalter (> 1 h) verwerfen (T8e-08).
9. **Telegrafisches Escape erweitern:** `telegram_markdown_escape` um `*`, `` ` ``, `[`, `\` (oder parse_mode HTML mit echtem Escape) — dann stirbt die „Sendung 400 geht verloren“-Klasse (T8e-09).
10. **Token-Redaktion:** Sender-Logs über `_bot_label`-Muster laufen lassen, `last_error` für Telegram-Tokens redigieren (T8e-10).
11. **Header-/Template-Guards:** Zeilenumbruch-Validierung in Subject/From/To-Schreibstellen, `_render_template`-Restregex vereinheitlichen, Variablen in einer durchgereichten Reihenfolge escapen/werte-sicher machen (T8e-11).
12. **Bug-Report-Inbound:** `max_length` auf description/logs (pydantic), Screenshot-Größenlimit (Byte-Länge des decodierten Strings), Rate-Limit keyed per Caller statt prozessglobal (T8e-12).
13. **Webhook-Härtung:** optionaler HMAC (Key beim API-Key mitgeliefert) + Timestamp-Window gegen Replay, `detail`-Redaktion in stop/cancel, `last_used`-Batching (T8e-13).
14. **Digest-Zeiten** auf die `created_at`-UTC-Politik stellen (oder umgekehrt konsistent lokal mit Zeitzone) undMinute-Budget statt exakter Gleichheit (`HH:MM <= now < HH:MM+Küche`) (T8e-14).
15. **Provider-config-Schemata** je Typ (pydantic-Modelle, Validierung bei Create/Update statt beim Senden) (T8e-15).
16. Template-Cache auf Werte-Paaren statt ORM-Objekten (T8e-16); audit_log-I/O in `to_thread` bei nächster Berührung (T8e-17); Secret-Masking für `config`-Rückgaben analog `alert_channels.status` (T8e-18).

### H. Offen (nicht gelesen)

- `models/notification.py` und `models/notification_template.py` im Detail (DEFAULT_TEMPLATES-Inhalt, `NotificationDigestQueue`-Spalten, Unique-Constraints von `TelegramPendingVerdict`) — Befunde über die Verwendungen erschlossen, nicht aus den Definitionen.
- `services/print_confirmation.py` (`one_tap_url`, `apply_outcome_verdict`, `confirm_outcome_for_new_queue_item») nur über Aufrufstellen — der Verdict-Verbrauch des confirm_tokens und die One-Tap-Marker (notification_service.py:1232–1244 beschreiben sie) sind unbelegt gelesen.
- `api/routes/support.py` (`_collect_support_info`, `_get_recent_sanitized_logs`, `_apply_log_level`) — was im Bug-Report-Support-Paket konkret an Interna geht, nur über die Aufrufer sichtbar.
- `schemas/notification*.py`: Felder der Test-/Provider-Requests (z. B. ob `NotificationTestRequest.config` weiter restringiert ist als `dict`) — Befund T8e-12/15 lesen die Verwendung, nicht das Schema.
- Frontend-Aufrufer der Test-Routen (Ratenlimite-T8e-Kontext „Testversand“) und die Telegram-Webhook-Variante (`setWebhook` existiert im Code nicht — nur Polling; das habe ich per Fehlersuche in `telegram_reactions.py` und dem Meldungspfad bestätigt, nicht per globaler Suche).
- `core/websocket.py ws_manager.broadcast` (Ankündigungen-Tell-Open-Pages) nur über die aufrufende Stelle gelesen.

## Teil F. Sicherung, Updates, Systembetrieb

### A. Abdeckung

| Datei | Zeilen | Stufe | Was gelesen wurde |
|---|---:|---|---|
| `services/github_restore.py` | 1.969 | **A** | vollständig (Ref-Auflösung, Preview, `_plan_settings`, alle Kategorien-Applier, K-Profil-Acks, Fehlerpfade) |
| `services/github_backup.py` | 950 | **A** | vollständig (Scheduler, Locking, private-Repo-Zweifachprüfung, Sammler für K-/Cloud-/Settings-/Spool-/Archivdaten, Push) |
| `api/routes/github_backup.py` | 599 | **A** | vollständig |
| `services/local_backup.py` | 316 | **A** | vollständig (Scheduler, run_backup, Prune, resolve/delete) |
| `services/backup_path.py` | 201 | **A** | vollständig (Diagnose EROFS/Docker/ENOSPC, probe) |
| `api/routes/local_backup.py` | 125 | **A** | vollständig |
| `services/factory_reset.py` | 271 | **A** | vollständig |
| `services/db_maintenance.py` | 91 | **A** | vollständig |
| `services/update_guard.py` | 404 | **A** | vollständig (prepare/confirm/guard/rollback/apply_restore/systemd-Integration) |
| `services/update_signature.py` | 91 | **A** | vollständig |
| `api/routes/updates.py` | 1.306 | **A (Teile)** | **Schreib-/Ausführungspfade A:** `_perform_update` (823–1153), `apply_update` (1156–1238), `restore_update_backup` (1266–1288), `_schedule_restart_after_update` (83–93), `_git_auth_env` (64–80), `_discover_target_release` (759–820), Notizpfade (1241–1305). **Lesepfade B:** Version-/Check-/Status-Abfragen, Release-Auswahl, Umgebungs-Erkennung (143–320), `parse_version` |
| `api/routes/system.py` | 915 | **A (Teile)** | **A:** Werkseinstellungen (690–765), DB-Wartung (768–789), Alerts (636–676), Slicer-Install (885–893), `get_system_info` (430–609), pi-health (623–633). **B:** Storage-Breakdown (156–429), db-pool, Crash-Report, appliance |
| `services/selftest.py` | 629 | **A** | vollständig |
| `services/pi_health.py` | 261 | **A** | vollständig |
| `services/log_health.py` | 268 | **A** | vollständig (Katalog-Scan, Sanitisierung) |
| `services/loop_watchdog.py` | 78 | **A** | vollständig |
| `api/routes/selftest.py` | 76 | B | vollständig |
| Umfeld (gezielt, Stufe B, als Belegkontext) | `api/routes/settings.py` 754–953 („create_backup_zip“), 1374–1663 („restore_backup“) | B | die beiden Funktionen, die die lokale Sicherung/Restore tatsächlich ausführen |

Nichts nachgestellt; die echte Datenbank blieb unberührt.

### B. High-Level-Überblick

- **Zwei Backup-Welten, drei Rettungswelten:** (1) Der GitHub/Git-Backup-Kollector (`github_backup.py`) schiebt
  JSON-Schnappschüsse (K-Profile, Cloud-Profile, Settings, Spools, Archivmetadaten) in ein privates Repo; der
  Restore (`github_restore.py`) liest Commits zurück und applied Kategorien einzeln in die DB bzw. an die Drucker.
  (2) Die lokale Sicherung (`local_backup.py` + `settings.create_backup_zip`) macht Voll-ZIPs mit Retention.
  (3) Werkseinstellungen (`factory_reset.py`) verschoben statt gelöscht, mit Auftragsdatei für den Neustart; der
  Update-Guard (`update_guard.py`) sichert DB+JSON vor Updates und rollt nach drei gescheiterten Starts zurück.
- **Update:** `/updates/apply` löst das Release-Tag via GitHub-API (Rate-Limit-Rückfall: `git ls-remote`),
  prüft Ref-Name + optional Signatur (`update_signature.py`, T1), sichert Daten (`update_guard.prepare`),
  `git fetch --tags --force` + `reset --hard`, pip/optional npm, dann SIGTERM an sich selbst
  (nur mit `PRINTLAB_AUTO_RESTART=1`). Der Guard zählt Starts in `ExecStartPre` und baut nach 3 fehlgeschlagenen
  Starts zurück.
- **Gesundheit:** `pi_health` liest vcgencmd//proc-Daten, `log_health` matcht ein Allowlist-Katalog gegen das
  eigene Log, `selftest.py` führt 16 Einzelprüfungen mit Probemeldung und Probefrage aus, `loop_watchdog`
  deckt einen Event-Loop-Stall über `faulthandler` auf.
- **Querschnitts-Stil:** die Datei ist stark kommentiert und die meisten heiklen Entscheidungen (per-Git-Commit-
  Kaskaden im Restore, Tag-Guard, Refusals für Auth-/LDAP-Keys) sind begründet mit Issue-Nummern — die Befunde
  liegen vor allem an den *Nähten* der vier Welten (Sicherung vs. Loop, Guard vs. Route).

### C. Kontroll- und Datenfluss (Update-Vorgang + Backup-Vorgang)

```
UPDATE
UI → POST /updates/apply (SYSTEM SETTINGS_UPDATE, updates.py:1156)
  ├─ _update_status-Check „downloading/installing“ (1165)      ← Race, T8f-02
  ├─ Docker-/HA-/Installer-Ausstiege (1175–1208)
  ├─ _discover_target_release(db) (1213)                        ← kein Versionsvergleich, T8f-03
  │    └─ GitHub-API ?per_page=20 → 403/429 → _git_tag_releases() (Rate-Limit-Rückfall)
  ├─ background_tasks.add_task(_perform_update, target_ref) (1225)
  ▼
_perform_update (823):  app_dir= repo-Wurzel, git_config=safe.directory
  ├─ origin-Url prüfen/setzen (884–896)
  ├─ git fetch --prune --tags --force (918)  [Token via GIT_CONFIG_* env, 64–80]     ← kein Timeout (T8f-04)
  ├─ is_safe_ref_name(target_ref) (945)
  ├─ Signatur erzwungen? → git verify-tag, signers aus data_dir (953–970)  → target_ref=refs/tags/<tag>
  ├─ update_guard.prepare (974)      ← .db via sqlite-Backup-API + *.json → update-backups/<stamp>, Marke
  │    └─ ensure_systemd_guard (978) (nachträglich ExecStartPre in die User-Unit)
  ├─ rebase/merge/cherry-pick/am --abort (1004–1027)
  ├─ git reset --hard <target_ref> (1035)                                            ← kein Timeout (T8f-04)
  ├─ pip install -r requirements.txt (1069)                                          ← kein Timeout (T8f-04)
  ├─ npm install + run build, nur wenn static/index.html fehlt (1099–1129)
  └─ _schedule_restart_after_update → SIGTERM an PID in 3 s (83–93)
       ▼
systemd Restart → ExecStartPre werkzeuge/update_guard.py guard() (update_guard.py:347)
  ├─ apply_restore (350): RESTORE-Pending → safety-Backup + .db kopieren, WAL/SHM löschen (284–297)
  ├─ Marke lesen, starts+1 (353–362); ab starts>MAX_STARTS=3 → rollback (300)
  │    └─ git reset --hard <previous_commit> + Gesicherte Dateien zurück + ROLLED_BACK-Marge
  └─ App-Start → schedule_confirmation 90 s (371) → Marke löschen → Update gilt als gelungen
```

```
LOKALE SICHERUNG
Scheduler (local_backup.py:_scheduler_loop, 60 s Tick)
  └─ _check_scheduled_backup (112): Settings aus DB (enabled/schedule/time/retention/path)
        └─ run_backup (185)            ← self._running-Sperre, check-set ohne Await (188–196)
             ├─ backup_dir.mkdir + create_backup_zip (198–202, settings.py:754)  ← sync IO im Loop, T8f-01
             │    ├─ PRAGMA wal_checkpoint(TRUNCATE) (settings.py:781)
             │    ├─ copy2 DB, copytree archive/virtual_printer/… (784, 847–856)
             │    ├─ .mfa_encryption_key einsammeln (875–888) — Fehler = Backup-Abbruch
             │    └─ zipfile an output_path/<name>.zip (900–904)  ← kein tmp+replace, T8f-06
             └─ _prune_backups(mtime, retention) (214–215)
UI-Routen: /local-backup/run|backups|download|restore|delete (local_backup route, SETTINGS_BACKUP/RESTORE)
  POST /backups/{name}/restore (91–114): resolve_backup_file (Traversal-Guard, local_backup.py:256)
      └─ file_path.read_bytes() → UploadFile → settings.restore_backup (107–114)  ← RAM/Loop, T8f-01
settings.restore_backup (settings.py:1374): ZIP-Slip-Prüfung → Manifest/Schema → Virt. Drucker/Planer stoppen
      → MFA-Key zuerst (1503–1543) → sqlite-Backup-API auf Live-DB (1572–1580) → Datendirs leeren+copy
      → reinitialize_database + init_db
Werkseinstellungen (system.py:703 → factory_reset.perform_reset, 243)
  ├─ create_backup in Thread (247): DB+ -wal/-shm roh in ZIP (92–115)  ← rissiges Pärchen, T8f-07
  ├─ Marke schreiben, Planer/Drucker stoppen, engine.dispose (250–261)
  ├─ apply_pending in Thread (262): alles nach reset-<stamp>/ verschieben, Auftragsdatei weg
  ├─ init_db (263)                ← Planer/Drucker bleiben aus, T8f-08
  └─ beim nächsten Start (falls unterbrochen): apply_pending vor init_db (factory_reset.py Module-Doc)

GitHub-Backup (github_backup.py:166 run_backup)
  ├─ Spiegel-Lock mit Restore (await-freie Region 176–202, restore: github_restore.py:750–759)
  ├─ test_connection: Repo noch privat? (221–260) — sonst Abbruch mit Log
  ├─ _collect_backup_data → settings (nur 2 Keys gefiltert, 746) → push_files via backend
  └─ GitHubRestoreService.run_restore (github_restore.py:731): Kategorien einzeln committet
       (archives → spools → settings → kprofiles, 885–1006), Fehlerpfad mit Ehrlichkeits-Zwischenstand
```

### D. Funktionsaufbau (Kern)

| Funktion | Zweck | Rückgabe / Nebenwirkung |
|---|---|---|
| `_perform_update` (updates.py:823) | Fetch→Signatur→prepare→reset→pip→npm→SIGTERM | mutiert `git`-Stand, Daten-Backup, global Status-Dict |
| `_discover_target_release` (updates.py:759) | Release-Tag aus GitHub-API/git-Tags wählen | Tag-String oder None; **keine** Versionsvergleich |
| `update_guard.prepare` (update_guard.py:161) | DB via sqlite-Backup-API sichern, Marke `update_pending.json` | wirft `UpdateGuardError` → Update-Abbruch |
| `update_guard.guard` (347) | ExecStartPre: Restore-Einspielen, Startzähler, Rollback | „none/counted/rolled_back/rollback_failed“ |
| `rollback` (300) | `git reset --hard` auf validierten Hash + Datendateien zurück | ROLLED_BACK-Marge |
| `update_signature.verify_tag` (update_signature.py:60) | `git verify-tag` gegen `update_allowed_signers` | (bool, Grund); fail-closed inkl. Timeouts |
| `run_backup` (github_backup.py:166) | Sammeln + in privates Repo pushen | Log-Zeile; Spiegel-Lock gegen Restore |
| `run_restore` (github_restore.py:731) | Kategorien aus Commit in DB/Drucker | per-Kategorie Tallies; einzelne Commits |
| `_restore_settings` (1554) | Settings-Zeilen mappen; Refusals (secrets/auth/Companion) | plant über `_plan_settings` vor dem Schreiben |
| `LocalBackupService.run_backup` (local_backup.py:185) | Voll-ZIP + Retention | Status-Dict; `_running`-Sperre |
| `probe_backup_dir` (backup_path.py:172) | Schreibprobe mit Diagnose (EROFS/Docker/ENOSPC) | `remedy`-Snippet für systemd/compose |
| `db_maintenance.run` (db_maintenance.py:64) | `quick_check` / `VACUUM` (AUTOCOMMIT) | Größen vorher/nachher |
| `factory_reset.perform_reset` (factory_reset.py:243) | ZIP-Sicherung, Verschieben, neues Schema | Auftragsdatei für Neustart-Fortsetzung |
| `pi_health.snapshot` (pi_health.py:237) | Temp/Throttle/Disk/Memory/Backup-Zustand | Warnliste mit codes |
| `selftest.run` (selftest.py:584) | 16 unabhängige Checks, Probemeldung + Probefrage | ok/warn/fail/skip pro Check |
| `scan_logs` (log_health.py:192) | Log gegen Allowlist-Signaturen, sample-sanitisiert | `ScanResult` |
| Start/Stop `loop_watchdog` | faulthandler-Timer alle 10 s neu aufziehen | Stackdump bei Stall > 30 s |

### E. Befunde

Schweregrad: **H** hoch (Datenverlust oder Erreichbarkeit im Betrieb), **M** mittel (Konsistenz, Fehlverhalten mit
Umweg, falsche Melldaten), **N** niedrig (Kleinigkeit, Drift, Codequalität), **I** Hinweis (Struktur/Muster).
Alle „gelesen“.

#### T8f-01 (H, gelesen) Lokale Sicherung und Restore des ZIPs: komplette Copy-/Zip-/Lese-Arbeit synchron im Event-Loop
`LocalBackupService.run_backup` (async, aufgerufen vom Scheduler-Tick und von `POST /local-backup/run`,
local_backup.py:56–62) wartet `await create_backup_zip(output_path=backup_dir)` (202). Diese Funktion ist eine
async-Koroutine, die ihre komplette Arbeit **synchron** im Loop macht: `wal_checkpoint` und `shutil.copy2` der
Datenbank (settings.py:780–784), `shutil.copytree` von `archive`, `virtual_printer`, `icons`, `projects`
(838–856) und die ZIP-Kompression über `zf.write` für jede Datei (900–904). Bei einer GB-großen Archiv-Bibliothek
dauert das auf dem Pi **Minuten** — dieselbe Loop, in der MQTT-Verbindungen, WebSockets und der Druckplaner
laufen. Die Tranche hat hierzu den Kontrast im eigenen Code: T5/Kontraste zeigen, dass `asyncio.to_thread` überall
dorthin gehört, wo Kopieren steht (der Storage-Scan in `system.py` macht es richtig, 414). Dieselbe Familie im
Restore: `POST /backups/{filename}/restore` liest das ganze ZIP **in den RAM** (`file_path.read_bytes()`,
local_backup.py:110) — Loop-Block plus Speicherspitze von der ZIP-Größe auf einem Pi mit 8 GB, während der
Restorepfad in `settings.py` wenigstens über SQLite-APIs arbeitet.
**Vorschlags-Verweis:** f.1, f.2.

#### T8f-02 (M, gelesen) `POST /updates/apply` erlaubt parallelen Doppelstart: Check-then-Set mit vielen Awaits dazwischen
Der Doppelstart-Schutz (updates.py:1165–1170) liest `_update_status`, dann steht **vor** dem Zurückschreiben des
Status (1227–1232) die komplette Release-Discovery: zwei DB-Lese (773–775), ein GitHub-API-Aufruf mit
10-s-Timeout (785–790) und im Rückfall `git ls-remote` (30-s-Timeout). Zwei zeitgleiche POSTs — Doppelklick im
UI genügt — laufen beide durch diese Awaits, sehen beide `idle`, und starten **zwei** `_perform_update`-Tasks:
doppeltes `prepare` (zwei Update-Sicherungen, Markendatei überschrieben), doppeltes `git reset`, zwei pip-Läufe.
Der Kollector-Schwesterncode dokumentiert exakt die richtige Technik und ihren Grund — „Everything from here to
`self._running_backup = True` must stay await-free“ (github_backup.py:176–183) — und die Restore-Seite nimmt
eine `asyncio.Lock` (github_restore.py:750). Nur die Updates-Route macht es nicht.
**Vorschlags-Verweis:** f.3.

#### T8f-03 (M, gelesen) Downgrade: `_discover_target_release` installiert ein *älteres* Release, ohne die laufende Version zu vergleichen
Die Funktion wählt das zuerst passende Release aus der Liste (neueste zuerst) und achtet nur auf den Beta-Kanal
(updates.py:809–820) — einen Vergleich mit `PRINTLAB_VERSION` über `is_newer_version` gibt es nur in
**`check_for_updates`** (585), nicht im Apply-Pfad. Zwei reale Fehlbetriebsarten: (1) Wer ein Beta
(`0.2.2b4`) installiert hat und `include_beta_updates=false` zieht, bekommt beim Klick auf „Update anwenden“ das
darunterliegende Stable `0.2.2` — `git reset --hard` wirft also still den neueren Stand und die neuere API
weg; der Rollback-Guard wird es sogar schützen (er merkt sich beide Stände), aber der Nutzer hat ein Downgrade
ausgelöst mit Erfolgsmeldung. (2) Der `--force`-Tag-Fetch (918–930) erlaubt, dass ein umgezogener Tag auch ein
bewusst älteres Release an dieselbe Stelle setzt — ohne Versionsprüfung wird das eingespielt. Das ist die
Facette zum in T1 dokumentierten Signaturvertrauen hier: die Signatur sagt „vom legitimen Maintainer signiert“,
nicht „neuer als das, was läuft“.
**Vorschlags-Verweis:** f.3.

#### T8f-04 (M, gelesen) `_perform_update`: git, pip und npm komplett ohne Timeout, Status-Dict bleibt in „installing“
Alle Ausführungsschritte des Updaters laufen `create_subprocess_exec(...)` + `await process.communicate()`
**ohne** `asyncio.wait_for` (fetch 918–931, abort-Versuche 1005–1013, reset 1035–1045, pip 1069–1081,
npm 1108–1115 und 1118–1126). Hängt eine Seite — WLAN-Ausfall beim fetch, pip gegen einen nicht erreichbaren
Index, npm-Freeze während der OOM-Situation, die der Kommentar auf dem Pi selbst erwähnt (1088–1089) — bleibt
`_update_status` dauerhaft auf „installing“/„downloading“ (der `apply`-Guard blockt dann jeden neuen Versuch,
T8f-02-Doppel). Und der Nutzer hat außer dem Status keinen Abbruchweg. Auch der Wiederanlauf ist unsauber:
kein `finally`, das bei Ausnahme den Fortschritt zurücksetzt — nur der letzte `except Exception` (1146) schreibt
„Update failed unexpectedly“, und das verdeckt die konkrete Fehlerursache (T8f-11). Die Kontraste im eigenen
Code: `verify_tag` (update_signature.py:83, Timeout 30) und `_git_tag_releases` (521, Timeout 30) machen es
richtig; und `update_guard.confirm` mit `CONFIRM_AFTER_SECONDS=90` zählt Starts — ein pip, das 15 Minuten
hängt, löst im schlimmsten Fall genau den Rollback des **noch nicht** gewechselten Stands… nein, korrekt: der
Guard läuft nur bei Neustarts; solange der Prozess lebt, ist das Problem der ewige Status.
**Vorschlags-Verweis:** f.3.

#### T8f-05 (M, gelesen) Backup-PAT im Query-Parameter: das GitHub-PAT steht in Access-Logs und Proxy-Ketten
`POST /github-backup/test` nimmt `token: str = Query(...)` (github_backup.py:346–350). FastAPI erlaubt Query-Args
in POST-Routen; das Zugangsdaten-„test“ landet damit im Klartext in: uvicorn access logs (sofern angeschaltet),
`journalctl -u`-Zeilen bei Debugging, Reverse-Proxys und Browser-History der Settings-Seite. Die Config-Routen
machen es richtig — Token nur als JSON-Body (GitHubBackupConfigCreate), das Response nur als `has_token`
(146–170) — und die Backup-/Restore-Locks sind genauso sauber gebaut. Ein Einzelfall, aber genau der „Test“-Pfad
ist der, den man mit dem gerade erzeugten, breit berechtigten PAT aufruft.
**Vorschlags-Verweis:** f.4.

#### T8f-06 (M, gelesen) Backup-ZIPs werden direkt unter dem Endnamen geschrieben — ein Abbruch hinterlässt eine „gültige“ halbe Sicherung
`create_backup_zip` schreibt das ZIP auf `output_path / printlab-backup-<stamp>.zip` (settings.py:891–904, von
local_backup.py:202 aufgerufen). Kein `*.zip.tmp` + `rename`: Schlägt der Schreibvorgang mitten in einem
ENOSPC, Stromausfall oder dem MFA-Key-Abbruch (der früher im Pfad kommt, 875–888) oder beim Retention-Lauf
dazwischen, bleibt ein kurzes ZIP unter dem offiziellen Namen in `backups/`. Konsequenzen: (1) `list_backups`
und `resolve_backup_file` zählen es als Sicherung (local_backup.py:277–290, 256–268) und der Restore-Fail
kommt erst beim Einspielen als 400 (settings.py:1422–1423 „Invalid backup file“) — 03:00 nachts, das
Genau-was-`probe_backup_dir` verhindern will (#2544). (2) `_prune_backups` rechnet es in die
Retention-Quota hinein (local_backup.py:232–244) und löscht dann womöglich die letzte **gute** Sicherung.
(3) Die mtime-basierte Sortierung ordnet das Krüppel-ZIP als „neueste Sicherung“ ein, was `pi_health`-Familien-
Checks zusätzlich verwässert (T8f-09). Der Update-Guard zeigt mit `_copy_sqlite` + `verify_sqlite` +
`shutil.rmtree(backup_dir, ignore_errors)` bei Fehler (update_guard.py:130–151, 169–173), wie das Backup
selbst aussehen will: verifizieren, und beim Misserfolg die Überreste tilgen. Und `probe_backup_dir`
(backup_path.py:172–199) deckt Schreibrechte ab, aber nicht Voll-Raum während des Schreibens — ENOSPC wird nur
*meldbar* (119–127), das Krüppel-ZIP bleibt trotzdem liegen.
**Vorschlags-Verweis:** f.2.

#### T8f-07 (M, gelesen) `factory_reset.create_backup` kopiert DB + WAL + SHM roh bei laufender App — das Rettungs-ZIP ist ein rissiges Datei-Paar
`perform_reset` legt das Sicherungs-ZIP **bevor** Planer/Drucker gestoppt und die Engine zerstört wird an
(factory_reset.py:247 → 92–115 → stop/dispose erst 256–261). `create_backup` macht `archive.write(path)`
über `printlab.db`, `-wal`, `-shm` (98–102) als drei **unabhängige** Datei-Sna­pshots während die DB
weitergeschrieben wird: DB-Datei und WAL werden zu unterschiedlichen Millisekunden gelesen, ein Checkpoint
(`wal_checkpoint`, wie settings.py:781 und `create_backup_zip` es macht) oder die SQLite-Backup-API (wie
`update_guard._copy_sqlite`, update_guard.py:97–107) fehlt. Wird später aus diesem ZIP wiederhergestellt
(README.txt des Reset-Ordners beschreibt genau diesen Weg, 145–154), kann die DB-WAL-Kante eine halbe
Transaktion oder eine veraltete Einstellungs-Ebene hineinziehen — ausgerechnet in die Datei, die für
„nichts wird gelöscht“ gedacht ist. Der Modulpromissor (Docstring, 5–11) gilt deshalb nur für die
*verschobenen* Ordner wirklich sauber; für die DB im ZIP nicht. Die verschobenen Dateien dagegen sind
stark (Zweitanlauf mit `.neu`-Suffix, 141–144).
**Vorschlags-Verweis:** f.5.

#### T8f-08 (M, gelesen) Werkseinstellungen/Reset-Rückholung stoppen Planer und Drucker dauerhaft — die App bleibt bis zum Neustart halbtot
Sowohl `perform_reset` (factory_reset.py:256–257) als auch `restore` (227–228) rufen
`print_scheduler.stop()` und `printer_manager.disconnect_all()`, danach `engine.dispose()` und `init_db()`
(261–263 bzw. 232–234). **Keines** der beiden startet Planer, Drucker oder virtuellen Drucker wieder — und
auch die Systemroute meldet nichts Dergleichen; die Erfolgsmeldung sagt „Die Seite neu laden“ (239, 269).
Bis der Dienst von Hand neu gestartet wird (wozu die UI nicht zwingt), läuft die App ohne
Autostart der Warteschlange, ohne Verbindungen zu den Druckern, und jede in-flight-Logik, die einen
`async_session` braucht, arbeitet gegen eine frisch initialisierte, aber vom Rest der App nur teilweise
wahrgenommene neue DB. Der Voll-`restore_backup` in settings.py hat denselben Kontrast: er stoppt die
Dienste bewusst und sagt klippens „Please restart PrintLab“ (settings.py:1644) — aber auch dort wird
nicht erzwungen. Hier die schärfere Variante, weil Werkseinstellungen als Normalfall „weiter arbeiten“
vorprügelnde Nutzer erleben.
**Vorschlags-Verweis:** f.5 (Nachricht/Flag + systemd-Neustart statt In-place).

#### T8f-09 (M, gelesen) Fehlalarm „Es gibt noch keine Sicherung“: `pi_health` sieht die regulären lokalen Sicherungen nicht
`latest_backup` liest nur `update-backups/` im Datenordner plus `~/printlab-backups` und
`PRINTLAB_BACKUP_TARGET` (pi_health.py:22, 147–160, 218–224). Die regulären geplanten Sicherungen aus
`local_backup` liegen dagegen unter `base_dir / "backups"` (local_backup.py:36–37, `_default_backup_dir`)
oder in einem in Settings konfigurierten Ordner (109) — für `pi_health` unerreicht. Auf einer Install, die
täglich/geplante lokale Sicherungen schreibt, aber seit Wochen kein Update gezogen hat: Der Update-Backup-
Ordner ist älter als 14 Tage, `BACKUP_MAX_AGE_DAYS` schlägt an (195–198), und der
**Selbsttest** meldet unter „Sicherungen“ „Die letzte Sicherung ist alt“ bzw. bei leerem Ordner „Es gibt noch
keine Sicherung“ (selftest.py:86–90, 493–508), obwohl eine stündliche Sicherung läuft. Die zwei Gesundheits-
Flächen (pi-health-Karte und Selbsttest) vermitteln also ein falsch-negatives Bild gegen die eigentliche
Sicherungsfunktion der Tranche. Keine Auswirkung auf die Sicherung selbst — aber der „Betriebscheck“ ist
unzuverlässig (Fehlalarm), und wer ihm folgt, richtet eine zweite, redundante Sicherung ein.
**Vorschlags-Verweis:** f.6.

#### T8f-10 (M, gelesen) `get_system_info`: synchroner `rglob`-Walk über das Archiv und `cpu_percent(interval=0.1)` im Loop
`get_system_info` ruft `get_directory_size(archive_dir)` (system.py:490) — ein voller `rglob("*")`-Walk mit
`stat()` je Datei (64–73) **synchron** in der async-Route, pro Info-Abruf; und danach
`psutil.cpu_percent(interval=0.1)` (607), das die Loop 100 ms blockiert. Auf dem Pi mit den üblichen Ta­usenden
Archiv-/Thumbnail-Dateien sind das je Aufruf Sekunden Loop-Stall — und die Route liegt am Ende des UI-Reloads
(Systemseite öffnen = genau dann, wenn auch WebSocket-Subscribe und MQTT-Traffic reinlaufen). Der Code weiß
richtig, wie es geht: `get_storage_usage_cached` packt denselben Walk in `asyncio.to_thread` (system.py:414).
Inkonsistenz innerhalb einer Datei.
**Vorschlags-Verweis:** f.7.

#### T8f-11 (N, gelesen) Update-Fehlermeldungen geben Git-Internas an die Oberfläche
`_perform_update` setzt bei einem fetch-/reset-Fehler `"error": error_msg` = roher `stderr.decode()`
(updates.py:933–941, 1047–1055) — URLs, Hostpfade, Git-Tips im API-Status und damit in der UI. Auch
`run_factory_reset` fängt `OSError` mit `f"...: {exc}"` in das HTTP-500-Detail (system.py:725–727) — Pfad-In­
terna auf dem Pi. Muster ist bekannt (T5/T7 analoge Befunde), hier noch an zwei Stellen offen. Anders als bei
den Ausnahme-Logs ist der Update-Status-Dict (1148–1152) auch bewusst generisch („Update failed
unexpectedly“) — es ist nur der Pfad *davor*, der roh durchgeht.
**Vorschlags-Verweis:** f.3 (Status-Dict vereinheitlichen, Detail nur ins Log).

#### T8f-12 (N, gelesen) DB-Wartung ohne Ausführungs-Sperre; „database is locked“ läuft unbefangen auf einen rohen 500
`db_maintenance.run` setzt kein Modul-Lock: Zwei parallele `POST /system/database/maintenance` mit
`vacuum` laufen gleichzeitig — der zweite VACUUM scheitert unter Last mit SQLite-`OperationalError` (der
15-s-busy_timeout laut Kommentar in github_restore.py:913–917 reicht bei einer großen DB für VACUUM, das
komplett neu schreibt, nicht garantiert) und wird von der Route nicht auf die bekannte
`DatabaseMaintenanceError`-Klasse geparst (system.py:786–789) → nackter 500. Ebenso ist `quick_check` auf
einer Multi-GB-DB auf dem Pi ein Daueraufenthalt ohne Fortschrittsanzeige. Nicht blockierend für die Loop —
aiosqlite arbeitet im eigenen Thread —, aber der Betriebsfall „Komprimieren während der Druckplaner schreibt“
ist nicht gegossen (kein Hinweis in der Antwort, kein Wiederhole-Gate). Andererseits ist der AUTOCOMMIT-Trick
richtig und der Kommentar erklärt ihn (db_maintenance.py:83–86).
**Vorschlags-Verweis:** f.7.

#### T8f-13 (N, gelesen) Selbsttest liest vcgencmd-Subprozess direkt im Loop
`selftest.run` ruft `health = d.health(d.data_dir)` (selftest.py:595) — mit `pi_health.snapshot` verdrahtet
(api/routes/selftest.py:68) — als **synchronen** Aufruf in einer async-Funktion. `snapshot` macht für
`throttled()` einen `subprocess.run(["vcgencmd", ...], timeout=5)` (pi_health.py:91–106) plus mehrere
/proc-Stat-Reads: bis 5 s Loop-Block je Selbsttest-Lauf. Die Systemroute macht es an genau derselben Funktion
richtig (`await asyncio.to_thread(pi_health.snapshot, ...)`, system.py:633) — und der Selbsttest-Route fehlte
nur dieselbe Zeile. Die Selbsttest-Checks selbst sind sauber `finally`-gesichert und unabhängig
(`_safe`, 574–581).
**Vorschlags-Verweis:** f.6 (eine Zeile `to_thread`).

#### T8f-14 (N, gelesen) GitHub-Backup schreibt Zugangsdaten (MQTT-/HA-/Prometheus-Geheimnisse) in eine Git-Historie — Rotation löscht sie dort nicht bewegt
`_collect_settings` filtert nur `bambu_cloud_token` und `auth_secret_key` (github_backup.py:746), lässt also
`mqtt_password`, `ha_token`, `prometheus_token`, LDAP-Bind-Passwörter in jedes Backup-Repo. Das ist dokumentiert
(github_restore.py:77–81 nennt die Lage ausdrücklich) und der private-Repo-Zwang (221–260, route 188–110)
macht es keinem unbehelligtem Zugang zugänglich. Die Facette bleibt: Git rotiert nichts. Nach einer
Credential-Rotation bleibt der alte Wert in allen Historie-Commits liegen; Jede Lesung des (privaten) Repos —
z. B. eine gehackte Maschine, die nur-Lese-PTAT hat — liest die alte Rotation-Kaskade wieder aus. Es gibt
kein Werkzeug (Rewrite-Hinweis, `git filter-repo`-Doc-Zeile, „historie löschen“-Schalter), das diese
Tatsache an den Nutzer weiterreicht, obwohl der Modulkommentar sie kennt.
**Vorschlags-Verweis:** f.8.

#### T8f-15 (N, gelesen) Selbsttest-429-Sperre lässt zwei Läufe nacheinander durch
`run_selftest` checkt `if _lock.locked(): raise 429` und geht dann in `async with _lock` (api/routes/selftest.py:54–56).
Zwei gleichzeitige POSTs, die beide zwischen Locked-Check und Acquire landen, laufen beide durch: der zweite
warten auf den ersten und starten dann einen zweiten vollen Durchlauf mit zweiter Probemeldung und zweiter
Modellprobe. Kein Fehler-Derby, aber die beabsichtigte „Läuft bereits“-Meldung wird in diesem Fenster nicht
ausgegeben. Sauber wäre `lock.acquire(blocking=False)`.
**Vorschlags-Verweis:** f.6.

#### T8f-16 (N, gelesen) Git-Restore ohne Versionskompatibilitätsprüfung — `metadata.version` wird nur angezeigt
`preview` liest `backup_metadata.json` und zeigt `metadata_version` an (github_restore.py:594–595, 628), der
Restore aber prüft es niemals (`_read_categories` lädt nur die Kategorienpfade, 847–883). Der Vollbackup-Restore
in `settings.py` behandelt genau diese Stelle als Abbruchkriterium mit eigener Fehlerklasse
(`check_backup_schema_compatible`, settings.py:1441–1452) — die Git-Restore-Variante fehlt dieses Raster, und
ein Backup einer deutlich älteren/neueren PrintLab-Version schreibt still Zeilen in ein Schema, das sich
dazwischen geändert hat (unkompatible/fehlende Keys landen als Defaults, github_restore.py:1293–1325).
Herkunftsangabe ja, Erzwingung nein.
**Vorschlags-Verweis:** f.8.

#### T8f-17 (N, gelesen) Update-Guard-Funktionen und Selbsttest raten die Unit hartkodiert aus `$HOME`
`guard_in_unit` (update_guard.py:277), `ensure_systemd_guard` (383) und `_guard_state` (api/routes/selftest.py:30)
bauen überall `Path.home() / ".config" / "systemd" / "user" / "printlab.service"` als festen Unit-Pfad. Auf
einer Install mit anderem Unit-Namen (System-instanz, Template-Unit `printlab@1.service` — die
`backup_path.py:36–38` sogar in den cgroup-Kommentar aufnimmt) liefern alle drei `no_unit`/False; der
Selbsttest meldet SKIP (falsch beruhigend), `/updates/backups` meldet `can_restore=false` mit Hinweis
„Installer erneut ausführen“ (updates.py:1278–1281) — als Fehldiagnose. Es gibt im Paket den
INVOCATION_ID/cgroup-Pfad (backup_path.py:41–55), der die echte Unit benennt — er wird hier nur nicht benutzt.
**Vorschlags-Verweis:** f.8.

#### T8f-18 (I, gelesen) Update-Zustand (Status, Rate-Limit-Backoff) ist rein prozesslokal
`_update_status` (updates.py:32–37) und `_github_rate_limit_until` (45) leben nur im Speicher. Ein Neustart
(zum Beispiel genau der, den der Updater selbst anstößt) verliert beide: Der Backoff-Fenster (#1420) nach einem
Neustart weg, doppelte 403-Rate-Limit-Anfragen, Status „installing“ wird als „idle“ wieder angezeigt, obwohl
der git-stand vielleicht schon halb gewechselt ist. Der Update-Guard ist dafür die eigentliche Rüstung
(„Sicherung vor dem Wechsel“), aber die UI-Schicht weiß zwischen zwei Neustarts nichts von der laufenden
Operation (keine `update_pending.json`-Prüfung im GET /status, nur der Rollback-Marge in 1248). Hinweis-Grade,
weil der Guard die tatsächliche Sicherheit trägt.
**Vorschlags-Verweis:** f.3 (GET /status zusätzlich den Marker lesen).

#### T8f-19 (I, gelesen) Log-Health-Katalog: Match-Verhältnis und Reihenfolge sind stabil, aber `database-locked` schlägt nur bei ERROR-Meldungen an
`log_health` ist sorgfältig: Mindest-Level, Logger-Scope und `min_count`-Gating verhindern Fehlalarme (log_health.py:69–147,
172–181), Sanitisierung über `collect_sensitive_strings` läuft immer (233). Eine Lücke bleibt: Die Signatur
`database-locked` (139–146) matcht auf jede ERROR-Zeile mit „database is locked“ — aber viele
SQLite-Kontentionen landen (wie T7a-03/T7b-10 dokumentieren) als `logger.warning` oder als `except`-Schluck,
die in keinem Log-Eintrag einen Treffer erzeugen. Der Health-Scan ist also ein ununtertreibener Negativ-Beweis:
ein leerer Finding-Liste beweist keine abwesenheit von DB-Kontention (die `_LEVEL_RANK`-Spreizung 172–173
erlaubt kein „auch WARNING“, und der Katalog bietet keine zweite `min_level="WARNING"`-Variante). Hinweis, nicht
Fehlverhalten.
**Vorschlags-Verweis:** f.8 (Signatur zusätzlich mit WARNING/`min_count=5` anbieten — wie `mqtt-connection-flapping`).

### F. Was gut gelöst ist

- **Der Update-Guard ist die stärkste Stelle der ganzen Backups-/Restore-Fläche:** die DB-Sicherung über die
  SQLite-Backup-API und *verifiziert* mit `integrity_check` (update_guard.py:97–127), der Abbruch bereinigt den
  halben Backup-Ordner (169–173), die Retention löscht nach der neuen Sicherung (185), die Wiederherstellung
  nimmt den Jetzstand als Sicherheitskopie mit (260–264), Git-Rollback nur mit validiertem Commit-Hash
  (300–309), und `apply_restore` läuft in `ExecStartPre`, **bevor** die App die DB öffnet — die Reihenfolge
  „Guard vor der App“ ist der eigentliche Design-Wurf, und `TimeoutStartSec=900` im Unit-Eintrag (391–392)
  zeigt, dass die Reinstallationsdauer einkalkuliert ist.
- **Spiegel-Locking Backup ↔ Restore:** beide Seiten dokumentieren die await-freie Region oder die echte
  `asyncio.Lock` (github_backup.py:176–202, github_restore.py:744–759) und verhindern ein Interleaving von
  „restore schreibt dieselben Tabellen, die der Kollector liest.“
- **Private-Repo-Mehrfachabsicherung:** `_enforce_private_repo` mit SSRF-Guard vor der URL
  (route 82–110), und der Kollector prüft **vor jedem Push** erneut, dass das Ziel noch privat ist
  (github_backup.py:217–260) — ein Nutzer, der das Repo in GitHub-UI öffnet, wird das nächste geplante Backup
  nicht als Leak merken.
- **GitHub-Restore-Kategorien-Ordnung** (archives → spools → settings → kprofiles mit **einzelnen Commits**,
  github_restore.py:899–1006) mit ehrlicher Fehlerpfad-Buchhaltung: die Zwischenstände werden nach dem Commit
  registriert, damit der failure-Pfad (821–841) „was ist wirklich auf Disk“ nicht als „nichts“ meldet. Und der
  Kommentarblock am `_apply`-Beginn (899–927) erinnert daran, **warum** einzelne Commits unter SQLite-Pflicht
  sind (ein Writer, 15-s-busy_timeout).
- **Credential-/Auth-Zurückweisung im Settings-Restore:** `_plan_settings` als Einmal-Klassifikator für
  secrets (`_SECRET_KEY_HINTS`), Auth-Keys und das Companion-Toggle-Problem mit „exposure pair“-Ausnahme
  (github_restore.py:88–282): ein Restore kann `prometheus_enabled` nicht einschalten, wenn die Token nicht
  herstellbar sind. Die Preview zählt dieselben Refusals — „preview und restore können nicht auseinander­laufen“
  (208–210).
- **Restore-Tags-Schutz** `_guard_tag_overwrite` (github_restore.py:1406–1453): verhindert Tag-Doppeltvergabe und
  Tag-Löschung durch Override und sagt sie als Note an — genau die Sorte von stillschweigender Korruption, die
  bei `_find_spool`-`.first()`-Nichtdeterminismus entstünde.
- **Werkseinstellungen umkehrbar statt destruktiv:** Verschieben statt Löschen (Docstring 5–11), Auftrags­datei
  mit Regex-validiertem Zielnamen (129–135), zweite-Lauf-`.neu`-Suffix (141–144), und der Selbst-Abbruchfall
  `apply_pending` vor `init_db` — die Wiederherstellung wird vom System zum Start hin durchgeführt, nicht von
  der UI.
- **`probe_backup_dir`** (backup_path.py) ist genau die Diagnose, die die Tranche von einer Sicherungsfunktion
  erhofft: echte Schreibprobe, systemd/compose-Remedie als Snippet, Container-Ephemeral-Warnung über
  `st_dev`.
- **Loop-Watchdog** (loop_watchdog.py) mit faulthandler-Timer aus dem C-Thread deckt den Fall der Fälle (Loop tot,
  kein Log) — und stoppt sauber mit `cancel_dump_traceback_later` (67–77).
- **`local_backup`-`resolve_backup_file`/`delete_backup`** wehren Traversal bewusst ab mit Kommentar und
  Prefix-.zip-Gate (256–312).
- **Retention ist korrekt ohne off-by-one:** `_prune_backups` zählt nach dem neuen Zip und löscht
  `backups[retention:]` (local_backup.py:232–244) — die 5 letzten (inkl. der frischen) bleiben.

### G. Refactoring-Vorschläge

1. **f.1 — Entblocken der lokalen Sicherung:** `create_backup_zip` in `asyncio.to_thread` aufrufen, Restore-Route
   auf Streaming/tempfile umstellen (`await asyncio.to_thread(file_path.read...)` oder „FileResponse als
   Upload-Proxy“) statt `read_bytes()` (T8f-01, T8f-10). Der Code hat das Muster (`asyncio.to_thread(_scan_storage_usage)`,
   system.py:414), nur nicht an allen Stellen.
2. **f.2 — ZIPs atomar schreiben:** in `create_backup_zip` nach `<name>.zip.tmp` schreiben und beim Erfolg
   `Path.replace`; ein Fehlerpfad, der das Partial-ZIP löscht. Optional ein `verify_zip`-Aufruf
   (ZipFile-read-loop) als zweiter Fall wie `verify_sqlite` beim Update-Guard (T8f-06).
3. **f.3 — Updates-Route härten:** (a) Modul-`asyncio.Lock` (oder synchrones Flag direkt nach dem Eintritt, vor
   der Awaits) für `apply_update`; (b) Versionsvergleich `is_newer_version(target, PRINTLAB_VERSION)` im Apply-Pfad
   mit Bestätigungs-Pfad für bewusste Downgrades; (c) `wait_for`-Timeouts + Kill für fetch/reset/pip/npm und
   Status-Reset in `finally`; (d) Status-Dict: Fehlerdetail ins Log, UI nur Kategorien; (e) GET /status liest
   `update_pending.json` mit (T8f-02, T8f-03, T8f-04, T8f-11, T8f-18).
4. **f.4 — PAT aus dem Query-Parameter in den Body** (`POST /github-backup/test` via `GitHubBackupTestRequest`) oder
   in ein Token-Body-Feld wie `/config` (T8f-05).
5. **f.5 — Werkseinstellungen konsistenter:** `create_backup` über SQLite-Backup-API statt roher Kopie von
   `.db/-wal/-shm` (T8f-07); die Planer-/Drucker-Stop-Sequenzen über die Systemroute an einen
   expliziten „Dienst wird neu gestartet“-Pfad koppeln (oder Planer/Drucker-Manager nach `init_db` wieder
   starten) statt nur „Seite neu laden“ (T8f-08).
6. **f.6 — Gesundheitschecks vereinheitlichen:** `pi_health` sollte `backups/` (und den Settings-Pfad) in
   `BACKUP_FOLDERS`/extra_dirs aufnehmen (T8f-09); `selftest.run` den `pi_health.snapshot`-Aufruf in
   `to_thread` (T8f-13); Selbsttest-Sperre mit `acquire(blocking=False)` (T8f-15).
7. **f.7 — DB-Wartung:** Modul-Lock gegen Parallelläufe, `OperationalError` der VACUUM-/Check-Strecke als
   `DatabaseMaintenanceError` mit klarer Meldung (T8f-12); `get_system_info`-Storage-Teil in `to_thread`,
   `cpu_percent(interval=None)` mit Cache (T8f-10).
8. **f.8 — Kleiner Block:** Backup-Repo-Historie-Kosten dokumentieren/aufnehmen (Hinweis nach
   Credential-Rotation oder „Repo neu anfangen“-Doc-Zeile, T8f-14); `metadata.version` im
   Git-Restore als Check (`check_backup_schema_compatible`-Parallele, T8f-16); Unit-Suche über cgroup/
   INVOCATION_ID statt hartkodiertem Pfad (T8f-17); `database-locked`-Signatur als
   WARNING-Variante mit `min_count` (T8f-19).

### H. Offen (nicht gelesen)

- `services/git_providers/*` (GitHub/GitLab/Gitea/Forgejo-Backends): die tatsächlichen API-Aufrufe (Rate-Limit
  pro Anbieter, Token-Scope, `push_files`-Baumschreib-Transaktionen) sind nur über ihre Aufrufstellen
  verifiziert — eigene Tranche wert.
- `services/slicer_manager.py` + `slicer_cache.py` (nur die Aufrufstellen in system.py:875–914): der
  „OrcaSlicer-Engine herunterladen und installieren“-Weg ist ein eigener Download-und-Ausführen-Pfad
  (Vertrauensfrage analog der Update-Signatur, hier nicht vertieft).
- `services/crash_diagnostics.py`, `services/alert_channels.py`, `services/log_reader.py`,
  `services/remote_access.py`, `services/setup_status.py` (nur deren Aufrufstellen in system.py gelesen) —
  die Meldeweg- und Crash-Fläche.
- `werkzeuge/update_guard.py` (das ExecStartPre-CLI-Entry) — nur über sein aufgerufenes `guard()` gelesen.
- `core/database.py` (busy_timeout, WAL-Pragmas) nur über Zitate in Kommentaren (github_restore.py:913–917,
  settings.py:1549–1569) — die Unterlast-/Sperrverhalten-Prüfung des VACUUM (T8f-12) hängt an dieser Konstante.

## Teil G. Externe Systeme

### A. Abdeckung

| Datei | Zeilen | Stufe | Was gelesen wurde |
|---|---:|---|---|
| `services/outbound_webhooks.py` | 578 | **A** | vollständig (Guard, Persistenz, Zustellung, Dead-Letter, Fan-out) |
| `api/routes/webhooks_outbound.py` | 107 | **A** | vollständig |
| `services/farm_mesh_relay.py` | 181 | **A** | vollständig |
| `api/routes/farm_mesh_route.py` | 144 | **A** | vollständig |
| `services/orca_cloud.py` | 461 | **A** | vollständig (Device Grant, Poll-Automat, Refresh, External API) |
| `api/routes/orca_cloud.py` | 710 | **A** | vollständig (Schreibpfade: Storage-Brücke User/Settings, pair/poll/status/logout/profiles) |
| `services/ecommerce_bridge.py` | 224 | **A** | vollständig |
| `api/routes/ecommerce_bridge_route.py` | 143 | **A** | vollständig |
| `api/routes/connected_apps.py` | 406 | **A** | vollständig (Code-Fluss, Rate-Limit, PKCE, Admin-Verwaltung) |
| `services/homeassistant.py` | 472 | **A** | vollständig |
| `services/ha_sensor_manager.py` | 312 | **A** | vollständig |
| `services/ha_discovery.py` + `api/routes/ha_discovery_route.py` | 277+48 | **A** | vollständig |
| `services/location_ha_sensor_manager.py` | 217 | **A** | vollständig |
| `api/routes/ha_sensors.py` + `location_ha_sensors.py` | 240+325 | **A** | vollständig |
| `services/remote_access.py` | 390 | **A** | vollständig (Install/Checksum/Extract, Daemon, serve share, Autostart) |
| `api/routes/remote_access.py` | 136 | **A** | vollständig |
| `services/external_camera.py` | 1.386 | **A (Teile)** | Netz/SSRF-Schicht (37–209), In-Flight-Koaleszing (288–489), Einzelframe-Pfade (492–917), Streaming-Generatoren (920–1385) — die Stream-Generatoren waren in T6 ausdrücklich offen; ffmpeg-Aufrufe und Auflösungserkennung gelesen, Farbkorrektur/Puffer-Feinheiten nur quer |
| `services/spaghetti_detector.py` | 355 | **A** | vollständig (+ Aufrufer `layer_inspection.py` nur Stellen: `to_thread` 154/200/257) |
| `services/obico_detection.py` | 532 | **A** | vollständig |
| `services/obico_actions.py` + `obico_smoothing.py` + `api/routes/obico.py` | 94+106+106 | **A** | vollständig |
| `api/routes/metrics.py` | 441 | **A** | vollständig |
| `api/routes/discovery.py` | 197 | **A** | vollständig; `services/discovery.py` nur Struktur-Schnitt (Validierung `ip_network`, /22-Cap 456–482, SSDP-Bind 234–254) |
| `api/routes/_url_safety.py` | 141 | **A** | vollständig |
| `routes/smart_plugs.py` (Ausschnitte) | — | B | HA-Test/Entities-Aufrufstellen 412–475 (SSRF-Guard-Frage) |
| `services/lifespan_flow.py` (Ausschnitte) | — | B | geteilter HTTP-Client 46–72 (Orca-Client-Ownership-Frage) |

### B. High-Level-Überblick

- **Zwei ausgehende URL-Politiken** (`_url_safety.py:1–22`): „LAN-Dienst" (Spoolman, HA, Obico-ML, ntfy, Slicer —
  Loopback/RFC-1918 erlaubt, Metadaten/Multicast/Numerik verboten) und „öffentliches Internet" (OIDC). Ausgehende
  Webhooks haben ihre eigene, strengere Zwei-Stufen-Politik in `outbound_webhooks.py`; externe Kameras wieder eine
  eigene in `external_camera.py` (LAN + Loopback-Verbot). Diese Vielfalt ist die zentrale Angriffs- und Driftoberfläche
  der Tranche — ein Guard-Modul fehlt (Befund T8g-03).
- **Ausgehende Webhooks** sind der bestgebäute Teil: Encrypt-at-Rest via `secret_codec` (Z. 306), Zustellzeit-DNS-Prüfung
  mit dokumentierter Rest-TOCTOU (23–27), `follow_redirects=False` (529), Thread-Executor mit Semaphore-Backpressure
  (56–60), Dead-Letter nach 5 Streaks (445–448).
- **Home Assistant** existiert in *zwei* Richtungen: PrintLab liest Entitäten aus HA (zwei Poller, Cache, Edge-Trigger)
  und veröffentlicht Discovery-Schemas für MQTT. Beide Poller sind sorgfältig gebaut (Kalt-Cache-Trigger-Vermeidung,
  Stale-ID-Sweep, per-Pass-Commit). Die MQTT-Richtung erzeugt aber Schemas, die von keinem eigenen Broker-Pfad
  verdrahtet werden (`ha_discovery_route.py` baut Payloads, es gibt keinen Publisher in der Tranche).
- **Connected Apps (OAuth-Code-Fluss)** ist der sicherste Auth-Pfad der Tranche: Code 60 s, Single-Use via
  `DELETE … RETURNING`, PKCE S256, bcrypt mit Dummy-Hash-Gegenprobe, doppelseitiges Rate-Limit (Client+IP),
  Konsens-Grant-Register, API-Key-Verweigerung für den Consent (connected_apps.py:216–229).
- **„Phase 24/25"-Integrationen (E-Commerce, Farm-Mesh) sind Anzeige-Stubs**: Orders werden zu Dicts umgeformt und als
  HTTP-Antwort **zurückgegeben** statt persistiert/gequeued; Mesh-Knoten leben im Prozessgedächtnis. Wer die
  Endpunkte für funktionierende Integrationen hält, baut auf Features, die nichts tun (T8g-12, T8g-14, T8g-16).
- **Orca-Cloud** (RFC 8628 Device Grant) ist durchdacht mit einem echten Konsistenz-Kern: single-turn Refresh-Token mit
  ~60-s-Grace — Routen-Persistenz muss atomar sein, was `_persist_tokens` (310–336) leistet; Background-Caller dürfen
  Tokens bei Refresh-Fehlern nicht löschen, weil Revoke/Verlust ununterscheidbar sind (452–460). Token liegen
  unverschlüsselt in `users`/`settings` (T8g-04).
- **Obico**: Frames werden **lokal** erfasst (Kontrollierte Timeouts) und unter Einmal-Nonces dem externen ML-API
  via `/obico/cached-frame/{nonce}` (authentifiziert durch Nonce-Länge + Single-Use) übergeben — saubere Lösung für
  die 5-s-Read-Timeout-Realität der Obico-API. Verdict-Logik kennt `unknown`/`error` und erfindet kein „safe" (#2952).

### C. Kontroll- und Datenfluss

```
AUSGEHENDER WEBHOOK
Ereignis (print.completed aus archive._emit_lifecycle_hooks / wear-Alert / Testroute)
  └─ dispatch_event() (sync, Aufrufer-Kontext)
       ├─ _load_webhooks()  ← outbound_webhooks.json, sync-Read, threading.Lock (293–295)
       ├─ filter enabled ∧ _event_matches ("*" abonniert alles)   (571–572)
       └─ _executor.submit(deliver_webhook_sync, hook, event, data)   (574)
            (ThreadPoolExecutor, 4 Worker — Event-Loop blockiert nicht)
                 ├─ SSRF Stufe 1: is_safe_webhook_url   (481)
                 │    └─ IP-Literal + numerische Kodierungen + Metadaten-Hostnames
                 ├─ SSRF Stufe 2: _validate_resolved_host → getaddrinfo, JEDE
                 │    aufgelöste Adresse geprüft (Rebinding)   (487–497)
                 ├─ Backpressure _inflight-Semaphore(32), sonst Verwurf ohne Streak (499–503)
                 ├─ httpx.Client(timeout=4.0, follow_redirects=False), POST
                 │    Retry 3× (1 s, 4 s) nur bei 5xx/429/Netz; 4xx bricht (536–539)
                 ├─ X-PrintLab-Signature: HMAC-SHA256 über body, Secret decrypt via
                 │    secret_codec — Fehlschlag = Failed-Delivery, kein Unsigned-POST (551)
                 └─ _record_delivery_outcome: failure_streak → ab 5 Dead-Letter
                      (enabled=False, dead_lettered=True — kein Reaktivierungs-Endpunkt, T8g-06)

HA-SENSOR-VERTEILUNG (lesen aus HA → Cache/DB/Alarm)
Background-Task ha_sensor_manager._poll_loop (15 s)
  └─ poll_once(): async_session → alle PrinterHASensor
       ├─ Stale-Sweep: Cache-IDs ∉ DB → forget()   (148–149)
       ├─ _configure(): Settings ha_url/ha_token → Singleton konfigurieren (192–203)
       ├─ fetch_states(entity_ids): EIN httpx-Client, JE Entität ein GET,
       │    gather (426–459) → {entity_id: payload|None}
       └─ _apply (205–250):
            je Sensor → evaluate() (271–301: numeric/binary, unavailable-Abwehr)
            ├─ _readings[id] = reading              (Cache, sofort)
            ├─ last_state persistierbar gekürzt (persistable_state, 48–64)
            ├─ Kante nach alerting: war False ∧ jetzt True ∧ notify → alerts (229–230)
            │    (Kalt-Cache `None` feuert NICHT — kein Restart-Ping)
            ├─ ein commit je Pass (235)
            └─ je Alarm: notification_service.on_ha_sensor_alert (241–248)
                 (db.get(Printer) statt Lazy-Relationship, Kommentar 238–239)
       Verbraucher: readings-Route (Cache, kein HA-Traffic), blocked_printers()
       für die Warteschlangen-Sperre (105–121, EINE Query für die Flotte)
```

Parallelwelt `location_ha_sensor_manager`: identische Logik, wiederverwendet `evaluate/describe_state/
persistable_state` über ein explizites Structural-`Protocol` (ha_sensor_manager.py:253–261) — Import-Ebene
statt Kopie, 120 s Poll mit Settings-Floor 60 s.

### D. Funktionsaufbau (Kern)

| Funktion | Zweck | Rückgabe / Nebenwirkung |
|---|---|---|
| `is_safe_webhook_url` / `_validate_resolved_host` (outbound:142/191) | Registrierzeit- ohne DNS / Zustellzeit-mit-DNS SSRF-Prüfung | `(safe, reason)` bzw. Verbotsgrund |
| `deliver_webhook_sync` (outbound:462) | Ein Webhook synchron senden (Worker-Thread) | bool; schreibt Streak/Dead-Letter (416–459) |
| `register_webhook` / `delete_webhook` (281/336) | JSON-Persistenz, Geheimnis verschlüsselt | hook / bool; Max 200 Hooks |
| `dispatch_event` (565) | Fan-out an passende Hooks | Anzahl aktiver Abonnenten |
| `register_peer_node` / `get_mesh_aggregated_overview` (farm_mesh_relay:42/123) | Mesh-Registrierung / Aggregation (NUR Prozess-Dict) | Record bzw. Overview; Overview **ohne** `_public_view` (T8g-01) |
| `record_node_heartbeat` / `route_job_across_mesh` (96/142) | Herzschlag / „Routing"-Empfehlung (nichts wird versendet) | Status-Dicts; Auto-Register-Zweig tot vom Routen-Guard |
| `OrcaCloudService.request_device_code/poll_token/refresh` (orca_cloud:220/254/296) | RFC 8628-Kette | Status/Antworten; Refresh ändert `self`, persistiert NICHT |
| `_persist_tokens` / `_persist_rotated_tokens` (routes:308/352) | atomare Paar-Persistenz (User-Zeile ∨ Settings-Keys) | commit; Clear der Pending-Phase |
| `_build_authenticated_service` (431) | JIT-Refresh + Client-Close-Hygiene (BaseException-Zweig 497–507) | Service; 401/502 gemappt |
| `verify_*` (ecommerce_bridge:56–82) | Shopify/WooCommerce-HMAC (Base64), SAP Bearer | compare_digest gegen `_config` (nur Prozess) |
| OAuth-`authorize`/`exchange_code` (connected_apps:258/321) | Code-Ausgabe / -Einlösung | 60-s-Single-Use-Code → Identity+Permissions |
| `HomeAssistantService.fetch_states` (ha:426) | N-Entitäten über EINEN Client | `{entity_id: payload|None}` |
| `HASensorManager.poll_once/_apply` (manager:135/205) | Poll-Pass → Cache + Commit + Edge-Alarme | — |
| `evaluate` / `persistable_state` (271/48) | Alarm-Regel / Zustandskürzung | SensorReading; von Location-Manager geteilt |
| `install/_extract` (remote_access:191/224) | Tailscale laden (SHA-256 gegen pkgs.tailscale.com) und nur die zwei Binaries entpacken | Version; synchrones Tar-Handling |
| `status/autostart` (130/370) | Zustandsabfrage (mit Self-Heal, T8g-13) / Neustart-Wiederaufbau | Info-Dicts, schreibt Config |
| `_sanitize_camera_url`/`_get_checked` (ext_cam:94/166) | URL-Fabrik + Weiterleitungs-Vetrierung (T6-06-Fix) | gereinigte URL; `CameraRedirectError` |
| `capture_frame` (ext_cam:352) | Koaleszing je `(url,type,snapshot)`-Key | JPEG-Bytes oder None; Leader/Follower-Logik |
| `_capture_rtsp_frame`/`_stream_rtsp` (661/1102) | ffmpeg mit Protokoll-Whitelist, rtsps via TLS-Proxy | Bytes/Generator; Prozess-Cleanup in `finally` |
| `stash_frame/pop_frame`/`cached_frame`-Route (obico:68/77/87) | Frame unter Einmal-Nonce dem ML-API servieren | Nonce / JPEG-Response |
| `ObicoDetectionService._check_printer` (317) | Capture → ML-Call → EWM → Klassifikation → Action-once | — ; setzt `_errors`/`_last_class` |
| `format_labels`/`get_metrics` (metrics:31/54) | Prometheus-Text-Aufbau (Token via compare_digest, 66–82) | Response; Label-Escaping fehlt (T8g-02) |

### E. Befunde

Schweregrade: **H** hoch, **M** mittel, **N** niedrig, **I** Hinweis. Alle **gelesen**.

##### T8g-01 (M, gelesen) Farm-Mesh-Overview leakt Knoten-Tokens im Klartext — der dafür gebaute `_public_view`-Schutz wird umgangen
`farm_mesh_relay.py:137`: `{... "remote_nodes": list(_mesh_nodes.values()), ...}` gibt die **rohen** Records inklusive
`auth_token` zurück — derselbe Dienst definiert drei Zeilen früher explizit `_public_view` (35–39), das Token nie über
Leseschnittstellen hinausreicht, und `list_peer_nodes` nutzt es konsequent (77). Die Route `/mesh/overview` hängt nur
hinter `PRINTERS_READ` (`farm_mesh_route.py:125–130`), also hinter dem Recht „Druckerlisten ansehen" — jedes
Inventory-/Kiosk-API-Key-Set sowie jeder normale UI-Benutzer liest damit die Bearer-Tokens fremder Standorte, mit denen
sich deren Heartbeats fälschen lassen (`farm_mesh_route.py:100–122`). Der Leak geht auch an `local_node`
(136: `LOCAL_NODE` — harmlos, ohne Token).
**Vorschlags-Verweis:** g.1.

##### T8g-02 (M, gelesen) Prometheus-Label-Injection: `format_labels` maskiert nichts — Druckername kann Scrape brechen oder Werte einschleusen
`metrics.py:31–36` baut `k="v"` ohne Maskierung von `\`, `"` und ohne Zeilenumbrüche zu kodieren. `printer_name`,
`serial`, `model` (`:120–125`, `:137–141`, `:209–213` usw.) sind frei benennbare Modelleigenschaften. Ein Printername
mit `"` bricht jeden Scrape (Defekt bei Prometheus' Text-Parser), ein Name mit `\n` erzeugt eine **neue** Metrikzeile —
z. B. `a"\nprintlab_injected_total 999\n# …` erscheint als eigenständiges Sample. Die Werte selbst
(`temp:.1f`, `state_to_numeric`) sind sauber typisiert; nur die Labels sind Angriffs- und Bruchstelle. Kardinalität ist
hingegen gezähmt: alles per-Printer-gebunden, `result`-Label aus einem beschränkten Status-Vokabular (364–368).
**Vorschlags-Verweis:** g.2.

##### T8g-03 (M, gelesen) Der gemeinsame LAN-URL-Guard lässt Oktal-/Kurzform-IPv4 als „symbolische Hostnames" durch — genau die Klasse, die two Guards daneben schließen
`_url_safety.py:126–132`: `NUMERIC_IP_RE` kennt nur dezimale/hexadezimale Ganzformen; `0251.0376.0251.0376`
(oct-codierte 169.254.169.254) oder `0177.0000.0000.0001` fällt in `ip_address` auf `ValueError` → Kommentarzeile 132
„symbolic hostname — out of scope by design" → **akzeptiert**. libc-Resolver (httpx→anyio `getaddrinfo`) dekodieren
diese Schreibweisen nach `inet_aton`-Regeln — der Guard sieht den wahren Cloud-Metadaten-Zielort nicht. Die Schwester-
Guards schließen genau das: `external_camera.py:57–66` läuft bewusst zuerst durch `socket.inet_aton` (Kommentar
49–55: „a list of spellings only ever catches whichever one someone thought to write down"), und
`outbound_webhooks.py:183–184` verwirft numerische Hostnamen ohne Buchstaben pauschal als „nicht eindeutig dekodierbar".
Betroffen sind alle LAN-URL-Einstellungen und Body-Testpfade: Spoolman, Home Assistant (`homeassistant.py:191–224`),
Obico-ML (`obico_detection.py:476–481`), ntfy/Bark/Gotify, Slicer-Sidecars.
**Vorschlags-Verweis:** g.3.

##### T8g-04 (M, gelesen) Cloud-Tokens im Klartext: Orca-Access/-Refresh (90 Tage!) und Obico-ML-Token in `users`/`settings` — obwohl `secret_codec` im Code existiert
`orca_cloud`-Routen persistieren `access_token`, `refresh_token`, `device_code` unverschlüsselt in die User-Zeile
(`routes/orca_cloud.py:320–335`) bzw. Settings-Keys (337–349, `_SETTINGS_KEYS` 134–143). Obico lagert `ml_token` als
Klartext-Settings-Key (`obico_detection.py:208–209`). Der Refresh-Token ist **90-Tage-Kredit** (Docstring
services/orca_cloud.py:17–20) — DB-Lesezugriff (LFI/Backup-Exfil/T3-Familie) genügt für Vollzugriff auf das Orca-Konto
und 24-h-Access-Refresh dauerhaft. Andere ausgehende Integrationen tun es richtig: `outbound_webhooks.py:303–306`
speichert via `encrypt_secret` mit transparenter Legacy-Lesung — das Muster existiert im Repo, wird hier aber nicht
angewandt (Facette zur T1-14-Klasse, dort „Kurzlebige Token im Klartext"; hier Langzeit + neues System, deshalb
eigener Befund).
**Vorschlags-Verweis:** g.4.

##### T8g-05 (M, gelesen) E-Commerce-Brücke hält Geheimnisse nur im Prozessspeicher — PUT-Config wird nicht persistiert, Neustart schaltet unbemerkt ab
`update_bridge_config` schreibt das Modul-Dict `_config` (`ecommerce_bridge.py:42–53`) und sonst nichts — keine
Datei, kein Settings-Key. `PUT /integrations/ecommerce/config` (`ecommerce_bridge_route.py:70–77`) antwortet Erfolg;
nach einem Neustart sind UI-gesetzte Shopify-/WooCommerce-/SAP-Secrets weg, während `enabled: True` und
`auto_queue_incoming_orders: True` (22–27) aus den Defaults wiederkommen. Für den Betreiber ein stiller
Konfigurationsverlust mit Fehlerbild „plötzlich 401 am Shop" — ohne jeden Hinweis, dass die Secrets nie
dauerhaft waren. (Signaturprüfung/compare_digest selbst: gut, `ecommerce_bridge.py:56–82`.)
**Vorschlags-Verweis:** g.5.

##### T8g-06 (N, gelesen) Dead-Lettered Webhook ist nur Lösen+Neuanlegen — kein PATCH/Reaktivierungs-Endpunkt, obwohl der Docstring einen verspricht
`outbound_webhooks.py:66–68` formuliert: „Der Betreiber sieht das in der Webhook-Verwaltung und **kann den Hook
reaktivieren**". `api/routes/webhooks_outbound.py` kennt aber nur GET / POST / DELETE / GET events / POST test —
weder PATCH auf `enabled`, noch Reset von `failure_streak` oder `dead_lettered`. Reaktivieren heißt: Hook löschen,
neu anlegen — und das wiederregenerierte, in keiner Antwort rekonstruierbare Geheimnis (maskiert,
`webhooks_outbound.py:66–67`) neu am Empfänger eintragen. Der API-Seite fehlt die Hälfte der Dead-Letter-Erklärung.
**Vorschlags-Verweis:** g.6.

##### T8g-07 (M, gelesen) Obico erfasst Drucker **seriell** mit 20 s + 30 s Timeout im Pass — ein träger Drucker verzögert die Überwachung aller anderen
`_poll_once` (`obico_detection.py:257–271`) bearbeitet die Druckerkarte in einer Schleife mit `await` pro Drucker;
je Drucker hängen drin: Snapshot bis `SNAPSHOT_CAPTURE_TIMEOUT = 20` (Z. 36) plus ML-Aufruf bis
`DETECTION_TIMEOUT = 30` (Z. 35). Bei n verbundenen Druckern dauert ein Pass im Worstcase n×50 s — erst danach
greift `await asyncio.sleep(interval)` (243–244). Fünf Drucker hinter einer langsamen Kamera bedeuten: Drucker 4–5
wird alle ~4 Minuten statt alle 10 Sekunden geprüft, und das Erkennungsfenster (EWM-Span 12, Warmup 30 Frames,
obico_smoothing.py:17–21) verlangsamt im gleichen Schlepptau. Der HA-Sensor-Poller daneben zeigt das bessere Muster:
`fetch_states` parallelisiert über `asyncio.gather` (homeassistant.py:443–457).
**Vorschlags-Verweis:** g.7.

##### T8g-08 (N, gelesen) Obico-Frame-Cache im RAM nur TTL-beschränkt — keine Größen-/Anzahlcap
`_frame_cache` (`obico_detection.py:43–65`) prünt nach 30 s (FRAME_CACHE_TTL), sonst keinerlei Begrenzung: Bei
Poll-Intervall ≥ 5 s, ~3 Frames pro Drucker im Fenster, bis 20 MB je Snapshot (externer Kamera-Cap,
external_camera.py:159) und vielen Kammern sind das theoretisch hunderte MB im Prozess-Heap — auf dem Pi-5-Gerät mit
8 GB relevant. Ein globaler Byte-Budget-Merge (älteste zuerst verwerfen, statt nur TTL) würde reichen.
**Vorschlags-Verweis:** g.8.

##### T8g-09 (N, gelesen) HA-Sensor-Zuordnung: Create ohne `IntegrityError`-Rückstop — die Schwester-Route dokumentiert ebendiesen Fix
`ha_sensors.py:142–153`: Duplikatprüfung als `select`-dann-insert ohne Absicherung gegen den parallelen Create —
wenn Druckergrenze Unique-Index auf `(printer_id, entity_id)` existiert (die Location-Route verlässt sich kommentiert
auf genau diesen Backstop: `location_ha_sensors.py:219–223` „the unique index is the backstop, and its loser should
read like the pre-check"), klingt der Verlierer als IntegrityError-500 statt als die freundliche 400. Der gleiche
Muster-Befund auf PATCH-Ebene ist dort zusätzlich gerahmt (`:294–301`); der Drucker-Zweig hat beides nicht.
**Vorschlags-Verweis:** g.9.

##### T8g-10 (N, gelesen) Farm-Mesh: Herzschlag verfaltet niemals — `last_heartbeat` geschrieben, aber nie gelesen; Auto-Register-Zweig ist Leichenteil
`record_node_heartbeat` setzt `status="ONLINE"` bei jedem Meldung (`farm_mesh_relay.py:109–113`) und
`get_mesh_aggregated_overview` zählt jeden jemals gemeldeten Knoten als online (128, `mesh_health` 131). Der
`last_heartbeat`-Zeitstempel (61, 109) wird nirgends gegen ein Timeout ausgewertet — tote Standorte bleiben mit
`ONLINE` in der Cluster-Übersicht. Daneben: der Auto-Registrierungs-Zweig (104–106) ist vom Routen-Guard aus
unerreichbar (`farm_mesh_route.py:111–116` verlangt, genau das zu verhindern, bereits registriert) — nur tote Codezeile
mit irritierendem Kommentar „Sonst könnte jeder beliebige Standorte anlegen".
**Vorschlags-Verweis:** g.10.

##### T8g-11 (N, gelesen) rtsps-Kamera: TLS-Proxy-Pfad rekonstruiert userinfo aus percent-dekodierten Feldern — der Fall, den `_sanitize_camera_url` eigens verhindert
`external_camera.py:133–139` trägt Credentials bewusst **roh** über das netloc („re-emitting those would corrupt any
password containing an @ or a :"). Die rtsps-Zweige tun genau das dann doch: `urlparse(safe_url)` liefert
`parsed.username`/`parsed.password` percent-dekodiert, und `f"rtsp://{userinfo}127.0.0.1:…"` (701–706, gleich
1143–1154) baut daraus neue URLs — ein Passwort mit `@` oder `:` wird im Proxy-Pfad korrupt, genau die korrupten
Fälle, die die Sanitierung bewusst durchlässt. Nur rtsps-Kameras mit Sonderzeichen im Passwort betroffen.
**Vorschlags-Verweis:** g.11.

##### T8g-12 (N, gelesen) `list_usb_cameras` blockiert den Event-Loop: sync `subprocess.run` (2× je Gerät, timeout 5 s) und `/dev`-Glob
`external_camera.py:212–272`: `subprocess.run(v4l2-ctl …, timeout=5)` zweimal je `/dev/videoN`-Node plus `Path("/dev")
.glob` — die Funktion ist rein sync und wird aus async Routen gerufen. Mit einem USB-Hub-Detektor-Einzelbild
(10 Geräte-Nodes) sind das bis zu 100 s an blockierender Event-Loop-Zeit in einer Anfrage — in derselben Schleife
laufen MQTT-Verbindungen und Live-Streams. Der `except (subprocess.TimeoutExpired, Exception)` (258) ist nebenbei
redundant gefasst (Exception schließt TimeoutExpired schon ein); der Block gehört in `to_thread` wie der
`_transcode_to_jpeg`-Pfad (846) und der Layer-Inspector.
**Vorschlags-Verweis:** g.12.

##### T8g-13 (N, gelesen) Fernzugriff: `stop_daemon` blockierendes `wait()` und sync Tar-Entpacken im Event-Loop; GET `/remote-access` hat Selbst-Heal-Nebenwirkung
Drei Facetten: (1) `stop_daemon` ist sync und wartet bis 5 s auf das Beenden (`remote_access.py:276–279`) — gerufen
aus async `disable()` (Z. 365) blockiert es den Loop bis zur Timeout-Dauer. (2) `_extract` parst/Packt bis 120 MB
Archivbytes synchron (224–243), gerufen aus async `install()` nach dem streamenden Download (218–220) — Sekunden
Blockierzeit. (3) `status()` (130–185) „heilt" in der GET-Anfrage selbst: bei nicht mehr laufendem `serve` ruft es
`share(target_port)` + Zusatz-Mapping nach 8080 (177–182) — eine Statusabfrage mit Netzwerk-Änderung (auch in
`autostart` 373–387 nachgerechnet), was bei Fehlern in der Diagnose optisch als „Statusanfrage hat Freigabe
angewandt" unlesbar ist.
**Vorschlags-Verweis:** g.13.

##### T8g-14 (N, gelesen) `/remote-access/disable` ohne den Anmeldung-Guard der anderen Änderungs-Endpunkte
`routes/remote_access.py:129–135`: `RequirePermissionIfAuthEnabled(SETTINGS_UPDATE)` — `_require_auth` (21–23), das
`/setup`, `/share`, `/https`, `/slicer` verlangt (47, 66, 88, 112), fehlt hier. Mit ausgeschalteter Anmeldung kann
jeder LAN-Teilnehmer den Tailscale-Dämon beenden und die Freigaben zurücksetzen. Bei ausgeschalteter Anmeldung gibt
es ohnehin keine Grenze, aber die Route bricht die eigene Konvention und audit_log-Verhalten bleibt gleich
(`remote_access_disable`), was den Befund schwer erklärbar macht.
**Vorschlags-Verweis:** g.14.

##### T8g-15 (N, gelesen) Obico-Aktion `_turn_off_linked_plugs` nutzt privaten Manager-Helper — Schichtbruch wie T7c-09
`obico_actions.py:58`: `await smart_plug_manager._get_plugs_for_printer(printer_id, db)` — Unterstrich-Privat
des Smart-Plug-Managers aus fremdem Dienst. Zusammen mit `spaghetti_detector` als reine CV-Bibliothek mit
`layer_inspection`-Import (dort korrekt in `to_thread` gekapselt, 154/257) ist der Service-Haufen sauber; nur
diese eine Stelle greift unter die Decke.
**Vorschlags-Verweis:** g.15.

##### T8g-16 (I, gelesen) Farm-Mesh ist eine Simulation mit hart kodierten Werten (Familie T7d-02)
`farm_mesh_relay.py:17–24`: fixer Lokalknoten „PrintLab Hauptwerkstatt / München HQ / http://localhost:8000"; neue
Peers bekommen `latency_ms: 15.0` fabriziert (63), Herzschläge defaulten `4` Drucker / `12 ms` (98–100);
`route_job_across_mesh` routet nichts, sondern textet eine Empfehlung (142–180) — `target_api_url` wandert in die
Antwort, wird aber von keinem Pfad angefragt (kein SSRF-Potential, nur eine leere Vokabel). Die Endpunkte sind
reale (rechtegesichert, Heartbeat mit Token-Verify — besser als erwartet), das Feature dahinter existiert nicht.
**Vorschlags-Verweis:** g.16.

##### T8g-17 (I, gelesen) E-Commerce „Aufträge an Warteschlange weiterleiten" ist ein Echo-Stub (Familie T7d-02)
`process_shopify_order`/`process_woocommerce_order`/`process_sap_erp_order` (ecommerce_bridge.py:85–202) bauen
ein Dict; die Routen geben das Dict als HTTP-Antwort zurück (`ecommerce_bridge_route.py:96, 115, 128`). Kein
Eintrag in einer Warteschlangentabelle, keine Persistenz, keine Fulfillment-Abgleich-Route in die Gegenrichtung
(`format_fulfillment_payload` wird nur von `/fulfillment/preview` vorgeführt, 131–142 — nie versendet). Ein
eingerichteter Shop „funktioniert" signaturgeprüft — und druckt nichts.
**Vorschlags-Verweis:** g.16.

##### T8g-18 (I, gelesen) Kamera-DNS-Rebinding bewusst offengelassen — dokumentiert, aber im Guard-Set ungleiche Strenge
`external_camera.py:67–78`: Hostnames werden absichtlich nicht aufgelöst („aiohttp and ffmpeg each resolve
independently … a check here decides nothing"), ffmpeg löst den Host dann selbst auf — gegen die Regeln von
`outbound_webhooks` (Zustellzeit-DNS-Prüfung) und `_url_safety` (dokumentierter Verzicht) fehlt hier die
Zustellzeit-Prüfung ganz. Auf der Pi-Heim-Topologie vertretbar und ehrlich kommentiert (Restrisiko wie T7b-14),
aber die drei ausgehenden URL-Guards sind nun in drei Strenge-Stufen.
**Vorschlags-Verweis:** g.3 (gleiches Zielmodul wie T8g-03).

##### T8g-19 (I, gelesen) `ha_discovery.safe_id` maskiert nur Leerzeichen — MQTT-Topic-Sonderzeichen (`+`, `#`, `/`) ungefiltert
`ha_discovery.py:20, 39`: `str(printer_id or "default").replace(" ", "_").lower()`. Die Routen übergeben heute nur
numerische IDs (`ha_discovery_route.py:38`), die Topics sind also aktuell unkritisch; aber der Helfer trägt sein
Versprechen („safe") nicht für String-IDs, die künftige Aufrufer ohne den int-Zwang übergeben können — ein
`printer_id` mit `#`/`+` injiziert Wildcards bzw. Topic-Ebenen in `homeassistant/<component>/printlab_<id>/…`
(235). Die Drucker-**Namen** landen nur in JSON-Payload-Feldern (Z. 50 usw.) — kein Topic-Injection-Vektor.
**Vorschlags-Verweis:** g.17.

##### T8g-20 (I, gelesen) Discovery: `start`-`duration` unbeschränkt, `/scan`-Subnetts beliebig, Merge-Kommentar widerspricht Code
`routes/discovery.py:90–101`: `duration: float = 10.0` ohne `ge`/`le`-Begrenzung — `1e9` hält SSDP-Sockets
dauerhaft offen (Dienste koppeln am Endwert der UI, ein Tippfehler ist ein Dauerzustand). `:145–161`: `subnet`
landet validiert (`ip_network`, `services/discovery.py:456`) und /22-gekappt (461) — aber ohne Beschränkung auf das
lokale Netz: `DISCOVERY_SCAN`-Träger können beliebige CIDRs (auch über den Router hinaus geroutete RFC-1918 oder
Public-Netze pro Host) scannen. Daneben Drift: Kommentar „may override if same IP" (125) gegen Code
`if p.ip_address not in printers` (126–128) — Subnet-Treffer verdrängen SSDP-Treffer nie, im Gegenteil zum Text.
**Vorschlags-Verweis:** g.18.

##### T8g-21 (I, gelesen) Prometheus: `TYPE counter`-Semantik bricht bei Log-Löschungen („Counter-Reset-Spikes")
`metrics.py:387–401`: `printlab_filament_used_grams` und `print_time_seconds` sind DB-Aggregate (`coalesce(sum(…),0)`)
mit deklariertem `TYPE counter` — löscht ein Nutzer Print-Log-Einträge (print_log-Route hat eigene DELETE-Rechte,
T7a-Kontext), sinkt die Zahl; Prometheus liest den Rückgang als Counter-Reset und produziert positive Spikes in
`increase()`/`rate()`. Korrekter wäre `TYPE gauge` (oder eine `total`-Tabelle mit Monotonie-Garantie).
**Vorschlags-Verweis:** g.19.

### F. Was gut gelöst ist

- **Ausgehende Webhooks (v2.0.2/v2.0.55-Härtung hält an allen Stellen):** Zwei-Stufen-SSRF mit Zustellzeit-DNS-Prüfung
  und dokumentierter Rest-TOCTOU (outbound_webhooks.py:16–27), `follow_redirects=False` (529), 4xx-von-5xx-
  getrenntes Backoff mit Dead-Letter statt Endloswarnung (445–448), Semaphore-Backpressure ohne Streak-Zuordnung
  (499–503), Secret verschlüsselt persistiert mit transparenter Legacy-Lesung (303–306, 355–366), Signatur-Feilschung
  verweigert statt Unsigned-POST (551–555), Backpressure-Verwurf zählt nicht als Empfängerfehler (502).
- **Connected Apps trifft die klassischen OAuth-Fehlstellen alle:** Single-Use-Code über `DELETE … RETURNING` *
  bevor* geprüft wird (connected_apps.py:361–378), PKCE-S256-only mit `hmac.compare_digest`, bcrypt-Gegenprobe mit
  Dummy-Hash gegen Timing-Unterschiede (80–85, 355), einheitliche `invalid_client`/`invalid_grant`-Antworten
  (330–332), doppelte Rate-Limits (Client ∧ IP, 337–342), API-Keys vom Consent bewusst ausgeschlossen (216–229)
  und Integritäts-Rückstop über `IntegrityError` (292–306).
- **HA-Sensor-Vermittlung ist vorsichtig konstruiert:** Kalt-Cache löst keinen Alarm aus und wird für genau dieses
  Trainingsverhalten begründet (ha_sensor_manager.py:225–230, location:188–193); Ausfall = „keine Meinung" statt
  „Alarm klar" (13–15, evaluate 277–285); `persistable_state` verhindert, dass ein Sensor einen ganzen
  Alarm-Schienen-Kadaver von Updates umbringt (48–64); Stale-ID-Sweep gegen Backup-Wiederherstellung (143–149);
  `evaluate/describe_state` über ein erkennbares `Protocol` statt Kopie geteilt (253–261).
- **Orca-Cloud-Konsistenz:** Atomare Paar-Persistenz im selben `update()` wie die Pending-Clear (routes:308–336),
  JIT-Refresh mit 5-Minuten-Lee-Weise **vor** Gebrauch (80, 475–496), Refresh-Race als bewertete Entscheidung
  dokumentiert statt ungekennzeichnet (441–460), Client-Close inkl. `BaseException`/CancelledError-Debatte
  (497–507), naive/UTC-Fallstricke in Kommentaren niedergeschrieben (215–226).
- **Externe Kamera nach T6-Fixes:** Weiterleitungen werden **auf jeden** Hop gleich streng geprüft (`_get_checked`,
  166–186), Einzelframes 20-MB-Cap (159, 827–830), ffmpeg-Protokoll-Whitelist samt Transporten (29–34, 717–730),
  USB-Gerätepfad aus validiertem Integer neu gebaut (492–519), Credentials-Neigung in Logs über
  `redact_url_credentials` vor dem Trunkieren (339–349), Coalescing-Rahmen nach #2705/#2707 mit Follower-Eigentümern
  (352–434), nicht-JPEG-Snapshots außerhalb des Loops transkodiert (846) und Debug-Metadaten statt Bytes in Logs.
- **Obico-Nonce-Übergabe:** lokales Capture unter kontrolliertem Timeout, Übergabe an die Get-only-ML-API über
  Einmal-Nonces (obico_detection.py:39–87, routes:87–105) — der einzige Pfad der Tranche, der ein
  fremd-System-Design (5-s-Read-Timeout) durch eine saubere Eigenkonstruktion entschärft statt herumzuzitieren.
- **Metriken:** Token-Prüfung konstantzeitig (metrics.py:81), Deaktiviert-Zustand 404 statt leerer Antwort (69–70),
  Kardinalität an Druckerzahl gebunden.
- **Fernzugriff:** Download nur von pkgs.tailscale.com mit SHA-256-Prüfung gegen die dortige Summe (198–219),
  Archiv-Extraktion auf zwei Binaries gefiltert ohne Pfad aus dem Archiv (224–243), `create_subprocess_exec`
  ohne Shell mit reduzierter Umgebung (51, 94–99), Endpunkte hinter Anmeldung + Audit-Log (routes).

### G. Refactoring-Vorschläge

1. **Farm-Mesh-Overview auf `_public_view` stellen** (`farm_mesh_relay.py:136–137`) — der Helfer existiert, es fehlt
   nur der Aufruf; `local_node` analog ohne Token-Mitführung (T8g-01).
2. **Label-Escaping in `format_labels`** (metrics.py:31–36): `\` → `\\`, `"` → `\"`, Newlines → `\n` je
   Prometheus-Text-Format — drei Zeilen, schließt T8g-02 für alle gegenwärtigen und künftigen Labels.
3. **Ein Guard-Modul für die drei URL-Politiken:** die Oktal-/Kurzform-Ablehnung aus `outbound_webhooks.py:97–98,
   183–184` und die `inet_aton`-Erstlogik aus `external_camera.py:57–66` in `assert_safe_lan_service_url` heben
   (`_url_safety.py:126–132` erweitern um „numerischer Hostname ohne Buchstaben = unzulässig"), damit HA-/Obico-/
   Spoolman-URLs dieselbe Klasse schließen wie Kameras und Webhooks (T8g-03, T8g-18).
4. **`secret_codec` auf Cloud-/Settings-Tokens anwenden:** Orca `token`/`refresh_token` (und idealerweise
   `device_code` in `_persist_pending_device`) via `encrypt_secret` mit Bestands-Lesung wie in
   `outbound_webhooks.py:303–306, 355–366`; Obico `ml_token` im selben Zug (T8g-04). Backup-/DB-Exfiltration verliert
   damit die 90-Tage-Refresh-Kreditkarte.
5. **E-Commerce-Konfig persistieren:** `_config`-Schreibpfade in die Settings-Tabelle (wie `orca_cloud_*`-Keys) oder
   eine `ecommerce_bridge.json` mit atomarem Write, Env-Vars als Default statt als Quelle der Wahrheit; die Maskierung
   (`get_bridge_config`, 33–39) bleibt unverändert (T8g-05).
6. **Dead-Letter-Verwaltung abschließen:** `PATCH /webhooks/outbound/{id}` mit `enabled`/`description`-Feldern + Reset
   von `failure_streak`/`dead_lettered` bei Reaktivierung; Docstring-Zusage erfüllen (T8g-06). Der Store-API fehlt
   sonst keine Funktion — `register_webhook`-Seite ist dort schon vollständig.
7. **Obico-Drucker parallel prüfen:** `_poll_once` über `asyncio.gather` (Drucker-Grenze über Semaphore 2–3, damit die
   Kamera-Einzelleser-Pflicht erhalten bleibt) oder Pass-Aufrufe je Drucker als eigenständigen Task; dadurch bleibt
   die 10-s-Aufnahme je Drucker unabhängig von n (T8g-07). Im selben Zug Byte-Cap für `_frame_cache` (T8g-08).
8. **`IntegrityError`-Rückstop in `ha_sensors.py` nachziehen** — mit dem Kommentar von `location_ha_sensors.py:218–223`
   wörtlich auf Drucker-Seite übernehmen (T8g-09).
9. **Mesh-Herzschrift-Behandlung:** ein Staleness-Zeitschwellwert in `get_mesh_aggregated_overview` (`last_heartbeat`
   älter als 2×Herzschlagsintervall → „STALE"), Auto-Register-Zweig aus `record_node_heartbeat` entfernen (durch den
   Routen-Guard bewusst unerreichbar, farm_mesh_relay.py:104–106, Kommentar 105–109 auflösen) (T8g-10, T8g-16).
10. **rtsps-Proxy-URL aus dem roh übernommenen userinfo bauen** statt aus `urlparse`-Felder: `parsed = urlparse`
    durch `urllib.parse.unquote`-freien Zugriff an `safe_url.netloc` vor `@`-Split ersetzen, in beiden Stellen
    (701–706, 1143–1154) gemeinsam in einen lokalen Helfer ziehen (T8g-11).
11. **`list_usb_cameras` per `to_thread` rufen** und `except`-Klausel kürzen (T8g-12).
12. **Fernzugriff-Entblocken:** `stop_daemon` als async (`await asyncio.to_thread(process.wait, …)` oder
    `process.wait_for`) aufrufen, `_extract`/Tar-Parse in `to_thread`; `status()`-Selbst-Heal in eine explizite
    `ensure_serving()`-Routine ziehen, die nur von `autostart`/`share` aufgerufen wird (T8g-13).
13. **`/remote-access/disable` an den `_require_auth`-Konvention anschließen** (T8g-14).
14. **`_get_plugs_for_printer` als öffentlichen Helfer anbieten** (oder eine schmale `get_plugs_for_printer`-Fassade)
    — `obico_actions.py:58` auf den öffentlichen Namen umstellen (T8g-15).
15. **Stub-Integrationen kennzeichnen:** Farm-Mesh-/E-Commerce-Routen mit `X-PrintLab-Feature: preview`-artigem
    Marker oder Docstring „Anzeigen-Funktion, keine Ausführung" — bis eine echte Warteschlangen-/Mesh-Pflege
    angebunden wird (dann T8g-17/16 obsolet). Alternativ: Endpunkte bis zum echten Feature entfernen und UI-
    Anzeige auf „geplant" schalten.
16. **Discovery-Route begrenzen:** `duration: float = Query(10.0, ge=1, le=300)` in `start_discovery`; für `/scan`
    eine Lokalitäts-Prüfung (Subnetts ∩ `get_network_interfaces`) oder zumindest ein Konfig-Flag; den
    Merge-Kommentar (125) dem Code anpassen (T8g-20).
17. **`ha_discovery.safe_id` auf eine Topic-Ebene-Whitelist** (`[a-z0-9_-]` restlich entfernen) — heute nur
    zukunftsfest machend, da die Route eine Int-ID übergibt (T8g-19).
18. **`filament_used_grams`/`print_time_seconds` auf `TYPE gauge`** oder eine monotone Hilfsgröße — T8g-21.

### H. Offen (nicht gelesen)

- `services/discovery.py` im Detail (SSDT-Response-Parsing `_handle_response`, Alternative-Modus; UDP-Payload-Grenzen,
  Response-Größencaps) — nur Struktur-Schnitt gelesen; mDNS gibt es als eigenes Modul nicht gesichtet.
- `services/camera.py` auf der gemeinsamen Seite (TLS-Proxy `create_tls_proxy`, `capture_camera_frame_bytes`,
  `live_frame_for_capture`) — nur die Schnittstellen der externen-Kamera-Fragen gelesen, nicht die
  Implementierungsinvarianten.
- `api/routes/camera.py`-Verdrahtung externaler Streams (Registrierung `on_process`/`on_frame`, `/camera/stop`,
  Janitor) — die Callback-Verträge aus `external_camera.py:920–1010` nur einseitig verifiziert.
- `services/smart_plug_manager.py` (nur die `_get_plugs_for_printer`-Aufrufstelle) und die `SmartPlug`-HA-Felder.
- `models/user.py` / `models/settings.py` — ob `users.orca_cloud_*`-Spalten bei Backup-Exporten verschlüsselt oder
  exkludiert sind (betrifft die T8g-04-Umsetzung).
- Obico-Action „pause_and_off"-Nachfolgepfad: `printer_manager.pause_print`/MQTT-Sendepfad aus `client.pause_print()`
  nur indirekt (T2-umfeld).
- `api/routes/updates.py`/`system.py`-Nachbarschaften, ob noch mehr „Phase 24/25"-Stub-Integrationen (Customer
  Portal, MakerWorld-Routen) dieselbe Stubs-Struktur tragen (T8g-16/17-Familie über den Tranchenrand hinaus).

## Teil H. Energie-Steuerung und Support

### A. Abdeckung

| Datei | Zeilen | Funktionen | Stufe | Was gelesen wurde |
|---|---:|---:|---|---|
| `api/routes/smart_plugs.py` | 899 | 28 | **A** | vollständig (Routen, `_main_plug_rank`, Scan-Endpoints, `trigger_associated_scripts`, `check_power_alerts`) |
| `services/smart_plug_manager.py` | 761 | 31 | **A** | vollständig (Scheduler, Snapshot-Loop, alle Auto-Off-Zweige, Resume, Mark-Helper) |
| `services/mqtt_smart_plug.py` | 531 | 18 | **A** | vollständig (Connect/Callbacks, `_on_message`, Subscribe/Unsubscribe, `subscribe_plug_to_mqtt`) |
| `services/rest_smart_plug.py` | 317 | 10 | **A** | vollständig (URL-Guard-Delegation, `_send_request`, Status/Energy, `test_connection`) |
| `services/tasmota.py` | 240 | 10 | **A** | vollständig (`_validate_ip`, `_build_url`, alle Kommandos) |
| `services/energy_plug.py` | 104 | 4 | **A** | vollständig (Kandidaten-Ranking, `select_energy_reading`) |
| `services/plug_energy_history.py` | 119 | 3 | **A** | vollständig (`_counter_at`, `derive_today_yesterday`, `fill_derived_energy`) |
| `services/mqtt_relay.py` | 788 | 31 | **A** | vollständig (Connect/Callback-Handling, `_publish`, Status-/Event-Methoden; Publish-only — keine Topic-Filterung nötig) |
| `api/routes/support.py` | 1.517 | 33 | **A** | vollständig (Debug-Logging, Log-View, Sammel-Infos, Settings-Maskierung, `_get_log_content`, ZIP-Bau) |
| Umfeld (gezielt, Stufe A/B) | | | A/B | `api/routes/_url_safety.py` (140, vollständig — SSRF-Policy-Grundlage), `schemas/smart_plug.py` (284, vollständig), `models/smart_plug.py` + `models/smart_plug_energy_snapshot.py` (vollständig), `services/log_reader.py:1–237` (`sanitize_log_content`, `collect_sensitive_strings`), `services/discovery.py:595–714` (Tasmota-Scanner), `api/routes/bug_report.py:79` (Aufrufer), Permission-Lage (`core/permissions.py:90–94`, `core/auth.py:100,145`) |

Nicht gelesen (Abschnitt H): `services/homeassistant.py` im Ganzen (nur URL-Validierungs-Greps),
`services/ha_discovery.py`, `archives.py`-Energie-Aggregation (nur Greps 1451–1503), `log_health.py`,
`network_utils.py`, `core/tasks.py`, `utils/paho_teardown.py`.

**Subprocess/Shell:** In den neun Kern-Dateien existiert **kein** Subprocess- und kein Schaltvorgang mit
externen Hilfsprogrammen oder sudo — alle Einschalt-/Ausschaltwege sind HTTP (Tasmota/REST/HA) bzw.
MQTT-Abo-Only. Der einzige Prozesskontakt ist lesend in `support.py:_collect_process_info` (psutil,
Kinder werden auf den Exe-Namen reduziert, 377–387). Kein Shell-Injection-Risiko in dieser Tranche.

**Rate-Limit:** Es gibt für `POST /{plug_id}/control` keinen Rate-Limiter oder Dedup (T8h-08).

### B. High-Level-Überblick

- **Vier Plug-Typen über ein Modell:** `SmartPlug` (tasmota/homeassistant/mqtt/rest, `models/smart_plug.py:19`).
  Schaltvorgänge laufen über drei Dienste (`tasmota.py`, `rest_smart_plug.py`, `homeassistant.py`), die der
  Manager bzw. die Route per `plug_type` auswählt (`smart_plug_manager.py:34–45`, `smart_plugs.py:611–625`).
  MQTT-Plugs sind bewusst **monitor-only**: PrintLab abonniert, published nichts, `/control` lehnt sie ab
  (`smart_plugs.py:641–647`) — es ist also eine Abo-Strecke (`mqtt_smart_plug.py`), keine Treiber-Schaltstrecke.
- **Automatik:** `SmartPlugManager` hält pro Plug at-most-one Off-Task (`_pending_off`), markiert `auto_off_pending`
  in der DB (Neustart-Überleben, `_mark_auto_off_pending`, 630–645) und resümiert beim Start
  (`resume_pending_auto_offs`, 686–757). Schützende Guards: kein Ausschaltvorgang bei aktivem Druck (#1890,
  443–456, 570–584), `controls_printer_power` gate das Drucker-Offline-Mark (#2629), HA-Script-Entities werden
  nie „abgeschaltet“ (298–300 u.ö.).
- **Energie-Historie zweischichtig:** stündlicher Snapshot des Lebenszykluszählers je Plug
  (`smart_plug_manager.py:101–176`, lokal ausgerichteter Stunden-Tick) plus Synthese von Today/Yesterday aus
  Snapshots an **lokalen** Mitnächten mit Zähler-Reset-Abwehr (`plug_energy_history.py:56–98`). Die
  Plug-Auswahl für die Per-Print-Energie ist gerankt statt gefiltert (`energy_plug.py:61–75`).
- **MQTT-Relay:** Publish-only, qos=1, `retain` nur für Status/Zustands-Topics, Throttle 1/s je Drucker für Telemetrie
  (`mqtt_relay.py:27, 245–302`), Online/Offline-LWT-artige Status-Messages (212–218). Broker-Anmeldedaten kommen aus
  den Settings, werden nicht geloggt, aber in Klartext-Settings-Tabelle geführt.
- **Support:** Debug-Logging-Flag in Settings-Tabelle (persistiert + beim Start re-appliziert, 1507–1517),
  Log-View mit Filtern, Support-Bundle in-memory-ZIP mit Einstellungs-Maskierung (976–1014), strukturierter
  push_status-Redaktion (1342–1404) und Log-Auszug abgedeckt über rotierte Dateien (1269–1318). Bundle erfordert
  aktiviertes Debug-Logging (1437–1442) — ein guter Gate gegen unbemerkte Sammelabrufe.

### C. Kontroll- und Datenfluss

```
Schaltvorgang (REST-Plug, Pfad manuell + Automatik):

UI/Routing  POST /smart-plugs/{id}/control {action}
              │  Permission.SMART_PLUGS_CONTROL (smart_plugs.py:633)
              │  mqtt-Plugs → 400 monitor-only (641–647)
              ▼
        _get_service_for_plug (Rest → rest_smart_plug_service, 623–624)
              ▼
        RESTSmartPlugService.turn_on/turn_off (rest_smart_plug.py:129–161)
              │  _validate_url → assert_safe_lan_service_url (_url_safety.py:78–140)
              │    loopback/RFC-1918 bewusst erlaubt; Metadaten/Multicast/numerisch blockiert
              │  httpx.AsyncClient (timeout 10 s, follow_redirects=False Default)  ← kein Redirect-Bypass
              ▼
        Geräte-HTTP (LAN) ── Antwort → raise_for_status → bool
              ▼
        Route: plug.last_state/last_checked ← DB-Commit (smart_plugs.py:665–675)
              │  "OFF" + controls_printer_power → printer_manager.mark_printer_offline (670–673)
              │  main-plug → trigger_associated_scripts (677–682, HA-Scripts per turn_on)
              ▼
        mqtt_relay.on_smart_plug_state → Publish qos=1 (684–704, swallow)

Automatikpfade (dieselbe Schaltstrecke):
  print-start   → smart_plug_manager.on_print_start → turn_on oder cancels pending off (231–266)
  print-Ende    → on_print_complete (nur status=="completed") → _schedule_off_per_mode (268–324)
                   ├─ "time":       _delayed_off      Task in _pending_off, DB auto_off_pending=True
                   └─ "temperature": _temp_based_off   10-s-Polling, max 1 h, Print-Guard
  Queue-Job / Trocknung / Scheduler (60-s-Loop, _check_schedules 178–222) / Resume (686–757)
  → am Ende jeweils service.turn_off → _mark_auto_off_executed → mark_printer_offline

Energie-Historie (Schreibpfad):
  _snapshot_loop (lokal-stündlich) → _capture_energy_snapshots
    └─ je enabled Plug (mqtt übersprungen): get_energy → lifetime_kwh
         → SmartPlugEnergySnapshot-Zeile (plug_id, recorded_at naive UTC)  ← insert-only (T8h-04)
Lesepfad: get_plug_status → fill_derived_energy → derive_today_yesterday
    └─ lokal-Mitternachts-Snapshots ziehen (2 Queries, plug_id+time-Index) → today/yesterday

Support-Bundle:
  GET /support/bundle (Permission.SETTINGS_READ)
    │  Debug-Logging muss an sein (1437–1442)          ← Gate, kein Download-Token, Direct-Stream
    │  collect_sensitive_strings (printers/user/email)
    ▼
  _collect_support_info (794–1266)
    ├─ asyncio.to_thread(_collect_process_info)        ← GC-Census-RSS-Limit 2 GiB
    ├─ DB-Counts, Printer-Status (ohne Namen/IP/Serien), reachability-Gather
    ├─ Settings-Passthrough mit sensitive_keys-Maskierung → "[REDACTED]"
    ├─ Auth/Library/Queue/…-Counts, Integrationen (Spoolman/MQTT anonymisiert)
    └─ diagnostics-Snapshot (fail-soft, ~15 s Wallclock-Cap)
  ZIP in io.BytesIO (1451):
    ├─ support-info.json
    ├─ push-status/printer-N.json (strukturierte Redaktion, Werte-Sanitizer, net.info.ip → 0.0.0.0)
    └─ await asyncio.to_thread(_get_log_content, ...)  ← 10 MB über rotierte Files, off-Loop
  → StreamingResponse (1489–1504)
```

### D. Funktionsaufbau (Kern)

| Funktion | Zweck | Nebenwirkung / Bemerkung |
|---|---|---|
| `SmartPlugManager.get_service_for_plug` (34) | Treiber-Diskrimination inkl. HA-Rekonfiguration | HA-Config-Fehler → warning, alter Service bleibt (63–64) |
| `_schedule_loop` / `_check_schedules` (90–222) | Minuten-Loop, String-`%H:%M`-Vergleich | Schaltvorgänge sequenziell im Loop; `_last_schedule_check`-Dedup |
| `_snapshot_loop` / `_capture_energy_snapshots` (101–176) | Stunden-Snapshot des `total`-Zählers | naiver UTC-Timestamp; Commit nur bei `captured` |
| `on_print_start/complete` (231–306) | Plug-Follow des Druck-Zyklus | `on_print_start` canceled pending-off **vor** `auto_on`-Gate (#1890, 247) |
| `_schedule_delayed_off` / `_delayed_off` (393–489) | Zeit-Auto-Off | PlugInfo-Objekt mit eingefrorenen Credentials (T8h-15) |
| `_schedule_temp_based_off` / `_temp_based_off` (491–628) | Düsen-Tempel-Cooldown | 10-s-Polling, max 3600 s; INFO je Tick |
| `resume_pending_auto_offs` (686–757) | Neustart-Resume | 2-h-Verfall, Print-Guard, Sofort-Off bei time-Mode |
| `RESTSmartPlugService._send_request` (88–127) | alle HTTP-Rufe | URL-Guard + `raise_for_status`; `follow_redirects` explizit False (Default) |
| `_extract_json_path` / `get_energy` (71–276) | JSON-Pfad-Extraktion mit Multipliern | URL-Dedupe (250–251); heute/total getrennt (#2539) |
| `TasmotaService._validate_ip` (28–54) | IP-Guard absichtlich strenger als LAN-Guard | Hostnamen abgewiesen; nur IP-Destinationen |
| `MQTTSmartPlugService` (42–492) | Abo-Verwaltung je {topic → (plug_id, dtype)} | `threading.Lock` um alle Dicts; paho netzthread + `to_thread`-Connect |
| `subscribe_plug_to_mqtt` (495–527) | Legacy-/Per-Type-Topic-Resolution | 3 Aufrufpfade (create/update/startup) in einem Helper (#1010) |
| `MQTTRelayService._connect` / `configure` (43–154) | Broker-Verbindung, Reconnect bei Settings-Change | `cert_reqs=CERT_NONE` + `tls_insecure_set(True)` (T8h-03) |
| `MQTTRelayService.on_*` (245–784) | Event-Methoden, Topic `{prefix}/…` | Throttle nur für Status-Telemetrie |
| `plug_energy_history.derive_today_yesterday` (56–98) | Today/Yesterday-Synthese | lokale Mitnächte, negative Deltas → None |
| `fill_derived_energy` (101–119) | nur Füllen, nie Überschreiben | Tasmota unangetastet |
| `support._collect_support_info` (794) | Bundle-Sammelpfad | Settings-Maskierung 976–1014, `tskey-`-Value-Netz 1004 |
| `support._get_log_content` (1269) | Log-Extrakt über `.log.1..N` | Chronologisch, last-10MB, `to_thread` |
| `support.generate_support_bundle` (1428) | ZIP-Erzeugung | in-memory, kein Persistieren, Direct-Stream |
| `support._redact_raw_push_status` (1342) | push_status-Schlüssel-/IP-Redaktion | `_RAW_DATA_DROP_KEYS` 1326–1339 |

### E. Befunde

Schweregrade: **H** hoch, **M** mittel, **N** niedrig, **I** Hinweis.

---

##### T8h-01 (M, gelesen) Plug-Zugangsdaten landen unmaskiert (URLs mit Query-Keys, Header-Tokens) im Log; Bundle-Sanitizer deckt die Formen nicht ab
Rückmeldungen und Logpfade der Plug-Dienste nennen nutzergesteuerte URL-/Headerdaten im Klartext:
- `RESTSmartPlugService._send_request` loggt URL + Ausnahme in Warnungen (`rest_smart_plug.py:117–126`),
  `turn_on/turn_off` loggen die **volle Methode+URL** bei Erfolg auf INFO (`rest_smart_plug.py:140, 157`).
  REST-Plug-Endpoints sind per Schema freie Strings (`schemas/smart_plug.py:48–66`) und der übliche
  Shelly/openHAB-Stil steckt Auth in den Query (`…/rpc?auth=…`) oder in `rest_headers` (Bearer).
- `rest_headers` wird bei Parsefeler **roh** geloggt — inklusive enthaltenem Token (`rest_smart_plug.py:68`).
- Die Bundle-Maskierung hilft hier nicht: `sanitize_log_content` redacted nur Credentials in der
  `user:pass@host`-Form (`log_reader.py:172–176`), nicht Query-Parameter, und
  `collect_sensitive_strings` kennt nur Drucker/Benutzer/Cloud-E-Mail (`log_reader.py:204–235`) —
  keine Plug-URLs, keine Header-JSONs, keine Plug-IPs.
Damit gelangen Plug-Zugangsmittel in die lokale Logdatei und von dort unmaskiert in Bug-Report-Logauszüge
(`bug_report.py:79`) und Support-Bundle. Der Debug-Logging-Gate des Bundles (1437–1442) drosselt nur den
Zeitpunkt, nicht den Inhalt.
**Vorschlags-Verweis:** h.1 — Plug-spezifische Werte in `collect_sensitive_strings` aufnehmen (URL-Hosts,
`rest_headers`-Header-Werte, Tasmota-User/Pass), plus Query-Crendential-Muster (`(?:auth|apikey|token|password)=[^&\s]+`).

##### T8h-02 (M, gelesen) `SmartPlugResponse` gibt `password`, `username` und `rest_headers` an jeden Smart-Plugs-Read-Berechtigten zurück
`SmartPlugResponse(SmartPlugBase)` erbt die Felder unverändert (`schemas/smart_plug.py:194–204` ←
`SmartPlugBase:13–14, 53`), und `list_smart_plugs`/`get_smart_plug` serialisieren das ORM-Objekt direkt
(`smart_plugs.py:50–57, 479–490`) — jeder Nutzer mit `SMART_PLUGS_READ` sieht
Tasmota-Treppenhauspasswort und REST-Auth-Header im API-Klartext. `SmartPlugUpdate` nimmt die Felder
gleichfalls ungeschützt (`schemas/smart_plug.py:179–180`). Der Write-Pfad (Klartext-DB, `models/smart_plug.py:115–116`)
ist denselben Muster wie T7d-04; die Read-Exposition ist der neue Teil.
**Vorschlags-Verweis:** h.2 — Secret-Only-Write-Schema: Response ohne `password`/`rest_headers` (oder
`rest_headers` nur maskiert), Update-Felder mit „unset = unverändert“-Semantik.

##### T8h-03 (M, gelesen) MQTT-Broker-Verbindungen fahren TLS ohne Zertifikatsprüfung
Beide paho-Clients setzen bei `mqtt_use_tls` `tls_set(cert_reqs=ssl.CERT_NONE)` + `tls_insecure_set(True)`
(`mqtt_smart_plug.py:148–150`, `mqtt_relay.py:125–127`). Damit ist die Verbindung chiffriert, aber nicht
authentisiert: Broker-Passwörter (inkl. `mqtt_password` aus den Settings) gehen an jeden, der am Pfad
MITM-en kann, und Push-Telemetrie/Plug-Zustände sind fälschbar. Ein Kommentar nennt self-signed „for
testing“, aber der Schalter ist die dokumentierte Produkt-TLS-Option.
**Vorschlags-Verweis:** h.3 — CA-File-/`CERT_REQUIRED`-Default, „insecure“ nur hinter explizitem
Opt-in-Setting (analog `verify=False`-Dokumentationsmuster aus `support.py:657`).

##### T8h-04 (M, gelesen) Energie-Snapshot-Tabelle ohne Retention: insert-only, wächst monoton
Einzige Schreibstelle ist `_capture_energy_snapshots` (`smart_plug_manager.py:165–176`, INSERT); weder hier
noch in `plug_energy_history.py` gibt es einen Aufräumlauf oder Aggregat-Ausbau. 24 Zeilen je Plug/Tag ≈
8.8 k Zeilen/Plug/Jahr (Pi-5-SD-Karte, SQLite); gelöschte Plugs kaskadieren zwar (`models/smart_plug_energy_snapshot.py:20`),
die lebenden Plugs aber wachsen ungebremst — die Queries sind indiziert (`__table_args__`), die
Mitternachts-Suchfenster klein, die Laufzeit bleibt also solide: der Befund ist Datenaufbewahrung/Größe,
nicht Latenz. Das Schema kennt keinen „daily rollup“.
**Vorschlags-Verweis:** h.4 — Retention-Lauf im Snapshot-Loop (z. B. Stundensnapshots > 180 Tage prunen,
Tagesverlauf kann je Plug eh aus den Monats-Mitnächten hergeleitet werden).

##### T8h-05 (M, gelesen) Scheduler kann Switch-Minuten überspringen — String-Gleichheit ohne Fenster
`_schedule_loop` schläft pauschal 60 s (`smart_plug_manager.py:99`), `_check_schedules` vergleicht
`datetime.now().strftime("%H:%M")` hart mit `schedule_on_time`/`schedule_off_time` (183, 198, 209). Wenn
der Body länger als der Rest der Minute läuft (sequenzielle HTTP-Aufrufe je Plug, 10-s-Timeouts in
`rest_smart_plug.py:21`/`tasmota.py:18` bei ausgefallenen Plugs; DB-Lock), wandert die nächste Prüfung über
die Zielminute hinaus und die Schaltung findet **gar nicht** mehr statt — `_last_schedule_check` dedupliziert
Reruns, kann aber verpasste Minuten nicht nachholen. Bei mehreren Plugs mit Toten-Netzwerken ist das
realistisch.
**Vorschlags-Verweis:** h.5 — „letzter geprüfter Zeitpunkt“-Speicherung (oder Minutenfenster ±2), sodass
verpasste Minuten beim nächsten Tick kompensiert werden.

##### T8h-06 (M, gelesen) Log-Datei synchron im Event-Loop: komplette 5-MB-Lesung im Bug-Report- und Log-View-Pfad
- `_get_recent_sanitized_logs` liest die **gesamte** Logdatei per `log_file.read_text()` in den Speicher
  (`support.py:1419`) und wird von `bug_report.py:79` aus einem Route-Handler gerufen — 5 MB (Cap laut
  Kommentar an 1275) plus UTF-8-Decode plus Splitlines direkt im Loop.
- `get_logs` ruft `read_log_entries`, das mit `f.readlines()` die Datei vollständig einliest und dann
  rückwärts parsiert (`log_reader.py:85–93`) — `limit` begrenzt die Rückgabe, nicht die Lesezeit, bei
  Search/Level-Filter kann die gesamte Datei durchmustert werden.
- `clear_logs` schreibt die Datei synchron (`support.py:203–204`) — trivial, aber im selben Stil.
Das Support-Bundle macht es richtig (`asyncio.to_thread(_get_log_content)`, 1494) — die beiden übrigen
Stellen nicht; auf dem Pi blockieren sie das gleiche Loop, in dem MQTT-Callbacks laufen, Sekunden lang.
**Vorschlags-Verweis:** h.6 — die drei Lesepfade über `to_thread` bzw. `seek`+Tail-Lesung umstellen
(das `_get_log_content`-Seek-Muster existiert schon, 1306–1310).

##### T8h-07 (N, gelesen) Fehlgeschlagener Auto-Off lässt `auto_off_pending` dauerhaft gesetzt; kein Retry
`_delayed_off`: nach `asyncio.sleep` läuft der Off-Aufruf; bei `success=False` (Gerät nicht erreichbar, z. B.
Plug offline in der 5-min-Fenster) fällt die Funktion durch das `finally` (486–489) — der In-Memory-Eintrag
ist weg, aber `_mark_auto_off_executed` wurde nie aufgerufen, das DB-Flag `auto_off_pending=True` bleibt
stehen. `_cancel_pending_off` (672–679) räumt es bei einem neuen Print-Start auch nicht auf: der Guard
`if plug_id in self._pending_off` (674) greift nicht, weil der Task schon beendet ist. Das Flag verschwindet
erst beim nächsten Neustart (Resume), der dann im time-Mode **sofort ausschaltet** (743–747) — eine
Stunden-alte Intention wird beim Bot-Start ausgeführt. `is_print_active`-Guard schützt einen laufenden Druck,
der Phasen-Rest (Stecker stundenlang „pending“, surprise-off beim Restart) bleibt.
**Vorschlags-Verweis:** h.7 — im `finally`/Fehlerfall `_mark_auto_off_pending(plug_id, False)` setzen oder
begrenzten Retry-Zyklus einbauen.

##### T8h-08 (N, gelesen) Schaltvorgänge ohne Rate-Limit/Dedup; REST-`toggle` mit Read-then-Act-Lücke
`control_smart_plug` (`smart_plugs.py:628–706`) führt jeden Request ungefiltert aus — Double-Klicks, Retry-Loops
oder ein UI-Reconnect schalten das Gerät mehrfach physisch; der Relay-Publish (684–704) feuert je Mal. Dazu
REST-`toggle`: Status lesen, dann schalten (`rest_smart_plug.py:163–169`) — zwischen Lesen und Schalten kann
der Zustand wechseln, der „toggle“ verkehrt herum. Rechte sind sauber (`SMART_PLUGS_CONTROL`); die
`test-connection`-Routen verlangen denselben Control-Permission (409, 419, 883) — aus Sicht „physische
Wirkung“ konsistent, aber es besteht kein Drosselmechanismus.
**Vorschlags-Verweis:** h.8 — min-Interval je Plug (z. B. 1–2 s, analog `STATUS_THROTTLE_SECONDS`) oder
Idempotenz-Check (Status zuerst, Zielzustand schon erreicht → skip).

##### T8h-09 (N, gelesen) MQTT-Plug-Topics ungefiltert: Wildcards, Wildcard-übergreifende Abos, unbegrenzte Payloads
Topics, Pfade und Multiplier sind freie Strings (`schemas/smart_plug.py:25–47`); `subscribe` richtet das Abo
qos=1 ohne Validierung ein (`mqtt_smart_plug.py:416–430`) — ein MQTT-Plug mit `topic="#"` unter
`SMART_PLUGS_CREATE` hängt den kompletten Broker in PrintLab. `_on_message` parst das Payload
unbegrenzt (230–235) unter dem globalen `threading.Lock` — ein hohes Aufkommen auf `#` blockiert alle
Abo-Abfragen (`get_plug_data` aus der Status-Route, 466–469). Paho kapselt die Größe am Broker, kein
lokales Limit existiert.
**Vorschlags-Verweis:** h.9 — Topic-Guard (kein `#`/`+` auf oberster Ebene ohne Opt-in, oder
„mindestens ein Level“-Regel) + Payload-Größenlimit `msg.payload` (z. B. 64 KiB) vor dem JSON-Parse.

##### T8h-10 (N, gelesen) MQTT-Plug-Create: „Failed to connect“ trotz (noch) aufziehender Verbindung
Der Create-Route konfiguriert den Abo-Dienst und prüft danach `is_configured()` = `_configured and
connected` (`smart_plugs.py:89–114`; Definition `mqtt_smart_plug.py:66–68`). `_connect` wartet aber nur
1.0 s auf den Connect-Callback (`mqtt_smart_plug.py:162–174`) und gibt bei `self.connected == False`
trotzdem `True` zurück („Connection is async“). Ein Broker mit 2 s Handshake → Route antwortet
400 „Failed to connect“, obwohl der Subscribe nach Callback erfolgreich nachzieht; der Plug wird nicht
angelegt, der Nutzer konfiguriert neu. Retten tut das `subscribe(topic, qos=1)`-Resubscribe in
`_on_connect` (323–335) — nur wenn der Plug jemals angelegt wurde.
**Vorschlags-Verweis:** h.10 — Ergebnisbeurteilung auf „connected ODER Client existiert und Callback pendend“
erweitern oder Wartefenster auf Connect-Fertigstellung (`threading.Event` mit Timeout) setzen.

##### T8h-11 (N, gelesen) Tasmota-Scan: Request-Felder `from_ip`/`to_ip` werden akzeptiert und ignoriert; Sweep hinter READ-Permission
`TasmotaScanRequest` deklariert `from_ip`/`to_ip` (`smart_plugs.py:278–284`), aber der Handler überschreibt
sie mit dem Auto-Detect (`get_local_network_range()`, 341) — der Client-Body-Einfluss ist nur `timeout`
(342). Konsequenzen: nicht dokumentierbare, still abweichende Anforderung (wenn der Scanner einmal
„192.168.x.1–.254“ festschreibt, wird ein anders-Range-Suchlauf nie konfigurierbar, obwohl die API es
zusagt), und der /24-Netzweite-Sweep mit up-to-1024 Hosts (5-Batch-`gather`, `discovery.py:656–668`) läuft
hinter `SMART_PLUGS_READ` (`smart_plugs.py:333`) — dieselbe Permission wie „Liste anzeigen“, während die
Tasmota-/REST-Test-Routen CONTROL brauchen. Der Sweep ist rein-`/cm?cmnd=Power`-GET mit
`follow_redirects=False` (`discovery.py:697`) — kein SSRF, aber ein aktives Netz-Probing.
**Vorschlags-Verweis:** h.11 — Request-Felder nutzen (Range validieren, Subnetz-Beschränkung),
Scan-Endpoints auf `SMART_PLUGS_CREATE`/CONTROL anheben.

##### T8h-12 (N, gelesen) `_temp_based_off` loggt jeden 10-s-Tick auf INFO; deprecated `datetime.utcnow`-Default
Der Cooldown-Loop loggt auf jedem Iterationsschritt den Status (`smart_plug_manager.py:559–567` mit f-string,
auch 566–567 ohne `nozzle_2`) — bei einem langen Cooldown (bis 3600 s, 542–543) sind das bis zu 360
INFO-Zeilen je Plug je Druck, alles SD-Karten-Schreiben mit DEBUG-Log-Batch aus dem Scheduler-Loop selbst.
Daneben `SmartPlugMQTTData.last_seen` mit `default_factory=datetime.utcnow` (deprecated)
(`mqtt_smart_plug.py:29`) — das Feld wird bei jedem Message-Event über die UTC-aware-Zuweisung (267) eh
überschrieben, aber der Default ist toter Codepfad mit deprecation-warning-Risiko auf neuen Pythons.
**Vorschlags-Verweis:** h.12 — Tick-Log auf DEBUG und nur bei Zustandswechsel; `datetime.now(timezone.utc)`
im Default.

##### T8h-13 (N, gelesen) Support-Probes mit `verify=False` und ohne URL-Guard an den Zielen
`_check_url_reachable` und `_fetch_slicer_health` bauen `httpx.AsyncClient(verify=False)` und rufen die
Einstellungs-URLs direkt (`support.py:657, 685`; nosec-Kommentar begründet self-signed Sidecars). Die URLs
kommen aus DB-Settings (`bambu_studio_api_url`, `orcaslicer_api_url`, Settings-Lesung 724–732) und sind
nicht gegen `assert_safe_lan_service_url` geprüft; der Probe-Pfad ist admin-gate’d
(SETTINGS_READ + `enabled`-Switch, 756), aber das Muster (Settings-Werte unverprüft outbound schicken) ist
eine Ausnahme vom übrigen Guard-Establishment der Tranche. `follow_redirects=False` ist gesetzt —
kein Redirect-Bypass.
**Vorschlags-Verweis:** h.13 — die URLs vor der Probe durch den LAN-Guard, Ergebnis „blocked“ als
`reachable: None`-Klasse ausweisen (dann sieht der Supporter sofort eine ungültige Einstellung).

##### T8h-14 (I, gelesen) DNS-Rebinding/TOCTOU bleibt ein bewusstes Restrisiko (dokumentiert)
`assert_safe_lan_service_url` prüft Hostnamen **string-basiert ohne DNS-Resolve** (`_url_safety.py:105–109,
131–132`) — bei jedem REST-Plug-Call wird die URL frisch validiert (`rest_smart_plug.py:96`), aber zwischen
Validation und `client.request` kann DNS wechseln (Rebinding), und ein symbolic Hostname wie
`metadata.google.internal`-ähnliches internes Ziel ist nur in der festen Hostname-Liste geblockt. Auf dem
Pi-5-Heimnetz-Zielbetrieb ist das dokumentierte Risiko (T7b-14-Präzedenz), aber es bleibt mit Beleg festzuhalten:
Loopback/RFC-1918 sind erlaubt, damit sind alle LAN-Adressen im Guard-Scope frei; die Ausnahme ist die
feste Cloud-Metadaten-Liste.
**Vorschlags-Verweis:** h.14 — optional: Resolve-then-Connect mit IP-Pinning (httpx-Transport
`connect=resolved_ip`) oder akzeptieren und im Security-README als bekanntes Restrisiko notieren (T7-Präzedenz).

##### T8h-15 (N, gelesen) Auto-Off-Tasks frieren Plug-Felder zur Schedule-Zeit ein
`_schedule_delayed_off`/`_schedule_temp_based_off` kopieren `ip_address`, `ha_entity_id`, `username`,
`password` und alle REST-Felder in die Task-Argumente (`smart_plug_manager.py:403–419, 501–517`) und bauen
später ein PlugInfo-Objekt (459–473, 587–599). Ändert der Nutzer binnen Delay/Cooldown URL, Header,
Zugangsdaten oder gar `plug_type`, feuert der Off-Task mit den **alten** Werten — bis hin zu „Plug
`rest_off_url` wurde geleert“, dann schaltet der Task trotzdem an die alte URL (oder an keine). Auch das
Gegenstück: Plug gelöscht → Off-Task läuft ohne Plug-Zeile.
**Vorschlags-Verweis:** h.15 — beim Feuern die frische Plug-Zeile laden (eine 1-Query-Lese im delayed Task
kostet nichts) statt Feld-Snapshot; gleiche Semantik wie der `is_print_active`-Guard.

##### T8h-16 (I, gelesen) Duplikate und Drift-Zwillinge zwischen Plug-Treibern und Manager
- Treiber-Diskrimination existiert zweifach: `smart_plug_manager.get_service_for_plug` (34–45) vs.
  `smart_plugs._get_service_for_plug` (611–625) — HA-Route konfiguriert ungefängt, Manager mit try/except.
- Script-Prädikate dreifach: `_is_script_plug` (`smart_plugs.py:141–143`), `energy_plug._is_script_entity`
  (`energy_plug.py:52–58`), plus vier inline `startswith("script.")`-Checks im Manager (298, 344, 381).
- Ranking-Zwillinge: `_main_plug_rank` (`smart_plugs.py:181–212`, 6 Kriterien, #2830) vs.
  `energy_plug._rank` (`energy_plug.py:61–75`, 4 Kriterien) — bewusst unterschiedlich, aber die
  `controls_printer_power`-Semantik sitzt in beiden, Drift-Risiko bei nächstem Pflegefall.
- `_extract_json_path` identisch als Kopie: `rest_smart_plug.py:71–86` vs. `mqtt_smart_plug.py:304–321`.
- PlugInfo-Zwillingsklasse im Manager (459–473 und 587–599).
Der Kommentar-Drift-Fall T7b-07 („the same defect fixed on the path next door“) wird hier strukturell
vorbereitet.
**Vorschlags-Verweis:** h.16 — ein `services/plug_common.py`: `is_script_plug`, `extract_json_path`,
Service-Resolver; Ranking-Tabellen bewusst dokumentiert nebeneinander lassen.

---

### F. Was gut gelöst ist

- **Physische-Effects-Guards sind sorgfältig gedacht:** kein Ausschalten bei aktiven Druck (#1890) an
  *allen* Endpunkten — delayed-off (443–456), temp-off (575–584), Resume (727–737); Queue-Wege ignorieren
  nicht mehr Plug-Settings (#1890, `_schedule_off_per_mode` 310–324); `controls_printer_power` gate das
  Offline-Mark überall (#2629, 219–220, 483–484, 613–615) mit Kommentaren, die den Schaden des alten
  Verhaltens nennen.
- **SSRF-Guard-Delegation statt Eigenbau:** REST-Plug (`rest_smart_plug.py:31–57`) und HA
  (`homeassistant._validate_url` → shared Guard) nutzen `assert_safe_lan_service_url`; der Kommentar
  dokumentiert, warum die alte Eigenprüfung in beide Richtungen falsch lag (127.0.0.1-False-Positive,
  alle Nicht-IP-True-fall-through). Tasmota bewusst strenger (nur IP-Literals, `tasmota.py:28–54`) mit
  Begründung. Redirect-Bypass ausgeschlossen (`follow_redirects=False` in allen Clients).
- **Energie-Historie-Zeitlogik:** Stunden-Tick an der **lokalen** Stunde inkl. Halbstundenzonen
  (`smart_plug_manager.py:108–126`), Mitternachts-Synthese lokal (`plug_energy_history.py:14–22`),
  Zähler-Reset-Abwehr (negatives Delta → None statt falscher kWh, 79–98), naive-UTC-Kommentar
  (SQLite-Drop-Verhalten, 140–143). Multiplier-/Einheiten-Trennung Today vs. Lifetime-Zähler
  (#2539) ist sauber getrennt dokumentiert (`rest_smart_plug.py:216–230`, Model Kommentar 70–81).
- **Support-Bundle-Maskierung:** Settings-Passthrough maskiert statt droppt (Key bleibt sichtbar,
  `support.py:970–1014`), Value-Netz mit `tskey-` (1002–1009), strukturierte push_status-Redaktion
  ohne Serialisierungs-Korruption (1381–1404, Issue #2702 belegt), `net.info[*].ip` → 0.0.0.0-Sentinel
  (1364–1373), Kinds-Process-Args auf Exe-Name reduziert (375–387, „ffmpeg argv carries camera URL“).
- **Blockier-I/O-Klassenzimmer:** GC-Census mit 2-GiB-RSS-Lockout (397–414), `_collect_process_info`
  via `to_thread` (830), `_get_log_content` via `to_thread` (1494) — genau die schwersten Blöcke sind
  ausgelagert; die verbleibenden sind die N-Fälle T8h-06.
- **MQTT-Relay-Disziplin:** Publish-only (keine Subscribe-Filter-Angriffsfläche), retain nur wo
  Zustand (`status`, `plate_clear` mit Kommentar, 336–365), Telemetrie-Throttle 1/s (245–262),
  `retire_paho_client` bei Teardown (`mqtt_relay.py:205`, `mqtt_smart_plug.py:487`), Connect mit
  `to_thread`-Timeout statt blocking `connect()` in beiden Diensten.
- **Energie-Plug-Auswahl gerankt statt gefiltert** (`energy_plug.py:32–87`): der `scalar_one_or_none`-Crash
  (#2859) ist dokumentiert inkl. warum keine UNIQUE-Constraint-Rückkehr.

### G. Refactoring-Vorschläge

1. **Plug-Geheimnissen-Grenzen:** Secrets-only-Response-Schema (ohne `password`/`rest_headers`-Klartext),
   `collect_sensitive_strings` um Plug-IPs/URLs/Header-Tokens erweitern, Query-Credential-Regex in
   `sanitize_log_content` — schließt T8h-01/T8h-02 zusammen.
2. **MQTT-TLS-Audit:** `CERT_REQUIRED`-Default, self-signed als separates Setting, mit klarer
   Absicherungswarnung (T8h-03).
3. **Snapshot-Retention-Lauf** in `_capture_energy_snapshots` oder im Scheduler (T8h-04); ggf.
   Tages-Aggregate bei >N Stundensnaps.
4. **Scheduler-Fenster:** letzter-geprüft-Zeitpunkt bzw. ±2-Minuten-Fenster im `_check_schedules`
   (T8h-05); zusätzlich die je-Plug-Schaltvorgänge parallelisieren statt sequenziell im Minuten-Tick.
5. **Log-I/O entblocken:** `_get_recent_sanitized_logs` + `read_log_entries` via `to_thread`/Tail-Seek
   (T8h-06), clear_logs ebenso; ein gemeinsamer Helper mit `_get_log_content`-Seek-Prinzip.
6. **Auto-Off-Fehlverhalten:** `_mark_auto_off_pending(False)` im Fehlerfall oder begrenzter Retry;
   Feld-Snapshot durch DB-Re-Read beim Feuern ersetzen (T8h-07, T8h-15).
7. **Control-Hygiene:** Min-Interval je Plug oder Reach-Check-Idempotenz; REST-`toggle` über
   get-then-act mit kurzem Retry (T8h-08).
8. **MQTT-Plug-Konfig-Härtung:** Topic-Guard ohne Wildcard-Restriktions-Overshoot + Payload-Limit
   (T8h-09); Create-Route-Ergebnis auf „pendend ok“ erweitern (T8h-10).
9. **Scan-Endpoints:** Route-Body-Range annehmen (mit Validierung), Permission auf CREATE/CONTROL
   (T8h-11).
10. **`services/plug_common.py`:** Script-Prädikat, JSON-Pfad-Extraktion, Treiber-Resolver, PlugInfo
    zentralisieren; Tick-Logs auf DEBUG (T8h-12, T8h-16).
11. **Probe-Guard:** lan-guard vor Support-Reachability-Probes (T8h-13); DNS-Rebinding-Risiko auf
    README-Restrisiko einlisten oder IP-Pinning (T8h-14).

### H. Offen (nicht gelesen)

- `services/homeassistant.py` im Detail (nur URL-Guard-Greps): Entity-Auflösung, Energie-Sensor-Reading
  (`_get_sensor_value`), Script-Trigger-Semantik — verdient eigene Betrachtung der HA-Strecke.
- `services/ha_discovery.py`: die HA-Discovery-Payloads (Topics/retain) sind nur über den Aufruf
  `mqtt_relay.py:367–379` bekannt.
- `api/routes/archives.py:1451–1503` (Greps): die per-Print-Energie-Aggregation über Snapshots (N+1,
  Fenster-Summen) — Teil des Inventar-/Archiv-Umfelds, gehört in die dortige Tranche.
- `services/log_health.py` und `network_utils.get_network_interfaces` (nur Imports) — die Log-Health-
  Scan-Sanitization und die Interface-Erhebung sind nicht gelesen.
- MQTT-Relay-Aufrufstellen (printer_manager / main): Wo `on_printer_status` je Tick gerufen wird, und ob
  der Throttle-Wert die Loop-Last wirklich deckt, ist nur aus dem Relay selbst belegt.
- `core/tasks.spawn_background_task`, `utils/paho_teardown.retire_paho_client`, `utils/local_time`
  (Helfer der Tranche, nur als Verweise gelesen).
- Support-Diagnostics: `services/diagnostic_snapshot.collect_diagnostic_snapshot` (1262) — Per-Printer-
  Probes mit „~15 s Wallclock-Cap“ sind nur im Kommentar belegt.
- Docker/Podman-Detektion (`discovery.detect_container_runtime`, `is_running_in_docker`) und
  `core.db_dialect.is_sqlite` — in `support.py` nur verbrauchend.
