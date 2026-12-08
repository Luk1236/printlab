# Schichtanalyse-Normalprofil Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Die Schichtanalyse lernt aus erfolgreich beendeten Drucken, welche Chaos-Werte an einem Drucker normal sind, und pausiert nur noch bei deutlicher Abweichung; ohne Profil wird nur gemeldet.

**Architecture:** Ein neuer Speicher `LayerProfileStore` (eigene Datei, eigene JSON) sammelt je Drucker vorläufige Messwerte des laufenden Drucks und übernimmt sie beim Druckende mit Status `completed` ins Normalprofil. `LayerInspectionService.observe` fragt den Speicher nach der Grenze für den aktuellen Fortschritt. Zwei neue Endpunkte (Fehlalarm, Profil zurücksetzen) und eine Erweiterung der Karte `LayerInspectionCard`.

**Tech Stack:** Python 3 / FastAPI / numpy / pytest (`-n 12`), React + TypeScript + TanStack Query / vitest, ruff.

**Spec:** `docs/superpowers/specs/2026-12-08-schichtanalyse-normalprofil-design.md`

## Global Constraints

- Fortschrittsfenster ± 10 %; Fallback auf alle Normalwerte, wenn im Fenster weniger als 8 liegen.
- Grenze = 98. Perzentil der `chaos_score`-Vergleichswerte + 0,05, mindestens `sensitivity_threshold`.
- Höchstens 400 Normalwerte je Drucker, älteste fallen raus.
- Lernphase: weniger als 2 gelungene Drucke **oder** weniger als 20 Werte → nie pausieren, nur melden.
- Profil persistent in `settings.base_dir / "layer_inspection_profile.json"`, atomar (tmp + replace) wie `layer_inspection.py::_save`.
- Nur Druckende mit Status `"completed"` übernimmt; `"failed"`, `"aborted"` und ein neuer Druck ohne Abschluss verwerfen.
- Die Kantendichte-Untergrenze `MIN_FAILURE_EDGE_DENSITY` (0,03) in `spaghetti_detector.py` bleibt Zusatzbedingung.
- Neue Endpunkte mit `Permission.PRINTERS_CONTROL`, wie `PUT …/layer-inspection`.
- Alle neuen UI-Texte unter dem neuen Namensraum `layerProfile` in allen 15 Dateien `frontend/src/i18n/locales/*.ts`.
- Nur lokal am PC; nichts am Raspberry Pi. Commit nur nach Zustimmung des Users.
- Baut auf den uncommitteten Fix in `layer_inspection.py` (Zähler-Reset nach Pause) und `spaghetti_detector.py` (`MIN_FAILURE_EDGE_DENSITY`) auf. Branch vor dem Start mit dem User klären.
- Keine unnötigen Code-Kommentare; deutsche Docstrings wie im Bestand.

## Review Focus

- **Pi-Neustart mitten im Druck:** vorläufige Werte liegen nur im Speicher und gehen verloren; der Druck darf danach weder abstürzen noch falsche Werte übernehmen. → Test in Task 1 (`test_commit_without_pending_is_noop`).
- **Profil-JSON kaputt oder von Hand geändert:** Laden darf nicht werfen, Profil gilt dann als leer (Lernphase). → Test in Task 1 (`test_corrupt_file_loads_empty`).
- **Fortschritt fehlt (`None`) oder ist 0** (Drucker meldet kein `mc_percent`): Wert wird mit Fortschritt 0 gespeichert, Vergleich fällt auf alle Werte zurück, keine Ausnahme. → Test in Task 2 (`test_observe_without_progress`).
- **Fehlalarm-Klick auf einen Eintrag, der nach Neustart nicht mehr existiert:** 404 statt 500. → Test in Task 4.
- **Fehlalarm-Klick zweimal:** Wert nur einmal im Profil. → Test in Task 2 (`test_false_positive_is_idempotent`).

---

### Task 1: Profilspeicher

**Files:**
- Create: `backend/app/services/layer_inspection_profile.py`
- Test: `backend/tests/unit/test_layer_inspection_profile.py`

