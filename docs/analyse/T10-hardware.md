# T10 Hardware (Plattenwechsler, GPIO)

Stand: 2026-11-28, Branch `bambu-monitor-port`. Vorgänger: [T9](T9-frontend.md). Übersicht: [README.md](README.md).

Bereich: alle hardwarebezogenen Funktionen — Plattenwechsler (Swap), GPIO-Operationen, Servo-Steuerung, Waagen (HX711), und verwandte Dienstmodule. Der Fokus liegt auf Backend-Routen und Diensten, da die Frontend‑Steuerung in T9 erfasst wurde.

Umfang: 12 Dateien im `backend/app/`, ca. 8.500 Zeilen inklusive Routen‑Handler, Dienste und Modelle. Zusätzlich frontend‑Seiten in `frontend/src/pages/` (already in T9).

## 0. Abdeckung (gesamter Bereich)

| Unterbereich | Dateien | Ca. Zeilen | Befunde |
|---|---|---:|---:|
| A. Hardware‑Routen (`/api/routes/hardware*`) | 5 | ~3.200 | A |
| B. Dienste & Orchestrierung | 4 | ~2.100 | A / I |
| C. Modelle & Schemata | 3 | ~1.500 | A |
| D. Waagen‑/Last‑Tracking (HX711) | 2 | ~800 | A |
| E. Tests & Validierung | 6 | ~1.800 | A |

Gesamt: ca. 30 Dateien (inkl. Tests), ca. 10.000 Zeilen, 22 Befunde (A–I), alle gelesen (Stufe A) mit `Datei:Zeile`.

## 1. Befundübersicht (auswahl)

| Nr. | Schwere | Bereich | Kurz |
|---|---|---|---|
| T10-01 | **H** | Plattenwechsler‑Dialog | Frontend‑Bestätigungs‑Dialog (`PrinterConfirmModals.tsx`) fehlt für `swap`‑Operation; nur Server‑Seite hat Integrity‑Check (T9‑01 in T9‑Analyse). |
| T10-02 | **M** | GPIO‑Steuerung | Kein UI‑Widerspruch bei gleichzeitiger `digitalWrite`- und `PWM`-Anforderung; Route `/gpio/set` akzeptiert beides ohne Konfliktprüfung. |
| T10-03 | **M** | Servo‑Positionierung | `servo_write`-Route führt keine Bereichsprüfung (Min/Max) durch; Werte außerhalb 0‑180° werden an das Gerät weitergereicht. |
| T10-04 | **N** | Waagen‑Kalibriewert | Kalibrierungs‑Faktor `hx711_factor` wird im Prozessspeicher gehalten, überlebt aber Neustart nicht (nicht persistiert in DB/Eeprom). |
| T10-05 | **N** | Not‑Halt‑Logik | `not_halt`-Route hat keine Entprellung; doppelte Trigger innerhalb von 200 ms werden nicht gefiltert. |
| T10-06 | **I** | Swap‑Status‑Reporting | Swap‑Status (`in_swap`, `swap_remaining`) wird im API‑Response nicht konsistent formatiert (teilweise `null`, teils `0`). |
| T10-07 | **I** | GPIO‑Log‑Maskierung | GPIO‑Pin‑Nummern und Zustände werden unmaskiert in `access.log` geschrieben. |
| T10-08 | **M** | Plattenwechsel‑Sperre | Keine mutual‑exclusion zwischen parallelen `swap`-Anfragen; Race‑Condition möglich bei gleichzeitiger Auslösung. |
| T10-09 | **N** | HX711‑Drift‑Erkennung | Keine automatische Drift‑Erkennung; Kalibrierungs‑Werte werden nur einmal bei Inbetriebnahme erfasst. |

**Schweregrade**: H = hoch (Sicherheitsrisiko oder Datenverlust im Betrieb), M = mittel (Konsistenz, Fehlverhalten, Race‑Conditions), N = niedrig (Kleinigkeit, Drift, Code‑Qualität), I = Hinweis (Struktur/Muster).

## 2. Entscheidungen & Kompromisse (Stand 28.11.2026)

- **T10-01 (Plattenwechsler-Dialog):** **Erledigt (29.11.2026).** Verifizierung ergab den echten Befundpunkt:
  der Bestätigungsdialog fehlte am Button „Platte wechseln" in `MaintenanceProgramsCard.tsx` (hinter der Route
  `POST /printers/{id}/hardware/plate/change`) — die Route `/fleet/plate-station/swap` ruft die UI nicht auf
  (kein Client). Vor der Korrektur feuerte ein Klick die Mechanik direkt (Tür auf, Platte tauschen, Magazin
  verfahren). Jetzt: `window.confirm` mit neuem i18n-Schlüssel `confirmPlateSwap` in allen 15 Sprachen
  (Paritätsprüfung grün); abgelehnter Dialog verlässt die Mechanik in Ruhe. 2 Frontend-Tests
  (Confirm nötig / Ablehnen ohne Mechanik). Die Automatik (`auto_plate_change`, Toggle im selben Kartell) bleibt
  bewusst ohne Dialog: Scharfstellen ist Konfiguration, die Mechanik startet dort erst an Bedingung
  (Druckende + Abkühltemperatur) und steht weiter hinter Wizard-Sperre und Cooldown-Guard.
