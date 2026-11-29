# T9 Frontend

Stand: 2026-11-28, Branch `bambu-monitor-port`. Vorgänger: [T8](T8-integrationen-betrieb.md). Übersicht: [README.md](README.md).

Bereich: Benutzeroberfläche (`frontend/src/`) — Seiten, Komponenten, API-Client, i18n, Verträge mit Backend-Änderungen
aus T7/T8, Build. Analyse im Aufbau; nur verifizierte Befunde stehen hier (mit `Datei:Zeile` und Reproduktionsweg).
Der vorläufige Sockel dieser Datei (früherer Entwurf) hatte nicht alle Befunde am Code nachgeprüft; die verifizierten
Positionen sind unten einzeln belegt.

## 0. Verifizierte Befunde und deren Umsetzung

| Nr. | Schwere | Bereich | Befund | Umsetzung |
|---|---|---|---|---|
| T9-04 | M | Provider-Formular | Geheimnis-Maskierung (T8e-18) zerstöschreibt Provider beim Editieren: Formular nimmt `***` an, PATCH schreibt das Maskieren als Klartext zurück; Kanal wird still abgeschaltet | **erledigt 28.11.2026** — Backend `_resolve_masked_secrets`, Frontend-Testpfad per ID |
| T9-03 | M | GitHub-Backup | `testGitHubConnection` schickt PAT im Query-String; neuer Vertrag verlangt JSON-Body (T8f-05) | erledigt — `frontend/src/api/endpoints.ts:3785`, Tests gegen den Body (`githubBackupApi.test.ts`) |

## T9-04 Provider-Formular überschreibt gespeicherte Geheimnisse mit dem Maskieren

**Nachweis:**
- Maske auf der Leseseite: `backend/app/api/routes/notifications.py:52` (`_mask_provider_config`, T8e-18) —
  `bot_token`, `password`, `auth_header`, … erscheinen als `***` im API-Output.
- Formular übernimmt: `frontend/src/components/AddNotificationModal.tsx:66` — `config`-State initialisiert aus
  `provider.config`, das Maskieren landet unverändert im Formularfeld.
- Formular schickt alles zurück: `AddNotificationModal.tsx:186` (`finalConfig` = `{ ...config }`), Update via
  `PATCH /notifications/{id}`.
- Schreiben ohne Bewusstseins für die Maske: `backend/app/api/routes/notifications.py:611` — `config` wurde
  unverändert persistiert. Ein Editieren ohne Neu-Eingabe des Tokens ersetzte `bot_token` mit dem Literal `***`
  und der Kanal sendete nie wieder.

**Umsetzung (28.11.2026):**
- Backend: `_resolve_masked_secrets` (`notifications.py:70`) — `***` in einem Geheimnisfeld heißt "unverändert",
  der gespeicherte Klartext wird wiederhergestellt; ohne Bestand (Provider-Typ-Wechsel) wird geleert statt
  `***` zu speichern. Angebunden im PATCH-Pfad (`notifications.py:612`).
- Frontend: Testversand im Modal (`AddNotificationModal.tsx:109`) wechselt bei verbliebenem Maskieren auf die
  ID-Route `POST /notifications/{id}/test` — der Server testet dann die gespeicherte (unmaskierte) Konfiguration
  statt des Formular-Zustands.
- Tests: `backend/tests/integration/test_t8e_routes_hardening.py` (3 neue: Bestand bleibt, Neuwert ersetzt,
  Bestandslos leert) + `frontend/src/__tests__/components/AddNotificationModal.test.tsx` (2 neue: Maskiert →
  ID-Route, Unmaskiert → Formular-Route).

## T9-03 GitHub-Verbindungstest: PAT läuft nur im JSON-Body

**Nachweis & Umsetzung:** siehe T8f-05 (`docs/analyse/T8-integrationen-betrieb.md`) — Route verlangt Body
(`backend/app/api/routes/github_backup.py:370`), Frontend sendet Body
(`frontend/src/api/endpoints.ts:3785`), Frontend-Tests prüfen den Body-Nutzlast
(`frontend/src/__tests__/api/githubBackupApi.test.ts`).

## 1. Offene Punkte (vorgesehen für die T9-Vertiefung)

## In-Browser-Slicing (three-slicer, 29.11.2026) — erledigt und offene Folgerunde