**Interfaces:**
- Produces:
  - Konstanten `PROGRESS_WINDOW = 10.0`, `MIN_WINDOW_SAMPLES = 8`, `PERCENTILE = 98`, `MARGIN = 0.05`, `MAX_SAMPLES = 400`, `MIN_PRINTS = 2`, `MIN_SAMPLES = 20`, `PROFILE_PATH = settings.base_dir / "layer_inspection_profile.json"`.
  - `Sample = dict` mit Schlüsseln `chaos_score: float`, `orientation_entropy: float`, `edge_density: float`, `progress: float`.
  - `class LayerProfileStore(path: Path = PROFILE_PATH)`, thread-sicher (`threading.RLock`):
    - `add_pending(printer_id: int, sample: Sample) -> None`
    - `discard_pending(printer_id: int) -> None`
    - `commit_print(printer_id: int) -> int` — übernimmt vorläufige Werte, zählt `prints += 1` nur wenn mindestens ein Wert übernommen wurde, gibt die Anzahl zurück, speichert.
    - `add_normal(printer_id: int, sample: Sample) -> None` — ein Wert direkt ins Profil (Fehlalarm), zählt keinen Druck.
    - `reset(printer_id: int) -> None` — Profil und vorläufige Werte des Druckers leeren, speichern.
    - `is_learning(printer_id: int) -> bool`
    - `limit_for(printer_id: int, progress: float, base_threshold: float) -> float | None` — `None` in der Lernphase, sonst die Grenze nach Global Constraints.
    - `summary(printer_id: int) -> dict` mit `samples: int`, `prints: int`, `learning: bool`, `pending: int`.
  - Modul-Singleton `layer_profile_store = LayerProfileStore()`.
  - Dateiformat: `{"printers": {"<id>": {"prints": int, "samples": [Sample, …]}}}`; vorläufige Werte nur im Speicher.

- [ ] **Step 1: Failing tests schreiben** (Fixture `store(tmp_path)` → `LayerProfileStore(tmp_path / "p.json")`, Helfer `_s(chaos, progress=50.0)` baut ein Sample)

```python
def test_new_printer_is_learning(store):
    assert store.is_learning(1)
    assert store.limit_for(1, 50.0, 0.65) is None
    assert store.summary(1) == {"samples": 0, "prints": 0, "learning": True, "pending": 0}

def test_commit_moves_pending_into_profile(store):
    for c in (0.8, 0.82): store.add_pending(1, _s(c))
    assert store.commit_print(1) == 2
    assert store.summary(1) == {"samples": 2, "prints": 1, "learning": True, "pending": 0}

def test_discard_drops_pending(store):
    store.add_pending(1, _s(0.9)); store.discard_pending(1)
    assert store.commit_print(1) == 0
    assert store.summary(1)["prints"] == 0

def test_commit_without_pending_is_noop(store):
    assert store.commit_print(1) == 0
    assert store.summary(1)["prints"] == 0

def test_learning_ends_after_two_prints_and_twenty_samples(store):
    for _ in range(2):
        for i in range(10): store.add_pending(1, _s(0.80 + i * 0.01))
        store.commit_print(1)
    assert not store.is_learning(1)

def test_limit_uses_window_percentile_plus_margin(store):
    # 2 Drucke à 10 Werte bei Fortschritt 50, chaos 0.80..0.89; dazu 10 Werte bei Fortschritt 90 mit chaos 0.99
    ...  # aufbauen
    assert store.limit_for(1, 50.0, 0.65) == pytest.approx(np.percentile([0.80 + i * 0.01 for i in range(10)] * 2, 98) + 0.05)

def test_limit_falls_back_to_all_samples_when_window_sparse(store):
    # 20 Werte bei Fortschritt 10 (chaos 0.5), 2 Drucke; Abfrage bei 80
    assert store.limit_for(1, 80.0, 0.65) == pytest.approx(0.65)  # p98(0.5)+0.05 = 0.55 < Basis 0.65

def test_limit_never_below_base_threshold(store): ...  # wie oben, Ergebnis == base_threshold

def test_profile_capped_at_400_oldest_dropped(store):
    for i in range(450): store.add_normal(1, _s(i / 1000))
    data = json.loads((tmp_path / "p.json").read_text())
    samples = data["printers"]["1"]["samples"]
    assert len(samples) == 400 and samples[0]["chaos_score"] == pytest.approx(0.05)

def test_profile_survives_reload(tmp_path): ...  # commit, neuer Store auf gleicher Datei, summary gleich (pending 0)

def test_reset_clears_profile_and_pending(store): ...

def test_corrupt_file_loads_empty(tmp_path):
    (tmp_path / "p.json").write_text("{kaputt")
    assert LayerProfileStore(tmp_path / "p.json").summary(1)["samples"] == 0
```

