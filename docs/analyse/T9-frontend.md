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

**Folgerunde (dokumentiert, nicht still):**
- [ ] Multi-Platten-3MF und Archiv-Wiederslicen im Browser (plate-aware loader / Intake fürs Archive)
- [ ] Multithread-Kern aktivieren (COOP/COEP-Header am PrintLab-Server — Camera/Assets-Auswirkung prüfen)
- [ ] Vorschau im SliceModal aus `result.layers` (rollen-erhaltend, statt G-Code-Rücklesen mit Wand-Kollaps)
- [ ] Slicervorschau-Regler (Vorschau-Renderer aus demselben Paket, wie beim G-Code-Weg)

## Sonstige offene Punkte

- [ ] i18n-Maskier-Paritäts-Check: `scripts/check-i18n-parity.mjs` prüft Schlüsselgleichheit — ergänzen: keine
      Sprachdatei darf einen Maskier-Literal (`***`) als Beispielwert oder in Beispielen festschreiben.
- [ ] Fokus-Management in Modals prüfen (Esc schließt, Tab-Loop) und je Modal festnageln.
- [ ] `SettingsPage.tsx` (811 kB Chunk) splitten — Chunkliste beim Build auswerten.
- [x] ProviderCard-Testversand bestätigt: nutzt bereits die ID-Route
      (`NotificationProviderCard.tsx:51`, `api.testNotificationProvider(provider.id)`) und berührt maskierte
      Formularzustände nie — kein Folgeauftrag. 28.11.2026 geprüft.
- [ ] Weitere UI-Verträge aus T7/T8-Migrationsänderungen gegenprüfen (z. B. `/github-backup/test-stored`).

## 2. Belege

Alle Befunde wurden durch Lesezugriff auf `backend/app/api/routes/notifications.py`,
`frontend/src/components/AddNotificationModal.tsx`, `frontend/src/api/endpoints.ts` und den i18n-Lokales erhoben;
die Umsetzung ist über die genannten Tests gedeckt (Backend 116 Integrationstest im notifications-Bereich grün,
Frontend 75 Tests grün, tsc/eslint sauber, static/ neu gebaut).
