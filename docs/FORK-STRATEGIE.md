# Fork-, Upstream-Sync- & Auslieferungs-Strategie (PrintLab)

Stand: 29.11.2026 · Branch: `bambu-monitor-port` · Basis: Bambuddy `1.2.5.7` (AGPL-3.0).

## 1. Einordnung als eigenständiger Hard-Fork

PrintLab liegt **über 440 Commits** (und > 420 000 hinzugefügte Zeilen) vor `upstream/main` (`maziggy/bambuddy`). Ein blindes `git merge upstream/main` würde in Monolithen wie `bambu_mqtt.py`, `database.py`, `archives.py` oder `SettingsPage.tsx` hohe Konflikt- und Regressionsrisiken erzeugen.

**Verbindliche Regel:**
- PrintLab wird als **eigenständiger Hard-Fork unter AGPL-3.0** weitergeführt (Pflichthinweise und Herkunft in `NOTICE` und `LICENSE` bleiben erhalten).
- Sinnvolle Upstream-Korrekturen (z. B. neue Bambu-Druckermodelle, MQTT-/Firmware-Protokolländerungen oder Sicherheits-Patches) werden **gezielt per `git cherry-pick`** oder isoliertem Port übernommen statt per Voll-Merge.

## 2. Auslieferung des Frontends (`static/` vs. `frontend/`)

`frontend/vite.config.ts` baut nach `../static` (`emptyOutDir: true`). Dadurch läuft PrintLab auf dem Raspberry Pi 5 und im Docker-Abbild **ohne Node.js zur Laufzeit**.

- **Trennung in der Git-Historie:** Quellcode-Änderungen (`frontend/src/`) und der kompilierte Build (`static/`) werden in getrennten Commits geführt (Muster `Rebuild static frontend` bzw. CI-Workflow `.github/workflows/build-static.yml`), damit Code-Reviews lesbar bleiben.
- **Prüfreihenfolge vor einem `static/`-Build:** `npm run typecheck` → `npm run lint` → `npm run test:run` (`vitest` + `check:i18n`) → `npm run build` (`vite build` + `check:baseline`).

## 3. Architektur- & Größenbudget-Leitplanken

Damit PrintLab trotz hoher Feature-Dichte wartbar bleibt, gelten vier verbindliche Leitplanken:

1. **Fork-Router-Bündelung:** Neue API-Router gehören in `backend/app/api/routes/fork_routers.py`, nicht in `backend/app/main.py`.
2. **Dateigrößen-Budget:** `backend/tests/unit/test_file_size_budget.py` deckelt gewachsene Dateien streng nach oben (`DEFAULT_LIMIT = 2 600` Zeilen). Erweiterungen an Budget-Dateien verlagern vorab gleichwertige Logik in eigene Services/Mixins/Komponenten.
3. **Fehlerbehandlungs-Budget:** `backend/tests/unit/test_error_handling_budget.py` erzwingt **0 stille `except Exception: pass`-Blöcke** (Ausnahmen mindestens über `logger.debug(..., exc_info=True)` protokollieren).
4. **Plugin-/Hook-First-Prinzip:** Kundenspezifische Sonderintegrationen (externe Webhooks, Automations-Skripte, KI-Entwürfe) werden vorrangig an `backend/app/services/plugin_hooks.py` oder `werkzeuge/mcp_server.py` angeschlossen, statt den Kern aufzublähen.