- [ ] **Step 2: Tests laufen lassen, müssen fehlschlagen**

Run: `.venv/Scripts/python.exe -m pytest backend/tests/unit/test_layer_inspection_profile.py -q -p no:cacheprovider`
Expected: FAIL, `ModuleNotFoundError: backend.app.services.layer_inspection_profile`

- [ ] **Step 3: `LayerProfileStore` implementieren** in `backend/app/services/layer_inspection_profile.py`

Fensterauswahl: `[s for s in samples if abs(s["progress"] - progress) <= PROGRESS_WINDOW]`, bei weniger als `MIN_WINDOW_SAMPLES` alle; Grenze `max(base_threshold, float(np.percentile(chaos, PERCENTILE)) + MARGIN)`. Laden: `json.loads`, bei `OSError`/`ValueError` oder falscher Struktur leeres Profil.

- [ ] **Step 4: Tests laufen lassen**

Run: wie Step 2. Expected: alle PASS. Dazu `.venv/Scripts/python.exe -m ruff check backend/app/services/layer_inspection_profile.py backend/tests/unit/test_layer_inspection_profile.py`.

- [ ] **Step 5: Commit (nur nach Zustimmung)** — `feat(layer-inspection): Normalprofil-Speicher`

---

### Task 2: Schichtanalyse entscheidet mit dem Profil

**Files:**
- Modify: `backend/app/services/layer_inspection.py` (`__init__`, `observe`, `get_status`, `reset`; neue Methoden)
- Modify: `backend/app/services/printer_telemetry_flow.py:172-181` (Aufruf von `observe`)
- Test: `backend/tests/unit/test_layer_inspection.py`

**Interfaces:**
- Consumes: `LayerProfileStore` aus Task 1.
- Produces:
  - `LayerInspectionService.__init__(self, path=CONFIG_PATH, profile: LayerProfileStore | None = None)` — Standard `layer_profile_store`.
  - `observe(…, progress: float | None = None)` — neuer Keyword-Parameter.
  - Verlaufseintrag zusätzlich: `id: str` (`uuid4().hex[:12]`), `progress: float`, `profile_limit: float | None`, `false_positive: bool` (Start `False`). `is_failure` im Eintrag = Verdacht nach Profil.
  - `action_taken`-Werte: wie bisher `"ok"`, `"warning (n/m)"`, `"alert"`, `"paused"`, neu `"learning"` (Bedingung erfüllt, aber Lernphase → keine Pause; Benachrichtigung mit `action="spaghetti_learning"`).
  - `on_print_finished(self, printer_id: int, status: str | None) -> int` — `"completed"` → `profile.commit_print`, sonst `profile.discard_pending`; gibt übernommene Anzahl zurück.
  - `mark_false_positive(self, printer_id: int, entry_id: str) -> bool` — `False`, wenn Eintrag fehlt; sonst Sample ins Profil (`add_normal`) nur beim ersten Mal, `false_positive=True`, Zähler auf 0.
  - `reset_profile(self, printer_id: int) -> None`.
  - `get_status` liefert zusätzlich `"profile": profile.summary(printer_id)`.

**Entscheidungsregel in `observe`** (ersetzt `result.is_failure` als Auslöser):

