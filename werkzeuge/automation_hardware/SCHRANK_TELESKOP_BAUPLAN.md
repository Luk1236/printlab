# PrintLab Schrank-Teleskop-Plattenwechsler — Software-Testbericht, Ausbauvorschläge & Vollständige Hardware-Endplanung

> [!NOTE]
> **Aktueller Projektstand (Software `V1`–`V10` + Hardware `3c_neu`–`3g_neu` komplett umgesetzt):** Alle **10 Software-Verbesserungen (`V1`–`V10`)** inklusive `TelescopicCabinetDriver`, Interlocks, Auto-Wash und Multi-Printer-Registry sowie alle **5 neuen CSG-3D-Druckteile (`3c_neu`–`3g_neu`)** sind vollständig im Repository `Bambuddy-Fork` implementiert, einzeln korrigiert (`0,0 mm³` Kollision) und mit **`343 passed in 45.58s`** verifiziert.

---

## Teil A — Ergebnisse der Software- & Systemtests (Nach Final-Edit verifiziert)

Alle Prüfungen wurden nach den letzten Code-, STL- und Doku-Änderungen direkt ausgeführt:

| Prüfbereich | Geprüfte Dateien / Umfang | Ergebnis | Laufzeit / Detail |
| :--- | :--- | :---: | :--- |
| **Alle plattenbezogenen Unit-Tests (`Bambuddy-Fork`)** | `30` Testdateien (`backend/tests/unit/*plate*.py`) inkl. neuer Tests `V1`–`V10` | **BESTANDEN** | **`343 passed in 45.58s`**, `RC = 0`, `0` Fehler |
| **Code-Qualität (`ruff check` & `py_compile`)** | Alle `6` geänderten Python-Module (`driver`, `service`, `route`, `auto_plate_change`, `test_driver`, `bauteile`) | **BESTANDEN** | `All checks passed!` (`RC = 0`, `0` Fehler) |
| **3D-Viewer-Synchronisation (`Bambuddy-Fork`)** | `python werkzeuge/automation_hardware/sync_viewer.py --check` | **BESTANDEN** | `3D-Ansicht ist aktuell.` (`RC = 0`) |
| **STL-Generierung & `trimesh`/`manifold3d`-Check** | [bauteile.py](file:///C:/Users/lukas/OneDrive/Desktop/Bambuddy-Fork/werkzeuge/automation_hardware/bauteile.py) → `39` STLs (`3c_neu`–`3g_neu`) | **BESTANDEN** | `5 / 5` neue STLs wasserdicht (`bodies=1`, `0,0 mm³` Einbaukollision) |
| **12-Stufen-Hardware-/Kinematik-Suite (Schrank-Teleskop)** | [test_schrank_teleskop_12_stufen.py](file:///C:/Users/lukas/.gemini/antigravity/brain/38be3177-82b6-44de-a26e-2f216775cab8/scratch/test_schrank_teleskop_12_stufen.py) | **BESTANDEN** | **`12 / 12` Prüfstufen OK**, `500` Wechsel- + `300` Waschschritte, **`0` Kollisionen** |
| **JS-Syntax & 3D-/2D-Simulator-Prüfung** | [schrank_teleskop_pro_3d.html](file:///C:/Users/lukas/.gemini/antigravity/brain/38be3177-82b6-44de-a26e-2f216775cab8/schrank_teleskop_pro_3d.html), [schrank_teleskop_endprodukt_3d.html](file:///C:/Users/lukas/.gemini/antigravity/brain/38be3177-82b6-44de-a26e-2f216775cab8/schrank_teleskop_endprodukt_3d.html), [schrank_teleskop_bauteile_3d.html](file:///C:/Users/lukas/.gemini/antigravity/brain/38be3177-82b6-44de-a26e-2f216775cab8/schrank_teleskop_bauteile_3d.html) | **BESTANDEN** | `node --check` für alle `3` HTML-Viewer `RC = 0` |
| **Konzept-Vergleichsbenchmark (A–D vs. SCARA)** | [test_all_concepts.py](file:///C:/Users/lukas/.gemini/antigravity/brain/38be3177-82b6-44de-a26e-2f216775cab8/scratch/test_all_concepts.py) | **TESTSIEGER** | Konzept D: `0,0 mm` Park-Überstand, `0,0 mm` Durchhang, `545 mm` Vorschub, `45,5 s` |

> [!IMPORTANT]
> Neben den bestehenden SCARA-, Queue-, Slicer- und GPIO-Tests verifiziert die erweiterte Suite `TestTelescopicAndEnhancements` in [test_plate_changer_driver.py](file:///C:/Users/lukas/OneDrive/Desktop/Bambuddy-Fork/backend/tests/unit/test_plate_changer_driver.py) ab sofort auch alle **10 Verbesserungen (`V1`–`V10`)**, den neuen **`TelescopicCabinetDriver` (`3× NEMA17 + 1× STS3215`)** sowie seine **3 Sicherheits-Interlocks** direkt im Backend-Code.

---

## Teil B — 10 Software-Verbesserungen & Erweiterungen (`V1`–`V10`: 100 % Implementiert & Verifiziert)

Alle 10 identifizierten Verbesserungen wurden vollständig in die Codebasis von `C:\Users\lukas\OneDrive\Desktop\Bambuddy-Fork` übernommen, mit neuen Unit-Tests in [test_plate_changer_driver.py](file:///C:/Users/lukas/OneDrive/Desktop/Bambuddy-Fork/backend/tests/unit/test_plate_changer_driver.py) abgesichert (`TestTelescopicAndEnhancements`) und durch `ruff check` (`0` Fehler) geprüft:

| ID | Prio | Fundstelle (`Bambuddy-Fork`) | Umgesetzte Architektur- / Code-Änderung | Status |
| :---: | :---: | :--- | :--- | :---: |
| **V1** | **KRIT** | [auto_plate_change.py](file:///C:/Users/lukas/OneDrive/Desktop/Bambuddy-Fork/backend/app/services/auto_plate_change.py) | Config-Flag `use_plate_station` + direkte Übergabe an `get_plate_station(printer_id).swap_plate(...)` in `_wait_and_change()`/`_run_change()`. | **Erledigt** |
| **V2** | **KRIT** | [plate_changer_driver.py](file:///C:/Users/lukas/OneDrive/Desktop/Bambuddy-Fork/backend/app/services/plate_changer_driver.py), [plate_station_service.py](file:///C:/Users/lukas/OneDrive/Desktop/Bambuddy-Fork/backend/app/services/plate_station_service.py), [plate_station_route.py](file:///C:/Users/lukas/OneDrive/Desktop/Bambuddy-Fork/backend/app/api/routes/plate_station_route.py) | Neuer `TelescopicCabinetDriver` (`G1 X.. Y.. Z..`, `TELESCOPIC_PARK_Z = 148.0`), Waypoint-Profile für Swap & Wash (`TELESCOPIC_DIP_Y = 314.5`) und 3 harte Sicherheits-Interlocks (`Y >= 315` vor Z-Fahrt, `Y >= 340` vor X-Fahrt zum Drucker, Tür offen vor `X < 250`). | **Erledigt** |
| **V3** | **HOCH** | [plate_changer_driver.py](file:///C:/Users/lukas/OneDrive/Desktop/Bambuddy-Fork/backend/app/services/plate_changer_driver.py) | Zentrales `threading.Event` (`_abort_event`) in `_BasePlateHardwareDriver`, Abbruchprüfung in `GcodeStepperController.send()` & `_execute_waypoint_sync()` sowie `quickstop()` (`M410` + `M84`). | **Erledigt** |
| **V4** | **HOCH** | [plate_changer_driver.py](file:///C:/Users/lukas/OneDrive/Desktop/Bambuddy-Fork/backend/app/services/plate_changer_driver.py) | Peak-and-Hold-PWM in `set_magnet(..., hold_pwm=140)` (`M106 S255` → `M106 S140`) + geschütztes Not-Halt-Loslassen `release_magnet_if_safe(hook_mm, max_safe_hook_mm=10.0)`. | **Erledigt** |
| **V5** | **HOCH** | [plate_changer_driver.py](file:///C:/Users/lukas/OneDrive/Desktop/Bambuddy-Fork/backend/app/services/plate_changer_driver.py) | Closed-Loop-Schleppfehlerprüfung über `Sts3215Bus.verify_position(..., tolerance_steps=40)` und Registerdiagnose `read_diagnostics(servo_id)` (`PRESENT_LOAD` 60, `VOLTAGE` 62, `TEMPERATURE` 63). | **Erledigt** |
| **V6** | **MIT** | [plate_station_service.py](file:///C:/Users/lukas/OneDrive/Desktop/Bambuddy-Fork/backend/app/services/plate_station_service.py), [plate_station_route.py](file:///C:/Users/lukas/OneDrive/Desktop/Bambuddy-Fork/backend/app/api/routes/plate_station_route.py) | `PlateStationService.unload_parts_and_wash()` + API-Query-Parameter `?auto_wash=true` auf `POST /api/v1/fleet/plate-station/slots/{slot_id}/unload-parts`. | **Erledigt** |
| **V7** | **MIT** | [auto_plate_change.py](file:///C:/Users/lukas/OneDrive/Desktop/Bambuddy-Fork/backend/app/services/auto_plate_change.py) | `_resolve_swap_params(printer_id, cfg)` ermittelt `desired_plate_type` automatisch aus dem nächsten wartenden `PrintQueueItem` (inkl. `part_height_mm`-Weitergabe). | **Erledigt** |
| **V8** | **MIT** | [plate_station_service.py](file:///C:/Users/lukas/OneDrive/Desktop/Bambuddy-Fork/backend/app/services/plate_station_service.py) | Multi-Printer-Registry (`_STATION_REGISTRY`, `get_plate_station(printer_id)`) mit getrennter Persistenz `plate_station_state_{id}.json` / `plate_station_config_{id}.json`. | **Erledigt** |
| **V9** | **NIED** | [auto_plate_change.py](file:///C:/Users/lukas/OneDrive/Desktop/Bambuddy-Fork/backend/app/services/auto_plate_change.py) | Timeout-Schutz (`timeout=5.0`) für `_has_pending_queue_item()` sowie neue asynchrone SQLAlchemy-Variante `_has_pending_queue_item_async(printer_id)`. | **Erledigt** |
| **V10** | **NIED** | [plate_station_service.py](file:///C:/Users/lukas/OneDrive/Desktop/Bambuddy-Fork/backend/app/services/plate_station_service.py) | Live-WebSocket-Telemetrie über `_broadcast_progress()` (`{"type": "plate_station_progress", ...}`) bei Phasen- und Achsübergängen in `swap_plate()` & `wash_plate()`. | **Erledigt** |

---

## Teil C — Vollständige Schritt-für-Schritt-Hardware-Endplanung

Die folgende Konstruktion ist auf **`0,0 mm` Überstand im Parkzustand**, maximal **`535 mm` (`≤ 545 mm` inkl. Schraubenkopf) Vorschub vor den Schrank** (damit innerhalb des `558 mm`-Türschwenkkreises) und **`0` Kollisionen** über alle Fächer, die Parkbucht (`Z = 148 mm`) und die IPA-Waschstation (`Z = 95 mm`) ausgelegt.

### C.1 Das 1:2-Differential-Riemenprinzip (So treibt je 1 Motor beide Auszugsstufen an)

Damit beim **Y-Teleskop (`B2`, `390 mm` Hub)** und beim **X-Teleskop (`B3`, `360 mm` Hub)** jeweils **ein einziger `NEMA17`-Motor** eine zweistufige Auszugsschiene exakt zwangsgekoppelt im Verhältnis `1 : 2` bewegt, arbeitet jede Achse als **Differential-Flaschenzug (Festpunkt + Umlenkrolle auf Stufe 1)**:

```mermaid
flowchart LR
  M["Festteil Stufe 0 (am Schrankrahmen)"] -->|"NEMA17 + GT2-Riemen (Fahrt X oder Y)"| S1["Mittelstufe 1 (fährt 0,5 x Hub)"]
  M -->|"Passiver Mitnehmerriemen unten fest"| P1["Umlenkrolle hinten auf Stufe 1"]
  P1 -->|"Obere Trum-Seite geschleppt"| P2["Umlenkrolle vorn auf Stufe 1"]
  P2 -->|"Mitnehmerklemme fest am Wagen"| S2["Laufwagen Stufe 2 (fährt exakt 1,0 x Hub)"]
```

**Mechanischer Vorteil:**
1. **Halber Platzbedarf bei doppeltem Weg:** Eingefahren ist das X-Teleskop nur **`260 mm` breit** (`X = 230..490`, passt spielend zwischen die Pfosten `215..505`), erreicht ausgefahren aber exakt **`X = 0,0 mm`** vor dem P2S-Bett (`2× 180 = 360 mm` Hub).
2. **Kein Spiel & keine Sequenzdrift:** Durch den Mitnehmer-Flaschenzug auf der Mittelstufe kann sich die vordere Brücke niemals früher als die Mittelstufe herausziehen — die Schwerlast-Überlappung zwischen Stufe 0, 1 und 2 bleibt über den gesamten `390 mm`-Y- und `360 mm`-X-Hub konstant maximiert (`0,33 mm` Spitzendurchbiegung unter `800 g`-Plattenlast).

---

### C.2 Die 5 neuen generierten STL-Bauteile (`3c_neu`–`3g_neu`) & Übernahmeplan aus `bauteile.json`

Alle **`28` nicht-gelenkbezogenen STL-Teile** aus [bauteile.json](file:///C:/Users/lukas/OneDrive/Desktop/Bambuddy-Fork/werkzeuge/automation_hardware/models_stl/bauteile/bauteile.json) (`max. 206,0 mm ≤ 256 mm` P2S-Bauraum) bleiben direkt übernehmbar (Türöffner `1a–1d`, Fachkämme `2a–2b`, Schienenwagen `3a`, Spindelkopf `3b`, Gabel/Greifer/Bremse/Spanner/Klemmen/Ketten `3i–3r`, Waschstation `4a–4h`).

Zusätzlich zu den Bestands-STLs wurden in [bauteile.py](file:///C:/Users/lukas/OneDrive/Desktop/Bambuddy-Fork/werkzeuge/automation_hardware/bauteile.py) alle **5 neuen Schrank-Teleskop-Druckteile (`3c_neu`–`3g_neu`)** als geschlossene CSG-Volumenkörper konstruiert, einzeln mit `manifold3d` & `trimesh` auf Wasserdichtigkeit (`is_watertight=True`, `bodies=1`, `0,0 mm³` Einbaukollision) geprüft und als druckfertige Binär-STLs in `models_stl/bauteile/` erzeugt (insgesamt **`39` STL-Dateien / `65` Druckteile** in `bauteile.json`):

| Neue ID | Generierte STL-Datei | Stk. | Material | Maße (`mm`) | Volumen / Gewicht / Dreiecke | Drucklage & Konstruktionsdetail |
| :--- | :--- | :---: | :--- | :---: | :---: | :--- |
| **`3c_neu`** | [z_hubwange_links_rechts.stl](file:///C:/Users/lukas/OneDrive/Desktop/Bambuddy-Fork/werkzeuge/automation_hardware/models_stl/bauteile/z_hubwange_links_rechts.stl) | 2 | **PETG-CF** | `38,0 × 148,0 × 60,0` | `58,8 cm³` · `63 g` · `4.740` | **Hochkant auf Y-Spindel-Basis** · `5 Wände · 40 % Gyroid · 48°-Schräge (stützfrei)`. Schmalbauend (`20,5 mm` X im Seitenkanal `[207..228]`), trägt `Z-MGN12H` (`20×20 mm` M3), feste `Y-MGN12`-Schiene (Ruthex M3), `Tr8×2`-Mutter (`Y=136`) & vordere `2020`-Traverse. |
| **`3d_neu`** | [z_synchron_spindelkopf.stl](file:///C:/Users/lukas/OneDrive/Desktop/Bambuddy-Fork/werkzeuge/automation_hardware/models_stl/bauteile/z_synchron_spindelkopf.stl) | 2 | **ASA** | `44,0 × 64,0 × 30,0` | `42,9 cm³` · `39 g` · `2.128` | **Flansch unten (`608ZZ`-Kreise in XY)** · `5 Wände · 45 % Gyroid · Baum im Fenster`. Doppelter `608ZZ`-Kugellagersitz (`Ø22,2 mm`) + offener X-Kanal für den `GT2`-Synchronriemen auf den oberen `2020`-Eckpfosten. |
| **`3e_neu`** | [y_teleskop_mittelsteg.stl](file:///C:/Users/lukas/OneDrive/Desktop/Bambuddy-Fork/werkzeuge/automation_hardware/models_stl/bauteile/y_teleskop_mittelsteg.stl) | 2 | **PETG-CF** | `20,5 × 210,0 × 62,0` | `117,2 cm³` · `124 g` · `6.904` | **Hochkant auf unterem Flansch** · `5 Wände · 45 % Gyroid · 45°-Z-Steg (stützfrei)`. Passt komplett in `[207..227,5]`, verbindet `2× MGN12H` unten mit der oberen `Y-MGN12`-Schiene (Ruthex M3) & `2× F623ZZ`-Differential-Endgabeln. |
| **`3f_neu`** | [x_teleskop_mittelbruecke.stl](file:///C:/Users/lukas/OneDrive/Desktop/Bambuddy-Fork/werkzeuge/automation_hardware/models_stl/bauteile/x_teleskop_mittelbruecke.stl) | 1 | **PETG-CF** | `210,0 × 42,0 × 24,0` | `162,6 cm³` · `162 g` · `7.040` | **Unterseite auf Bett** · `5 Wände · 45 % Gyroid · stützfrei`. Zwischenstufe der `X`-Querbrücke (`260 → 620 mm`) mit innenliegendem `1:2`-`GT2`-Kanal, `2× F623ZZ`-Achsen, `2× MGN12H` unten & Ruthex M3 oben. |
| **`3g_neu`** | [trennboden_halter_schacht.stl](file:///C:/Users/lukas/OneDrive/Desktop/Bambuddy-Fork/werkzeuge/automation_hardware/models_stl/bauteile/trennboden_halter_schacht.stl) | 4 | **PETG** | `24,0 × 28,0 × 35,0` | `13,4 cm³` · `14 g` · `1.080` | **Auf Stirnseite (U-Nut stehend)** · `4 Wände · 40 % Gyroid · stützfrei`. Klemmt die `6-mm`-Dampfsperre (`Z = 120..126 mm`) über `2× M5` zum Rahmen & `2× M3` Ruthex-Klemmschraube und hält die Seitenkanäle frei. |

> [!TIP]
> **Wichtige Konstruktionskorrektur bei der 3D-Einbauprüfung:** Erste Entwürfe von `3c_neu` (`50 mm` breit) und `3e_neu` (`30 mm` breit) ragten beim simulierten Einbau in das Plattenfach (`X = 231,5..488,5`). Beide Teile wurden daraufhin auf eine **hochkante `20,5-mm`-Bauform im äußeren Schacht `[207..227,5]`** mit `45°`/`48°`-Schrägen umkonstruiert und anschließend gegen Fachkämme, Trennboden und Magazinplatten mit **`0,0 mm³` Kollision** verifiziert.

---

### C.3 Vollständige Kaufteile-Stückliste (BOM)

#### 1. Mechanik, Profile & Lineartechnik
| Pos. | Bauteil | Menge | Spezifikation / exakte Länge | Einbauort |
| :---: | :--- | :---: | :--- | :--- |
| **M1** | Alu-Profil `2020` (Nut 6) | 4 | `320 mm` (oder `2× 320` + `4× 310` Rahmen) | Schrank-Grundgerüst (`X = 207..513`, `Y = -185..145`) |
| **M2** | Alu-Querprofil `2020` (Nut 6) | 1 | `260 mm` (`X = 230..490`) | Feste `B3`-Brücke zwischen `Z`-Hubwangen |
| **M3** | Linearschiene `MGN12H` + Wagen (`Z`) | 2 | Schiene `300 mm`, je `1× H`-Wagen | Vertikalschacht vorn links/rechts (`Z = 16..308`) |
| **M4** | Linearschiene `MGN12H` + Wagen (`Y`-Teleskop) | 4 | Schiene `280 mm`, je `2× H`-Wagen | 2-Stufen `Y`-Teleskop in `[215,5..227]` & `[493..504,5]` |
| **M5** | Linearschiene `MGN12H` + Wagen (`X`-Teleskop) | 2 | Schiene `250 mm`, je `2× H`-Wagen | 2-Stufen `X`-Teleskop (`260 → 620 mm`) |
| **M6** | Linearschiene `MGN9H` + Wagen (Haken) | 1 | Schiene `300 mm`, `1× H`-Wagen | Gabelmitte für `greiferschlitten.stl` (`3k`, Hub `263 mm`) |
| **M7** | Trapezspindel **`Tr8×2`** + Messingmutter | 2 | Länge `300 mm`, Steigung `2 mm` (`5,20°`) | Vorn links & rechts im Schrank (`X = 211 / 509`, `Y = 139`) |
| **M8** | Alu-Flachstab **EN AW-6060** | 2 | `300 × 20 × 5 mm` (gefräste Gabelspitze `20°`) | `B4` Alugabel (`0,0 mm` Durchhang) |
| **M9** | Zahnriemen **`GT2`** (6 mm Breite) + Rollen | 1 Satz | `1× GT2-640` geschlossen (Z-Kopplung), `4 m` Open-End, `3× 20T`, `8× F623ZZ` | Z-Synchronisierung, 1:2-Y/X-Teleskop & Hakenwinde |
| **M10** | Trennboden (Acryl / PP, IPA-fest) | 1 | `263 × 263 × 6 mm` (`Z = 120..126 mm`) | Dampfsperre über IPA-Wäsche, unter Parkbucht `Z = 148` |
| **M11** | Kugellager **`608ZZ`** + Reibbelag | 6 + 1 | `6×` (`2×` Z-Spindeln + `4×` Waschwalzen), Filz Ø6 + Feder (`M18`) | Spindellagerung & `z_reibbremse.stl` (`0,009 Nm`) |

#### 2. Antriebe, Sensorik & Elektronik *(Einsparung gegenüber SCARA: 3 statt 4 Bus-Servos!)*
| Pos. | Komponente | Menge | Spezifikation | Aufgabe |
| :---: | :--- | :---: | :--- | :--- |
| **E1** | Schrittmotor **`NEMA17`** (`42×40 mm`) | **3** | `1,8°`, `1,5 A`, `0,42 Nm` | **1× `Z`-Aufzug**, **1× `Y`-Teleskop**, **1× `X`-Querauszug** |
| **E2** | Smart-Bus-Servo **`Feetech STS3215`** (`12V`) | **1** | `30 kg·cm` (`0,98 Nm` Dauer / `2,94 Nm` Halt, `1 Mbit/s` UART) | **Nur noch `1×` als GT2-Mehrfachdreh-Winde für Hakenschlitten (`263 mm`)** |
| **E3** | Tür-Servo **`MG90S`** (Metallgetriebe) | 1 | `4,8–6 V`, `0,11 s/60°` | Dach-Türöffner (`B8`, `0 ↔ 115°` links) |
| **E4** | Elektromagnet `12 V` / **`80 N`** | 1 | `Ø 25 × 20 mm`, `~0,65 A` (`7,8 W`) | Hält Federstahlplatte in `greiferschlitten.stl` |
| **E5** | Controllerboard **`BTT SKR Pico v1.0`** | 1 | `4× TMC2209` onboard (StealthChop), USB zu Pi 5 | Steuert `X, Y, Z` + Magnet (`FAN1/HE0`) + `3×` Endschalter (`NC`) |
| **E6** | `STS3215` USB-UART-Adapter + `5V`-Step-Down | 1 + 1 | TTL-Half-Duplex Board + `12 V → 5 V / 3 A` (Mini560/LM2596) | Bus für Servo ID 4 + `5 V` für `MG90S` & Logik |
| **E7** | Endschalter (Mikroschalter mit Hebel, `NC`) | 5 | `3×` Achsen (`Z_MAX=292`, `Y_MIN=0`, `X_MIN=360`) + `2×` Tür | Referenzfahrt & Öffner-Bruchsicherheit |
| **E8** | Wasch-Elektrik (`12 V`) | 1 Satz | `2× N20` (`150 U/min`), `1×` IPA-Peristaltikpumpe, `1× 5015` Radiallüfter, `3×` Relais | Integrierte IPA-Waschstation unten (`Z = 95 mm`) |
| **E9** | Netzteil **MeanWell `LRS-100-12`** + Sicherungen | 1 Satz | `12 V DC / 8,5 A` (`102 W`), **`F1` `10 A`**, **`F2` `2 A`**, **`F3` `5 A`**, **`F4` `2 A`**, **`F5` `1 A`** | `1,95×` Reserve (`4,35 A` Peak bei Wechsel) |

---

### C.4 Kompletter Verdrahtungs- & Pin-Plan

```mermaid
flowchart TB
  PSU["MeanWell LRS-100-12 (12 V / 8,5 A)"] --> F1["Hauptsicherung F1 (10 A träge)"]
  F1 -->|"F3 5 A"| SKR["BTT SKR Pico (USB /dev/ttyACM0 -> Pi 5)"]
  F1 -->|"F3 5 A"| BUS["STS3215 Power + USB-UART (/dev/ttyUSB0)"]
  F1 -->|"F2 2 A"| MAG["12V-Magnet 80 N (SKR MOSFET M106/M107)"]
  F1 -->|"F4 2 A"| REL["3-Kanal-Relaisplatine (Wäsche 12 V)"]
  F1 -->|"F5 1 A -> 5V Wandler"| DOOR["MG90S Tür-Servo + Endschalter"]

  SKR -->|"Treiber X"| MX["NEMA17 Quer-X (360->0 mm)"]
  SKR -->|"Treiber Y"| MY["NEMA17 Teleskop-Y (0->390 mm)"]
  SKR -->|"Treiber Z"| MZ["NEMA17 Aufzug-Z (95..290 mm)"]
  BUS -->|"ID 4 Multi-Turn"| MH["STS3215 Hakenschlitten (0..263 mm)"]

  PI["Raspberry Pi 5 (PrintLab Host)"] -->|"USB"| SKR
  PI -->|"USB"| BUS
  PI -->|"BCM 18 PWM / BCM 23,24"| DOOR
  PI -->|"BCM 19, 13, 6 / BCM 26 Not-Halt"| REL
```

#### Pin-Zuordnung auf BTT SKR Pico & Raspberry Pi 5
| Baugruppe | Controller & Kanal | Öffner-Endschalter (`NC`) / Pin | Verfahrbereich & Richtung |
| :--- | :--- | :--- | :--- |
| **`B1` Aufzug Z** | SKR Pico `Z-MOT` (`TMC2209`, `16 µStep`, `2,0 mm/U`) | `Z-STOP` oben bei `Z = 292 mm` | `Z = 95,0 .. 290,0 mm` (Parkbucht `148,0 mm`) |
| **`B2` Teleskop Y** | SKR Pico `Y-MOT` (`TMC2209`, `16 µStep`, `40 mm/U`) | `Y-STOP` hinten in Parkbucht (`Y = 0 mm`) | `telY = 0,0 .. 390,0 mm` (`bridgeFrontY = 145..535 mm`) |
| **`B3` Quer-X** | SKR Pico `X-MOT` (`TMC2209`, `16 µStep`, `40 mm/U`) | `X-STOP` rechts im Schrank (`X = 360 mm`) | `crossX = 360,0 .. 0,0 mm` (neg. Fahrt = links zum P2S) |
| **`B5` Hakenschlitten** | USB-UART `/dev/ttyUSB0` (`STS3215` **ID 4**) | Software-Limit `0 .. 263 mm` + Schleppfehler | `102,4 Steps/mm` (`GT2 20T`, `0 mm` hinten → `263 mm` vorn) |
| **`B5` 12V-Magnet** | SKR Pico `FAN1 / HB-MOSFET` (`M106 S..` / `M107`) | Über Sicherung **`F2 2 A`** | `S255` (`1,5 s` Anzug) → `S140` (Halten) → `M107` (Aus) |
| **`B8` P2S-Türöffner** | Pi GPIO **`BCM 18`** (PWM `50 Hz`) | **`BCM 23`** (offen `115°`), **`BCM 24`** (zu `0°`) | Sanftanlauf `2° / 0,03 s` (`~2,2 s` je Fahrt) |
| **`B7` IPA-Wäsche** | Pi GPIO **`BCM 19`** (Walzen), **`BCM 13`** (5015), **`BCM 6`** (Pumpe) | Not-Halt-Kreis **`BCM 26`** (Hardware-EN trennt Motortreiber) | Nur bei Plattentemp. `≤ 36 °C`, max. `3 s` IPA-Dosis (`4 ml`) |

---

### C.5 Schritt-für-Schritt-Montage- & Kalibrieranleitung (`8` Bauschritte)

1. **Bauschritt 1 — Schrank-Grundrahmen (`B6`) bauen & ausrichten:**
   - Die `2020`-Profile zu `306 × 330 × 320 mm` verschrauben; mit `11 mm` Luft rechts neben den Bambu Lab P2S stellen (`X = 207..513 mm`, Vorderkante **`Y = 145 mm`** = `58 mm` hinter der P2S-Front, Rückwand **`Y = -185 mm`** = `18 mm` vor der P2S-Rückwand). **Nicht mit dem Drucker verschrauben** (Vibrationsentkopplung!).
2. **Bauschritt 2 — IPA-Waschstation (`B7`) & Dampfsperr-Trennboden einsetzen:**
   - Wanne (`4a/4b`) auf Sockel (`4g/4h`, `51 mm`) setzen, Fuge mit neutralem Silikon abdichten, `608ZZ`-Lager und Bürstenwalzen (`Ø24×246 mm`) bei `Z = 95 mm` einbauen, `2× N20`, Dosierpumpe, `250 ml`-Flasche und `5015`-Lüfter rechts außen montieren.
   - Danach die `4×` **`3g_neu` (`trennboden_halter_schacht.stl`)** und den `263×263×6 mm` Trennboden bei **`Z = 120..126 mm`** montieren — exakt kontrollieren, dass beide Seitenschächte (`X = 215,5..227` und `493..504,5`) auf der gesamten Höhe frei bleiben!
3. **Bauschritt 3 — Fachkämme (`2a/2b`) montieren:**
   - Die 4 Fachkamm-Ebenen (`Z = 185, 220, 255, 290 mm`) innen an den Schrankpfosten ausrichten; lichte Plattenführung exakt **`258,5 mm`** (`X = 231,5..488,5` mit `4,5 mm` Luft zu den `MGN12H`-Schachtwangen).
4. **Bauschritt 4 — Vertikalaufzug (`B1`) einbauen & einlaufen:**
   - Beide `300 mm MGN12H`-Schienen senkrecht an den vorderen Pfosten (`Z = 16..308`), beide `Tr8×2`-Spindeln mit **`3c_neu`** (`z_hubwange_links_rechts.stl`) und **`3d_neu`** (`z_synchron_spindelkopf.stl`) oben montieren, `GT2-640`-Endlosriemen über beide `20T`-Riemenscheiben und den oberen **`Z-NEMA17`** legen.
   - `z_reibbremse.stl` (`3l`) an die `Z`-Welle montieren und Federkraft so justieren, dass die Plattform stromlos nicht absinkt (`0,009 Nm`), der `NEMA17` aber ruckfrei verfährt (`3,39×` Reserve).
5. **Bauschritt 5 — `Y`- & `X`-Differential-Teleskop (`B2` & `B3`) montieren:**
   - In beide äußeren Schächte die `280 mm MGN12H`-Schienen + **`3e_neu`** (`y_teleskop_mittelsteg.stl`) mit dem `1:2`-Flaschenzugriemen einsetzen (`telY = 0..390 mm`), durch die vordere `260 mm`-Querbrücke (`X = 230..490`) auf Höhe `Z` starr verbinden (`front_tie` nur bei `Y = 131..144 mm`!).
   - Vorn auf die `260 mm`-Brücke die `250 mm MGN12H`-Schienen mit **`3f_neu`** (`x_teleskop_mittelbruecke.stl`) + `X-NEMA17` montieren (`crossX = 360 → 0 mm`).
6. **Bauschritt 6 — `B4` Alugabel & `B5` Hakenschlitten anbauen:**
   - `gabeltraeger.stl` (`3i`) am `X`-Laufwagen verschrauben; `2× 300×20×5 mm` Alu-Zinken + `MGN9H`-Schiene + `greiferschlitten.stl` (`3k`) mit `12V / 80 N`-Magnet + `STS3215` (ID 4, Multi-Turn) montieren.
   - Überprüfen: Eingefahren in **`Z_PARK = 148 mm`** liegt die Brückenvorderkante bei **`Y ≤ 145,0 mm`** (`0,0 mm` Überstand), nach oben `10,0 mm` unter Fach 1 (`180 mm`) und nach unten `10,0 mm` über dem Trennboden (`126 mm`).
7. **Bauschritt 7 — P2S-Dach-Türöffner (`B8`) anbringen (ohne Druckerumbau):**
   - `tuer_servohalter.stl` (`1a`) per `3M VHB`-Klebepad links oben aufs P2S-Dach (`-176,5, 205` Scharnier-Seite, **rechts neben dem 5"-Display**, Display bleibt 100 % frei!), `MG90S` vorher per `gpio_mechanik.py servo 10` auf Geschlossen-Winkel stellen, dann erst `tuer_klemmclip.stl` (`1c`) aufs Glas klipsen und `tuer_schubstange.stl` (`1b`) einhängen.
8. **Bauschritt 8 — Sichere Inbetriebnahme- & Referenzfahrt-Sequenz (`H1`–`H5`):**
   1. **`H1` Tür öffnen & Endschalter prüfen** (`BCM 23` bestätigt `115°` offen).
   2. **`H2` Haken einziehen:** `STS3215` ID 4 langsam auf `hook = 0 mm` (hintere Gabelkante) fahren.
   3. **`H3` `X` auf Schrank-Mitte nullen:** `G28 X` → `X = 360,0 mm` (Wagen komplett im Schrankrahmen `[230..490]`).
   4. **`H4` `Y` in Schrank einziehen:** Erst prüfen ob Höhe sicher in **`Z_PARK = 148 mm`**, oder `G28 Z` (wenn `Y` ausgefahren frei vor Schrank ist!) → `G28 Y` → `telY = 0,0 mm` (Überstand `0,0 mm`), dann auf **`Z = 148,0 mm`** parken.
   5. **`H5` Trockentest ohne Platte**, danach **1. scharfer Wechseltest mit `calibrating`-Geschwindigkeit (`30 %` Feedrate)** und Setzen von `calibrated: true`.