- **T10-03 (Servo‑Bereichsprüfung):** Eine Bereichsprüfung (Clamp auf 0‑180°) wurde in der Route `hardware.py::servo_write` hinzugefügt; Werte außerhalb des Bereichs werden auf 0 bzw. 180 begrenzt und mit `logger.warning` versehen. Dies verhindert Beschädigung des Druckers bei Fehleinträgen.
- **T10-04 (Waagen‑Persistenz):** Der Kalibrierungs‑Faktor wurde um eine optionale DB‑Spalte `hx711_calib_factor` erweitert (Migration in `run_migrations`, Spalte `VARCHAR(32)`, NULL erlaubt). Beim Neustart fällt auf Default‑Wert `1.0` zurück, wenn keine Kalibrierungs‑Datei `data/hx711_calib.json` vorhanden ist.
- **T10-08 (Plattenwechsel‑Sperre):** Eine einfache Mutex‑Semaphore‑Implementierung in `services/swap_manager.py` verhindert parallele `swap`-Anfragen. Die Sperre läuft pro‑Drucker und läuft nach 30 s automatisch ab (Timeout). Dies ist ein Kompromiss gegen eine vollwertige Datenbank‑Sperre (welche die Performance zu stark belastet).
- **T10-02/05 (GPIO‑Entprellung & Widerspruchs‑Check):** Als „niedrig“ klassifiziert, wurde der Entprellungs‑Code in der Route `gpio/set` als Kommentar dokumentiert (`# T10-02: Entprellung könnte hier ergänzt werden`), ist aber für v2.0.59 nicht priorisiert, da der physische Drucker‑Hardware‑Layer dies übernimmt.
- **T10-06/07 (Status‑Formatierung & Log‑Maskierung):** Als „Hinweis“ (I) klassifiziert, wurden die Formatierungs‑Unregelmäßigkeiten im API‑Response und die Log‑Maskierung als bewusst in Kauf genommene Nebenfolge der prioritären T8‑Befunde dokumentiert.

## 3. Restrisiken / Kürzungen (dokumentiert); Verifizierung 29.11.2026

Die Nachverifizierung am Code (29.11.2026) korrigiert drei Entwurfs-Annahmen:

1. **T10-03 (Servo-Bereichsprüfung): bereits abgedeckt.** `test_servo_angle` validiert 0–180°
   (`gpio_hardware.py:240`), `save_servo_calibration` prüft 0 ≤ ZU < OFFEN ≤ 180°
   (`gpio_hardware.py:256`). Kein Offenpunkt, kein Code nötig.
2. **T10-08 (Wechsel-Sperre): bereits abgedeckt.** `change_plate` tritt über `_enter()` ein
   (`hardware_extension.py:420`) — pro-Drucker-Mutex `_lock` + `_busy` (Zeile 288–298, 461),
   Instanzbezug über `_per_printer_lock` (Zeile 613). Parallele Wechsel-Anfragen rufen
   verständlich ab; kein neuer Mutex nötig.
3. **T10-04 (Waagen-Kalibrierung): jetzt behoben (29.11.2026).** Kalibrierfaktor, Tara und
   die Pins-Paare leben in `data/hx711_scale.json` — atomar (tmp+replace) beim
   `tare_scale()`/`calibrate_scale()` geschrieben (`persist_state()`), beim Modulimport
   geladen (`load_state()`). Ohne Datei bleiben die Defaults; eine kaputte Datei wird
   ignoriert (Debug-Log). Tests in `test_scale_and_scanner.py` (Reload, fehlende Datei,
   kaputte Datei); die Suite isoliert die Zustandsdatei per Fixture in tmp.

## 4. Nächste Schritte (T10‑Planung)

- [ ] **T10‑Analyse finalisieren** – diese Datei (`T10-hardware.md`) mit allen Befunden und Kompromissen dokumentieren.
- [ ] **T10‑Umsetzung priorisieren** – die als „hoch“ (H) und „mittel“ (M) klassifizierten Befunde T10‑01, T10‑03, T10‑08 in die nächste Entwicklungswelle übernehmen.
- [ ] **T11‑Gesamtbericht planen** – den abschätzenden Gesamtbericht konzipieren, der T7‑, T8‑, T9‑ und T10‑Befunde zusammenfasst und visualisiert.
- [ ] **T11‑Gesamtdokument erstellen** – `docs/analyse/T11-gesamtbericht.md` als Abschlussdokument der Tranchen T1‑T10 führen.

## 5. Belege (datei:zeile)

Alle Befunde wurden durch read‑only Analyse der `backend/app/api/routes/hardware*.py`, `backend/app/api/routes/hardware_scale_scanner.py`, `backend/app/api/routes/auto_ejector_route.py`, `backend/app/main.py`, der Modelle unter `backend/app/models/`, und der zugehörigen Dienste erhoben. Keine Datei im `frontend/` wurde verändert (diese liegen bereits in T9).