```python
limit = self._profile.limit_for(printer_id, progress or 0.0, threshold)
suspicious = result.is_failure and (limit is None or result.chaos_score > limit)
learning = limit is None
```

Jede Prüfung ruft `profile.add_pending(printer_id, sample)` auf. Im Zweig „Neuer Druckjob“ (`task_name` wechselt) vorher `profile.discard_pending(printer_id)`. Bei erreichter Folge und `learning` wird nicht pausiert, `action_taken = "learning"`, Zähler auf 0.

- [ ] **Step 1: Failing tests schreiben** (Fixture `service` bekommt `profile=LayerProfileStore(tmp_path / "p.json")`; Helfer `_teach(profile, chaos, prints=2, n=10, progress=50.0)`)

```python
async def test_learning_phase_never_pauses(service): # spaghetti x2 bei leerem Profil
    assert res2["history_item"]["action_taken"] == "learning"
    assert client.pause_print.call_count == 0

async def test_profile_tolerates_normal_texture(service): # Profil chaos ~0.95 bei progress 50; spaghetti-Bild (chaos ~0.9) bei progress 50
    assert not res["history_item"]["is_failure"]
    assert res["history_item"]["action_taken"] == "ok"

async def test_profile_still_pauses_clear_outlier(service): # Profil chaos 0.30..0.39 (Basis 0.65), spaghetti x2 bei progress 50
    assert res2["history_item"]["action_taken"] == "paused"

async def test_observe_without_progress(service): # progress weggelassen
    assert res["history_item"]["progress"] == 0.0

async def test_completed_print_feeds_profile(service): # 3 Prüfungen, dann on_print_finished(1, "completed")
    assert service.on_print_finished(1, "completed") == 3
    assert service.get_status(1)["profile"]["prints"] == 1

async def test_failed_print_is_discarded(service):
    assert service.on_print_finished(1, "failed") == 0

async def test_new_job_discards_previous_pending(service): # task_name "a", dann "b", dann completed
    assert service.on_print_finished(1, "completed") == 1

async def test_false_positive_is_idempotent(service):
    eid = res["history_item"]["id"]
    assert service.mark_false_positive(1, eid) is True
    assert service.mark_false_positive(1, eid) is True
    assert service.get_status(1)["profile"]["samples"] == 1
    assert service.get_status(1)["consecutive_alerts"] == 0

def test_false_positive_unknown_entry(service):
    assert service.mark_false_positive(1, "fehltgibts") is False
```

Bestehende Tests `test_observe_failure_and_auto_pause` und `test_pause_resets_the_counter_…` erwarten eine Pause: dort vorher `_teach(service._profile, 0.30)` aufrufen, damit das Profil aktiv ist und Spaghetti klar darüber liegt.

- [ ] **Step 2: Tests laufen lassen, müssen fehlschlagen**

Run: `.venv/Scripts/python.exe -m pytest backend/tests/unit/test_layer_inspection.py -q -p no:cacheprovider`
Expected: FAIL (`TypeError` bei `profile=`, fehlende Methoden)

- [ ] **Step 3: `layer_inspection.py` erweitern** wie in Interfaces und Entscheidungsregel beschrieben.

- [ ] **Step 4: Aufrufer anpassen** — in `printer_telemetry_flow.py` `progress=getattr(li_state, "progress", None)` an `observe` übergeben.

- [ ] **Step 5: Tests laufen lassen**

Run: `.venv/Scripts/python.exe -m pytest backend/tests -q -p no:cacheprovider -n 12 -k "layer_inspection or spaghetti or telemetry"` und ruff auf die geänderten Dateien.
Expected: alle PASS.

- [ ] **Step 6: Commit (nur nach Zustimmung)** — `feat(layer-inspection): Pause nur bei Abweichung vom Normalprofil`

---

### Task 3: Druckende füttert das Profil

**Files:**
- Modify: `backend/app/services/mqtt_print_complete.py` (neue Funktion + Aufruf in `on_print_complete` direkt nach `clear_3mf_cache`)
- Test: `backend/tests/unit/test_layer_inspection.py`