**Umgesetzt** (alle Workflows grün, Branch `8140d4835`): Die Engine-Auswahl „Im Browser" ist benutzbar —
OrcaSlicer-abgeleiteter WASM-Kern (`three-slicer` 0.4.4, AGPL) im Worker, PrintLab verpackt das Ergebnis
(`utils/gcode_container.py` → `.gcode.3mf` mit Firmware-md5) und filed es wie ein Sidecar-Ergebnis. Verträge
und Grenzen: `lib/browserSlice.ts` (Kopfkommentar), `docs/analyse/T11-gesamtbericht.md`-Nachtrag folgt beim Release.

**Folgerunde 1a/1b + 2 (29.11.2026, nachgereicht):**
- [x] **Archiv-Wiederslicen im Browser** — `POST /archives/{id}/slice-browser-result`: verpackt und filed wie ein
      Wiederslice (Drucker/Projekt aus der Quelle geerbt, `sliced_in_browser`-Marker, Thumbnail-Weg unverändert);
      `slice_and_persist_as_archive` nimmt `prefetched_result` + `prefetched_plate` + `extra_metadata`. Der
      SliceModal-Fluss wählt Bytes/Intake je Quelle, die „nur Bibliothek"-Meldung entfällt (2 Intake-Tests).
- [x] **Multithread-Kern aktivierbar** — COOP/COEP per `PRINTLAB_CROSS_ORIGIN_ISOLATION=1`, bewusst opt-in
      (require-corp bricht Cross-Origin-Bilder; ohne Header fällt der Worker automatisch auf den st-Kern).
- [x] **Digest-Verifizierung konstant-zeitlich** — SpoolBuddy-Geräte-Secret-Vergleich über `hmac.compare_digest`
      (T7d-03-Follow-up); Suite 113/113 unverändert grün.
- [x] **VAPID-Hauptschlüssel verschlüsselt** — `secret_codec`-Layout (Klartext-Bestand migriert beim Lesen,
      Migrationstest in der Web-Push-Suite).
- [x] i18n-Parität läuft bereits in der CI (`test:run` → `check:i18n`) — nichts zu tun.
- [x] **Multi-Platten-3MF im Browser: sicher verweigert** (29.11.2026, nachgemessen am Loader: die
      Plate-Zuordnung fehlt im Triangle-Soup — der plate-aware Loader ist der eigentliche Restbaustein).
      Der Browser-Fluss verweigert Multi-Platten-Quellen mit Meldung (kein stiller Misch-Slice), das
      Alles-Platten-Regelwerk blendet sich bei „Im Browser" aus.
- [x] **Fokus-Management** — der bestehende `useFocusTrap`-Hook (Tab-Schleife, Escape, Scroll-Lock) sitzt
      jetzt auch in den großen custom-Modals (AddNotification, AddSmartPlug); die Standard-Modals
      (Confirm/Alert/Preview) hatten ihn längst.
- [ ] Vorschau im SliceModal aus `result.layers` (rollen-erhaltend, statt G-Code-Rücklesen mit Wand-Kollaps)
      — Design offen: Container-Member `Metadata/plate_1.toolpaths` + Viewer-Lese-Weg.

## Sonstige offene Punkte

- [ ] Fokus-Management in Modals prüfen (Esc schließt, Tab-Loop) und je Modal festnageln.
- [x] `SettingsPage.tsx` (811 kB Chunk) gesplittet (29.11.2026): die acht schwergewichtigsten Karten laden
      per React.lazy nach — Einstiegs-Chunk 811,8 → 621,8 kB (gzip 144,0 → 113,0 kB, −23 %).
- [x] ProviderCard-Testversand bestätigt: nutzt bereits die ID-Route
      (`NotificationProviderCard.tsx:51`, `api.testNotificationProvider(provider.id)`) und berührt maskierte
      Formularzustände nie — kein Folgeauftrag. 28.11.2026 geprüft.
- [x] **UI-Vertrag `/github-backup/test-stored` geprüft (29.11.2026):** `backend/app/api/routes/github_backup.py:395` (`POST /test-stored`), `frontend/src/api/endpoints.ts:3778` (`testGitHubStoredConnection`) und `GitHubBackupSettings.tsx:592` stimmen exakt überein.
- [ ] Weitere UI-Verträge aus T7/T8-Migrationsänderungen stichprobenartig gegenprüfen.

## 2. Belege

Alle Befunde wurden durch Lesezugriff auf `backend/app/api/routes/notifications.py`,
`frontend/src/components/AddNotificationModal.tsx`, `frontend/src/api/endpoints.ts` und den i18n-Lokales erhoben;
die Umsetzung ist über die genannten Tests gedeckt (Backend 116 Integrationstest im notifications-Bereich grün,
Frontend 75 Tests grün, tsc/eslint sauber, static/ neu gebaut).