**Interfaces:**
- Consumes: `layer_inspection_service.on_print_finished(printer_id, status)` aus Task 2.
- Produces: `def _feed_layer_inspection_profile(printer_id: int, data: dict) -> None` in `mqtt_print_complete.py` — ruft `on_print_finished(printer_id, data.get("status"))`, fängt jede Ausnahme und loggt sie mit `logger.warning`; wirft nie.

- [ ] **Step 1: Failing tests schreiben**

```python
def test_print_complete_hook_passes_status(monkeypatch):
    calls = []
    monkeypatch.setattr(layer_inspection_service, "on_print_finished", lambda pid, st: calls.append((pid, st)) or 0)
    _feed_layer_inspection_profile(1, {"status": "completed"})
    assert calls == [(1, "completed")]

def test_print_complete_hook_never_raises(monkeypatch):
    monkeypatch.setattr(layer_inspection_service, "on_print_finished", Mock(side_effect=RuntimeError))
    _feed_layer_inspection_profile(1, {"status": "completed"})
```

- [ ] **Step 2: Tests laufen lassen, müssen fehlschlagen** (`ImportError`)
- [ ] **Step 3: Funktion anlegen und in `on_print_complete` aufrufen**
- [ ] **Step 4: Tests + `-k "print_complete or layer_inspection"` laufen lassen, alle PASS; ruff**
- [ ] **Step 5: Commit (nur nach Zustimmung)** — `feat(layer-inspection): erfolgreiche Drucke ins Normalprofil übernehmen`

---

### Task 4: API für Fehlalarm und Profil-Reset

**Files:**
- Modify: `backend/app/api/routes/layer_inspection.py`
- Test: `backend/tests/integration/test_layer_inspection_api.py`

**Interfaces:**
- Consumes: `mark_false_positive`, `reset_profile`, `get_status` aus Task 2.
- Produces:
  - `POST /printers/{printer_id}/layer-inspection/history/{entry_id}/false-positive` → `{"status": "ok", "profile": {…summary}}`; 404 `"Prüfeintrag nicht gefunden."` wenn `mark_false_positive` `False` liefert; 404 für unbekannten Drucker über `_get_printer_or_404`.
  - `DELETE /printers/{printer_id}/layer-inspection/profile` → `{"status": "ok", "profile": {…summary}}`.
  - `GET …/layer-inspection` enthält `profile` (kommt aus `get_status`).

- [ ] **Step 1: Failing tests schreiben** im Stil der vorhandenen Tests der Datei: GET enthält `profile` mit `learning: true`; Fehlalarm auf unbekannte ID → 404; Fehlalarm auf echten Eintrag (Eintrag vorher per `layer_inspection_service._history` anlegen oder `observe` mit Testbild) → 200 und `profile.samples == 1`; DELETE → 200 und `samples == 0`.
- [ ] **Step 2: Tests laufen lassen, müssen fehlschlagen** (404/405 für neue Routen)
- [ ] **Step 3: Routen implementieren**, Berechtigung `Permission.PRINTERS_CONTROL`
- [ ] **Step 4: `pytest backend/tests/integration/test_layer_inspection_api.py` PASS; ruff**
- [ ] **Step 5: Commit (nur nach Zustimmung)** — `feat(layer-inspection): Endpunkte für Fehlalarm und Profil-Reset`

---

### Task 5: Karte zeigt Profil, Fehlalarm-Button, Reset

**Files:**
- Modify: `frontend/src/api/types_finance.ts` (`LayerInspectionHistoryItem`, `LayerInspectionStatus`)
- Modify: `frontend/src/api/hardware_endpoints.ts` (zwei Funktionen)
- Modify: `frontend/src/components/LayerInspectionCard.tsx` (Profilzeile über der Verlaufstabelle, Button-Spalte in der Tabelle, Reset-Button)
- Modify: alle 15 `frontend/src/i18n/locales/*.ts` (Namensraum `layerProfile`)
- Test: `frontend/src/__tests__/components/LayerInspectionCard.test.tsx` (neu; Mock-Muster wie `__tests__/components/AMSHistoryModal.test.tsx`)

**Interfaces:**
- Consumes: Endpunkte aus Task 4.
- Produces:
  - Typen: `LayerInspectionHistoryItem` + `id: string; progress: number; profile_limit: number | null; false_positive: boolean`; neu `LayerInspectionProfile { samples: number; prints: number; learning: boolean; pending: number }`; `LayerInspectionStatus.profile: LayerInspectionProfile`.
  - `hardwareEndpoints.markLayerInspectionFalsePositive(printerId: number, entryId: string)` (POST) und `hardwareEndpoints.resetLayerInspectionProfile(printerId: number)` (DELETE), Rückgabe `{ status: string; profile: LayerInspectionProfile }`.
  - i18n-Schlüssel `layerProfile.*`: `status` („Normalprofil: {{samples}} Werte aus {{prints}} Drucken“), `active` („aktiv“), `learning` („Lernphase ({{prints}} von 2 Drucken) – pausiert nicht, meldet nur“), `reset` („Profil zurücksetzen“), `resetConfirm` („Normalprofil wirklich löschen? Danach beginnt die Lernphase neu, z. B. nach Plattenwechsel.“), `resetDone` („Normalprofil zurückgesetzt“), `falsePositive` („Fehlalarm“), `falsePositiveDone` („Als normal übernommen“), `markedNormal` („als normal markiert“), `actionLearning` („Lernphase“). Englisch und die übrigen 13 Sprachen sinngemäß übersetzt.
  - Fehlalarm-Button nur in Zeilen mit `action_taken` `paused`, `alert`, `learning` oder beginnend mit `warning`, und nur wenn `!entry.false_positive` und `canControl`; nach Klick zeigt die Zeile `layerProfile.markedNormal`. Die Zeilen-`key` wird `entry.id`.
  - Reset nutzt das in der Karte bereits verwendete Bestätigungsmuster (falls keines vorhanden: `window.confirm`).

- [ ] **Step 1: Failing tests schreiben**

```tsx
it('zeigt Lernphase', …)           // profile.learning true → Text mit "Lernphase"
it('zeigt aktives Profil', …)      // learning false, samples 132, prints 3 → "132" und "aktiv"
it('Fehlalarm ruft API auf', …)    // Eintrag action_taken "paused", Klick → markLayerInspectionFalsePositive(1, 'abc123')
it('kein Fehlalarm-Button bei ok', …)
it('kein Fehlalarm-Button ohne canControl', …)
```

- [ ] **Step 2: Tests laufen lassen, müssen fehlschlagen**

Run (in `frontend`): `npx vitest run src/__tests__/components/LayerInspectionCard.test.tsx`
Expected: FAIL

- [ ] **Step 3: Typen, Endpunkte, Karte und 15 Locales umsetzen**
- [ ] **Step 4: Prüfen**

Run (in `frontend`): `npx vitest run src/__tests__/components/LayerInspectionCard.test.tsx src/__tests__/i18n`, `npx tsc --noEmit`, `npx eslint src/components/LayerInspectionCard.tsx`
Expected: alles grün, i18n-Parität ok.

- [ ] **Step 5: Commit (nur nach Zustimmung)** — `feat(frontend): Normalprofil in der Schichtanalyse-Karte`

---

### Task 6: Gesamtprüfung

- [ ] **Step 1:** `.venv/Scripts/python.exe -m pytest backend/tests -q -p no:cacheprovider -n 12` → keine Fehler.
- [ ] **Step 2:** `.venv/Scripts/python.exe -m ruff check backend && .venv/Scripts/python.exe -m ruff format --check backend` → sauber.
- [ ] **Step 3:** In `frontend`: `npx vitest run` und `npx tsc --noEmit` → grün.
- [ ] **Step 4:** Lokale Instanz starten, Karte im Browser ansehen: Profilzeile „Lernphase (0 von 2 Drucken)“ sichtbar. Kein Test am Pi.
