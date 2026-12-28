# Changelog

Alle nennenswerten Änderungen an PrintLab. Versionsschema: siehe `docs/VERSIONING.md`.
PrintLab baut auf Bambuddy 1.2.5.7 auf (Herkunft und Lizenz: `NOTICE`).

## v2.13.0 (28.12.2026) — Abnahme am Drucker, eigene Druckplatten, Abfallbilanz

Die vorbereitete v2.12.1 ist nie erschienen, ihr Inhalt steckt hier mit drin.

**Bitte nach dem Update beachten:**

- **Shop, Kundenportal und Farm-Automatik sind ausgeblendet**, solange kein Profil gewählt ist: PrintLab startet jetzt im Hobby-Profil. Eine schon getroffene Wahl bleibt. Umstellen unter Einstellungen, es wird nichts gelöscht.
- **PETG-CF, PLA-CF und andere Fasermaterialien im AMS** wurden als PETG oder PLA eingetragen. Betroffene Fächer bitte einmal neu einrichten.

### Neu

- **Abnahme am Drucker** ([`AcceptanceCard.tsx`](frontend/src/components/settings/AcceptanceCard.tsx)): Unter Einstellungen → Einrichtung & Assistent steht eine feste Liste, was am eigenen Drucker einmal auszuprobieren ist, jeweils mit erwartetem Ergebnis. Funktionen, die dort noch nicht bestätigt sind, tragen das Kennzeichen „Erprobung“.
- **Sicherung auf USB-Stick oder NAS** ([`external_backup.py`](backend/app/services/external_backup.py)): Das Ziel lässt sich unter Einstellungen → Sicherung auswählen und mit „Jetzt sichern“ gleich prüfen. Der Datenträger muss unter `/media`, `/run/media` oder `/mnt` eingehängt sein. `PRINTLAB_BACKUP_TARGET` hat weiterhin Vorrang.
- **Eigene Druckplatten** ([`build_plates.py`](backend/app/services/build_plates.py)): Unter Einstellungen → Fehlererkennung lassen sich Platten anlegen, auch Nachbauten, mit eigener Betttemperatur, geeigneten Materialien und Fehlern, die PrintLab übergeht, solange die Platte als eingelegt gilt. Der Drucker meldet nicht, welche Platte liegt; PrintLab richtet sich nach dem zuletzt gestarteten Druck.
- **Objekte drehen, verschieben und kopieren** ([`SliceOrientationSection.tsx`](frontend/src/components/SliceOrientationSection.tsx)): Vor dem Slicen lassen sich einzelne Objekte drehen und verschieben. Bei 3MF-Dateien geht auch die Anzahl der Kopien und eine eigene Datei je Platte. Eine einzelne STL lässt sich drehen, aber nicht verschieben.
- **To-do-Liste der Warteschlange** ([`queue_todo.py`](backend/app/services/queue_todo.py)): zeigt auf einen Blick, worauf der Drucker wartet, etwa Platte räumen, Rolle einlegen oder Auftrag freigeben.
- **Eingelegtes zuerst** ([`loaded_first.py`](backend/app/services/scheduler/loaded_first.py)): Auf Wunsch druckt die Warteschlange zuerst, wofür das Filament schon eingelegt ist. Ab Werk aus.
- **Abfallbilanz** ([`filament_waste.py`](backend/app/services/filament_waste.py)): Die Statistik zeigt, wie viel Filament Farbwechsel und Spülturm gekostet haben, gemessen am G-Code. Ältere Drucke kommen nach dem Update nach und nach dazu.
- **Meldung „Druck pausiert“**: Neue Meldewege haben sie ab Werk aus, bestehende übernehmen die Einstellung von „Druckerfehler“.

### Behoben

- **Verbrauch bei Rollenwechsel** ([`tray_split.py`](backend/app/utils/tray_split.py), [`usage_tracker.py`](backend/app/services/usage_tracker.py)): Übernahm in einem mehrfarbigen Druck die Ersatzrolle, wurde der ganze Verbrauch dieser Farbe der ersten Rolle abgezogen. Jetzt bekommt jede Rolle ihren Anteil, auch wenn die Ersatzrolle eine andere Farbe hat. Das gilt für das eigene Lager und für Spoolman.
  - Bei abgebrochenen Drucken mit Spoolman bleibt es bei der bisherigen Abrechnung ohne Aufteilung.
- **Meldung beim Rollenwechsel** ([`spool_switch.py`](backend/app/services/spool_switch.py)): Übernimmt während des Drucks die Ersatzrolle, erscheint ein Hinweis mit leerem Fach, Ersatzfach und Restmenge. Über Telegram, E-Mail und die anderen Meldewege kommt er, wenn dort „Filament niedrig“ eingeschaltet ist.
- **Kiosk-Tasten** ([`kiosk.py`](backend/app/api/routes/kiosk.py), [`KioskModePage.tsx`](frontend/src/pages/KioskModePage.tsx)): Der „Not-Halt“ meldete Erfolg, ohne dass das sicher war, und andere Tasten blieben ohne Wirkung. Die Tasten führen jetzt aus, was sie melden, sonst erscheint ein Fehler. Die rote Taste heißt „Druck stoppen“, weil sie genau das tut.
- **Kiosk-Anzeige**: Zustand, Fortschritt, Temperaturen und Schichten stammen jetzt vom Drucker. Vorher standen dort feste Ersatzwerte.
- **PETG-CF, PLA-CF und andere Fasermaterialien** ([`printerFilamentTypes.ts`](frontend/src/utils/printerFilamentTypes.ts)): Beim Einrichten eines AMS-Fachs wurden sie als PETG oder PLA eingetragen. **Betroffene Fächer bitte einmal neu einrichten.**
- **Warteschlange**: Fehlt die SD-Karte oder lehnt der Drucker einen Auftrag ab, steht das jetzt am Auftrag. Erneutes Einreihen übernimmt alle Einstellungen. Meldet sich das AMS kurz nicht, geht die Fachzuordnung nicht mehr verloren.
- **3D-Ansicht**: Gedrehte Teile erscheinen richtig herum.

### Technik

- Tests für die Druckbefehle Stopp, Motoren und Lüfter. Stapel-Routen, FTP-Typen und der Sicherungsbereich der Einstellungen liegen in eigenen Dateien.
- Geprüft mit Tests und nachgestellten Druckerdaten, **nicht an einem echten P2S**. Dafür ist die Abnahmeliste da.

## v2.12.0 (27.12.2026) — Ersatzrolle und Fehler vorab ignorieren

- **Ersatzrolle festlegen** ([`spool_backup.py`](backend/app/services/spool_backup.py), [`SpoolBackupSection.tsx`](frontend/src/components/SpoolBackupSection.tsx)): Im Fenster „AMS Filament Backup“ lässt sich für jedes Fach wählen, welche Rolle übernimmt, wenn es während des Drucks leer wird. Den Wechsel macht der Drucker selbst, ohne Pause.
  - Das Material muss gleich sein, Farbe und Marke dürfen abweichen.
  - Erlaubt die Drucker-Firmware eine freie Wahl, trägt PrintLab die Ersatzrolle dort ein. Sonst übernimmt das Ersatzfach die Angaben der ersten Rolle, bis die Ersatzrolle aufgehoben wird. Rollen mit Bambu-Chip gehen auf diesem zweiten Weg nicht.
  - Der Rest der Ersatzrolle zählt mit, wenn PrintLab vor dem Druck prüft, ob das Filament reicht.
- **Fehler vorab ignorieren** ([`fault_auto_ignore.py`](backend/app/services/fault_auto_ignore.py), [`FaultAutoIgnoreCard.tsx`](frontend/src/components/FaultAutoIgnoreCard.tsx)): Unter Einstellungen → Fehlererkennung lässt sich je Drucker einschalten, bei welchen Fehlern PrintLab ohne Nachfrage weiterdruckt: falsche Platte, Plattenmarkierung, keine Platte erkannt, Kamera, erste Schicht, Spaghetti. Ab Werk ist alles aus.
  - Höchstens dreimal je Fehler und Druck, danach erscheint das Fehlerfenster wie gewohnt. Die letzten ignorierten Fehler stehen darunter.
  - Fehler an Heizung, Motoren, Tür oder Düse und Gegenstände auf dem Druckbett sind ausgenommen.
- **Verzogene Ecke an runden und sechseckigen Teilen** ([`model_maker.py`](backend/app/services/model_maker.py)): Auf ARM-Windows mit x64-Python waren Zylinder, Kegel und Sechskante aus der Modell-Werkstatt verformt. **Dort erzeugte Teile bitte neu erzeugen.**
- Ersatzrolle und vorab ignorierte Fehler sind mit Tests und einem nachgestellten Drucker geprüft, nicht an einem echten P2S.

## v2.11.1 (25.12.2026) — Richtige Druckplatte beim Slicen

- **Falsche Druckplatte beim Slicen** ([`slicer_cli.py`](backend/app/services/slicer_cli.py)): „Smooth PEI Plate“ und „Cool Plate SuperTack“ kamen beim Slicer als „Cool Plate“ an. PETG brach mit „Filaments are not compatible with the plate type“ ab, PLA wurde ohne Hinweis mit zu kaltem Bett geslict. **Damit geslicte Dateien bitte neu slicen.**
- **Verständliche Meldung**, wenn ein Material auf der gewählten Druckplatte nicht erlaubt ist: Sie nennt Material, Platte und die passenden Platten.

## v2.11.0 (24.12.2026) — Druckerfehler direkt entscheiden

- **Fehlerfenster auf jeder Seite** ([`FaultWatcher.tsx`](frontend/src/components/FaultWatcher.tsx), [`HMSErrorModal.tsx`](frontend/src/components/HMSErrorModal.tsx)): Bei einer Störung öffnet sich das Fenster einmal von selbst, egal welche Seite gerade offen ist. Zur Wahl stehen „Ignorieren und weiterdrucken“, „Druck stoppen“ oder „Meldung schließen“. Ignorieren und Stoppen fragen vorher nach. Das Fenster erscheint nur für Benutzer, die Drucker steuern dürfen.
  - Hat der Drucker den Druck bereits abgebrochen, lässt sich der Fehler nicht ignorieren. PrintLab weist darauf hin.
  - Knöpfe ohne Wirkung werden nicht mehr angezeigt.
- **Fehlende Fehlermeldungen** ([`status_report_mixin.py`](backend/app/services/mqtt/status_report_mixin.py)): Der Drucker meldet Störungen auf zwei Wegen, die sich bisher gegenseitig überschrieben. Jetzt erscheinen beide.
- **Meldungen löschen** schließt auch das Fenster am Drucker.
- Die Fehlerauswahl ist mit Tests und Beispieldaten geprüft, nicht an einem echten Drucker.

## v2.10.0 (24.12.2026) — Neue Zeitleiste

- **Zeitleiste der Warteschlange** ([`queue_timeline.py`](backend/app/services/queue_timeline.py), [`QueueTimelineGantt.tsx`](frontend/src/components/QueueTimelineGantt.tsx)): Tage und Uhrzeiten, Name und Zeiten direkt im Balken, Zeitraum von 6 Stunden bis 7 Tagen, bis zu 30 Tage zurückblättern und eine Listenansicht. Ein Klick zeigt Dauer, Filament, Fehlergrund und den Link ins Archiv. Je Drucker steht dabei, wann er frei wird und wie stark er ausgelastet ist.
  - Die Vorschau berücksichtigt jetzt Priorität, geplante Startzeit und die Restzeit des Druckers. Am Drucker gestartete Drucke erscheinen ebenfalls.
  - Die Texte waren immer englisch und folgen jetzt der eingestellten Sprache.
  - Wer nur eigene Aufträge sehen darf, sieht fremde nur noch als belegte Zeit.
- **Anmeldung ab Werk Pflicht** ([`auth_policy.py`](backend/app/core/auth_policy.py)): **Wer PrintLab bisher ohne Anmeldung betreibt, muss sie nach dem Update auf der Seite `/setup` einrichten.** Bis dahin ist die Schnittstelle gesperrt. `PRINTLAB_REQUIRE_AUTH=0` schaltet die Pflicht ab.
- **Not-Halt am Raspberry Pi** ([`gpio_hardware.py`](backend/app/services/gpio_hardware.py)): Der Taster war wirkungslos, und auch der Not-Halt in der Software stoppte keinen Drucker. Beides ist behoben, ebenso die Pausetaste. Der Taster ist weiterhin ab Werk ausgeschaltet. Anschluss: Öffner zwischen GPIO 26 und 3,3 V. Ist er eingeschaltet, aber nicht angeschlossen, löst der Not-Halt aus.
- **Störungen am ruhenden Drucker** werden sofort gemeldet. Bisher konnten sie warten, bis sich ein anderer Wert änderte.
- **Shop-Aufträge**: Wiederholt zugestellte Bestellungen drucken und reservieren nicht mehr doppelt. Die Auftragsverfolgung zeigt den echten Stand. Die Webhook-Befehle `stop` und `cancel` funktionieren wieder.
- **Waage, Auswerfer, Handscanner und Farm-Verbund** arbeiten mit echten Werten statt mit simulierten.
- **Dateimanager**: Ordner lassen sich verschieben, per Menü oder Ziehen. Mehrere markierte Dateien lassen sich als einzelne Druckaufträge einreihen.
- **Spulen** merken sich Zeitpunkt, Temperatur und Dauer der letzten Trocknung.
- **Etiketten** drucken auch polnische, kyrillische, griechische, chinesische, japanische und koreanische Zeichen.
- **Kleineres**: Der Kammerlüfter der H2-Serie heißt jetzt Abluft. `SIDECAR_BIND` bindet die Ports des Slicer-Containers an eine Adresse. Mehrere sehr große Quelldateien sind aufgeteilt.
- Not-Halt, Waage und Auswerfer sind nur mit Tests geprüft, nicht an echter Hardware.

## v2.9.0 (22.12.2026) — Rest drucken

- **Rest drucken** ([`print_remainder.py`](backend/app/services/print_remainder.py), [`RemainderModal.tsx`](frontend/src/components/RemainderModal.tsx)): Bei abgebrochenen Drucken steht im Archiv jetzt ein Scheren-Knopf. PrintLab trennt das Originalmodell in der Abbruchhöhe, und nur der fehlende obere Teil wird gedruckt und angeklebt. In vier Testmodellen mit Abbruch bei 65 % sank die Druckzeit laut Slicer etwa auf die Hälfte.
  - Die Höhe ist aus der letzten Schicht vorbelegt und lässt sich korrigieren. Nachmessen lohnt sich: Bei verstopfter Düse zählt der Drucker weiter. Drucke von vor v2.9.0 kennen ihre letzte Schicht nicht, dort muss die Höhe gemessen werden.
  - Auf Wunsch kommen Löcher für Passstifte aus 1,75-mm-Filament dazu, samt Bohrschablone für das gedruckte Teil.
  - Nötig ist das Original als STL oder 3MF. PrintLab sucht es selbst und warnt, wenn es nicht zum Druck passt. Nacheinander gedruckte Teile („Nach Objekt“) werden nicht unterstützt.
- **Sicherheitsupdate**: `es-toolkit` (Teil der Diagramme) auf 1.53.1 angehoben, wegen [GHSA-mc5p-3gj7-h877](https://github.com/advisories/GHSA-mc5p-3gj7-h877).

## v2.8.0 (22.12.2026) — Kleiner Spülturm

- **Kleiner Spülturm** ([`low_prime_tower.py`](backend/app/services/low_prime_tower.py)): Neuer Schalter im Slice-Fenster bei mehreren Filamenten. Der Turm wächst nur noch in Schichten mit Filamentwechsel. Bei einem 100 mm hohen Testteil war er 2 statt 90 mm hoch; laut Slicer sinkt der Druck von 169 auf 133 Minuten und von 61 auf 43 g. Weil die Düse dafür neben dem Modell nach unten fährt, prüft PrintLab am fertigen G-Code den Abstand zu Druckkopf und Querstange und verschiebt Modell oder Turm bei Bedarf. Reicht der Platz nicht oder wechselt das Filament in den meisten Schichten, wird der Turm stattdessen schmaler.
- **„No sparse layers“ entschärft**: Die gleichnamige Option von OrcaSlicer 2.4.2 druckt in der Luft und fährt die Düse beim letzten Wechsel durch das Modell. PrintLab gibt sie nicht mehr an den Slicer weiter, sondern baut den niedrigen Turm selbst.

## v2.7.0 (22.12.2026) — Stützen mit Trennschicht

- **Stützen mit Trennschicht** ([`support_interface.py`](backend/app/services/support_interface.py)): Neuer Schalter im Slice-Fenster. Die letzten Stützschichten vor dem Modell kommen dann aus einem zweiten Material, zum Beispiel PETG bei PLA. Weil beide kaum aneinander haften, liegt die Trennschicht ohne Luftspalt an. PrintLab stellt Stützen, Spülturm und Spülmenge ein und verschiebt die Düsentemperaturen in den Bereich, den beide Filamente vertragen. Materialien, die mit dem Modell verschweißen, werden abgelehnt.
- **„Gerätemodell inkompatibel“ (0500-4037) behoben** ([`slicer_cli.py`](backend/app/services/slicer_cli.py)): Die Druckdatei nennt jetzt den internen Modellcode, den der Drucker erwartet (beim P2S `N7`), statt des Namens. Bei Vorlagen für einen anderen Drucker, etwa den Kalibrierdrucken, steht jetzt der gewählte Drucker in der Datei. Früher geslicte Dateien bitte neu slicen.
- **Verbrauch je Filament**: Bei mehrfarbigen Drucken steht der Verbrauch jetzt beim richtigen Filament. Bisher wurde alles dem ersten zugeschrieben, das zweite galt als unbenutzt.
- **Zwei-Faktor-Anmeldung**: Ein benutzter Code gilt jetzt endgültig als verbraucht. Bisher ließ er sich kurz nach dem Wechsel des 30-Sekunden-Fensters noch einmal verwenden.

## v2.6.1 (22.12.2026) — Eigener Drucker vorgewählt, Filamente aller Hersteller

- **Slice-Fenster wählt den eigenen Drucker vor** ([`slicePresetPicker.ts`](frontend/src/utils/slicePresetPicker.ts)): Vorausgewählt ist jetzt der in PrintLab eingerichtete Drucker mit der eingebauten Düse. Bisher stand bei Dateien ohne Druckerangabe, etwa den Kalibrierdrucken, irgendein Profil aus der Liste. Die Angabe in der Datei zählt nur noch, wenn sie zu einem eigenen Drucker und dessen Düse passt.
- **Filamentprofile aller Hersteller** ([`slicer_filaments.py`](backend/app/services/slicer_filaments.py)): Neben Bambu Lab stehen jetzt die Profile zur Wahl, die OrcaSlicer mitbringt, zum Beispiel SUNLU, eSUN, Polymaker, Overture und Elegoo. Marken aus dem eigenen Spulenlager stehen unter „Standard“ oben.
- **Düsen 0,2, 0,6 und 0,8 mm am P2S**: Dafür gibt es jetzt passende Prozessprofile. Mit der 0,2er Düse brach das Slicen bisher ab.

## v2.6.0 (22.12.2026) — Eingebaute Kalibrierdrucke

- **Kalibrierung als eigener Menüpunkt mit eingebauten Testdrucken** ([`calibration_models.py`](backend/app/services/calibration_models.py), [`CalibrationPage.tsx`](frontend/src/pages/CalibrationPage.tsx)): „Kalibrierung“ steht jetzt in der Seitenleiste unter „Drucken“. Alle vier Testdrucke stecken in PrintLab; ein Klick auf „Testdruck starten“ legt die Datei ab und öffnet das Slice-Fenster. MakerWorld und ein Konto dort sind nicht mehr nötig. Es sind eigene Modelle, weil die Vorlagen von MakerWorld nicht weitergegeben werden dürfen. Schon geladene MakerWorld-Vorlagen werden weiter erkannt.
  - Den Temperaturturm gibt es für PLA, PETG, ABS und ASA. Passt das gewählte Filament nicht zur Beschriftung, lehnt PrintLab das Slicen mit einem Hinweis ab.
  - Beim Fluss der ersten Schicht (88 bis 112 %) und beim Glätten (10 bis 25 % Fluss, 20 bis 80 mm/s) hat jedes Feld seine eigenen Slicer-Werte, die als Zahl darauf stehen.

## v2.5.0 (22.12.2026) — Kalibrier-Assistent & Modell-Werkstatt

- **Modell-Werkstatt** ([`model_maker.py`](backend/app/services/model_maker.py), [`ModelMakerPage.tsx`](frontend/src/pages/ModelMakerPage.tsx)): Neue Seite, die druckfertige Teile baut. Acht Vorlagen mit einstellbaren Maßen: Schraube und Mutter mit echtem ISO-Gewinde (M3 bis M30), Unterlegscheibe, Abstandshalter, Box mit Deckel, Schild mit Text, Wandhaken und Winkel. Klare Wünsche wie „M8 Schraube 30 mm“ versteht das Textfeld ohne KI. Freie Beschreibungen übersetzt das Modell des KI-Assistenten in eine geprüfte Liste aus Grundkörpern; Code vom Modell wird nie ausgeführt. Wie gut der Entwurf ist, hängt vom Modell ab, kleine Modelle schaffen nur einfache Formen. Das Ergebnis lässt sich ansehen, in den Dateien speichern und direkt slicen. Neue Abhängigkeit: `manifold3d`.
- **Kalibrier-Assistent** ([`slice_calibration.py`](backend/app/services/slice_calibration.py), [`CalibrationCard.tsx`](frontend/src/components/calibration/CalibrationCard.tsx)): Vier Testdrucke von MakerWorld sind fest hinterlegt: [Temperaturturm](https://makerworld.com/en/models/54325), [Fluss der ersten Schicht](https://makerworld.com/en/models/1096452), [Testblock für Fäden, Überhang und Passung](https://makerworld.com/en/models/1451728) und [Glätten](https://makerworld.com/en/models/175615). Ist einer davon fertig gedruckt, öffnet sich ein Fenster für das Ergebnis. PrintLab trägt die Werte danach bei jedem Slice mit diesem Material und dieser Düse ein, wahlweise nur für ein Filamentprofil, ein Druckermodell oder eine Druckplatte. Der genaueste Eintrag gewinnt; was im Slice-Fenster von Hand eingestellt wird, hat Vorrang.
  - Der Temperaturturm enthält selbst keine Temperaturwechsel. PrintLab baut sie beim Slicen für PLA, PETG, ABS und ASA ein.
  - Vorschläge unter „Einstellungen → Workflow“ nennen den nächsten Test, einen besten Wert am Rand des Turms und Tests, die nach einer neuen Temperatur wiederholt werden sollten. Der vorige Wert bleibt sichtbar.
  - Nicht betroffen sind Slices mit den Einstellungen aus der Datei („Eingebettete Einstellungen der Datei verwenden“) und Slices im Browser. Glättwerte wirken nur, wenn Glätten eingeschaltet ist.

## v2.4.1 (22.12.2026) — Signiertes Release & Sicherheitsupdate

Inhaltlich wie v2.4.0. Der Tag v2.4.0 wurde ohne Signatur veröffentlicht; Geräte mit eingerichteter Signaturprüfung lehnen ihn ab. Bitte direkt auf v2.4.1 aktualisieren.

- **CSV-Vorschau:** `papaparse` 5.7.2 schließt CVE-2026-127056. Eine präparierte CSV-Datei konnte den Browser-Tab blockieren.
- **Pillow (CVE-2026-137940):** Betroffen ist nur `ImageMath`, das PrintLab nicht benutzt; eine korrigierte Pillow-Version gibt es noch nicht. Die Ausnahme in der Sicherheitsprüfung ist dokumentiert, ein Test schlägt an, falls `ImageMath` doch einmal verwendet wird.

## v2.4.0 (22.12.2026) — Rückfragen im Slice-Berater, Auto-Slice per Drag & Drop, LFM3 & Slicing-Korrekturen

- **Rückfragen im KI-Slice-Berater** ([`slice_advisor.py`](backend/app/services/slice_advisor.py), [`SliceAdvisor.tsx`](frontend/src/components/slicer/SliceAdvisor.tsx)): Lässt die Beschreibung etwas Wichtiges offen, fragt der Berater mit festen Antworten nach, höchstens drei Fragen auf einmal: ob das Teil Last trägt, ob die Last dauerhaft wirkt (nur bei PLA, wegen Kriechen), wo es benutzt wird, was wichtiger ist (Oberfläche oder Tempo) und ob es Überhänge hat. Gefragt wird nur, was der Text offen lässt und den Vorschlag ändern würde. Jede Antwort rechnet den Vorschlag sofort neu, ohne das Sprachmodell erneut zu fragen; Antworten zählen mehr als Stichwörter. Fragen lassen sich überspringen, Antworten per Klick zurücknehmen.
- Die Kriech-Warnung für PLA richtet sich jetzt nach der Antwort: bei viel Last, außer sie wirkt nur kurz, und bei wenig Last, wenn sie dauerhaft wirkt.
- **Auto-Slice: Modell auf die Druckerkarte ziehen** ([`auto_slice.py`](backend/app/services/auto_slice.py), [`AutoSliceDialog.tsx`](frontend/src/components/AutoSliceDialog.tsx)): Eine STL- oder 3MF-Projektdatei auf einer Druckerkarte öffnet ein kleines Fenster mit optionaler Notiz („Wandhalter, trägt 3 kg“). PrintLab nimmt die Profile vom letzten Slicen für dieses Druckermodell, passt sie über den Slice-Berater an die Notiz an, slict im Hintergrund und reiht den Druck mit „Start per Klick“ ein. Gedruckt wird nie von allein. Die Meldung danach nennt die geänderten Einstellungen und führt zur Warteschlange. Vorlieben wie „schnell“ oder „schön“ zählen nur, wenn sie in der Notiz stehen; das Sprachmodell liefert nur Sachangaben wie Last oder Hitze. Gibt es für das Druckermodell noch keine gespeicherten Slice-Einstellungen, sagt das Fenster das und bietet den Slice-Dialog an. Die Idee stammt aus Mirdain Forward („Gwaith auto-slice“), hier ohne Konto und Cloud.
- **LFM3 als lokales KI-Modell** ([`assistant_autoconfig.py`](backend/app/services/assistant_autoconfig.py), [`KI-EINRICHTUNG.md`](docs/KI-EINRICHTUNG.md)): Neuer Standard ist `lfm3` (Liquid AI, 1,7 Mrd. Parameter) für Assistent und Slice-Berater, `lfm3-vl:2b` für die KI-Fehlererkennung. Im Test prüfte LFM3-VL ein Kamerabild auf dem Laptop in 3 s statt 85–150 s mit `qwen2.5vl:3b`, auf dem Pi 5 in rund 14 s, und LFM3 antwortet im Chat in brauchbarem Deutsch. Beim Slice-Berater ist `qwen2.5:1.5b` schneller, weil es den Anfang der Anweisung zwischenspeichern kann; die Anleitung nennt die Messwerte. Ein schon eingerichteter PrintLab behält sein Modell, bis man es umstellt; `werkzeuge/ki_einrichten.sh` lädt beide neuen Modelle.
- Der Slice-Berater übernimmt keine geratenen Werte mehr: Füllt das Modell einfach alle Felder aus oder nennt es „schnell“ und „genau“ zugleich, zählen nur die Last und klare Ja-Werte.
- **Fehlerbehebungen:**
  - Denkmodelle `lfm3`, `gemma4` und `qwen3-vl` denken nicht mehr ungebremst nach und antworten nicht mehr leer ([`assistant_llm.py`](backend/app/services/assistant_llm.py)).
  - Slicen: Die mitgelieferten Profile „Optimal“, „Fine“, „Extra Fine“, „Draft“ und „Strength“ wurden alle als 0,20 mm Standard geslict. Sie bauen jetzt auf den echten P2S-Profilen auf; eigene Profile übernehmen ihr Elternprofil, und ein unbekanntes Profil wird gemeldet statt ersetzt ([`slicer_cli.py`](backend/app/services/slicer_cli.py)).
  - Slicen: Eine bereits geslicte 3MF wird mit neuen Einstellungen wirklich neu geslict, statt den alten G-Code zurückzugeben. Enthält sie nur G-Code oder fehlt die gewählte Platte, sagt PrintLab das ([`builtin_slicer.py`](backend/app/services/builtin_slicer.py)).
  - Slicen: 3MF-Dateien aus einem neueren Bambu Studio, zum Beispiel von MakerWorld, werden nicht mehr mit „Returncode 232 … return -24“ abgelehnt ([`slicer_cli.py`](backend/app/services/slicer_cli.py)).
  - Slicen: Die Fehlermeldung nennt den eigentlichen Grund, zum Beispiel ein zu großes Modell, und nicht mehr den Fehler eines Wiederholversuchs ohne die gewählten Profile.
  - Ein Modell, das als `lfm3` eingetragen ist und von Ollama als `lfm3:latest` gemeldet wird, gilt jetzt als vorhanden (vorher zeigte der Status „Modell fehlt“).

## v2.3.0 (13.12.2026) — Neu slicen bei falscher Platte, KI-Slice-Berater, Schrägen-Vorschau & Schichtanalyse, die aus gelungenen Drucken lernt

- **Normalprofil für die Schichtanalyse** ([`layer_inspection_profile.py`](backend/app/services/layer_inspection_profile.py), [`LayerInspectionCard.tsx`](frontend/src/components/LayerInspectionCard.tsx)): Die Schichtanalyse merkt sich die Messwerte erfolgreich beendeter Drucke je Drucker und pausiert nur noch, wenn ein Bild deutlich davon abweicht (98. Perzentil bei ähnlichem Fortschritt + Abstand). Fehlgeschlagene und abgebrochene Drucke zählen nicht.
- **Lernphase:** Bis zwei gelungene Drucke im Profil sind, wird nie pausiert; höchstens eine Meldung pro Druck, ohne Fehlerbild und KI-Scan.
- **Fehlalarm melden und Profil zurücksetzen** direkt in der Karte; eine rote Warnung erscheint, wenn das Profil keine Erkennung mehr zulässt (Prüfrahmen liegt z. B. auf einer strukturierten Platte).
- **KI-Slice-Berater im Slice-Dialog** ([`slice_advisor.py`](backend/app/services/slice_advisor.py), [`SliceAdvisor.tsx`](frontend/src/components/slicer/SliceAdvisor.tsx)): Kurz beschreiben, was das Teil können muss („Wandhalter, trägt 3 kg, warme Garage“), und PrintLab schlägt Wände, Füllung, Stützen usw. mit Begründung vor. Das lokale Modell ordnet nur die Anforderungen ein, die Werte kommen aus festen Regeln; übernommen wird erst per Klick. Ohne KI-Server zählen Stichwörter. Warnt, wenn das gewählte Material nicht passt.
- **Schrägen-Vorschau (Versuch)** ([`nonplanarPreview.ts`](frontend/src/lib/nonplanarPreview.ts), [`NonplanarPreview.tsx`](frontend/src/components/slicer/NonplanarPreview.tsx)): Zeigt am Modell, wo Treppenstufen entstehen und wo die Düse einer Schräge folgen könnte, ohne dass der Druckkopf anstößt (Maße aus dem Druckerprofil). Reine Anzeige, es entsteht kein nicht-planarer G-Code.
- **Falsche Druckplatte: direkt neu slicen** ([`plate_type.py`](backend/app/services/plate_type.py), [`PlateMismatchDialog.tsx`](frontend/src/components/plate/PlateMismatchDialog.tsx)): Pausiert der Drucker, weil die Platte nicht zur Datei passt, meldet PrintLab das auf jeder Seite, auf der Druckerkarte und im Fehlerfenster. Im Menü die eingelegte Platte wählen, und PrintLab slict mit denselben Einstellungen neu; sind sie nicht gespeichert, öffnet sich das Slice-Fenster mit dieser Platte. Der alte Druck wird erst per Klick abgebrochen, der neue startet nie von allein.
- **Warnung vor dem Druck:** PrintLab merkt sich je Drucker die zuletzt benutzte Platte und warnt im Druckfenster, wenn die Datei für eine andere geslict ist. Das ist ein Hinweis und keine Messung, denn der Drucker meldet nicht, welche Platte liegt.
- **Mehr Fehler erkannt, in deiner Sprache** ([`hms_errors.py`](backend/app/services/hms_errors.py), [`fault_notification.py`](backend/app/services/fault_notification.py)): Der Fehlerkatalog kennt rund 2.000 Codes mehr. Fehlertexte erscheinen in der eingestellten Sprache, soweit Bambu Lab sie übersetzt hat, auch in Benachrichtigungen.
- **Druckschritte mit Dauer und Verlauf** ([`print_steps.py`](backend/app/services/print_steps.py), [`PrintStepLine.tsx`](frontend/src/components/PrintStepLine.tsx)): Druckerkarte und Stream-Overlay zeigen übersetzt, was der Drucker gerade macht. Die Karte zeigt auch, wie lange schon, markiert ungewöhnlich lange Schritte und öffnet per Klick den Verlauf des Drucks. Nach einem Neustart von PrintLab beginnt der Verlauf neu.
- **Größere Ansicht auf dem Handy** ([`index.css`](frontend/src/index.css), [`useIsPhoneScreen.ts`](frontend/src/hooks/useIsPhoneScreen.ts)): Schrift, Symbole, Knöpfe und Abstände sind auf Handys rund 18 % größer und richten sich nach der im Browser eingestellten Schriftgröße. Druck- und Slice-Fenster nutzen die Breite besser, und Knopfleisten, die auf schmalen Bildschirmen über den Rand ragten, brechen um. PC, Tablet und Stream-Overlay behalten ihre Schriftgröße.
- **Fehlerbehebungen:**
  - KI-Assistent: Bei Denkmodellen (`qwen3`, `qwen3.5`) schaltete PrintLab das Nachdenken an Ollamas `/v1`-Schnittstelle nicht wirklich ab. Antworten dauerten unnötig lange oder kamen leer zurück ([`assistant_llm.py`](backend/app/services/assistant_llm.py)).
  - Nach einer Auto-Pause und dem Fortsetzen pausierte jeder einzelne weitere Treffer sofort erneut; der Zähler beginnt jetzt wieder bei null ([`layer_inspection.py`](backend/app/services/layer_inspection.py)).
  - Wenige verstreute Kanten (frühe Schichten, Staub, Plattenstruktur) gelten nicht mehr als Filament-Salat: Mindest-Kantendichte 0,03 ([`spaghetti_detector.py`](backend/app/services/spaghetti_detector.py)). Wirkt auch auf die Edge-Pipeline und den Modus „edge_only“ der lokalen KI-Überwachung (außer bei Schwellwert 0).

## v2.2.0 (07.12.2026) — Wartungsprotokoll, WLED, Any-model-Verteilung, Etikettendrucker, Alembic & Sicherheits-Härtung

- **Wartungsprotokoll** ([`maintenance.py`](backend/app/api/routes/maintenance.py), [`MaintenanceLogModal.tsx`](frontend/src/components/MaintenanceLogModal.tsx)): Jede erledigte Wartung landet mit Zeitpunkt, Person und optionalem Kommentar im Protokoll; Export als CSV je Drucker oder für alle, Aufräumen nach Alter oder Drucker. Bestehende Wartungsdaten werden beim Update übernommen.
- **WLED-Lichtsteuerung** ([`wled.py`](backend/app/services/wled.py), [`WLEDSettings.tsx`](frontend/src/components/WLEDSettings.tsx)): Neuer Einstellungs-Tab „WLED“: je Drucker einem Zustand (druckt, fertig, Fehler, Platte räumen …) ein WLED-Preset zuordnen, Verbindung und Preset direkt testen.
- **Any-model-Aufträge verteilen sich gezielter**: nur an Drucker mit passender Düse, Reihenfolge wählbar, und der Aufwecker nimmt den Drucker mit den wenigsten Druckstunden.
- **Etikettendrucker und Live-Barcode-Scanner** für Spulen und Inventar; Spulen behalten beim CSV-Umzug ihre IDs.
- **MQTT-Relay** meldet Tür, Extruder, Filamente und HMS und setzt einen Last Will am Broker.
- **Datenbank:** Alembic ist jetzt der einzige Migrationsweg.
- **Fehlerbehebungen:**
  - Die Auto-Pause der Schichtanalyse und der Erste-Schicht-Prüfung meldete „Automatisches Pausieren fehlgeschlagen“, obwohl pausiert wurde ([`layer_inspection.py`](backend/app/services/layer_inspection.py)).
  - Ein virtueller Drucker mit fester Bind-IP startet nach dem Booten von selbst, sobald WLAN/DHCP die Adresse vergeben hat ([`bind_wait.py`](backend/app/services/virtual_printer/bind_wait.py)).
  - Drucker, die sich neu verbinden, hängen nicht mehr im Upload-Backoff; Spulen-Zuordnungen überstehen einen Reconnect mitten im Druck; lange Uploads warten auf die vollständige Datei.
  - HMS-Meldungen kommen nach einem Neustart nicht erneut; ein Druck, der vor der ersten Schicht endet, bucht kein Filament ab; eine abgebrochene Kamera-Ansicht blockiert keinen CPU-Kern mehr.
- **Sicherheit & Robustheit:** Passkeys, Tracking-Secret und Backup-Wiederherstellung gehärtet; Downloads mit Prüfsumme; Rolle folgt der Gruppe „Administrators“; Deploy-Vorlagen (Proxmox, TrueNAS, Unraid, systemd) verlangen eine Anmeldung; Hintergrund-Tasks werden beim Beenden sauber abgebrochen.

## v2.1.0 (05.12.2026) — Start-G-Code-Treue, Bundle-Diät, Modulare Architektur, WebAuthn/Passkeys, ZUGFeRD PDF/A-3b, WebRTC & Playwright-E2E

- **Slicer- & Start-G-Code-Zuverlässigkeit (BBL-Vererbung, Priming & Düsen-Zuordnung)**:
  - Vererbungs- (`inherits`) und `;===== ... =====`-Include-Auflösung inkl. Düsen-Suffixen, Cool-Plate-Mapping (`Cool Plate (SuperTack)`) sowie vollständiger Start-G-Code-, Purge-/Extrusions- und `first_layer_print_sequence`-Übernahme im CLI- und Browser-Slicer ([`slicer_cli.py`](backend/app/services/slicer_cli.py), [`builtin_slicer.py`](backend/app/services/builtin_slicer.py), [`gcode_container.py`](backend/app/utils/gcode_container.py), [`browserSlice.ts`](frontend/src/lib/browserSlice.ts)).
  - Pre-Flight-G-Code-Prüfung ([`slice_output_check.py`](backend/app/services/slice_output_check.py)) vor der Auslieferung sowie verteilter Slicer-Worker-Pool ([`slicer_worker_pool.py`](backend/app/services/slicer_worker_pool.py)).
- **Frontend-Bundle-Diät & HTTP-Kompression**:
  - `5,35 MB`-Katalogdaten aus dem JS-Client-Bundle entfernt; Browser-Slicer lädt Katalog-Profile bedarfsbezogen über `GET /api/v1/slicer/catalog-profile` ([`slicer_presets.py`](backend/app/api/routes/slicer_presets.py), [`slicer_endpoints.ts`](frontend/src/api/slicer_endpoints.ts)) — Produktions-Assets unter `static/` von `43,8 MB` auf `38,83 MB` reduziert.
  - `GZipMiddleware(minimum_size=500)` in [`main.py`](backend/app/main.py) aktiviert; `sw.js` automatisch mit Release-Cache-Stempel gebaut.
- **Modulare Zerlegung & Alembic-Baseline**:
  - [`database.py`](backend/app/core/database.py) (`6.210 -> 653` Zeilen) in [`db_migrations_helpers.py`](backend/app/core/db_migrations_helpers.py), [`db_migrations_legacy.py`](backend/app/core/db_migrations_legacy.py), [`db_migrations_legacy_b.py`](backend/app/core/db_migrations_legacy_b.py) und [`db_seeders.py`](backend/app/core/db_seeders.py) aufgeteilt; [`alembic.ini`](alembic.ini) & Baseline-Revision [`20261205_001_baseline_v2_0_70.py`](backend/alembic/versions/20261205_001_baseline_v2_0_70.py) ergänzt.
  - [`bambu_mqtt.py`](backend/app/services/bambu_mqtt.py) (`7.219 -> 6.133` Zeilen) um [`commands_mixin.py`](backend/app/services/mqtt/commands_mixin.py) entlastet; [`SettingsPage.tsx`](frontend/src/pages/SettingsPage.tsx) (`5.756 -> 4.972` Zeilen) und [`PrinterCard.tsx`](frontend/src/pages/PrinterCard.tsx) (`4.935 -> 4.501` Zeilen) in Sektionskomponenten zerlegt.
- **Sicherheit, Auth & Compliance**:
  - **WebAuthn / Passkeys (FIDO2)** mit CBOR-/COSE-(ES256/RS256)-Verifikation, `signCount`-Replay-Schutz und Einstellungs-Karte ([`webauthn_service.py`](backend/app/services/webauthn_service.py), [`webauthn.py`](backend/app/api/routes/webauthn.py), [`PasskeySettingsCard.tsx`](frontend/src/components/settings/PasskeySettingsCard.tsx)).
  - **ZUGFeRD PDF/A-3b XMP/OutputIntent + KoSIT-Validator-Hook** sowie **XRechnung Pro**, **DATEV**, **lexoffice**, **DHL** und **Sendcloud** ([`einvoice.py`](backend/app/services/einvoice.py), [`accounting_export.py`](backend/app/services/accounting_export.py)).
  - **Globales Rate-Limiting**, Pre-Update-SQLite-Hot-Backup, UI Experience Mode (Basis/Experte), Command Palette und `useVirtualList`-Virtualisierung für große Tabellen.
- **WebRTC-First CamWall, Multi-Brand-Queueing, Deployment & CI**:
  - [`WebRtcCameraPlayer.tsx`](frontend/src/components/WebRtcCameraPlayer.tsx) mit WHEP-Aushandlung und automatischem MJPEG-Fallback; Multi-Brand-Warteschlangen-Dispatch für Klipper/OctoPrint/PrusaLink.
  - One-Click-Templates für Proxmox LXC ([`install-printlab-lxc.sh`](deploy/proxmox/install-printlab-lxc.sh)), Unraid ([`printlab.xml`](deploy/unraid/printlab.xml)), TrueNAS SCALE ([`docker-compose.truenas.yml`](deploy/truenas/docker-compose.truenas.yml)) und Grafana ([`printlab-dashboard.json`](deploy/grafana/printlab-dashboard.json)).
  - **CI & Release-Gate**: Python `3.13` vereinheitlicht sowie 12 Playwright-E2E-Smoke-Flows ([`smoke.spec.ts`](frontend/e2e/smoke.spec.ts)) im [`release-gate.yml`](.github/workflows/release-gate.yml).

## v2.0.70 (01.12.2026) — Drucker verbinden sich wieder, Sicherheitssperren für den automatischen Auswurf, Plugin-Ereignisse & Plattenstation-Bedienfeld

- **Drucker verbinden sich wieder** ([`bambu_mqtt.py`](backend/app/services/bambu_mqtt.py)): Seit v2.0.59 prüfte die MQTT-Verbindung zum Drucker dessen Zertifikat gegen die System-Zertifizierungsstellen (`CERT_REQUIRED`). Bambu-Drucker weisen sich aber mit einem Zertifikat ihrer eigenen Geräte-CA aus, die in keinem System hinterlegt ist. Dadurch scheiterte jeder TLS-Handschlag, bevor der Login überhaupt gesendet wurde. Kein Drucker kam online, auch nicht beim Hinzufügen, und weil der Drucker nie antworten konnte, stand nirgends ein Grund. Die Verbindungsdiagnose zeigte nur „erreichbar, aber nicht verbunden“, obwohl Zugangscode und Seriennummer stimmten. Die Verbindung ist weiter verschlüsselt, prüft das Zertifikat aber wieder nicht, so wie FTPS und Kamera. Die Pflichtprüfung bleibt für selbst betriebene Broker (Smart-Plug-MQTT, MQTT-Relay), für die sie gedacht war. Neuer Test mit echtem TLS-Handschlag gegen einen selbstsignierten Broker ([`test_bambu_mqtt_tls_selfsigned.py`](backend/tests/unit/services/test_bambu_mqtt_tls_selfsigned.py)); mit dem alten Stand bricht er mit genau dem Fehler des Pi ab.
- **Automatischer Auswurf abgesichert** ([`auto_ejector.py`](backend/app/services/auto_ejector.py), [`auto_ejector_route.py`](backend/app/api/routes/auto_ejector_route.py), [`auto_plate_change.py`](backend/app/services/auto_plate_change.py)):
  - **Ab Werk aus**: Der Werkzeugkopf-Auswurf muss einmal bewusst eingeschaltet werden. Wer ihn schon nutzt und die Einstellung nie gespeichert hat, schaltet ihn bitte neu ein.
  - **Sperren im Auswerfer selbst** (gelten für Knopf und Automatik): Not-Halt, Drucker verbunden, kein laufender Druck (`PREPARE`/`SLICING`/`RUNNING`/`PAUSE`), Zustand bekannt.
  - **Betttemperatur wird am Drucker gemessen**, nicht mehr vom Aufrufer übernommen. Ohne Messwert wird nicht ausgeworfen. `force` überspringt nur noch die Temperaturgrenze.
  - **Überfahrhöhe nach Bauteilhöhe**: Bauteilhöhe + 10 mm (mindestens 25 mm). Ohne bekannte Höhe fährt der Kopf auf 200 mm, bei mehr als 230 mm wird abgelehnt. Bisher fuhr der Kopf immer auf 25 mm über das Bett.
  - **Kein falsches „Erfolgreich“ mehr**: Wenn der Drucker den G-Code nicht annimmt, meldet der Auswurf einen Fehler. Die GPIO-Modi melden ehrlich, dass sie noch nicht an die Hardware angebunden sind.
  - **Oberfläche** ([`FarmLoopCockpit.tsx`](frontend/src/components/FarmLoopCockpit.tsx)):
    - Im Modus „Toolhead-Sweep“ gibt es einen Schalter „Werkzeugkopf-Auswurf freigeben“ mit Hinweis auf die Sperren.
    - „GPIO Servo / Pneumatik“ ist als „noch nicht angebunden“ gekennzeichnet und nicht mehr neu wählbar.
- **CI**: Zwei Verschleiß-Tests an die neue Komponente `build_plate_clean` aus v2.0.69 angepasst.
- **Plugin-Ereignisse kommen jetzt alle an** ([`plugin_hooks.py`](backend/app/services/plugin_hooks.py)):
  - Neu ausgelöst werden:
    - `on_print_finished` beim Druckende, mit `status` `completed` oder `failed`.
    - `on_plate_swapped` beim Wechsel über die Oberfläche und durch die Automatik.
    - `on_quote_accepted`, wenn ein Angebot angenommen wird. Der Link-Token wird nicht mitgeschickt.
    - `on_low_stock` einmal beim Unterschreiten des Mindestbestands.
    - `on_order_received` bei jeder eingehenden Shop-Bestellung.
  - `on_order_shipped` steht jetzt in der Liste der Ereignisse; bisher scheiterte es still.
  - Ein fehlerhaftes lokales Plugin wird protokolliert und übersprungen, statt die Zustellung abzubrechen.
- **Kundenportal-Widget** ([`customer_portal_route.py`](backend/app/api/routes/customer_portal_route.py), [`PortalInquiriesCard.tsx`](frontend/src/components/settings/PortalInquiriesCard.tsx)): Steht keine Adresse in `TRUSTED_FRAME_ORIGINS`, warnt die Karte, dass der Browser das Widget auf fremden Seiten blockiert, und erklärt die Einstellung. Sonst zeigt sie die erlaubten Adressen.
- **KI-Modell-Katalog** ([`edge_vision_pipeline.py`](backend/app/services/edge_vision_pipeline.py)): Die beiden Presets zeigten auf nicht erreichbare Hugging-Face-Repositories (HTTP 401) und hatten keine Prüfsumme. Sie sind entfernt. Eigene Modelle lassen sich weiter per HTTPS-Adresse installieren, in der Oberfläche steht ein Hinweis dazu.
- **Plattenstation** ([`plate_station_service.py`](backend/app/services/plate_station_service.py), [`plate_station_route.py`](backend/app/api/routes/plate_station_route.py), [`PlateStationPanel.tsx`](frontend/src/components/PlateStationPanel.tsx), [`gpio_mechanik.py`](werkzeuge/gpio_mechanik.py)):
  - **Abbrechen** (`POST /fleet/plate-station/abort`): schaltet die Motoren stromlos und beendet Wechsel oder Waschgang an der nächsten Prüfung, ohne den Not-Halt zu verriegeln.
  - **IPA nachgefüllt** (`POST /fleet/plate-station/ipa/refill`): setzt den Füllstand zurück. Bisher blieb die Wäsche unter 5 % dauerhaft gesperrt.
  - **Bedienfeld in den Wartungsprogrammen** (bei „Plattenstation nutzen“) mit folgenden Teilen:
    - Anzeige: Magazin, IPA-Füllstand, laufende Phase und Fehler.
    - Knöpfe: Referenzfahrt, Platte wechseln, IPA nachgefüllt und Abbrechen. Abbrechen bleibt auch während eines Wechsels bedienbar.
  - **CLI `gpio_mechanik.py swap --station`**:
    - Findet das Backend jetzt auch als Skript gestartet.
    - Prüft den Not-Halt vor dem Wechsel.
    - Meldet einen fehlgeschlagenen Wechsel als Fehler; bisher stand dort immer „SWAP:OK“.
- **Sicherheitsupdate**: `react-router`/`react-router-dom` 7.18.2 → 7.18.5. Das behebt GHSA-2rq8-3rm6-2w8f, GHSA-qhgm-jj2j-75wj und GHSA-mjj8-rxh9-q8f5, die den Frontend-Sicherheitscheck der CI rot gemacht hatten.
- **Release nur bei grüner CI** ([`release.py`](werkzeuge/release.py)): Das Skript taggt nur, wenn der letzte CI-Lauf auf genau diesem Commit grün ist; `--check-only` prüft das ebenfalls. Für reine „Rebuild static frontend“-Commits zählt die CI des Quell-Commits darunter.

## v2.0.69 (30.11.2026) — Edge-Vision Warnbild-Verlauf & Feedback, Druckbett-Wartung & Inventar-Auslagerung (Welle 2)

- **KI-Überwachung Empfindlichkeit & Warnbild-Feedback (Paket 3A)** ([`edge_vision_history.py`](backend/app/services/edge_vision_history.py), [`edge_vision_route.py`](backend/app/api/routes/edge_vision_route.py), [`local_ai_watch.py`](backend/app/services/local_ai_watch.py), [`EdgeVisionCard.tsx`](frontend/src/components/error/EdgeVisionCard.tsx)):
  - **Persistenter Warnbild-Ringpuffer (`edge_vision_alerts.json`)**: speichert die letzten 20 Live-Test- und AI-Watch-Alarme atomar mit kompakten JPEG-Thumbnails (`<= 48 KB`).
  - **Feedback & Schwellen-Kalibrierung**: `GET /api/v1/error-help/edge/alerts` und `POST /api/v1/error-help/edge/alerts/{event_id}/feedback` (*„Echter Fehler“* / *„Fehlalarm“*); schlägt bei wiederkehrenden Fehlalarmen automatisch eine höhere Edge-Schwelle vor (1-Klick-Übernahme in der UI).
  - **Empfindlichkeits-Regler + 3 Presets** (`Sensibel 45 %`, `Standard 65 %`, `Streng 80 %`) direkt in `EdgeVisionCard`.
- **Materialgewichtete Druckbett-Reinigung & GF-Faktoren (Paket 3B)** ([`wear_tracker.py`](backend/app/services/wear_tracker.py), [`maintenance_wear.py`](backend/app/api/routes/maintenance_wear.py)):
  - Neue Wartungskomponente `build_plate_clean` (`30 h` Basisintervall) mit materialgewichteter Belastung (`ABS`/`ASA`/`PA`/`NYLON`/`PC` `1.5×`, `PETG` `1.3×`, `TPU` `1.2×`, `PLA` `1.0×`) inkl. Reset-Support.
  - Glasfaser-Multiplikatoren (`PLA-GF`, `PETG-GF` `5.0×`, `PA-GF` `6.0×`) im Tracker ergänzt.
- **Inventar-Auslagerung & Dateigrößen-Budget (Paket 4)** ([`InventorySpoolViews.tsx`](frontend/src/components/inventory/InventorySpoolViews.tsx), [`InventoryPage.tsx`](frontend/src/pages/InventoryPage.tsx), [`test_file_size_budget.py`](backend/tests/unit/test_file_size_budget.py)):
  - `PaginationBar`, `SpoolCard`, `SpoolLocationFooter`, `SpoolTableRow`, `SpoolTableGroup`, `EmptyFilterState` sowie gemeinsame Sensor-Anzeige (`LocationSensorReadingText`) aus `InventoryPage.tsx` ausgelagert (`3245 -> ~2650` Zeilen) und Budget-Limit von `3267` auf `2750` gesenkt.

## v2.0.68 (30.11.2026) — Spulen-Restprüfung, Druckkosten-Vorschau, Browser-Slicer 3D-Transform & Foto-Cover (Welle 1)

- **Druckstart-Sicherheit & Kostenblick (Paket 1)**:
  - **Spulen-Restwarnung + 1-Klick-Ersatzspule** in `PrintModal/FilamentMapping.tsx`: warnt direkt unter jedem Slot, wenn der bekannte Restbestand kleiner als der Druckbedarf ist, und bietet automatisch einen 1-Klick-Wechsel auf die vollste passende AMS-Ersatzspule an.
  - **Material- + Stromkosten-Vorschau (`~€ X.XX`)**: neuer Dienst [`printCostEstimate.ts`](frontend/src/utils/printCostEstimate.ts) berechnet Material- + geschätzte Stromkosten direkt auf den Dateikarten (`FileManagerCard.tsx`) sowie ergänzend neben den Filamentkosten in `PrintModal`.
  - **CI-Testfix**: `FileManagerPage.test.tsx` (`.gcode.3mf` enthält nun *„Generate Thumbnail“*) angepasst.
- **Browser-Slicer 3.0 & Objektbild per Foto (Paket 2)**:
  - **3D-Skalierung (`10–400 %`) & 90°-Drehung (X/Y/Z)** direkt vor dem Slicen im Browser (`transformAndCenterOnOrigin` in `browserSlice.ts`, UI-Leiste [`BrowserModelTransformBar.tsx`](frontend/src/components/slicer/BrowserModelTransformBar.tsx) in `SliceModal.tsx`).
  - **Hochgeladenes Druckfoto als Kartenbild setzen**: neuer Endpunkt `POST /api/v1/library/files/{id}/photos/{filename}/set-thumbnail` (`library.py`) plus Stern-Button direkt auf den hochgeladenen Fotos in `LibraryFileDetailsModal.tsx`.

## v2.0.67 (30.11.2026) — Objektmaße & Stapel-Ansicht, Browser-Slicer 2.0 (Multi-Platten/Presets/Direkt-Druck) & CI/Lint-Fixes

- **Dateiverwaltung-Upgrade** (`FileManagerCard.tsx`, `libraryGrouping.ts`, `library_thumbnail_service.py`, `schemas/library.py`, `library.py`):
  - **Objektmaße (`B × T × H mm`) & Druckbett-Warnung**: `extract_mesh_dimensions_mm` speichert Abmessungen beim Upload, ZIP-Entpacken und Thumbnail-Backfill in `file_metadata.dimensions_mm`; `FileCard` zeigt Maße inkl. gelber `256 mm`-Bett-Überschreitungswarnung an.
  - **Optionale Modell-Stapel-Ansicht („Stapeln“)**: `groupLibraryFilesByModel` fasst gleichnamige Quelle (`.stl`/`.3mf`) + geslicete Druckdateien (`.gcode.3mf`) im selben Ordner mit `+N`-Badge zum Auf-/Zuklappen zusammen.
  - **Code-Entlastung**: `FileCard`, `FileTypePlaceholderIcon` und `DocumentPreviewIcon` in [`FileManagerCard.tsx`](frontend/src/components/library/FileManagerCard.tsx) ausgelagert (`FileManagerPage.tsx` Budget von `4050` auf `3850` gesenkt).
- **Browser-Slicer 2.0** (`plate_stl_export.py`, `library_slicing.py`, `browser_endpoints.ts`, `slicerQuickPresets.ts`, `SlicerQuickPresetsBar.tsx`, `SliceModal.tsx`):
  - **Multi-Platten-3MFs im Browser slicen**: neuer Endpunkt `GET /api/v1/library/files/{id}/plates/{plate_id}/stl` extrahiert per `Metadata/model_settings.config` gezielt die gewählte Bauplatte als STL.
  - **Eigene Schnell-Voreinstellungen speichern & verwalten**: benutzerdefinierte Quick Presets lassen sich über *„Als Preset speichern“* dauerhaft in `localStorage` sichern und löschen.
  - **Direkt drucken nach dem Slicen**: neue Footer-Option *„Direkt drucken“* öffnet nach erfolgreichem Browser-Slice direkt das `PrintModal` mit der neuen `.gcode.3mf`.
- **CI-TypeScript- & Lint-Bereinigung**: `useAutoLibraryThumbnails.ts` (`canModify`-Signatur für `tsc -b` geschärft) und alle 5 verbliebenen `react-hooks/exhaustive-deps`-Warnungen (`SetupGuidePage.tsx`, `SystemSettingsSection.tsx`, `SetupSettingsSection.tsx`, `GeneralSettingsSection.tsx`, `AssistantPanel.tsx`) behoben (`--max-warnings 0`).

## v2.0.66 (30.11.2026) — Automatische Objekt-Vorschaubilder für `.stl`, `.3mf`, `.gcode.3mf`, `.gcode` & Browser-Slicer

- **Neuer Thumbnail-Dienst [`library_thumbnail_service.py`](backend/app/services/library_thumbnail_service.py)**:
  - **Pillow-3D-Fallback für STL & 3MF** (`render_mesh_pillow_png`, `generate_stl_thumbnail_with_fallback`): falls `matplotlib` ein Mesh nicht rendert, erzeugt der schattierte Isometrie-Renderer zuverlässig ein `#00AE42`-PNG auf dunklem Hintergrund.
  - **3D-Extrusions-Vorschau für G-Code** (`render_gcode_preview_png`): rendert Höhen-schattierte Isometrie-Werkzeugwege aus `M83`/`M82`-G-Code für `.gcode`- und reine `.gcode.3mf`-Dateien ohne eingebettete Vorschau.
  - **Vollständige 3MF-Kette & Geschwister-Matching** (`generate_thumbnail_for_library_item`, `file_stem_for_sibling_match`): prüft eingebettete Cover -> `sliced_from_library_file_id`-Quellverknüpfung -> gleichnamige `.stl`/`.3mf`-Dateien im selben Ordner (z. B. `Wasted.gcode.3mf` ↔ `Wasted.stl`, `PLaque letter.gcode.3mf` ↔ `PLaque letter.stl`) -> 3MF-Mesh -> G-Code-3D-Vorschau.
- **Browser-Slicer bettet Thumbnails direkt ein** (`gcode_container.py`, `library_slicing.py`):
  - `build_gcode_3mf(..., thumbnail_png=...)` schreibt `Metadata/plate_<n>.png` sowie `Metadata/plate_<n>_small.png` (`128x128`) direkt in die erzeugte `.gcode.3mf`.
  - `slice_library_file_browser_result` und `persist_browser_slice_archive` übernehmen bzw. rendern das Quell-Vorschaubild (und tragen fehlende Thumbnails bei der Quell-STL/3MF direkt nach).
- **Automatisches Nachladen in der Dateiverwaltung** ([`useAutoLibraryThumbnails.ts`](frontend/src/hooks/useAutoLibraryThumbnails.ts), `FileManagerPage.tsx`, `library.py`):
  - `batch_generate_stl_thumbnails` und `hasServerThumbnail()` decken nun `stl`, `3mf`, `gcode.3mf`, `gcode` und `pdf` ab; auch `upload_file` und `extract_zip_file` erzeugen jetzt Fallbacks für alle Formate.
  - Beim Öffnen der Dateiverwaltung lädt `useAutoLibraryThumbnails` fehlende Vorschaubilder bestehender Objekte automatisch in kleinen Batches nach.

## v2.0.65 (30.11.2026) — Interner Browser-Slicer mit 6 Schnell-Voreinstellungen, Engine-Umschaltung & CI-Fixes

- **Browser-Slicer (`three-slicer` OrcaSlicer WASM) verbessert & vereinfacht**:
  - **6 schlüsselgeprüfte 1-Klick-Schnell-Voreinstellungen** in [`SlicerQuickPresetsBar.tsx`](frontend/src/components/slicer/SlicerQuickPresetsBar.tsx) & [`slicerQuickPresets.ts`](frontend/src/lib/slicerQuickPresets.ts): *Schnell / Entwurf (0,28 mm)*, *Standard (0,20 mm)*, *Fein / Detail (0,12 mm)*, *Stabil / Funktion (4 Wände / 40 % Gyroid)*, *Mit Baum-Stützen (`tree(auto)`)* und *Starke Haftung (8 mm Außen-Brim)* — automatisch gegen `process-schema.json` und `serializeOverrides()` geprüft (`slicerQuickPresets.test.ts`).
  - **Direkte Engine-Umschaltung & 3 Bugfixes in `SliceModal.tsx`**: Segmented Switch *Sidecar (PC)* vs. *Im Browser (ohne PC)* sowie 1-Klick-Schalter im Sidecar-Fehlerbanner; `isReady` blockiert im Browser-Modus nicht mehr durch ein fehlendes PC-Sidecar; STL-/Einzelplatten-Quellen (`plate == null`) fallen im Browser-Modus sauber auf `plate = 1` zurück statt abzubrechen; `serializedProcessOverrides` (inkl. Schnell-Voreinstellungen) werden nun auch an `buildKernelParams()` im Browser-Slicer übergeben plus WASM-Prewarming via `warmBrowserSlicer()`.
- **CI-Regressionen aus `v2.0.64` geschlossen**:
  - `backend/app/api/routes/archives.py`: Re-Export von `annotate_rack_groups` (`# noqa: F401`) wiederhergestellt (`test_nozzle_rack_positions_1784.py` grün).
  - `backend/app/services/archive_design_files.py`: `resolve_source_3mf_path` lehnt absolute / führende Slash-`file_path`-Werte explizit mit HTTP 500 (`"outside the data directory"`) ab, bewahrt unaufgelöste `base_dir`-Präfixe für Symlink-Speicher unter `DATA_DIR` und ergänzt `resolve()`-Fallback in `save_source_3mf_file`.

## v2.0.64 (30.11.2026) — ONNX-Modell-Katalog & Installer, Smart-Material-Precheck, Mobile-App & Dateibudget-Schnitte (Paket 3)

- **ONNX Spaghetti-Modell-Katalog & HTTPS/SHA-256 Installer (Paket 3A)**: `edge_vision_pipeline.py` ergänzt kuratierten Modell-Katalog (`get_onnx_model_catalog()`) und `install_onnx_model_from_url(...)` mit Public-HTTPS-SSRF-Prüfung, Limit `MAX_ONNX_MODEL_BYTES` und SHA-256-Verifizierung; Endpunkte `GET /api/v1/error-help/edge/models/catalog` & `POST /api/v1/error-help/edge/model/install` plus Preset/URL-Panel in `EdgeVisionCard.tsx`.
- **Intelligente Warteschlangen-Materialprüfung & Nachbestell-CSV (Paket 3B)**: neuer Dienst `queue_material_precheck.py` + Router `queue_precheck_route.py` (`GET /api/v1/queue-precheck`, `GET /api/v1/queue-precheck/reorder.csv` mit Formel-Injektionsschutz) prüft benötigte Filament-Gramm aller offenen Queue-Jobs gegen aktive Spulenbestände; Live-Banner `QueueMaterialPrecheckBanner.tsx` in `QueuePage.tsx`.
- **Mobile-App-Grundlage Android/iOS (Paket 3C)**: `frontend/capacitor.config.ts` (`de.printlab.app`, HTTPS/Push/SplashScreen) + deutschsprachige Bau- und Tailscale-Anleitung in `docs/MOBILE-APP.md`.
- **Dateigrößen-Budgets weiter abgesenkt (Paket 3D)**: `archive_project_page.py` aus `archives.py` (`5525 -> 5325`), `EditLogEntryModal.tsx` aus `ArchivesPage.tsx` (`3750 -> 3600`) sowie `TemplatesModal.tsx` + `templateStorage.ts` aus `ProfilesPage.tsx` (`3075 -> 2850`) ausgelagert; alle 305 Backend-Tests, Budgets & 15/15 i18n-Lokales grün.

## v2.0.63 (30.11.2026) — CI-Sicherheitswächter, Obico-Token-Verschlüsselung, Stromtarif-Scheduler/UI, Kundenanfragen-Postfach & Shop-Tracking-Sync

- **CI-Sicherheits-Backstops geschlossen (Paket 1)**: `archive_design_files.py` auf `safe_join_under(...)` umgestellt, alle neuen URL-Felder (`ExternalPrinterCreate.base_url`, `HookCreateRequest.url`, `OrderSyncTrackingRequest.shop_url`, `BridgeConfigUpdate.shop_tracking_url`, `OrderShipRequest.tracking_url`) im SSRF-Wächter klassifiziert und öffentliche Portal-/Etsy-Routen dokumentiert.
- **Obico `obico_ml_token` Schreibverschlüsselung & Maskierung**: `PUT /api/v1/settings/` verschlüsselt neue `obico_ml_token`-Werte direkt via `secret_codec`, schützt gespeicherte Tokens bei maskiertem `"***"` vor Überschreiben, ergänzt `_SENSITIVE_FIELDS_FOR_API_KEY` und löst `"***"` in `POST /obico/test-connection` serverseitig auf.
- **Stromtarif- & PV-Überschuss-Scheduler + UI (Paket 2)**: `energy_tariff.py` ergänzt 30s-TTL-Cache (`clear_cache()`) und Home-Assistant-PV-Abruf; `scheduler/queue_pass.py` hält normale Aufträge außerhalb günstiger Fenster zurück (Eilig-Priorität `>= 2` startet weiterhin sofort); neue Einstellungs-Karte `EnergyTariffSettingsCard.tsx` unter Warteschlange.
- **Kundenportal-Postfach & Shop-Tracking-Sync-UI**: `PATCH /api/v1/portal/inquiries/{inquiry_id}` + `PortalInquiriesCard.tsx` (inkl. 1-Klick-HTML-Embed-Code) in Allgemeinen Einstellungen sowie verschlüsselt gespeicherte `shop_tracking_url`/`shop_tracking_token` mit `"An Shop senden"`-Button in `EcommerceFulfillmentPanel.tsx`.

## v2.0.62 (30.11.2026) — Gemischte Flotte, Printago End-to-End, Obico <1s, AutoFarm3D 24/7, Energie-Tarife, Backup-Verify & Update-UX

- **Gemischte Druckerflotte & Mobile-UX (SimplyPrint/3DPrinterOS-Niveau)**: `CrealityBackend` & `OctoPrintBackend` in `backend/app/services/printer_backends/` ergänzt, vereint im Flottenstatus-Feed (`/external-printers/fleet/statuses`), direkter G-Code/.bgcode/.3mf-Upload+Druckstart (`POST /external-printers/{id}/print`) inkl. Upload-Button in `ExternalFleetSection.tsx` und kompakte Mobile-Bottom-Navigation (`MobileBottomNav.tsx`).
- **E-Commerce End-to-End-Fulfillment (Printago-Muster)**: Automatische Bestandsreservierung (`finished_goods`), echte `PrintQueueItem`-Einreihung, automatische Umstellung auf `ready_to_ship` nach letztem abgeschlossenen Druckjob (`mqtt_print_complete.py` -> `on_queue_item_completed`), aktive Shop-Tracking-Rückmeldung via HTTPS mit SSRF-Schutz (`POST /integrations/ecommerce/orders/{id}/sync-tracking`), DHL-CSV-Export und UI-Panel `EcommerceFulfillmentPanel.tsx`.
- **Obico `<1s` Edge-Vision + Live-Kamera-Vorschau**: `edge_vision_pipeline.py` (gecachtes ONNX + OpenCV <1s ohne zwingendes VLM in `edge_fast`/`edge_then_vlm`) erweitert um `POST /error-help/edge/screen-printer/{printer_id}` mit Live-Annotierung (`debug_image_b64` + Bounding-Box-Anzeige in `EdgeVisionCard.tsx`).
- **AutoFarm3D 24/7 Produktionsschleife**: Persistenter Circuit Breaker (`farm_loop_guard.py`, `farm_loop_state.json`), Multi-Pass Werkzeugkopf-Auswurf (`auto_ejector.py`, `auto_plate_change.py`), `24/7-Farm-Preset`, Sperr-Reset (`POST /hardware/reset-lockout`) und Bedien-Cockpit `FarmLoopCockpit.tsx` in `MaintenanceProgramsCard.tsx`.
- **Update-UX, CRLF-Signaturfix & Service-Worker-Reload**: `update_signature.py` normalisiert CRLF in `update_allowed_signers` automatisch via `_lf_normalized_signers`, liefert aussagekräftigere `verify_tag`-Details und Diagnosen über `GET /updates/signature-check`; `UpdatesSettingsSection.tsx` ergänzt „Erneut versuchen“ + „Signatur prüfen“; `SwUpdateBanner.tsx` (SW `printlab-v33`) zeigt neue App-Stände sofort an.
- **Dynamische Stromtarife & PV-Überschuss**: neuer Dienst `energy_tariff.py` (aWATTar DE, Tibber GraphQL, Home Assistant Solar, Manuell, verschlüsselte Token-Ablage) + `/energy-tariff/*`.
- **Kundenportal-Embed, Live-Kiosk & Backup-Integrität**: einbettbares Quote-Widget (`/portal/embed.js`, `/portal/inquiry`, `/portal/inquiries`), echter Live-Flottenstatus & Schnellaktionen in `KioskModePage.tsx` sowie ZIP-CRC + SQLite `PRAGMA integrity_check` (`backup_verify.py`, `POST /local-backup/backups/{filename}/verify` & `BackupIntegrityCard.tsx`).
- **Dateibudget-Schnitte**: `bambu_mqtt_types.py` aus `bambu_mqtt.py` sowie `printerCardTypes.ts` aus `PrinterCard.tsx` extrahiert; alle Budget- und Fehlerbehandlungs-Checks (`129` Backend-Tests, `153` Frontend-Vitest-Tests) grün.

## v2.0.61 (29.11.2026) — Schnelleres Pi-Sprachmodell, Edge-Vision, Multi-Printer-Backends, Fertigwarenlager, Plugins & MCP

- **Schnelleres Pi-Sprachmodell (Ollama)**: Standard-Modell von `qwen2.5:3b` auf **`qwen2.5:1.5b`** umgestellt (`assistant_config.py`, `assistant.py`, `werkzeuge/ki_einrichten.sh`, `docs/KI-EINRICHTUNG.md`); `PREFERRED_MODELS` in `assistant_autoconfig.py` priorisiert flotte 1B–2B-Modelle (`qwen2.5:1.5b`, `gemma3:1b`, `llama3.2:1b`); Thinking-Modelle (`qwen3:`, `qwen3.5:`, `deepseek-r1`) werden in `assistant_llm.py` automatisch mit `think: false` gesteuert.
- **Zweistufige Edge-Vision-Pipeline (P1)**: neuer Dienst `edge_vision_pipeline.py` + Endpunkte `/error-help/edge/*` (OpenCV-Heuristik + optionales ONNX-Modell als lokale Vorprüfung vor VLM-Eskalation).
- **Fertigwarenlager & E-Commerce-Brücke (E1, E4)**: Bestand an fertigen Druckteilen mit Auftrags-Abgleich (`finished_goods.py`, `/finished-goods/*`), Etsy-HMAC-Webhook, `fulfillment_plan`-Kopplung und DHL-Versandlabel-CSV-Export mit Formel-Injektionsschutz (`ecommerce_bridge.py`).
- **Multi-Printer-Backends (E2)**: vereinheitlichte Backend-Schicht `printer_backends/` (Bambu-Adapter, Moonraker/Klipper, PrusaLink) inkl. Endpunkten unter `/external-printers/*`.
- **Actionable Web-Push (E3)**: interaktive Benachrichtigungs-Aktionen (`actions`/`action_urls`, `build_print_alert_actions` in `web_push.py`) und Service-Worker-Unterstützung (`frontend/public/sw.js`, `printlab-v32`).
- **Plugin-/Hook-System & MCP-Entwurfs-Tools (E5, E6)**: erweiterbare Hook-Registry + Vorschlagsablage (`plugin_hooks.py`, `/plugins/*`) sowie vier opt-in MCP-Entwurfs-Tools (`PRINTLAB_MCP_ALLOW_DRAFTS=1`) in `werkzeuge/mcp_server.py`.
- **Werkstatt-Profile & Budget-Schnitte (P2–P5)**: umschaltbare UI-Profile (`hobby` / `workshop` / `commercial`) in `sidebarLayout.ts` und `WorkspaceProfileSelector.tsx` in den Allgemeinen Einstellungen; Dateigrößen-Schnitte in `print_scheduler.py`, `printers.py`, `archives.py`, `endpoints.ts`, `QueuePage.tsx` und `ArchivesPage.tsx`; neue Fork-Leitlinie `docs/FORK-STRATEGIE.md` und Doku-Abgleich (`docs/analyse/`, `werkzeuge/automation_hardware/README.md`).
- **Folgerunde seit v2.0.60 (bereits auf dem Branch)**: In-Browser-Slicer Archiv-Wiederslicen, opt-in MT-Kern (`PRINTLAB_CROSS_ORIGIN_ISOLATION=1`) & Multi-Platten-Schutz; Constant-Time-Digest für SpoolBuddy + verschlüsselter VAPID-Private-Key; `useFocusTrap` in Custom-Modalen; getönte Bettplatte im G-Code-Viewer; Queue-Gantt-Zeitleiste; Headless-Slicer Instant-Quote; Read-Only-MCP-Server; Staggered Start (`bulk-stagger`); Microsoft-Teams-Adaptive-Card-Webhook.

## v2.0.60 (29.11.2026) — In-Browser-Slicer (Orca-Kern im Browser), Waagen-Persistenz, schlankere Einstellungen

- **Im Browser slicen („Slice-Engine: Im Browser")**: der OrcaSlicer-abgeleitete WASM-Kern
  (`three-slicer` 0.4.4, AGPL) läuft im Browser-Worker — ohne Server-Sidecar. Der Dialog holt die
  Modellbytes, normalisiert das Modell (Zentrum, Platte), übernimmt die Drucker-/Prozess-/Material-Presets
  und slicet mit Fortschritt im Knopf; der Server nimmt das fertige G-Code-Ergebnis an, baut den
  `.gcode.3mf`-Container (`utils/gcode_container.py`, inklusive der `.gcode.md5`-Seitenrate, die die
  Firmware validiert) und filed die Datei in die Bibliothek — Druck, Warteschlange und Archiv-Karte
  laufen unverändert. Der Kern-Frame spiegelt die zweite Achse entgegen der Loader-Konvention — das wird
  in der Eingabe-Konversion behoben (nachgemessen am asymmetrischen L-Probe: unten-schwer rein,
  unten-schwer raus). Erste-Runde-Grenzen, mit Meldung verweigert statt still falsch: Archive-Wiederslicen
  und das Alles-Platten-Sentinel (Multi-Platten-3MF) — beides läuft über den Sidecar-Weg, der unverändert
  existiert. Kernel-WASM (2 × 6 MB) bleibt Lazy-Chunk und lädt erst beim ersten Slice. Lizenz: AGPL,
  dokumentiert in `NOTICE` (Herkunft: kimgh06/Three_Slicer).
- **Waagen-Kalibrierung überlebt Neustarts** (T10-04): Kalibrierfaktor, Tara und die Pins-Paare
  persistieren atomar in `data/hx711_scale.json`; ohne Datei gelten die Defaults, eine kaputte Datei
  wird ignoriert. Servo-Bereichsprüfung (T10-03) und Wechsel-Sperre (T10-08) waren am Code bereits
  abgedeckt — verifiziert und dokumentiert, kein neuer Code.
- **Einstellungen laden schneller**: die acht schwergewichtigsten Karten (GitHub-Backup, Smart-Plug-Dialog,
  Material-Verschnitte, Slicer-Pipelines, OIDC, API-Browser) sind nur in ihrem Reiter sichtbar und laden
  per React.lazy nach. Einstiegs-Chunk 811,8 → 621,8 kB (gzip 144,0 → 113,0 kB, −23 %).
- **Tests/Infra**: die T8g-Suite ist plattform- und Reihenfolge-fest (Mesh-Modulzustand isoliert,
  Plattformverhalten gestubbt); die Performance-Budgets nutzen den Faktor 3,0 standardmäßig (lokal wie CI,
  strenge Grenze via `PRINTLAB_PERF_FACTOR=1`); 16 neue Browser-Slice-Tests (Container-Rücklesen mit den
  eigenen 3MF-Lesern, Intake-Integrationstests, STL-Wandler/Normalisierung/Param-Ableitung).

## v2.0.59 (28.11.2026) — Meldungen, Betrieb und Integrationen: Zustell-Budget, Update-Sperre, kein Geheimnis in Antworten

Umsetzung der Code-Analyse T8 „Integrationen und Betrieb" (`docs/analyse/T8-integrationen-betrieb.md`,
74 Befunde: 1 hoch, 28 mittel, 32 niedrig, 13 Hinweise — alle umgesetzt).

- **Meldungen** (`notification_dispatch.py`): Kanalversand mit 45-s-Budget, Retry nur bei 5xx/Netz, Dead-Letter
  nach 5 Fehlsendungen in Folge; der Digest leert seine Queue erst nach bestätigter Zustellung (kein Verlust mehr
  bei Netzfehler); `force_immediate` wirkt. Telegram weist bei leerer Chat-Freigabe **alle** Befehle ab (bisher:
  alle Chats autorisiert) und hält seine Update-Offsets dauerhaft auf der Platte.
- **E-Mail/Push/Audit**: SMTP im Arbeitsthread, Web-Push-Endpoints gegen den SSRF-Guard geprüft, `/push/test`
  mit je-Anrufer-Limite, Audit-Log per Thread, Geheimnisse in Provider-Antworten maskiert.
- **Eingehende Webhooks**: optionales HMAC-Secret (sobald gesetzt: Pflicht, ±5-min-Fenster, konstant-zeitiger
  Vergleich), Payload-Deckel 64 KB, keine Interna in Fehltexten, `last_used` nur an Zustellrouten.
- **Sicherung/Werkseinstellungen**: Backup-ZIPs werden in einem Staged-Bereich gebaut, per Integritätsprobe
  (`testzip`, Pflichteinträge, Mindestgröße) geprüft und erst dann in die Retention übernommen — Krüppel-ZIPs
  gelten nicht mehr als "gültige Sicherung". Das Werkseinstellungs-Backup kopiert die Datenbank über die
  SQLite-Backup-API (wal/shm nie mit), und Werkseinstellungen/Restore fahren Planer und Drucker-Verbindungen
  anschließend wieder an. pi_health erkennt reguläre Sicherungen (Fehlalarm "keine Sicherung" weg).
- **Updates**: Doppellauf → 409, Downgrade → 409 (bestätigbar mit `allow_downgrade=true`), git/pip/npm mit
  600 s Timeout und klarem Fehlerzustand (kein Dauer-"installing"), Status/Reset ohne Git-Interna. Der
  Verbindungstest des GitHub-Backups nimmt das PAT nur noch im JSON-Body — die alte Query-Form antwortet 422.
  Restore verweigert Sicherungen aus neueren Versionen. Bei unterbrochenem Update zeigt der Status
  "unterbrochen" aus dem Marker.
- **Externe Systeme**: Farm-Mesh-Overview filtert Geheimnisse (`_public_view`); die Prometheus-Labels maskiert
  und gegen ungültige Namen geprüft; der LAN-Sicherheitsschutz erkennt Oktal- und Kurzform-IPv4; Orca-/Obico-Token
  verschüsselt abgelegt (Klartext-Bestand beim Lesen migriert); E-Commerce-Konfiguration überlebt Neustarts;
  ausgehende Webhooks mit Dead-Letter-Reaktivierung; Obico prüft Drucker parallel (Semaphore 3, 90 s-Budget);
  Mesh-Knoten ohne Heartbeat verfallen (`STALE`, 30 min); rtsps-Userinfo mit `@`/`:` funktioniert wieder;
  USB-Kamerasuche blockiert nicht mehr den Event-Loop; `/remote-access/disable` authentifiziert; Discovery
  nur aus lokalen Netzen, Dauer begrenzt; DB-Metriken als `gauge` statt `counter`.
- **Energie/Steckdosen**: `SmartPlugResponse` enthält keine Zugangsdaten (leer im PATCH = unverändert);
  MQTT-TLS prüft Zertifikate (`CERT_REQUIRED`, Ausnahme nur bewusst via `mqtt_tls_insecure`); Plug-URLs im Log
  maskiert, Support-Bundle säubert Zugangsdaten auch in URLs; Energie-Snapshots mit Retention (180 Tage,
  Stundenlauf); der Schaltplaner rechnet in Tagesminuten (Wrap- und Stall-Cap) und feuert je Schaltzeitpunkt
  einmal **je Tag** (bisher: überhaupt nur einmal); Auto-Off schreibt keine Plug-Credentials in die Warteschlange
  mehr; Schalten mit Limit (10/min je Plug) und idempotentem REST-Toggle; Wildcard-MQTT-Topics werden abgewiesen
  und Payloads auf 64 KiB begrenzt; der Tasmota-Scan wendet seinen IP-Filter an und benötigt CONTROLL-Rechte.
- **Migrationen**: Orca-Refresh-Token-Spalte auf PostgreSQL bedingungsweise auf VARCHAR(512) geweitet; Unique-Index
  `uq_printer_ha_sensor_entity` auf `(printer_id, entity_id)` in `printer_ha_sensors` (mit Duplikat-Räumer).
- **Provider-Formular und Maskierung zusammen (T9-04)**: `PATCH /notifications/{id}` interpretiert ein maskiertes
  Geheimnis (`***` aus T8e-18) als "unverändert" und stellt den gespeicherten Klartext wieder her — ein Provider-Formular,
  das ohne Neu-Eingabe des Tokens gespeichert wird, zerschießt den Kanal nicht mehr. Der Testversand im Formular nutzt
  bei verbliebenem Maskieren die gespeicherte Konfiguration (per ID). 5 neue Tests.
- **Plattenwechsel mit Bestätigung (T10-01)**: Der Button „Platte wechseln" in der Wartung startet die Mechanik
  (Tür, Platte, Magazin) nicht mehr aus einem versehentlichen Klick — ein Bestätigungsdialog (`confirmPlateSwap`,
  alle 15 Sprachen, Parität grün) geht voraus; abgelehnt = keine Bewegung. 2 neue Frontend-Tests.
- Dazu: Frontend-Verbindungstest mit JSON-Body, `static/` neu gebaut; rund 130 neue/angepasste Tests.

## v2.0.58 (28.11.2026) — Inventar/Verbrauch: verlorene Buchungen verhindert, Spoolman-Outbox, ehrliche Hardware-Stubs

Umsetzung der Code-Analyse T7 „Inventar und Verbrauch" (`docs/analyse/T7-inventar-verbrauch.md`, 55 Befunde:
3 hoch, 23 mittel, 22 niedrig, 7 Hinweise — alle umgesetzt, rund 90 neue Tests).

- **Verbrauchsmeldung verliert nichts mehr (T7b-01)**: Die Spoolman-Buchung läuft über eine Outbox — die Tracking-Zeile
  eines Drucks bleibt bestehen, bis Spoolman die Buchung bestätigt hat (Status `recording`/`pending`, Versuchszähler,
  Backoff 60 s bis 30 min, Übernahme beim nächsten Druckstart oder Druckabschluss desselben Druckers). Nach 8 Versuchen
  wird verworfen — mit lauter Warnung statt still. Schlägt `use_spool` wegen 4xx dauerhaft fehl, wird der Schlüssel
  „vergiftet" (kein Re-Abzug). Migration: fünf Spalten auf `active_print_spoolman`.
- **Buchung idempotent und im Hintergrund (T7b-02, T7b-03)**: `use_spool_idempotent` quittiert jeden Abzug unter
  `spool.extra.bambu_last_use_note`; Wiederholungen greifen in der Quittung ab. Die Buchung verlässt den
  MQTT-Ende-Handler (`spawn_background_task`) — ein langsames Spoolman verzögert die Abschlussverarbeitung nicht mehr.
- **Blockierende Parserei aus dem Ereignis-Loop (T7a-02, T7b-06, T7d-06)**: 3MF- und G-Code-Auswertungen laufen per
  `asyncio.to_thread`; das G-Code-Member wird zeilenweise gestreamt (`iter_member_lines` mit Größe-Deckel) statt als
  ganzer String (bis 768 MB) in den Speicher. Gleiches für den Dispatch-Pfad des Plattenwechslers/Queue-Starts und
  SpoolBuddy (3MF-Extraktion, Config-I/O, Keypair-I/O).
- **Handscanner und HX711-Waage lügen nicht mehr (T7d-01, T7d-02)**: Beide Stub-Dienste stehen hinter
  Einstellungs-Schaltern (`scanner_stub_enabled`, `scale_stub_enabled`, Standard **aus**); ausgeschaltet antworten die
  Endpunkte 503 mit Handlungsvorschlag, es entstehen keine Bestandszeilen mehr. Eingeschaltet tragen Antworten ein
  explizites `simulated: true` (auch im Protokoll). Die Vorabfreigabe `can_safely_print` meldet ohne echte Hardware
  strikt `false` mit Grund.
- **SpoolBuddy mit Gerätegeheimnis (T7d-03, T7d-04, T7d-05)**: Geräte bekommen ein Geheimnis (sha256-Digest,
  Klartext nur einmal bei der Registrierung); Meldungen ohne Geheimnis tragen den Übergangsschalter
  `spoolbuddy_legacy_devices_allowed`. Der Backend-API-Key wandert beim ersten Heartbeat aus dem Klartext-Payload in
  einen Digest. Die SSH-Update-Pfade sind fail-closed: kann der Host-Key nicht verifiziert werden, bricht der Vorgang
  mit klarer Meldung ab statt ohne Prüfung weiterzulaufen (auch für sudo-Schritte).
- **Warteschlangen-/Planungs-Quellungen aufgeräumt (T7a-01, T7a-04, T7d-07, T7d-08)**: Verbrauchsbuchungen sind doppelt
  beständig — Prozess-Guard (Replay-Fenster) und atomarer SQL-Akkumulator (`UPDATE … COALESCE(weight_used,0)+:g`);
  die Debug-Route „Druckabschluss simulieren" bucht nichts mehr (Antwort mit `simulated: true`, Route zusätzlich hinter
  `DEBUG=true`). Der Dispatch-Pfad lädt jeden Spool pro Lauf maximal einmal statt bis zu 2n Spoolman-Abfragen. Die
  Prognose nutzt nach einem Baseline-Reset eine Reset-nahe Spanne und nennt in `rate_note` den Grund.
- **Wallet-Abzug gesperrt (T7d-09)**: Prüfen und Schreiben unter `with_for_update()` (PostgreSQL) bzw.
  je-Wallet-`asyncio.Lock` (SQLite, Ein-Prozess) — zwei parallele Entnahmen können kein negatives Guthaben erzeugen.
- **Eigener Inventar konsolidiert (T7c-01 bis T7c-13)**: REST-Zuweisung/Entzug und Slot-Anlage laufen unter dem
  je-Drucker-Zuweisungslock; RFID-Tags haben einen partiellen Unique-Index (ein Tag, eine aktive Spule; Bulk-Kopien
  werden 422, PATCH 409 mit Träger-Spool-ID); das Fuzzy-Tag-Matching weist Mehrfachtreffer ab statt still die erste
  Zeile zu nehmen; der CSV-Rundweg trägt BOM und liest cp1252-Dateien mit Warnung; Spool-Löschen mit laufender
  Zuweisung verlangt `force`; `sync-ams-weights` (beide Varianten, intern und Spoolman) ist **nur noch Melden** —
  geschrieben wird mit `apply: true`, präzise gelernte Spulen werden nie übergeschrieben (`blocked_precise_tracking`).
- **Rechte und Meldungen (T7a-05, T7a-08, T7b-09, T7b-10, T7a-10)**: AMS-Historie-Löschen hat eine eigene Permission
  (`ams_history:delete`), keine mehr unter Leserechten; Print-Log-GETs schreiben nicht mehr nebenbei; SSRF-Abweisungen
  kommen als 400 statt 500; Fehltexte geben keine Internas und keine Fremdsystem-Rohdaten mehr weiter; 4xx werden
  nicht mehr als „Spoolman nicht erreichbar" wiederholt; Diagnose-Protokoll sinkt auf DEBUG.
- **Nebenfund**: `spool.archived_at` fehlte seit dem Inventar-Feature komplett im Migrationspfad — Bestandsdatenbanken
  wären beim ersten Aufruf der Inventarliste mit „no such column" gelaufen. Spalte, Duplikat-Aufräumung und
  Tag-Unique-Index sind nachgezogen.
- **Wartung**: Die Finance-Migrationshelfer sind in `core/migrations_finance.py` ausgelagert (Dateigrößen-Budget von
  `core/database.py` wieder eingehalten); Budget- und Migrations-Robustheitstests grün.

## v2.0.57 (27.11.2026) — Slice-Dialog wieder mit Profilen, Plattenwechsler als Schrank-Teleskop

- **Slice-Dialog:** Die Liste der Druck-, Prozess- und Filamentprofile stürzte ab (Fehler 500), sobald die Bambu Cloud für
  einen leeren Bereich `null` statt einer leeren Liste lieferte. Der Dialog bot dann keine Profile an, und es wurde nur mit
  den Einstellungen aus der Datei geslict. Gleiches beim Abgleich der Filamentnamen und bei den Cloud-Einstellungen.
- **MakerWorld-Download:** Antwortet Bambu für ein Profil mit 422 („Invalid input parameters“), probiert PrintLab jetzt die
  übrigen Varianten der Anfrage, statt sofort abzubrechen.
- **Plattenwechsler** (Planung und Treiber, noch keine gebaute Hardware): Schrank-Teleskop rechts neben dem Drucker statt
  SCARA-Arm, mit Maßmodell (38 Prüfungen), neuen Druckteilen (Hubwangen, Ritzel, Lagerköpfe, Motorhalter, Brückenwinkel,
  Riemenklemmen) und Alu-Endwinkeln; die 3D-Ansicht zeigt den Schrank. Treiber und Plattenstation:
  - Automatik und Bedienung nutzen dieselbe Station (vorher lief die Automatik still in einer zweiten, simulierten Station).
  - Die Automatik prüft vor dem Wechsel Not-Halt, Druckerzustand und Betttemperatur wie die Oberfläche.
  - Lange Fahrten brechen nicht mehr nach 5 s ab; die Wartezeit richtet sich nach Strecke und Vorschub.
  - Waschgang: Pumpe und Walzen laufen erst, wenn die Platte auf den Walzen liegt; ein Fehler schaltet die Antriebe ab.
  - Nach einem Absturz mitten im Vorgang bleibt die Station nicht mehr dauerhaft gesperrt.
- **Wechsel-Automatik:** neuer Schalter „Plattenstation verwenden“ (in allen Sprachen).
- **Tests:** TOTP-Tests mit ausreichend langen Geheimnissen (pyotp 2.12 lehnt kürzere ab).

## v2.0.56 (15.11.2026) — Plattenprüfung hält den Auftrag sichtbar, KI meldet einen fehlenden Modell-Server

- **Überwachung von außen** (`printlab-watch`): prüft bei eingeschaltetem Assistenten oder eingeschalteter KI-Fehlererkennung
  auch den Modell-Server. Antwortet er 10 Minuten nicht, kommt eine Meldung mit `sudo systemctl start ollama`, danach einmal
  am Tag eine Erinnerung und eine Meldung, sobald er wieder läuft. Ein gestoppter Ollama fiel vorher tagelang nicht auf.
- **Tests stabiler:** Zeitgrenzen der Leistungstests gelten in der CI dreifach (geteilte Rechner schwanken stark); der
  Vorheiz-Test zählt nur noch die eigenen Wartezeiten statt aller `asyncio.sleep`-Aufrufe im Testlauf.
- **Abhängigkeiten:** doppeltes `httpx` entfernt, `pydantic` auf Version 2 begrenzt.

- **KI-Bildprüfung ohne Modell-Server:** Läuft Ollama nicht, steht jetzt eine klare Meldung mit Adresse und Startbefehl
  (`sudo systemctl start ollama`) in der Fehlerhilfe und im Protokoll, statt eines Tracebacks bei jedem Versuch. Automatische
  Prüfungen pausieren danach 5 Minuten; die erste erfolgreiche Antwort hebt die Pause auf.
- **Systemprüfung:** neuer Punkt „Spaghetti-Erkennung (Obico)“. Eingeschaltet ohne Adresse des Obico-ML-Servers prüfte sie
  bisher still keinen einzigen Druck; jetzt gibt es eine Warnung mit Abhilfe. Der Hinweis bei fehlendem Bild-Server nennt
  Adresse und Startbefehl.
- **Absturzschutz-Skript** (`werkzeuge/pi_absturzschutz.sh`): startet Ollama nach dem Setzen der Speicherregeln neu, wenn der
  Dienst aktiviert ist. Ein vorheriges `systemctl stop ollama` blieb sonst bis zum nächsten Booten bestehen.
- **Rechnungen:** Die Summe „überfällig“ nimmt denselben Stichtag wie die Liste der überfälligen Rechnungen.
- **Plattenprüfung vor dem Start:** Sieht die Kamera Objekte auf der Platte, steht der Grund jetzt am Auftrag
  („Objekt auf Druckbett erkannt … – Platte abräumen“), statt dass er ohne Hinweis und mit ETA als startbar erscheint.
  Die Kamera prüft danach nur noch einmal pro Minute statt bei jedem Durchlauf alle paar Sekunden (vorher Kamerabild und
  KI-Prüfung in Dauerschleife), und nur die erste Sperre einer Folge benachrichtigt. Ist die Platte frei, startet der Druck
  spätestens nach einer Minute von selbst; „Platte geräumt“ hebt die Wartezeit sofort auf.
- **Plattenwechsler-Plan** (nur Planung, keine Hardware): Z-Spindel mit Messingmutter und Reibbremse, damit der Querträger
  bei Not-Halt auch mit geschmierter Mutter hält; Servostrom erklärt; „Tür zu“ über den Türsensor des P2S. Der Turm ist
  breiter (lichte Weite 266 statt 240 mm), weil die 257-mm-Platte nicht zwischen die Steher passte.
- **Druckteile des Plattenwechslers:** alle 26 Teile als druckfertige STL mit Material und Druckeinstellungen
  (`werkzeuge/automation_hardware/bauteile.py`, `models_stl/bauteile/`), Waschwanne zweiteilig mit zwei N20-Motoren.
  Liegende Bohrungen, Senkungen und Fasen werden korrekt erzeugt (`Manifold.rotate` lieferte in manifold3d 3.5.4 verzerrte
  Körper); der Motorhalter ist breit genug für den NEMA17.

## v2.0.55 (11.11.2026) — Sicherheits- und Fehlerkorrekturen aus der Code-Analyse (T3 bis T6)

Befunde und Belege: `docs/analyse/` (je Tranche ein Dokument, Abschnitt „Umsetzung“).

- **API-Schlüssel mit Drucker-Liste** gelten jetzt auf jeder Route nur für diese Drucker. Bisher wurde die Liste nur in den
  Dateirouten geprüft; Stopp, Pause, Bewegung, Kamera und der Rest ließen jeden Drucker zu (T6-01).
- **Virtueller Drucker:** FTP sperrt eine Adresse nach 5 falschen Zugangscodes für 60 s, Datenverbindungen werden nur noch von
  der Adresse der Steuerverbindung angenommen, der FTP-Proxy reicht Listen und Downloads vom Drucker zum Slicer durch (T6-02, T6-03, T6-08).
- **Uploads und Zip-Dateien begrenzt:** Obergrenzen für alle Upload-Routen (`MAX_UPLOAD_MB`, Standard 1024; `MAX_PORTAL_UPLOAD_MB`,
  Standard 25), Zip-Bomben werden vor dem Entpacken erkannt, die Modellanalyse im Kundenportal läuft begrenzt und außerhalb der
  Ereignisschleife (T5-01 bis T5-03). Auf einem Pi mit 1 GB RAM `MAX_UPLOAD_MB` niedriger setzen.
- **F3D-Upload** für Archive ohne 3MF schreibt nicht mehr oberhalb des Datenordners (T5-04).
- **Bewegungsbefehle** lehnen `nan` und `inf` ab; die Vorschau von Druckerdateien lädt höchstens 256 MB; externe Kameras folgen keiner
  Weiterleitung mehr auf gesperrte Ziele und liefern Einzelbilder bis 20 MB (T6-04 bis T6-06).
- **Warteschlange:** Budget-Reservierungen werden bei Abbruch, Ablehnung und Aufräumen freigegeben, die Stückzahl ist auf 999 begrenzt,
  ein Drucker, der erst eingeschaltet werden muss, blockiert den Durchlauf nicht mehr, und Aufträge für ein Modell werden nicht mehr
  dauerhaft an einen Drucker gebunden, wenn der Upload zurückgestellt wird (T4-01 bis T4-04).
- **Lieferzeit-Einstellung** bleibt nach einem Neustart erhalten (T3-01).
- **Tests** schreiben nicht mehr in den Projektordner und überschreiben keine versionierten Kalibrierdateien.
- Dazu aus anderen Sitzungen: CI-Befunde (Tests, Lint, Typen, Übersetzungen, Webhook-Härtung), Dateimanager-Reparatur, Plattenwechsler-
  Planung und 3D-Ansicht der Automatik-Hardware (Dokumentation).

## v2.0.54 (08.11.2026) — Multi-Location Farm Mesh & Cloud-Relay (Phase 25)

- **Multi-Location Farm Mesh Relay (`backend/app/services/farm_mesh_relay.py`, `/api/v1/mesh/*`):**
  - Standortübergreifende Peer-to-Peer-Vernetzung mehrerer Druckwerkstätten in einem gemeinsamen Leitstand.
  - Dynamisches Cross-Location Job-Routing (`POST /api/v1/mesh/route-job`): Leitet Druckaufträge bei lokaler Farm-Überlastung oder fehlendem Spezialfilament automatisch an Partner-Standorte mit freier Kapazität weiter.
  - Aggregierte Flotten-Telemetrie (`GET /api/v1/mesh/overview`) und Node-Heartbeat-Überwachung mit Latenzmessung.

## v2.0.53 (08.11.2026) — ERP & E-Commerce Webhook-Brücke für Shopify, WooCommerce & SAP (Phase 24)

- **Kryptographische Webhook-Empfänger (`backend/app/services/ecommerce_bridge.py`, `/api/v1/integrations/ecommerce/*`):**
  - Direkte Auftragsübernahme aus Shopify (`X-Shopify-Hmac-Sha256`), WooCommerce (`X-WC-Webhook-Signature`) und SAP ERP (Bearer-Token-Authentifizierung).
  - Automatische Konvertierung von Shop-Bestellzeilen (SKUs, Stückzahlen, Farben) in fertige PrintLab Fertigungs- und Queue-Aufträge.
  - Statusrückmeldung & Fulfillment-Payload-Generierung mit DHL/UPS/DPD Sendungsverfolgung.

## v2.0.52 (08.11.2026) — KI-Druckbett-Räumungsprüfung & Kollisionsschutz (Phase 23)

- **Optische Druckbett-Räumungsprüfung (`backend/app/services/plate_clearance_detector.py`, `/api/v1/plate-clearance/*`):**
  - Vor-Druck-Kamerainspektion zur Vermeidung verheerender Werkzeugkopf-Kollisionen durch vergessene Bauteile, Spachtel, Werkzeuge oder Filamentreste.
  - Clearance-Score-Berechnung gegen registrierte Leer-Bett-Referenzen (`set-baseline`) mit konfigurierbarem Sicherheitsschwellwert (Standard 0.85).
  - Not-Halt und Dispatch-Sperre bei Fremdkörpern mit manuellem Bediener-Override (`override`).

## v2.0.51 (08.11.2026) — Automatischer Druckbett-Auswurf & Ejektor-Steuerung (Phase 22)

- **Automatischer Bauteilauswurf für Endlos-Serienfertigung (`backend/app/services/auto_ejector.py`, `/api/v1/automation/ejector/*`):**
  - Werkzeugkopf-Räumzyklus (Toolhead-Sweep-G-Code) und GPIO-Ansteuerung für Servo- oder Pneumatik-Auswerfer.
  - Cooldown-Wächter für thermische Selbstablösung auf PEI (PLA <= 32°C, PETG <= 30°C, ABS <= 45°C).
  - Automatische Plattenquittierung und Weiterschaltung des nächsten Warteschlangen-Auftrags ohne menschlichen Eingriff.

## v2.0.50 (08.11.2026) — HX711 Spulen-Wägezelle & Barcode Handscanner Scan-to-Action (Phase 21)

- **HX711 24-Bit ADC Spulen-Wägezelle (`backend/app/services/spool_scale_hx711.py`, `/api/v1/hardware/scale/*`):**
  - Live-Gewichtserfassung und automatische Netto-Gramm-Eichung über Tara-Abzug nach Spulenkörper-Hersteller (Bambu Reusable 230g, Polymaker 240g, Prusament 195g, Cardboard 180g).
  - Tare- und Referenzgewichts-Kalibrierung (`POST /api/v1/hardware/scale/calibrate`).
  - Preflight-Gewichtsprüfung vor dem Druckstart (`POST /api/v1/hardware/scale/verify-preflight`): Vergleicht vorhandenes Netto-Filament gegen den Job-Bedarf und warnt zuverlässig vor Materialmangel.
- **Handscanner 'Scan-to-Action' Workflow-Engine (`backend/app/services/handheld_scanner.py`, `/api/v1/hardware/scanner/*`):**
  - Intelligente Mustererkennung für Barcodes, QR-Codes und RFID-Tags.
  - Spulen-Erkennung (`spool_identify`) mit Ein-Klick-Zuweisung an AMS-Slots (`POST /api/v1/hardware/scanner/assign-spool-to-slot`).
  - Auftrags-Aufruf (`job_inspect`) und Versand-Statusaktualisierung (`order_update`).

## v2.0.49 (08.11.2026) — Düsenwechsel-Wartungsposition & Überholte Drucker-Reinigungsroutinen

- **Ergonomische Düsenwechsel- & Wartungsposition (`backend/app/services/maintenance_service_flow.py`, `POST /api/v1/maintenance/printers/{id}/service-position`):**
  - Fährt das Druckbett automatisch auf Z=180 mm herunter und positioniert den Werkzeugkopf sicher vorne Mitte (X=128, Y=30) für maximale Zugänglichkeit.
  - Schaltet das Kammerlicht für optimale Sicht ein und deaktiviert Heizelemente und Lüfter mit integrierter Abkühlungs- und Verbrennungswarnung (bzw. optionales Vorheizen auf 130°C für Hot-Tightening).
  - Sicheres Verlassen und Parken mit Achsen-Referenzierung (`POST /api/v1/maintenance/printers/{id}/exit-service-position`).
- **Interaktiver Schritt-für-Schritt Cold-Pull-Assistent (`POST /api/v1/maintenance/printers/{id}/cold-pull`):**
  - 4-Stufen-Reinigungsroutine gegen Düsenverstopfungen: Aufheizen (240–285°C) -> Schnellabkühlung mit 100% Bauteillüfter auf 85–90°C -> Elastisches Herausziehen verunreinigter Reste -> Inspektionsquittierung.
- **Automatisierte Reinigungs-Verfahrzyklen & Verschleiß-Reset (`POST /api/v1/maintenance/printers/{id}/cleaning-motion`, `POST /api/v1/maintenance/printers/{id}/complete-task`):**
  - Sanfte X-Achsen-Fahrten für die Reinigung der Carbon-X-Stangen mit 99% Isopropanol.
  - Mehrfache Z-Achsen-Hubfahrten zur gleichmäßigen Verteilung von frischem Schmierfett auf den drei Gewindespindeln.
  - Nozzle-Wiper Abstreiftest und automatische Nullung der Wartungszähler in `wear_tracker.py`.

## v2.0.48 (08.11.2026) — Spülmengen-Minimierer & Druckbett-Schadenszonen-Sperre (Phase 19)

- **Spülmengen-Minimierer & G-Code Farbwechsel-Optimierer (`backend/app/services/purge_optimizer.py`, `POST /api/v1/fleet/purge-optimize`):**
  - Analysiert Werkzeug- und Farbwechsel (T0, T1...) im G-Code und berechnet dynamische Spülmengen-Reduktion (Flush-Multiplikator von 1.0 auf 0.65).
  - Purge-to-Infill Filter: Leitet bis zu 40% des verbleibenden Farbwechsels in das Bauteil-Infill um, spart bis zu 60% Spülmüll und mehrere Euro Filament pro Mehrfarb-Auftrag.
- **Druckbett-Schadenszonen-Sperre & PEI Exclusion Zones (`backend/app/services/auto_nesting.py`, `POST /api/v1/fleet/auto-nest`):**
  - Guillotine-Bin-Packer mit Sperrzonen-Ausschnitt (`_carve_exclusion_zones`): Verhindert die Platzierung von Bauteilen auf beschädigten, zerkratzten oder abgelösten PEI-Druckbettbereichen.
  - Mathematische Kollisions- und Sperrzonen-Verifikation (`verify_no_exclusion_collisions`).

## v2.0.47 (08.11.2026) — Abrasive Filament Wear Predictor & AMS Taupunkt-Trocknungswächter (Phase 18)

- **Abrasive Filament Wear Predictor (`backend/app/services/wear_predictor.py`, `POST /api/v1/maintenance/wear/forecast`):**
  - Präzise Vorausberechnung der beschleunigten Abnutzung von Druckdüsen, Extruder-Zahnrädern und PTFE-Führungsschläuchen durch abrasive Füllstoffe (PA-CF 6x, PETG-CF 5x, PLA-CF/GF 5x, Glow 4x, Holz 2x).
  - Früherkennung vor Druckauftragsstart: Verhindert Düsenverschleiß-Abbrüche bei langen Druckaufträgen und sperrt unzulässige Messingdüsen bei abrasivem Filament.
- **AMS Taupunkt- & Feuchtigkeitswächter (`backend/app/services/humidity_guard.py`, `POST /api/v1/maintenance/ams/drying-guard`):**
  - Psychrometrische Taupunkt- und Kondensationsrisikoberechnung nach der Magnus-Formel aus AMS-Temperatur und relativer Feuchte.
  - Materialspezifische Feuchtigkeitsüberwachung für hygroskopische Filamente (PA max. 20 %, TPU max. 25 %, PVA/BVOH max. 15 %, PETG max. 35 %) mit gezielten Trocknungsempfehlungen (Temperatur in °C und Dauer in Stunden).
- **Integrierter Druckauftrag-Preflight-Check (`POST /api/v1/maintenance/preflight-check`):**
  - Kombinierte Vorab-Prüfung vor dem Absenden an die Druckfarm: Stellt sicher, dass das geladene Material ausreichend trocken ist und die Düse über die gesamte geplante Druckzeit standhält.

## v2.0.46 (08.11.2026) — Raspberry Pi 7" Touch-Kiosk Modus & SD-Card Wear Guard (Phase 17)

- **Raspberry Pi 7" Touch-Kiosk-Modus (`backend/app/api/routes/kiosk.py`, `frontend/src/pages/KioskModePage.tsx`):**
  - Große, handschuh- und touchscreen-optimierte Bedienoberfläche für Werkstatt- und Standalone-Displays.
  - Not-Halt (E-Stop) mit zweistufiger Bestätigungssperre (`POST /api/v1/kiosk/printers/{id}/quick-action?action=e_stop`).
  - Ein-Klick-Aktionen: Druckbettfreigabe (`plate_clear`), Kammerlicht umschalten (`toggle_light`), Vorheiz-Presets (PLA, PETG, ABS, ASA, TPU, Cooldown) und AMS-Spulenrescan (`ams_sync`).
- **SD-Card Wear Guard & /dev/shm RAM-Disk Pufferung (`backend/app/services/pi_sd_wear_guard.py`):**
  - Automatische Verlagerung flüchtiger I/O-Schreiblasten (Live-Webcam Einzelbilder, Zeitraffer-Renderframes, Slicer-Uploads) in den Linux tmpfs Arbeitsspeicher (`/dev/shm/printlab`).
  - Schont die MicroSD-Karte des Raspberry Pi vor Speicherzellen-Verschleiß und verhindert I/O-bedingte System-Hänger.
  - Statistiken und RAM-Disk Überwachung über `GET /api/v1/kiosk/sd-guard/stats`.

## v2.0.45 (08.11.2026) — ZUGFeRD 2.2 / Factur-X Hybrid PDF & DATEV EXTF Buchungsstapel-Export (Phase 16)

- **Amtlicher DATEV EXTF Buchungsstapel (CSV) Export (ackend/app/services/accounting_export.py, ackend/app/api/routes/accounting.py):**
  - Vollständige Unterstützung der amtlichen DATEV-Schnittstellendefinition (Format 700 / Version 12) für Steuerkanzleien und DATEV Unternehmen online.
  - Vorkonfigurierte Kontenrahmen SKR03 (Erlöskonten 8400, 8300, 8100, Forderungen 10000) und SKR04 (Erlöskonten 4400, 4300, 4100, Debitoren 10000).
  - Automatische Ermittlung von Bruttoumsatz, Soll/Haben-Kennzeichen, Belegdatum (TTMM), Belegfeld 1 (Rechnungsnummer) und Buchungstext sowie Vorab-Summenkontrolle (GET /api/v1/accounting/datev-preview).
- **Hybride E-Rechnung ZUGFeRD 2.2 / Factur-X (PDF/A-3):**
  - Generierung von maschinenlesbaren Hybrid-PDFs mit eingebettetem actur-x.xml (Profil EN 16931 / Comfort) im PDF/A-3 Dateistrom (GET /api/v1/accounting/invoices/{id}/zugferd-pdf).
  - Vollständige Gesetzeskonformität zur E-Rechnungspflicht ab 01.01.2025 im deutschen B2B-Geschäftsverkehr.

## v2.0.44 (08.11.2026) — Live Customer Tracking Portal & Volume Tier Pricing (Phase 15)

- **Echtzeit-Tracking-Portal für Kunden (`backend/app/services/customer_tracking.py`, `backend/app/api/routes/customer_tracking_route.py`):**
  - Öffentliche Auftragsverfolgung über fälschungssichere HMAC-SHA256 Tracking-Tokens (`GET /api/v1/portal/tracking/{token}`) ohne Benutzer-Login.
  - Mehrstufige visuelle Fortschrittsanzeige (`RECEIVED`, `QUEUED`, `PRINTING`, `POST_PROCESSING`, `QUALITY_CHECK`, `DISPATCHED`) mit Live-Schicht, Restzeit, Druckermodell und Sendungsverfolgungsnummer (DHL / DPD / UPS).
- **Dynamische Mengenstaffel-Berechnung (Volume Tier Pricing):**
  - 5-Stufen-Rabattmatrix für B2B- und Serienfertigung (1–9: 0 %, 10–49: 10 %, 50–99: 18 %, 100–249: 25 %, 250+: 32 %).
  - Transparente Ersparnisanzeige (`savings_eur`) und Staffelübersicht (`tiers_overview`) für Kunden im Sofortkalkulator.
- **Nachbearbeitungs-Optionen & 24h-Expressfertigung:**
  - Konfigurierbarer Katalog für Stützstrukturentfernung, thermische Gewindeeinsätze (M2–M6), Oberflächenfeinschliff und Ofen-Tempern.
  - 24h-Expressfertigung mit Prio-Warteschlange an der Spitze der Druckfarm (`express_24h`).
  - Endpunkte: `GET /api/v1/portal/pricing/options`, `POST /api/v1/portal/pricing/calculate-tiers`, `POST /api/v1/portal/tracking/token`.

## v2.0.43 (08.11.2026) — B2B & ISO-9001 Qualitätszertifikat PDF & Auto-Skip Defekt-Ausschluss (Phase 14)

- **DIN A4 ISO-9001 Werks- und Qualitätsprüfzertifikat (`backend/app/services/quality_certificate.py`, `backend/app/api/routes/quality.py`):**
  - Automatisierte PDF-Generierung für Industrie- und B2B-Kunden nach DIN EN 10204 2.1 / ISO-9001.
  - Enthält Druckparameter (Druckzeit, Schichtdicke, Filamentcharge, Nozzle-Ø, Betttemperatur), Qualitätsindex-Score (0–100), Güteklasse (A+, A, B, C), First-Layer-Score, Temperaturabweichung, kryptografischen SHA-256 Prüfhash und QR-Code zur Verifizierung.
  - Endpunkte: `POST /api/v1/quality/certificate/preview`, `POST /api/v1/quality/certificate/pdf`, `GET /api/v1/quality/certificate/{archive_id}/pdf`.
- **Echtzeit-Ausschluss defekter Einzelteile auf dem Druckbett (`backend/app/services/auto_skip_objects.py`):**
  - 2D-Objekt-Mapping von optisch oder per Sensor erkannten Fehlerkoordinaten (`defect_x_mm`, `defect_y_mm`) auf die Bounding-Boxen der platzierten Druckobjekte.
  - Bambu Lab MQTT-Befehlsinjektion (`skip_objects([id])`) zur selektiven Fortsetzung des Restdrucks ohne Abbruch der gesamten Bauplatte.
  - Endpunkte: `POST /api/v1/quality/printers/{printer_id}/skip-objects`, `POST /api/v1/quality/printers/{printer_id}/detect-and-skip`.

## v2.0.42 (08.11.2026) — Raspberry Pi Boot-Crash-Fix (Ollama LLM-Warmup-Sperre & Tailscale-Persistenz)

- **Kein automatisches Ollama-LLM-Warmup mehr beim Systemstart (`backend/app/services/assistant_autoconfig.py`):**
  - `ensure_on_startup()` hat bisher bei jedem Start von PrintLab automatisch `await warmup()` (`POST /api/generate`) an Ollama gesendet und dadurch ein 3B–8B-Sprachmodell (2,5–4,5 GB RAM + 100 % Last auf allen 4 CPU-Kernen) sofort nach dem Booten in den Arbeitsspeicher geladen. Das führte wenige Sekunden nach dem Start von `printlab.service` zum sofortigen OOM-/Spannungs-Absturz des Raspberry Pi.
  - Das automatische Vorladen beim Booten ist jetzt standardmäßig deaktiviert (nur noch auf explizite Anforderung über `PRINTLAB_ASSISTANT_WARMUP=1`).
- **Halbierung der Slicer-Sidecar-Threads beim Start (`backend/app/services/builtin_slicer.py`):**
  - `ensure_builtin_slicer_running()` startet standardmäßig nur noch eine Sidecar-Instanz (`Port 3001`) statt zwei redundanter Uvicorn-Server (`3001` und `3003`).
- **Tailscale bleibt bei Dienst-Neustarts online (`backend/app/services/lifespan_flow.py`, `werkzeuge/pi_neu_installieren.sh`, `werkzeuge/pi_absturzschutz.sh`):**
  - `stop_background_services()` beendet das abgekoppelte `tailscaled` (`start_new_session=True`) beim Neustart von PrintLab nicht mehr, und `KillMode=process` in `printlab.service` verhindert, dass systemd den Tailscale-Daemon beim Neustart von PrintLab mitbeendet.
  - `pi_absturzschutz.sh` begrenzt zudem eine eventuell installierte `ollama.service`-Instanz (`OLLAMA_KEEP_ALIVE=2m`, `OOMScoreAdjust=500`).

## v2.0.41 (08.11.2026) — 2D Auto-Nesting, 3D-Orientierungs-Analyse, M486-Injektor & Farm-Seriensplit (Phase 13)

- **Kollisionsfreies 2D-Multi-Plate-Bin-Packing (`backend/app/services/auto_nesting.py`, `POST /api/v1/fleet/auto-nest`):**
  - Guillotine-Bin-Packer (Best-Short-Side-Fit) mit automatischer $90^\circ$-Rotationsoptimierung für beliebige Stückzahlen und Bauteiltypen auf eine oder mehrere Bauplatten ($256 \times 256\,\text{mm}$).
  - Mathematische Kollisionsfreiheits-Garantie (`verify_no_collisions`), Plattenauslastung in Prozent, Filamentbedarf und Druckzeit pro Platte sowie automatische Erkennung übergroßer Bauteile (`oversized_parts`).
- **Paralleler Farm-Seriensplit (`split_batch_across_fleet`, `POST /api/v1/fleet/batch-split`):**
  - Verteilt die gepackten Bauplatten einer Großserie automatisch per Longest-Processing-Time-First (LPT) auf alle geeigneten, freien Farm-Drucker (passendes Material, Farbe, Düsendurchmesser) und berechnet den realen Speedup-Faktor (`speedup_factor`).
- **Optimale 3D-Druckausrichtung (`suggest_optimal_orientation`, `POST /api/v1/fleet/orientation-check`):**
  - Bewertet alle 6 orthogonalen Ausrichtungen anhand von Betthaftungsfläche, Kippsicherheit (Schwerpunkthöhe) und Überhanganteil.
- **G-Code `M486` Object-Exclusion-Injektor (`inject_m486_object_markers`, `POST /api/v1/fleet/gcode-m486`):**
  - Analysiert Slicer-G-Code und injiziert fehlende `M486 T<count>` / `M486 S<idx>` / `M486 S-1` Marker für das gezielte Überspringen einzelner fehlerhafter Bauteile während des Drucks.

## v2.0.40 (08.11.2026) — Raspberry Pi OOM-Absturzschutz beim Update & systemd Auto-Restart-Härtung

- **Vermeidung von OOM-Kernel-Freezes bei In-App-Updates (`backend/app/api/routes/updates.py`):**
  - `_perform_update` überspringt `npm install` und `npm run build` (`vite build`) auf dem Zielgerät automatisch, sobald das vorab gebaute Frontend (`static/index.html`) bereits im Repository liegt (optional erzwingbar über `PRINTLAB_FORCE_FRONTEND_BUILD=1`).
  - Verhindert den >2,5-GB-RAM-Peak beim Kompilieren von >3.000 Vite-Modulen auf dem Raspberry Pi sowie das Löschen von `static/` (`emptyOutDir`) bei einem Abbruch mitten im Build.
- **Zuverlässiger Git-Tag-Fallback bei Updates (`backend/app/api/routes/updates.py`):**
  - Doppeltes `return None` im `HTTPError`-Fallback von `_discover_target_release` entfernt und automatischen Fallback auf `_git_tag_releases()` ergänzt, wenn GitHub `/releases` eine leere Liste oder `404` liefert.
- **Automatischer Neustart nach Boot & Absturz (`werkzeuge/pi_neu_installieren.sh`, `werkzeuge/pi_absturzschutz.sh`, `werkzeuge/ueberwachung.py`):**
  - `loginctl enable-linger` wird sowohl bei der Installation als auch im Absturzschutz-Skript aktiviert, damit `systemd --user` den Dienst `printlab.service` und `printlab-watch.timer` beim Booten ohne offene SSH-Sitzung startet.
  - `StartLimitIntervalSec=0` und `OOMScoreAdjust=-200` in `printlab.service` sowie Drop-In `restart.conf` für User- und System-Units eingetragen, damit systemd nach mehreren Startfehlern nicht dauerhaft in `start-limit-hit` stehen bleibt.
  - `systemctl --user reset-failed printlab.service` vor jedem Neustart in `werkzeuge/ueberwachung.py` ergänzt.
  - Kernel-Sysctl (`vm.oom_kill_allocating_task=1`, `kernel.softlockup_panic=1`, `kernel.hung_task_panic=1`) in `werkzeuge/pi_absturzschutz.sh` verschärft, damit der Pi bei Speicherknappheit nicht im SD-Swap-Thrashing einfriert.

## v2.0.39 (08.11.2026) — Finaler Gesamttest & Exzellenz-Zertifizierung aller 10 Domänen (Phase 12)

- **Vollständige Verifikation aller 12 Ausbauphasen (v2.0.28 bis v2.0.39):**
  - **Backend-Zertifizierung:** 82/82 Phasen-Tests (Slicer-Cache, Presets, AMS Spool Auto-Fallback, GPIO-Hardware/Not-Halt, KI-Schichtanalyse, Kundenportal 2.0, Flottenmanagement, E2E-Benchmarks, Dateigrößen-Budgets) in 13,9s grün.
  - **Frontend- & WCAG 2.1 AA-Zertifizierung:** 43/43 Vitest-Assertions (useFocusTrap, ConfirmModal, AlertModal, PreviewModalShell, PrinterMovementPopover) in 2,87s grün; 199 Produktions-Bundles Safari-16.0-Baseline-konform.
  - **Durchstich-Abnahme (bnahme.py --nur-durchstich):** Alle 5 End-to-End-Stufen (Angebots-Link & XRechnung, Hardware-Trockenlauf & Not-Halt, Einmess-Assistent & Plattenwechsel, Kamera-Einmessung & Leerbett-Erkennung, Integrierter Slicer STL/3MF -> G-Code) mit 0 Fehlern und 0 Hinweisen bestanden.
  - **Statische Build-Hash-Synchronisation:** static/BUILD_SOURCE_SHA nach CRLF-Normalisierung festgeschrieben.

## v2.0.38 (08.11.2026) — E2E Integration, WebSocket-Parallelauslieferung & Performance-Benchmarks (Phase 11)

- **Paralleler WebSocket-Fanout & Slow-Client-Isolierung (`backend/app/core/websocket.py`):**
  - Umstellung von `ConnectionManager.broadcast()` und `broadcast_to_user()` von sequenzieller Auslieferung unter `self._lock` auf paralleles `asyncio.gather()` außerhalb des Verbindungs-Locks.
  - Pro-Client Sende-Timeout (`send_timeout=2.0s` via `asyncio.wait_for`), sodass langsame oder hängende TCP-Clients weder den Broadcast noch neue `connect`/`disconnect`-Vorgänge blockieren.
  - Automatische Bereinigung abgebrochener oder in ein Timeout gelaufener Sockets sowie Echtzeit-Latenzmessung (`last_broadcast_ms`, `avg_broadcast_ms`, `max_broadcast_ms`, `dropped_connections`).
- **Echtzeit-Telemetrie-Endpunkt (`GET /api/v1/fleet/metrics`):**
  - Neues Schema `FleetMetricsResponse` (`backend/app/schemas/fleet.py`) und Route in `backend/app/api/routes/fleet.py` sowie Frontend-Client `getFleetMetrics()` in `frontend/src/api/hardware_endpoints.ts`.
- **Präziseres Farb-Matching im Flotten-Load-Balancer (`backend/app/services/fleet_load_balancer.py`):**
  - Differenzierung zwischen exaktem Material- + Farb-Treffer (`+25.0` Punkte) und reinem Material-Treffer bei abweichender Spulenfarbe (`+15.0` Punkte).
- **E2E-Integrations- & Performance-Benchmark-Suite (`backend/tests/unit/test_e2e_and_performance_benchmarks.py`):**
  - **WebSocket-Stresstest:** 100 parallele Clients + 2 fehlerhafte/hängende Clients in <250ms inkl. automatischer Eviction.
  - **Load-Balancer-Benchmark:** Vollständiges Fitness-Scoring und Dispatching über 50 Farm-Drucker in <50ms.
  - **E2E-Dokumentenpipeline:** Binäres STL -> 3D-Mesh-Analyse -> Sofort-Kalkulation -> DIN A4 Lieferschein-PDF + 2 Thermo-Versandetiketten (`100x150` & `62x29`) in <1.5s.
  - **E2E-Flotten-API-Workflow:** WebSocket-Broadcast -> Fleet Overview -> Batch-Pause nach Standort -> Metrik-Verifikation.

## v2.0.37 (08.11.2026) — Erweitertes Drucker-Flottenmanagement & Batch-Steuerung (Phase 10)

- **Echtzeit-Flottenübersicht (`GET /api/v1/fleet/overview`):**
  - Aggregierte Live-Kennzahlen über alle aktiven Drucker (`total_printers`, `online_printers`, `printing_count`, `paused_count`, `idle_count`, `maintenance_count`, `hms_error_count`).
  - Detaillierte Job-Zusammenfassung (`FleetJobSummary`) für alle laufenden Druckaufträge inklusive Fortschritt, verbleibender Druckzeit, aktuellem Layer und Standort-Gruppierung (`locations`).
- **Batch-Kommandosteuerung über die gesamte Flotte (`POST /api/v1/fleet/command`):**
  - Unterstützung für flottenweite Sammelaktionen: `pause`, `resume`, `stop`, `emergency_stop` (inkl. `M112`), `chamber_light_on`, `chamber_light_off`, `maintenance_enter` und `maintenance_exit`.
  - Flexible Zielauswahl über explizite `printer_ids` oder Standortfilter (`location`), mit detaillierter Ergebnisrückmeldung (`succeeded`, `failed`, `skipped`).
- **Synchrone Flotten-Telemetrie-Aktualisierung (`POST /api/v1/fleet/sync`):**
  - Erzwingt sofortige Status-Updates über `printer_manager.request_status_update` für alle aktiven Drucker der Farm.
- **Pydantic-Schemas & Frontend-API-Anbindung:**
  - Neues Schema-Modul `backend/app/schemas/fleet.py` (`FleetCommandRequest`, `FleetCommandResponse`, `FleetCommandResultItem`, `FleetJobSummary`, `FleetOverviewResponse`).
  - Frontend-Integration in `frontend/src/api/hardware_endpoints.ts` (`getFleetOverview`, `executeFleetCommand`, `syncFleetTelemetry`).
- **Tests & Qualitätssicherung:**
  - Neue Unit-Test-Suite `backend/tests/unit/test_fleet_routes.py` für Flottenübersicht, Pause/Resume-Batch, Not-Halt (`M112`), Bauraumlicht, Wartungsmodus und Telemetrie-Sync (100% grün).

## v2.0.36 (08.11.2026) — Vollständige Barrierefreiheit & WCAG 2.1 AA Audits (Phase 9)

- **Zentraler Focus-Trap & Keyboard-Management Hook (`useFocusTrap.ts`):**
  - **Fokus-Einschluss (Focus Trap):** Verhindert das Ausbrechen von Tab und Shift-Tab Navigation in den Hintergrundbereich während geöffnete Dialoge aktiv sind (WCAG 2.1.2 No Keyboard Trap).
  - **Escape-Key Handler:** Globales und kontextsensitives Schließen von Modals über Escape mit vollständiger Scroll-Verriegelung des `body`-Elements (`overflow: hidden`).
  - **Automatischer Fokus & Rücksprung:** Automatisches Fokussieren des ersten interaktiven Elements beim Öffnen und zuverlässige Rückführung des Tastaturfokus auf das auslösende Element beim Schließen (WCAG 2.4.3 Focus Order).
- **Semantische ARIA-Überarbeitung aller Kern-Modals:**
  - **`ConfirmModal.tsx`:** Dynamische Rollenvergabe (`role="alertdialog"` für Warnungen/Gefahren, `role="dialog"` für Standard), `aria-modal="true"`, `aria-labelledby="confirm-modal-title"` und `aria-describedby="confirm-modal-description"`.
  - **`AlertModal.tsx`:** Barrierefreier Hinweisdialog mit `role="alertdialog"`, `aria-modal="true"`, dedizierten Titel- und Beschreibungs-IDs sowie automatischer Fokusführung.
  - **`PreviewModalShell.tsx`:** Vollständige Barrierefreiheit für alle Datei- und 3D-Viewer (3D-Model, G-Code, PDF, Spreadsheet, Image) inklusive Screen-Reader-Titel und Vollbild-Tastaturbehandlung.
- **Barrierefreiheit im Kundenportal (`CustomerPortalPage.tsx`):**
  - **Barrierefreie Dropzone:** Umwandlung der 3D-Upload-Zone in ein vollwertiges Tastatur-Bedienelement mit `role="button"`, `tabIndex={0}`, `aria-label` und Enter/Leertaste-Aktivierung.
  - **Screen-Reader-Unterstützung für Regler und Auswahlen:** Infill-Slider mit `aria-valuemin`, `aria-valuemax`, `aria-valuenow`, `aria-label`; Material- und Mengenstaffelknöpfe mit dynamischem `aria-pressed`.
- **Barrierefreiheit der Drucker-Achsensteuerung (`PrinterMovementPopover.tsx`):**
  - Jog-Popover als eigenständiger Dialog mit `role="dialog"`, `aria-haspopup="dialog"`, `aria-expanded` und `aria-pressed` für Schrittweiten-Buttons (1/10/50mm).
- **Test-Suite & Qualitätssicherung:**
  - Neuer Test-Satz `useFocusTrap.test.tsx`: 7 Unit-Tests zur Verifizierung von Fokus-Einschluss, Tab-Wrapping, Shift-Tab, Escape, Scroll-Lock und Fokus-Wiederherstellung.
  - Erweiterung von `ConfirmModal.test.tsx`: 20/20 Tests zur Verifizierung von ARIA-Attributen und Tastatur-Navigation.
  - 6/6 Tests für `PrinterMovementPopover.test.tsx` und 4/4 Tests für `AlertModal.test.tsx`.

## v2.0.35 (08.11.2026) — Code-Modularisierung der Monolithen & Dateigrößen-Budgets (Phase 8)

- **Modularisierung von library.py (Backend-Bibliotheksverwaltung):**
  - Reduzierung des Monolithen von 6.094 Zeilen auf 3.975 Zeilen (-2.119 Zeilen, -35%).
  - **library_helpers.py (854 Zeilen):** Saubere Kapselung von 3MF-Metadaten-Bereinigung, Pfadvalidierungen, STL/PDF-Thumbnail-Generierung und Sichtbarkeitsprüfungen.
  - **library_slicing.py (1.465 Zeilen):** Vollständige Auslagerung der Slicing-Workflows, Preset-Auflösung, G-Code-Extraktion, Cross-Class-Multi-Plate-Schleifen und Slicing-Jobs.
  - Rückwärtskompatible Re-Exporte aller Funktionen in library.py, sodass bestehende Integrationen unberührt bleiben.
- **Modularisierung von ambu_mqtt.py (MQTT-Druckerkommunikation):**
  - Reduzierung des Monolithen von 8.249 Zeilen auf 7.660 Zeilen (-589 Zeilen).
  - **ambu_mapping.py (627 Zeilen):** Saubere Kapselung aller AMS- und Nozzle-Rack-Mapping-Logiken, A2L Lite Einheiten-Normalisierung, 	ray_exist_bits-Bitmaskenberechnung und Rack-Positionierungs-Algorithmen.
- **Modularisierung von PrinterCard.tsx (Frontend-Druckersteuerung):**
  - Reduzierung der Hauptkarte von 5.232 Zeilen auf 4.981 Zeilen (-251 Zeilen).
  - **PrinterMovementPopover.tsx (215 Zeilen):** Auslagerung der interaktiven Achsensteuerung (XY, Z, Extruder, Homing, Schrittweitenauswahl 1/10/50mm) mit integrierter Bauraum-Kollisionswarnung (#2579).
  - **PrinterConfirmModals.tsx (190 Zeilen):** Zentrale Kapselung aller Betriebs- und Sicherheitsdialoge (Strom An/Aus, Wartungsmodus bei aktivem Druck, Abbruch, Pause, Fortsetzen, HA-Schalter).
- **Verschärfung der Dateigrößen-Budgets (	est_file_size_budget.py):**
  - ackend/app/api/routes/library.py: Budget gesenkt von 6.100 auf 4.200 Zeilen.
  - ackend/app/services/bambu_mqtt.py: Budget gesenkt von 8.275 auf 7.700 Zeilen.
  - rontend/src/pages/PrinterCard.tsx: Budget gesenkt von 5.300 auf 5.000 Zeilen.
- **Qualitätssicherung & Tests:**
  - 100% Pass auf allen 106 Bibliotheks- und Slicing-Tests.
  - 100% Pass auf allen 675 MQTT- und Hardware-Tests.
  - Vollständiger 5/5 Durchstich-Test bestanden (bnahme.py --nur-durchstich).

## v2.0.34 (08.11.2026) — Kundenportal 2.0 & Sofort-Kalkulator mit 3D-Upload, Lieferschein & Thermo-Labels (Phase 7)

- **3D-Mesh- und Geometrieanalyse (`mesh_analysis.py`):**
  - **STL, 3MF & OBJ Geometrieextraktion:** Automatisches Auslesen von Nettovolumen (cm³), Bounding-Box-Abmessungen (X × Y × Z in mm), Oberfläche (cm²), Dreiecksanzahl und Wasserdichtigkeit via `trimesh`.
  - **Bambu Lab Bauraum-Prüfung:** Automatischer Abgleich gegen den 256 × 256 × 256 mm Druckbereich mit visueller Warnung bei Übergröße.
  - **3D-Thumbnail-Vorschau:** Generierung eines 2D-Isometrie-Renderings direkt aus den Mesh-Daten für Kundenportal und Auftragsübersicht.
- **Lieferschein- & Thermo-Versandetiketten-Dienst (`delivery_note_service.py`):**
  - **DIN A4 Lieferschein (PDF):** Druckfertiges Warenbegleitdokument mit Firmenkopf, Kundendaten, detaillierter Positionstabelle, Material-/Gewichtsdaten und rechtssicherem Empfangsbestätigungsfeld.
  - **Thermo-Versandetiketten (PDF):** Vorkonfektioniert für Standard-Thermo-Versandaufkleber (100 × 150 mm / DHL/UPS) sowie Brother QL / Dymo Kompakt-Etiketten (62 × 29 mm).
  - **Dynamischer Tracking-QR-Code:** Auf allen Begleitdokumenten eingebettet; führt direkt zum hinterlegten Auftrag im Kundenportal.
- **Erweiterte Kundenportal-API (`customer_portal_route.py`):**
  - `POST /api/v1/portal/analyze-model`: Analysiert hochgeladene 3D-Modelle ohne vorheriges Speichern.
  - `POST /api/v1/portal/quote-from-model`: Erzeugt aus 3D-Modell und Parametern ein verbindliches Sofort-Angebot (`SQ-XXXXXXXX`).
  - `GET /api/v1/portal/quote/{quote_id}`: Ruft gespeicherte Kalkulationen ab.
  - `GET /api/v1/portal/delivery-note/{quote_id}/pdf`: Generiert und liefert den Lieferschein als PDF.
  - `GET /api/v1/portal/shipping-label/{quote_id}/pdf`: Liefert das passende Thermo-Versandetikett als PDF.
- **Web-Frontend Kundenportal 2.0 (`CustomerPortalPage.tsx`):**
  - **Drag-and-Drop 3D-Upload:** Barrierefreie Dateiauswahl mit Live-Statistiken (Volumen, Maße, Bauraum-Check).
  - **Interaktiver Konfigurator:** Materialprofile (PLA, PETG, ABS, ASA, TPU, PLA-CF), Infill-Schieberegler (5–100%), Schichthöhen (0.12–0.28 mm) und Mengenstaffel mit Rabatten (5% ab 5 Stk., 10% ab 10 Stk., 15% ab 25 Stk.).
  - **Transparente Preiskalkulation:** Live-Aufschlüsselung von Material-, Maschinenlaufzeit- und Rüstkosten sowie MwSt. und Gesamtsumme.
  - **Bestellabschluss & Dokumente:** Integrierter Stripe Checkout sowie direkte 1-Klick-Downloads für Lieferschein und Thermo-Labels.
  - Öffentliche Zugänglichkeit unter `/portal` und `/kalkulation` sowie Direktlink auf `FinancePage.tsx`.
- **Test-Suite:**
  - `test_mesh_analysis.py`: 4 Unit-Tests für Volumen, Bauraumgrenzen, fehlerhafte und leere Dateien.
  - `test_delivery_note_service.py`: 3 Unit-Tests für DIN A4 Lieferschein und Thermo-Labels (100x150 mm & 62x29 mm).
  - `test_customer_portal_v2_api.py`: 4 Integrationstests für Analyse, Sofortkalkulation, Lieferschein- und Label-PDF-Routen.

## v2.0.33 (07.11.2026) — KI & Kamera: Kontinuierliche Schichtanalyse & Edge-Spaghetti-Detektor (Phase 6)

- **Schneller lokaler Edge-Spaghetti-Detektor (`spaghetti_detector.py`):**
  - **OpenCV CLAHE-Beleuchtungskompensation:** Normalisiert Helligkeit und Kontrastschwankungen im LAB-Farbraum (Chamber-LED an/aus, Tag/Nacht, Reflexionen) vor der Merkmalsextraktion.
  - **Sobel-Orientierungsentropie:** Mathematische Trennung zwischen geordneten Druckbahnen (Wände, Gitter, Infill mit 0°/45°/90° Orientierungsspitzen) und chaotischem Filament-Salat (isotrope Winkeldistribution mit hoher Shannon-Entropie > 0.70).
  - **Kantendichte & Kontur-Clusterung:** Findet Spaghetti-Fäden mittels Canny-Kantendichte und gruppiert morphologische Filament-Nester zu einer exakten Fehler-Bounding-Box.
  - **Ultra-performant:** Läuft in unter 25 ms auf Raspberry Pi 5 / CPU ohne Cloud- oder LLM-Latenz.
- **Kontinuierlicher Schichtanalyse-Dienst (`layer_inspection.py`):**
  - Hook in `on_layer_change` in `printer_telemetry_flow.py`: Prüft das Druckbett im einstellbaren Takt (z. B. alle 2–3 Schichten).
  - **Schwellwert- & Bestätigungsfilter:** Verhindert Fehlalarme durch vorübergehende Verdeckungen (z. B. durch den Druckkopf) via Konfigurationsparameter `consecutive_alerts` (Standard: 2 bestätigte Prüfungen in Folge).
  - **Automatischer Not-Stopp (Auto-Pause):** Sendet bei bestätigtem Fehldruck sofort `pause_print()` an den Drucker, archiviert ein annotiertes Beweisfoto in der Fehlerbild-Sammlung und löst die AI-Alarmierungs-Pipeline aus.
  - Ringpuffer für die letzten 50 Schichtprüfungen mit Schichtnummer, Entropie, Kantendichte und Status.
- **API-Endpunkte (`layer_inspection.py`):**
  - `GET /api/v1/printers/{id}/layer-inspection`: Status, Konfiguration und Historie.
  - `PUT /api/v1/printers/{id}/layer-inspection`: Konfiguration aktualisieren.
  - `POST /api/v1/printers/{id}/layer-inspection/reset`: Laufenden Fehlerzähler zurücksetzen.
  - `POST /api/v1/printers/{id}/layer-inspection/test`: Sofortige Einzelprüfung mit Live-Kamerabild oder Test-Upload inklusive Base64-Vorschau.
- **Web-Frontend (`LayerInspectionCard.tsx`):**
  - Neues Diagnose- und Überwachungs-Panel auf der Wartungsseite mit Live-Statusanzeige, Sensitivitäts-Schieberegler, Prüfintervall, Auto-Pause-Schalter, Test-Upload mit annotierter Bildvorschau und Verlaufstabelle.
  - Direkte Schalter-Integration in der zentralen Karte `AiChecksCard.tsx`.
- **Test-Suite:**
  - `test_spaghetti_detector.py` (5 Unit-Tests für Normalisierung, Entropie, Gitter vs. Spaghetti, Bildformate).
  - `test_layer_inspection.py` (6 Unit-Tests für Konfiguration, Intervallfilter, Notpause-Ablauf, Sofort-Test).
  - `test_layer_inspection_api.py` (3 Integrationstests für REST-Endpunkte).

## v2.0.32 (07.11.2026) — GPIO Hardware-Taster, Not-Halt-Dienst & Servo-Justierung (Phase 5)

- **GPIO Not-Halt & Taster-Dienst (`gpio_hardware.py`):**
  - **Physischer Not-Halt (E-Stop):** Überwachung von GPIO 26 mit Software-Entprellung (50 ms) im Öffner- (NC) oder Schließer-Modus (NO). Bei Unterbrechung werden sofort alle Schrittmotoren stromlos geschaltet, aktive Drucke gestoppt und neue Warteschlangen-Aufträge verriegelt.
  - **Sicherheits-Verriegelung:** Der Not-Halt kann erst quittiert werden, wenn der physische Pilztaster mechanisch entriegelt ist.
  - **Quittier- & Pausetaster:** Physischer Quittiertaster (GPIO 16) zum Rücksetzen des Not-Halts oder Bestätigen von Plattenwechseln; Pausetaster (GPIO 20) zum Anhalten/Fortsetzen des Drucks.
  - **Status-LED-Ansteuerung:** GPIO 21 signalisiert den Betriebszustand (Bereit, Druckt, Not-Halt).
- **Servo-Winkel-Justierassistent:**
  - Kalibrierung der Endlagen für Türschließer-Servos (`zu_grad`, `offen_grad`) direkt über Schieberegler im Web-Interface mit Live-Testfahrt ohne manuelle JSON-Edits.
- **Web-Frontend (`GpioHardwareCard.tsx`):**
  - Neues Hardware-Bedienfeld auf der Wartungsseite mit Not-Halt-Statusbanner, rotem Not-Aus-Schalter, Quittierungs-Button, Live-Pinanzeige und Servo-Kalibrierung.
- **Unit-Tests:**
  - `backend/tests/unit/test_gpio_hardware.py` (4 Tests) deckt Status, Entprellung, E-Stop-Auslösung, Reset und Kalibrier-Endpunkte vollständig ab.

## v2.0.31 (07.11.2026) — Intelligenter Rollentausch & AMS Spool Auto-Fallback (Phase 4)

- **Intelligenter AMS Rollentausch & Spool-Auto-Fallback (`spool_auto_fallback.py`):**
  - **Automatische Backup-Erkennung:** Identifiziert kompatible Rollenpaare in allen AMS-Einheiten des Druckers basierend auf Materialtyp (PLA, PETG etc.), Farb-Kompatibilität (exakter Hex-Code oder Delta-E Schwellenwert) und Düsendurchmesser.
  - **Proaktive Auto-Refill-Aktivierung:** Beim Druckstart in `print_scheduler.py` und bei der Filament-Defizit-Prüfung in `filament_deficit.py` wird Bambus natives `ams_filament_backup` automatisch auf dem Drucker aktiviert, wenn kompatible Spulen geladen sind. Dies verhindert Druckabbrüche und Wartepausen bei leerlaufenden Spulen.
  - **Material-Pooling bei Defiziten:** Bei aktiviertem Auto-Fallback poolt PrintLab das Restfilament aller kompatiblen Schächte, sodass Aufträge ohne Fehlalarm starten können, wenn die Summe des Filaments ausreicht.
- **Neue API-Endpunkte für AMS-Fallback:**
  - `GET /api/v1/printers/{id}/ams-backup-pairs`: Liefert die aktiven und redundanten Spulenpaarungen pro AMS-Einheit mit Schacht-Nummern und Restmengen.
  - `POST /api/v1/printers/{id}/ams-auto-fallback/apply`: Erzwingt die proaktive Aktivierung des nativen AMS-Backups für kompatible Rollen.
- **Slicer & Slicing-Stabilität:**
  - `tree_support_wall_count` wird bei allen Prozesskonfigurationen standardmäßig auf `"0"` vorgegeben, wodurch der OrcaSlicer CLI Returncode 238 (-1 out of range) vollständig verhindert wird.
  - Linux-Paket-Abhängigkeiten (`libwebkit2gtk-4.1-0`, `xvfb`) und Multi-User-Service-Neustart in `werkzeuge/pi_slicer_installieren.sh` verbessert.

## v2.0.30 (07.11.2026) — Slicer-Preset-Manager UI & Profil-Verwaltung (Phase 3)

- **Slicer-Preset-Manager im Web-Frontend (`LocalProfilesView.tsx`):**
  - **Neues Profil erstellen:** Dialog zur Erstellung benutzerdefinierter Filament- und Prozess-Profile mit Auswahl vorgefertigter Basis-Vorlagen (Generic PLA, PETG, ABS, TPU sowie 0.20mm Standard, 0.12mm Fein, 0.28mm Schnell, 0.20mm Stabil).
  - **Profil bearbeiten:** Umfassender Editor mit Formular-Modus (Drucktemperaturen, Bett-Temperatur, Volumengeschwindigkeit, Schichthöhe, Wandlinien, Infill-Muster, Stützen etc.) und Experten-Modus (Live-JSON-Editor mit Syntax-Validierung).
  - **Profil klonen:** 1-Klick-Duplizierung bestehender Presets mit automatischer fortlaufender Namensgebung (`(Kopie)`).
  - **Profil exportieren:** Direkter Download als Bambu Studio / OrcaSlicer kompatibles `.json`.
  - **Kategorie-Filter:** Tab-Leiste zur schnellen Umschaltung zwischen allen Profilen, Filamenten, Prozessen und Druckern mit Mengenzählern.
- **Backend-Erweiterungen für Profile (`local_presets.py`):**
  - Neuer Endpunkt `GET /api/v1/local-presets/templates` für Standardvorlagen.
  - Neuer Endpunkt `POST /api/v1/local-presets/{id}/clone` zum Klonen.
  - Automatische Sanitisierung von Prozess-Parametern beim Anlegen und Aktualisieren zur Verhinderung von OrcaSlicer-Range-Fehlern.
  - Unit-Tests in `backend/tests/unit/test_local_presets_api.py`.

## v2.0.29 (07.11.2026) — Slicer-Cache-Hygiene & 3D-Toolpath-Direktvorschau

- **Slicer-Cache-Bereinigung & Speicher-Hygiene (`slicer_cache.py`):**
  - Automatischer Hintergrund-Watchdog bereinigt verwaiste temporäre Slicing-Ordner (`bambu_slice_*`) im System-Temp-Verzeichnis periodisch.
  - Begrenzt überdimensionierte Slicer-Logdateien (`*.log` > 5 MB) durch automatische Rotation/Kürzung.
  - Neue System-Endpunkte `GET /api/v1/system/slicer-cache` und `POST /api/v1/system/slicer-cache/clean` für Monitoring und manuelle Bereinigung.
  - Unit-Tests in `backend/tests/unit/test_slicer_cache.py`.
- **3D G-Code / Toolpath Direktzugriff nach Slicen:**
  - `ToastContext` um sekundäre Aktionen (`secondaryAction`) erweitert.
  - Slice-Fertigstellungs-Meldung bietet neben `[Jetzt drucken]` nun auch direkt `[3D-Vorschau]` an, um die visualisierten Werkzeugbahnen und Schichten ohne Umwege im Three.js G-Code-Viewer zu betrachten.
  - Frontend-Produktions-Build aktualisiert.

## v2.0.28 (07.11.2026) — OrcaSlicer Parameter-Validierung & Auto-Korrektur (tree_support_wall_count)

- **OrcaSlicer CLI Range-Validierungsfehler behoben (Returncode 238):**
  - **Tree-Support-Wandanzahl sanitisiert:** Bambu Studio / Bambu Cloud Profile setzen `tree_support_wall_count: -1` als Sentinel für "Auto". OrcaSlicer v2.4.2 validiert diesen Wert strikt gegen den Wertebereich `[0.0, 2.0]` und bricht mit Returncode 238 ab (`tree_support_wall_count: -1 not in range [0.000000,2.000000]`).
  - `slicer_cli.py`, `preset_resolver.py` und `library.py` sanitieren negative Sentinel-Werte nun proaktiv und setzen `tree_support_wall_count` auf den gültigen Standardwert `"0"`.
  - Zusätzliche Absicherung für weitere Bambu Studio Sentinel-Werte wie `raft_first_layer_expansion`, `prime_tower_brim_width` und `support_bottom_interface_spacing` (auf `0` geclampt).
  - Chirurgische Bereinigung eingebetteter Sentinels aus `.3mf`-Dateien (`project_settings.config`) auch beim direkten Slicing via Sidecar.
- **Resiliente automatische Fehler-Selbstheilung bei Slicer-Validierungsfehlern:**
  - Erkennt `slicer_cli.py` in der Slicer-CLI-Ausgabe einen Wertebereichs-Fehler (`<param>: <val> not in range [<min>, <max>]`), wird der betreffende Parameter automatisch auf den erlaubten Grenzwert geclampt und der Slice-Auftrag transparent wiederholt, ohne dass der Benutzer mit einem Fehlerdialog abbricht.

## v2.0.27 (07.11.2026) — SliceModal Stabilität & Slicer-Fehlerbehebung

- **SliceModal UI-Crash behoben (`(intermediate value).trim is not a function`):**
  - Robuste Typ-Normalisierung (`normalizeTypeString`) in `slicePresetPicker.ts` verhindert Abstuerze beim Oeffnen des Slicer-Fensters, wenn `filament_type` als Array (`["PLA"]`) oder `null`/`undefined` geliefert wird.
  - Backend-Bereinigung in `builtin_slicer.py` und `slicer_presets.py`: `filament_type` wird strikt zu einem standardkonformen String (`str`) normalisiert.
  - Automatischer Pydantic-Validator in `UnifiedPreset` garantiert typsichere Serialisierung der Preset-Daten.
  - Neu gebautes Produktions-Frontend in `static/` mit validiertem Quell-Hash.
- **Linux / Raspberry Pi WebKitGTK 4.1 Laufzeitumgebung & Fehlerbehandlung:**
  - `werkzeuge/pi_slicer_installieren.sh` installiert gezielt `libwebkit2gtk-4.1-0` und `libjavascriptcoregtk-4.1-0` fuer Raspberry Pi OS 12 (Bookworm) und neuere Debian/Ubuntu-Systeme.
  - Automatischer Installationsversuch im Slicer-Wrapper `run_slicer.sh` bei fehlenden Bibliotheken.
  - Verstaendliche, praezise Handlungsanweisung im Slice-Fehlerdialog mit dem exakten Terminalbefehl statt kryptischem Returncode 1.

## v2.0.26 (06.11.2026) — Offizielle OrcaSlicer-Engine integriert (GitHub Auto-Download & Headless-Slicing)

- **Echter GitHub-Slicer statt fehlerhaftem Python-Code (`builtin_slicer.py` & `slicer_manager.py`):**
  - Vollstaendige Abloesung des frueheren Polygon-basierten Python-Slicers durch die offizielle **OrcaSlicer v2.4.2 CLI-Engine** direkt von GitHub (`SoftFever/OrcaSlicer` sowie `kldzj/orca-slicer-arm64`).
  - Komplexe Geometrien, Handyhalter, Loecher, Waende, Infill und Ueberhaenge werden 1:1 exakt in echten Bambu Lab G-Code geslict – keine massiven Kloetze oder fehlerhaften Gitterstrukturen mehr.
  - Automatischer Download und Entpacken der passenden Binaerdatei fuer Windows (x64 / ARM64) und Linux / Raspberry Pi (x86_64 / aarch64 mit Xvfb-Headless-Unterstuetzung).
- **Robuste Profil- & Druckervalidierung (`slicer_cli.py`):**
  - Automatische Injektion von `compatible_printers` in Prozessprofile, sodass alle Druckerprofile (Bambu Lab P2S, P1S, X1 Carbon, A1, A1 mini, H2D) ohne OrcaSlicer-Preset-Fehler sauber geslict werden.
  - Automatische Zentrierung (`--arrange 1`) und Vermeidung der Bambu Lab Bett-Ausschlusszone (Cutter/Wiper) fuer STL-Modelle.
  - Automatischer Layer-Reset (`layer_gcode: ";AFTER_LAYER_CHANGE\nG92 E0"`) zur Verhinderung von Rundungsfehlern bei relativer Extrusion.
  - Praezise Rueckgabe von Druckzeit (`seconds`) und Filamentgewicht (`grams`) aus den erzeugten G-Code-Dateien und `slice_info.config`.
- **System-Verwaltung (`/api/v1/system/slicer-engine`):**
  - Neue API-Endpunkte zur Abfrage des Slicer-Zustands (`GET /slicer-engine`) und zur Hintergrund-Installation von GitHub (`POST /slicer-engine/install`).
  - Standalone-Installer `werkzeuge/pi_slicer_installieren.sh` fuer unkomplizierte Einrichtung auf Raspberry Pi OS.
- **SliceModal UI-Crash behoben (`(intermediate value).trim is not a function`):**
  - Robuste Typ-Normalisierung (`normalizeTypeString`) in `slicePresetPicker.ts` verhindert Abstuerze, wenn `filament_type` als Array (`["PLA"]`) oder `null`/`undefined` geliefert wird.
  - Backend-Bereinigung in `builtin_slicer.py` und `slicer_presets.py`: `filament_type` wird strikt zu einem standardkonformen String normalisiert.

## v2.0.25 (06.11.2026) — Vollwertige Solid-Skin & Mehrfach-Wand-Slicing, Pi OrcaSlicer-Installer

- **Vollstaendige Solid-Skin- & Mehrfach-Wand-Engine (`builtin_slicer.py`):**
  - **Dichte Decken & Boeden (Solid Shells):** Die ersten 4 Schichten am Druckbett und die obersten 4 Schichten werden zu 100% vollflaechig mit 0.42 mm Strangabstand gedruckt.
  - **Automatische Solid-Skin fuer Schraegflaechen & Ueberhaenge:** Schraeg abfallende Flaechen und Rampen (z. B. Handyhalterungen) werden schichtuebergreifend erkannt und dicht geschlossen statt als offenes Gitter gedruckt.
  - **Mehrfach-Waende (Inner & Outer Perimeters):** Exakte Umsetzung von `wall_loops` (2, 3 oder mehr Waende) durch geometrisches Polygon-Insetting (0.40 mm Versatz) mit automatischer Singularitaets- und Invertierungspruefung.
  - **45°/-45° Wechselschraffur:** Das Infill wechselt schichtweise den Winkel (+45° / -45°), sodass ein stabiles, tragendes Kreuzgitter entsteht.
  - **Bambu-Feature-Tags & Faden-Vermeidung:** Ausgabe von `; FEATURE: Outer wall`, `; FEATURE: Inner wall`, `; FEATURE: Top surface`, `; FEATURE: Sparse infill` zur korrekten Farbdarstellung im Bambu-Studio-Vorschaufenster sowie 0.8 mm Retraktion vor laengeren Travel-Fahrten.
- **OrcaSlicer CLI Installer fuer Raspberry Pi (`werkzeuge/pi_slicer_installieren.sh`):**
  - Ein-Klick-Installation des offiziellen OrcaSlicer ARM64 Linux AppImages inklusive Xvfb-Headless-Wrapper auf dem Raspberry Pi 4 / 5.
  - Ermoeglicht bei Bedarf vollwertiges Desktop-Slicing (inkl. Baum-Supports, adaptiver Schichthoehe, Nahtplatzierung) direkt auf dem Pi.
  - Automatische Erkennung in `slicer_cli.py` unter `/usr/local/bin/orca-slicer` und `/opt/orca-slicer/`.

## v2.0.24 (06.11.2026) — Raspberry Pi Absturzschutz, Watchdog-Auto-Reboot, Planarer Python-Slicer & MakerWorld-Download

- **Raspberry Pi Absturzschutz & Watchdog-Automatisierung (`werkzeuge/pi_absturzschutz.sh`):**
  - Automatisches sauberes Rebooten bei Freezes/Hangs durch Aktivierung des Hardware-Watchdogs (`bcm2835_wdt`, `RuntimeWatchdogSec=15s`, `RebootWatchdogSec=2min`).
  - Automatischer Kernel-Reboot nach 10 Sekunden bei Kernel-Panic (`kernel.panic = 10`, `kernel.panic_on_oops = 1`, `vm.panic_on_oom = 0`).
  - Persistenter systemd-Journal-Speicher (`Storage=persistent`, 100 MB MaxUse) zur Erhaltung von Log-Eintraegen ueber Reboots und Abstuerze hinweg.
  - 2 GB Swap-Speicher zur Vermeidung ploetzlicher Out-Of-Memory-Kernel-Crashes bei grossen Slices.
  - Systemd Service Auto-Restart mit 3-Sekunden-Backoff (`Restart=always`).
- **Absturz-Diagnose & Ursachen-Analyse (`crash_diagnostics.py`):**
  - Erkennt unsaubere Reboots und analysiert die Ursache: Unterspannung / Brownout via `vcgencmd get_throttled` (Bit 0/16), Out-Of-Memory (OOM-Killer), thermische Notabschaltung, Kernel-Panic, Watchdog-Reset oder Stromausfall.
  - Prominente Diagnose-Warnung in `PiHealthCard` mit verstaendlichen Erklaerungen, konkreten Loesungsschritten (z. B. 27W USB-C Netzteil, aktiver USB-Hub) und ausklappbarem Log-Auszug des vorherigen Boots.
  - Neue Endpunkte `GET /api/v1/system/crash-report` und `POST /api/v1/system/crash-report/dismiss`.
- **Echter planarer Python-Slicer (`builtin_slicer.py`):**
  - Ersetzt die fruehere Bounding-Box-Generierung durch echte geometrische 2D-Ebenenschnitte (`trimesh.intersections.mesh_plane`).
  - Rekonstruiert echte Aussenkonturen und Hohlraeume/Aussparungen (`_chain_segments`) und platziert Infill nur innerhalb der realen Polygonpfade (`_scanline_infill`).
  - Das geslicte Modell entspricht zu 100% der Geometrie des 3D-Modells – keine massiven Kloetze / Kastenleisten mehr.
- **MakerWorld-Download-Fix & Upstream-Fehler-Transparenz:**
  - Praezise Extraktion von Upstream-Fehlergruenden (`msg`, `error_msg`, `description`, `code`) statt eines undurchsichtigen HTTP 400.
  - Robuster Multi-Parameter-Fallback (`model_id`, `design_id`, `profile_id`, Fallback-User-Agent) fuer die Bambu Lab IoT API.

## v2.0.23 (06.11.2026) — Einstellungsfenster: Saubere Unterpunkte & Beseitigung redundanter Karten

- **Strukturierte Unterpunkte im Allgemein-Menü:**
  - Das Einstellungsfenster wurde modularisiert und in übersichtliche Unterbereiche (Pills-Navigation) unterteilt:
    - **Grundeinstellungen:** Sprache, Standard-Startseite, Datums- und Zeitformate sowie Standarddrucker.
    - **Erscheinungsbild:** Theme-Umschaltung (Dunkel / Hell / System), Farbpaletten, Akzente, Druckfortschritt im Browsertab sowie Menüleisten-/Seitenleisten-Quicklinks.
    - **Kosten & Abrechnung:** Währung, Filament- und Strompreise, Verbrauchsmodi, Abrechnung/Kostenstellen, Schutz vor unbefugtem Druck und monatlicher Budget-Reset.
    - **Kamera & Medien:** Externe Videostreams und Snapshots pro Drucker (MJPEG, RTSP, Snapshot, USB V4L2) mit Verbindungstest, Abschlussfotos bei Druckende und Druckbett-Parkposition.
    - **Dateien & Speicher:** Bibliotheks-Archivregeln, Speicherwarnschwelle, automatische Papierkorb- und Verlaufsbereinigung, visuelle Speicherplatz-Nutzungsanalyse und Wartungsfunktionen.
    - **Alle anzeigen:** Vollständige Übersicht aller Karten für schnellen Gesamteinblick.
- **Beseitigung von Duplikaten & Redundanzen:**
  - Die redundante Karte *Aktualisierungen* wurde aus dem *Allgemein*-Tab entfernt – sämtliche Update-, Firmware- und Versionsprüfungen befinden sich nun exklusiv im dafür vorgesehenen Hauptmenüpunkt *Updates & Version*.
  - Vermeidung unübersichtlicher 3-Spalten-Wände zugunsten strukturierter, responsiver Unterkarten mit Deep-Link- und Suchunterstützung.

## v2.0.22 (06.11.2026) — Slicer-Geometrie (Echte Werkzeugbahnen statt Kasten) & MakerWorld-Download-Fix

- **Echte Slicer-Geometrie statt Dummy-Kasten (Bambu Studio CLI G-Code Paketierung):**
  - Bambu Studio CLI erzeugt bei `--outputdir` standardmäßig `plate_1.gcode` und `result.json` statt einer direkten 3MF-Datei. Der fehlerhafte Parameter `--export-3mf <name>` (der zum Abbruch und Bounding-Box-Fallback führte) wurde korrigiert.
  - Neue Paketierungsfunktion `_package_gcode_3mf` führt die echten G-Code-Werkzeugbahnen, Schichten, Infill und Dauern mit der 3D-Geometrie und `Metadata/slice_info.config` zusammen.
  - Modelle werden nun mit 100% originalgetreuen Konturen, Aussparungen und Rundungen geslict – kein massiver rechteckiger Dummy-Kasten mehr.
- **MakerWorld / Bambu Lab API Download-Fix (Status 400 Fallback):**
  - `get_profile_download` fängt HTTP 400 von der Bambu Lab IoT-API ab und versucht automatisch alternative Parameter (`model_id` als Design-ID sowie ohne `model_id`-Filter).
  - Klare deutsche Fehlermeldung mit Extraktion des Upstream-Fehlers (`_extract_upstream_error`), wenn ein Profil nicht mehr verfügbar oder geschützt ist, statt eines kryptischen Status 400.

## v2.0.21 (06.11.2026) — Modell-Hub: Thangs 3D Benutzerführung, Yeggi-Metasuche & zuverlässige Links

- **Thangs 3D Benutzerführung & Aufklärung:**
  - Da Thangs eine Metasuchmaschine ist, die eigene Logins und Cloudflare verlangt, zeigt PrintLab bei Eingabe von `thangs.com`-Links nun sofort einen verständlichen Hilfekasten mit Schritt-für-Schritt-Anleitung an (Original-Quelle auf Thangs anklicken oder Datei per Drag & Drop importieren).
  - Backend liefert bei `thangs.com`-Links eine hilfreiche deutsche Handlungsanweisung statt eines technischen 400-Fehlers.
- **Yeggi 3D-Metasuche hinzugefügt:**
  - Yeggi (`yeggi.com`) als schlanke und unkomplizierte Suchmaschine direkt neben Thangs in der Schnellsuche integriert.
- **Zuverlässige Portal-Links:**
  - Alle Portal-Schaltflächen (MakerWorld, Printables, Thingiverse, Thangs) als echte Hyperlinks umgestellt, sodass sie nie wieder von Browser-Popup-Blockern verhindert werden.

## v2.0.20 (06.11.2026) — PC-Slicer Netzwerkanbindung (LAN & Tailscale), Auto-Erkennung OrcaSlicer & Update-SSL-Fallback

- **PC-Slicer Netzwerkanbindung für Raspberry Pi:**
  - `starte_pc_slicer.bat` lauscht auf allen Netzwerk-Schnittstellen (`0.0.0.0:3001`) und schaltet LAN- und Tailscale-Netzwerke (`100.64.0.0/10`, `192.168.0.0/16`, `172.16.0.0/12`, `10.0.0.0/8`) frei.
  - Zeigt beim Start im Konsolenfenster automatisch die genauen Adressen an (z. B. `http://<PC-IP>:3001`), die in PrintLab auf dem Raspberry Pi eingetragen werden müssen.
- **Automatische Slicer-Erkennung:**
  - `slicer_cli.py` erkennt neben Bambu Studio nun auch automatisch OrcaSlicer in Standardpfaden oder Umgebungsvariablen.
- **Update-Prüfung SSL-Fallback:**
  - Automatischer Fallback auf Git-Tags, wenn die GitHub-API durch Schul-/Unternehmens-Proxys oder Zertifikatsfehler (`[SSL: CERTIFICATE_VERIFY_FAILED]`) blockiert wird.

## v2.0.19 (06.11.2026) — Integrierter Slicer: Bambu Studio CLI Fix & echte Werkzeugbahnen für 3MF/STL

- **Bambu Studio CLI Plattenauswahl korrigiert:** Der ungültige Parameter `--export-plate <N>` wurde durch das offizielle `--slice <N>` ersetzt. Bambu Studio bricht nicht mehr mit Fehler `-2` ab.
- **Profil-Stubs & Fallback für 3MF behoben:** Rumpf-Profile (`{"inherits": ...}`) werden nicht mehr ungeprüft über `--load-settings` übergeben, was Bambu Studio zum Absturz brachte. 3MF-Dateien nutzen direkt ihre eingebetteten Original-Einstellungen mit automatischem Retry.
- **Keine Dummy-Kästen mehr:** Der fehlerhafte Notfall-Fallback in `pc_slicer.py` wurde behoben, sodass installierte Bambu-Studio-Installationen echte Werkzeugbahnen und G-Code erzeugen statt einer massiven rechteckigen Bounding-Box.
- **Signiertes Release:** Release-Tag wird mit SSH-Schlüssel signiert, um die Signaturprüfung auf Raspberry Pi und Zielsystemen zu bestehen.

## v2.0.18 (06.11.2026) — 3D-Modell-Hub (6 Plattformen & Quellen), Telegram-Aktionen & Auto-Druckbett-Prüfung

- **3D-Modell-Hub mit 6 Plattformen & Quellen:**
  - **🟢 MakerWorld (`makerworld.com`):** Direkte Auflösung von Bambu Lab 3MFs, Platten, Druckern und AMS-Farbzuweisungen.
  - **🟠 Printables (`printables.com`):** Prusa Research Modelle (3MF & STL) direkt per Link laden.
  - **🔵 Thingiverse (`thingiverse.com`):** Ultimaker Community-Modelle direkt per Link (z. B. `thing:763622`) abrufen und Platten/Dateien einzeln importieren.
  - **🟣 Thangs 3D (`thangs.com`):** Schnellzugriff auf die weltweit größte Metasuchmaschine für 3D-Druckmodelle.
  - **🔗 Direkt-Download:** Beliebige direkte Web-Links zu `.3mf`-, `.stl`- oder `.step`-Dateien werden sofort erkannt und geladen.
  - **📁 Eigener Datei-Upload:** `.3mf`-, `.stl`- und `.step`-Dateien können direkt per Klick auf „Modell hochladen“ oder via Drag & Drop ins Browserfenster importiert werden.
  - **Modell-Hub Navigation:** Untermenüpunkt in der Seitenleiste umbenannt zu *Modell-Hub (MakerWorld & 3D)*.
- **MakerWorld Download-Korrektur ("Did not return a download URL"):**
  - Kandidatenauflösung für Modelle mit vielen Platten (wie Mystic Dragon mit 23 Profilen) erweitert: dynamischer Abruf aller Platten über `get_design_instances` (`hits`), wenn eine Profil-ID außerhalb der ersten 4 Standardinstanzen liegt.
  - Robuste rekursive Fallback-Suche nach signierten 3MF/STL-URLs (`bblmw.com`) in verschachtelten Manifest-Antworten.
- **Interaktive Telegram-Bot-Steuerung:**
  - Neue Chat-Befehle `/pause`, `/resume`, `/licht`, `/stop` sowie interaktive Inline-Keyboard-Buttons (`cmd:live`, `cmd:light`, `cmd:pause`, `cmd:resume`, `cmd:stop`, `cmd:stop_confirm`) mit Sicherheitsabfrage vor Abbruch.
- **Automatische Druckbett-Leerkontrolle in der Warteschlange:**
  - Automatischer Bed-Check vor Vorheizen und Druckjob-Upload in `print_scheduler.py` via `queue_plate_check.py`.
  - Blockiert automatisches Drucken und sendet Warnungen, wenn das Druckbett noch nicht geräumt ist.
- **Home Assistant MQTT Discovery & Telemetrie-Erweiterung:**
  - Neue Sensoren für Bauraumtemperatur (`chamber_temperature`), aktiven Druckauftrag (`current_print`), Bauteillüfter-Geschwindigkeit (`cooling_fan_speed`) und Schalter für Druck-Pause/Fortsetzen via MQTT-Discovery.

## v2.0.17 (05.11.2026) — Thingiverse-Integration & Direkter 3D-Modell-Upload

- **Thingiverse-Integration (`thingiverse.com`):**
  - Direkte Eingabe von Thingiverse-Modell-URLs (`thingiverse.com/thing:ID`, `thingiverse.com/thing/ID`, Dateilinks und Fragmente) im Modell-Hub.
  - Abfrage von Modell-Details, Metadaten, Beschreibungen, Bildern und Dateilisten (STL, 3MF, etc.) über die Thingiverse-API mit Fallback-Token-Extraktion.
  - Direkter und anonymer Download von Modell-Dateien über `cdn.thingiverse.com` ohne Cloud-Konto-Zwang.
  - Unterstützung von Thingiverse-Bildern (`cdn.thingiverse.com`, `resize.thingiverse.com`) im internen Thumbnail-Proxy unter Einhaltung der CSP.
  - Plattform-Badge (*Thingiverse*) und direkter Link („Auf Thingiverse öffnen“).
- **Direkter 3D-Modell-Upload im Modell-Hub:**
  - Neue Upload-Schaltfläche („Modell hochladen“) direkt im Kopfbereich des Import-Kartenfelds.
  - Nahtloses Drag & Drop von Modelldateien (`.3mf`, `.stl`, `.step`, `.stp`, `.zip`) direkt auf das Import-Kartenfeld mit visueller Hervorhebung.
  - Vollständige Integration des `FileUploadModal` inklusive Fortschrittsanzeige, STL-Vorschaubild-Generierung und automatischer Aktualisierung der Bibliothekslisten.

## v2.0.16 (05.11.2026) — Multihost-Modell-Hub (MakerWorld Fix, Printables & Direkt-Download)

- **MakerWorld Download-Korrektur ("Did not return a download URL"):**
  - Behebung des Download-Fehlers bei Platten-URLs mit abweichender Instanz- und Profil-ID (z. B. Mystic Dragon `#profileId-3884112`).
  - Duale Kandidatenauflösung gleicht IDs gegen `id` und `profileId` ab und wählt bei Fehlern automatisch den passenden Fallback.
  - Robuste Manifest-URL-Extraktion (`_extract_manifest_url_and_name`) für verschachtelte IoT-Antwortformate (`data.url`, `downloadUrl`, `files[]`).
  - System-Trust-Store Initialisierung (`load_default_certs(ssl.Purpose.SERVER_AUTH)`) für fehlerfreie TLS-Verbindungen unter Windows.
- **Integration von Printables (`printables.com`):**
  - Direkte Eingabe von Printables-Modell-URLs im Modell-Hub.
  - GraphQL-Integration zur automatischen Abfrage von Metadaten, Beschreibungen, Bildern und Dateilisten (STL, 3MF, etc.).
  - Kostenloser und anonymer Download über signierte Printables-Links ohne Notwendigkeit eines Bambu-Cloud-Kontos.
- **Integration von direkten 3D-Modell-Links (Direct URLs):**
  - Direkte Eingabe beliebiger Weblinks zu `.3mf`-, `.stl`-, `.step`- und `.stp`-Dateien (z. B. GitHub Releases, Thingiverse-Direktdownloads).
  - Automatisches Herunterladen und Speichern mit korrekter Dateiendung und Größenangabe in der Bibliothek.
- **Modell-Hub Oberfläche & Provider-Erweiterungen:**
  - Automatische Provider-Erkennung in der Eingabezeile mit Plattform-Badges (*MakerWorld*, *Printables*, *Direkt-Download*).
  - Proxying von Printables-Bildern (`media.printables.com`) über den internen Thumbnail-Proxy zur Einhaltung der Browser-CSP.
  - Provider-spezifische externe Links und angepasste Download-Hinweise (Bambu-Cloud-Warnung erscheint nur bei MakerWorld-Modellen).

## v2.0.15 (05.11.2026) — Fester KI-Assistent-Chat in der Seitenleiste & Schnellsuche entfernt

- **Seitenleiste optimiert:**
  - Die Suchzeile („Schnellsuche... Ctrl K“) oben links in der Seitenleiste wurde entfernt (Tastaturkürzel Ctrl+K bleibt weiterhin aktiv).
  - Neuer fester Menüpunkt **KI-Assistent** (`/assistant`) unter *Betrieb* direkt in der linken Navigation.
- **Reine Chat-Oberfläche für den KI-Assistenten (`/assistant`):**
  - Direkter Chat ohne technische Einstellungsformulare (keine Base-URL, kein Modell-Dropdown, keine Timeout-Felder, keine Auto-Setup-Karten).
  - Automatisches Aktivieren im Hintergrund, Live-Statusindikator (Bereit / Verbindung prüfen), Willkommens-Karten und Vorschlags-Chips.

## v2.0.14 (05.11.2026) — Vollständige Integration von Einrichtung & Systemzustand in die Einstellungen, Seitenleiste bereinigt

- **Vollständige Integration in die Einstellungen (`/settings`):**
  - **Einrichtungsassistent (`/settings?tab=setup`):** Alle Funktionen und Karten des bisherigen Einrichtungsassistenten (`/einrichtung`) sind vollständig in den Einstellungsbereich gewandert, sauber gegliedert in 4 logische Unterbereiche (*Checkliste & Kompass*, *KI & Schnellstart*, *Verbindungen & Slicer*, *Diagnose & Wartung*) sowie *Alle Bereiche*. Direkte Deep-Links und Anker (`#setup-alerts`, `#setup-remote`, `#setup-selftest`, etc.) schalten automatisch auf den passenden Unterbereich um.
  - **Systemzustand & Diagnose (`/settings?tab=system`):** Vollständige Übernahme aller System- und Ressourcen-Dashboards des bisherigen `/system`-Endpunkts in die Einstellungen. Aufgeteilt in Unterbereiche für *Hardware & Ressourcen* (CPU, RAM, Speicherplatz mit visuellen Fortschrittsbalken, Uptime, Hostname, Datenbank-Statistiken, verbundene Drucker), *Systemprüfung & Tests* (Live-Systemgesundheit mit Rescan, Drucker-Verbindungsdiagnose für alle konfigurierten Drucker) und *Support & Protokolle* (Debug-Logging mit Live-Laufzeit-Timer, Support-Bundle-Download mit Fortschrittsanzeige, integrierter Live-Logviewer).
  - **Automatische Weiterleitung:** Frühere Routen `/einrichtung` und `/system` leiten nahtlos auf die entsprechenden Einstellungs-Tabs um.
- **Bereinigte Seitenleiste (Keine Doppelungen):**
  - Unter dem Menüpunkt **VERWALTUNG** befindet sich jetzt exklusiv **Einstellungen**, womit alle Verwaltungs- und Systemfunktionen zentral an einem einzigen Ort gebündelt sind.
  - Veraltete, doppelte Navigationspunkte für Einrichtungsassistent und Systemzustand wurden aus der Haupt-Seitenleiste entfernt.
- **Frontend Cache-Robustheit:**
  - Automatisches Neuladen bei veralteten Dynamic-Import-Chunks (`vite:preloadError`), um Client-Fehlermeldungen („error loading dynamically imported module“) nach Version-Updates auf dem Raspberry Pi zu verhindern.

## v2.0.13 (05.11.2026) — Modulares Einstellungsmenü, Layout-Modernisierung & Schnellsuche

- **Modulares & aufgeräumtes Einstellungsmenü:**
  - Kategorisierte Navigationsleiste (`SettingsNavRail.tsx`) mit 5 Themenbereichen: *System & Allgemein*, *Geräte & Hardware*, *Workflow & Druck*, *Netzwerk & Schnittstellen* und *Sicherheit & Zugriff*.
  - Live-Indikatoren, Badge-Zähler und integrierte Echtzeit-Suchfilterung über alle Unterpunkte.
  - Auslagerung und Entrümpelung von `SettingsPage.tsx`:
    - `SetupSettingsSection.tsx`: Zentraler Einrichtungs-Hub (Quick-Setup, Checkliste, Selbsttest, Slicer-Verbindungscheck).
    - `SystemSettingsSection.tsx`: Systemdiagnose mit Live-Logviewer, Verbindungsdiagnose und Support-Bundle-Download.
    - `UpdatesSettingsSection.tsx`: Vollständige Versionsverwaltung, Update-Prüfung, Docker-/Windows-Befehle und GitHub-Release-Hinweise.
  - `SettingsPage.tsx` um fast 400 Zeilen verkleinert und Dateigrößen-Budgetierung abgesenkt.
- **Modernisiertes Layout & optimierte Seitenleiste:**
  - **Logo & Kopfbereich:** Schlankeres Logo (36 px statt 64 px), spart vertikalen Platz und führt per Klick direkt zur Startseite.
  - **Schnellsuche (Command Palette):** Zentral platziert im Hauptmenü (*„Schnellsuche... Ctrl K“*) und als Icon im mobilen Header.
  - **Vertikale Dichte & Scrollbar:** Schlankere Abstände (`py-1.5`) und neue `.sidebar-scroll`-Klasse (kein klobiger Windows-Scrollbalken mehr). Alle Menüpunkte passen ohne Scrollen auf Standard-Displays.
  - **Neugestaltete Collapse-Leiste:** Volle Aktionsleiste mit `Seitenleiste einklappen [` statt alleingestelltem Chevron.
  - **Aufgeräumter Footer:** Redundantes Info-Icon entfernt; eigene Benutzerprofil-Karte für Authentifizierung mit Direktzugriff auf Passwort-Änderung und Abmeldung.
  - **Direktverlinkung:** Update-Button leitet direkt auf den Unterpunkt `Updates` (`/settings?tab=updates`).

## v2.0.12 (05.11.2026) — Telegram-/ntfy-Erweiterungen & aufgeräumte Seitenleiste

- **Telegram Zwei-Wege-Bot:**
  - Live-Kamerafoto auf Abruf über Chat-Befehle (`/live`, `/foto`, `/snap`) sowie per Klick auf den Inline-Button `[📷 Live-Foto]`.
  - Detaillierte Status-Abfrage (`/status`) mit aktuellem Druckstatus, Dateiname, Fortschritt %, Restzeit (ETA), Schichten und Temperaturen.
  - Befehlsführung mit `/help` und Chat-Autorisierungsprüfung gegen konfigurierte Telegram-Provider.
  - Nahtlos über bestehendes Long-Polling (`getUpdates`) ohne externe Webhook-Freigabe.
- **ntfy Aktionsbuttons & Direktnavigation:**
  - Sofort-Navigation via `Click`-Header direkt auf die Detailseite des Druckers (`/printers/<id>`).
  - Schnellauswahl-Aktionen (`Actions`-Header) mit `[📷 Live-Kamera]` (`/cameras`) und `[🖨️ Drucker öffnen]`.
  - Vollautomatisches Abschlussbild bei Druckende an Telegram und ntfy.
- **Seitenleiste aufgeräumt & strukturiert:**
  - Logische Aufteilung: Neue Gruppe „Dateien & Modelle“ trennt den Druck-Workflow von der Modellbibliothek.
  - Einklappbare Kategorien (Akkordeon): Jede Kategorie per Klick auf- und zuklappbar; Zustand bleibt in `localStorage` erhalten.
  - Schlankere Abstände (`py-2`, `space-y-0.5`): Über 180 px Platzersparnis, kein vertikaler Scrollbalken mehr.
  - Mehrsprachige Übersetzungen für `nav.groupLibrary` in 15 Sprachen.

## v2.0.11 (05.11.2026) — Aufräumen: Lifespan-Orchestrierung und Queue-Ausdünnung

Reines Aufräumen und Modularisieren — Technik-Schulden aus `docs/ANALYSE-2026-10-28.md` und Dateigrößen-Budgetierung:

- **main.py unter 2.000 Zeilen:** Auslagerung der verbleibenden Lifespan-Orchestrierung
  (Cloud-HTTP-Clients, Startup-Fixups, Printer-Manager-Callbacks, MQTT-Setup,
  Starten und Stoppen der Hintergrunddienste) in `lifespan_flow.py` (373 Zeilen). `main.py`
  sinkt von 2.282 auf 1.985 Zeilen (Welle 11) und bleibt weit unter der 2.600-Fallgrenze.
- **QueuePage ausgedünnt:** Auslagerung von `GroupBatchModal` (64 Zeilen) und
  `QueueHistorySection` (242 Zeilen). `QueuePage.tsx` schrumpft von 3.091 auf 2.814 Zeilen;
  die Budget-Grenze im Dateigrößen-Wächter wurde von 3.091 auf 2.825 Zeilen gesenkt.
- **Frontend & Tests:** Vollständig grün (`tsc -b`, ESLint, Vitest 61/61 in QueuePage,
  `test_file_size_budget.py`).

## v2.0.10 (04.11.2026) — Aufräumen: Verfügbarkeit ausgelagert, API-Typen geteilt

Reines Aufräumen ohne Funktionsänderung — Technik-Schulden aus `docs/ANALYSE-2026-10-28.md`, damit neue
Anpassungen wieder Platz haben:

- **Druckplaner schrumpft:** Die Verfügbarkeits- und Wecker-Logik (Modell-Suche mit Filament-Matching,
  Aufwecken über Smart Plugs, Idle-Prüfung, Prüfung des vorherigen Auftrags, Blockade bei
  Filament-Knappheit) liegt jetzt als `scheduler/availability.py` (623 Zeilen). `print_scheduler.py`
  von 4 509 auf 3 928 Zeilen, Budget-Grenze 4 550 → 3 950. Gepatchte Namen greifen weiter über die
  `_rt()`-Fassade — 1 055 Planer-Tests und die volle Suite (7 084) laufen unverändert grün.
- **API-Typen geteilt:** `frontend/src/api/types.ts` von 4 221 auf 19 Zeilen reiner Wiederausgabe; die
  Typen liegen in zehn Bereichsdateien (`types_printer`, `types_archive`, `types_slicer`, `types_queue`,
  `types_messaging`, `types_spool`, `types_maintenance`, `types_finance`, `types_user`, `types_system`).
  Importstellen bleiben unverändert; tsc, ESLint und alle 4 411 Oberflächen-Tests grün.
- **Hausrat:** Die toten `spaghetti_check.json` (Feature seit v2.0.8 gelöscht) ist weg; das Signieren der
  Release-Tags lässt sich jetzt auch lokal verifizieren (`docs/VERSIONING.md`).
- **Neue Anleitung:** `docs/GITHUB-ABSICHERUNG.md` führt Schritt für Schritt durch 2FA/Passkey,
  Token-Inventur, Actions-Berechtigungen und die Branch-/Tag-Regelsätze für das öffentliche Repo.

## v2.0.9 (04.11.2026) — Barrierefreiheit: Skip-Link, Live-Region und Sprachmarkierung

- **Skip-Link:** Der erste Tab-Druck bietet „Zum Hauptinhalt springen“; der Sprung landet im
  Inhaltsbereich (`#main-content`) und übernimmt dort den Tastaturfokus — Tastatur- und
  Screenreader-Nutzende überspringen die Seitenleiste. Der Text steht in allen 15 Oberflächensprachen
  (Paritätsprüfung und Vitest 4411/4411 grün).
- **Meldungen für Screenreader:** Der Toast-Bereich ist jetzt eine Live-Region („polite“): neue
  Meldungen werden ohne Tastaturfokus vorgelesen, das Schließen bleibt stumm (kein doppeltes Vorlesen).
- **Sprachmarkierung:** `<html lang>` folgt der in den Einstellungen gewählten Sprache, damit
  Screenreader (NVDA/VoiceOver) Aussprache und Satzregeln der gewählten Sprache verwenden — vorher
  lasen sie z. B. japanische Oberfläche mit deutscher Aussprache vor.

## v2.0.8 (03.11.2026) — KI- und Kameraprüfungen zusammengeführt und korrigiert

- **Eine Übersicht:** Neue Karte „KI & Kameraprüfungen“ unter Einstellungen → Fehlererkennung mit den Schaltern aller
  Erkennungen. Obico und die Erkennung des Druckers werden dort nur angezeigt, Feineinstellungen bleiben verlinkt.
- **Entfernt:** Spaghetti-Prüfung und Leerbett-Prüfung. Die Platte beim Start prüft jetzt nur die Platten-Erkennung, die
  **nach dem Update ausgeschaltet ist** und bei einem Treffer den Druck anhält. Den laufenden Druck überwachen die
  KI-Überwachung und die Erkennung des Druckers. Die ungenutzten Module `spaghetti_detector` und `assistant_tools` sind weg.
- **Assistent:** Eine an den letzten Satz angehängte Aktionsliste bleibt nicht mehr im Antworttext stehen und wird ausgewertet.
- **Bildanalyse:** Sie wartet auf eine laufende Assistenten-Antwort und hat mindestens 300 Sekunden Zeit. Am Pi 5 dauert ein
  neues Bild knapp 3 Minuten, der Kaltstart mehr als 3 Minuten. Während einer Bildanalyse antwortet der Assistent mit „bitte warten“.
- **Bauteil-Wächter:** Umschalten setzt die gespeicherte Schwelle nicht mehr auf 1,0 zurück.
- **Obico:** Der Punkt am Reiter leuchtet nur noch mit eingetragener Server-Adresse.
- **Bekannte Grenzen:** Auf einer gemusterten Platte erkennt die Erste-Schicht-Prüfung fehlendes Material nicht, und der
  Bauteil-Wächter warnt mit der Vorgabe kaum. Das steht jetzt auch an den Schaltern und in `docs/KI-EINRICHTUNG.md`.

## v2.0.7 (03.11.2026) — Spaghetti-Prüfung lässt sich wieder einstellen

- **Spaghetti-Prüfung:** Lesen und Speichern der Einstellung endeten mit Fehler 500, weil die Schnittstelle die Funktionen
  am falschen Objekt aufrief. Zum Prüfen braucht sie weiter die 4-Ecken-Einmessung und eine Leerbett-Referenz; ohne sie
  überspringt sie den Druck.

## v2.0.6 (03.11.2026) — Absturz-Bildschirm: Seite lädt wirklich neu

- **Retry lädt die ganze Seite neu:** Der Knopf auf dem Bildschirm „UI Crash“ zeichnete die Seite nur neu. `React.lazy`
  merkt sich einen gescheiterten Import, deshalb lief das immer wieder in denselben Fehler, bis jemand von Hand mit
  `Strg + F5` neu lud.
- **Nicht ladbare Seitendatei heilt sich einmal selbst:** Scheitert das Laden einer Seitendatei („error loading
  dynamically imported module“, etwa während eines Neustarts nach dem Update oder bei einem Aussetzer im Netz), lädt die
  Seite einmal von selbst neu. Scheitert es innerhalb einer Minute wieder, bleibt der Fehlerbildschirm stehen, damit ein
  ausgefallener Server keine Endlosschleife auslöst.

## v2.0.5 (03.11.2026) — Oberfläche aufgeräumt: einheitliche Seitenköpfe, Systemzustand übersetzt

- **Einheitlicher Seitenkopf:** Neue Komponente `PageHeader` (Titel mit Symbol und Untertitel links, Hauptaktionen
  rechts, Nebenaktionen im Menü „Aktionen“) in Filament, Dateimanager, Statistik und Systemzustand. Filament zeigt
  statt 7 Knöpfen noch 3; CSV-Import/-Export, Lagerorte, Lieferanten und Etiketten liegen im Menü. Im Dateimanager
  liegen Vorschaubilder, Extern verknüpfen, Tags, Papierkorb und Aufräumen im Menü.
- **Einstellungs-Kompass eingeklappt:** In den Einstellungen ist die Karte standardmäßig zu und merkt sich die Wahl,
  die eigentlichen Einstellungen stehen sofort sichtbar. Auf der Seite Einrichtung bleibt sie offen.
- **Systemzustand übersetzt:** 66 Texte der Seite standen in keiner Sprachdatei, dort erschien immer Englisch. Sie
  stehen jetzt in allen 15 Sprachen (von Hand übersetzt, nicht muttersprachlich gegengelesen).
- **Statistik ohne Drucke:** Statt acht leerer Widgets steht eine einzige Hinweiskarte; die Widgets Lieferanten und
  Materialnummern bleiben, weil sie aus dem Bestand rechnen.

## v2.0.4 (03.11.2026) — CI-Härtung: Contract-Fixes, Test-Isolation & Requirements-Paarung

- **Contract-Fixes:** URL-Klassifizierung (`GUARDED_BODY_URLS`: Outbound-Webhook-URL; `NOT_A_FETCH_TARGET`: 
  Stripe-Rückleitungen) und Auth-Allowlist für die bewusst öffentlichen Kundenportal-Routen; `werkzeuge/` wird 
  jetzt ins Test-Image kopiert (API-Doc-Doktest in CI lauffähig, war vormals `ModuleNotFoundError: werkzeuge`).
- **Test-Isolation:** `services/test_plate_detection.py` neu — der alte Rebase-unter-Mocks-Kurs vergiftete das 
  geteilte Modul dauerhaft (`OPENCV_AVAILABLE=False` ohne Restore) und stürzte alles danach im selben Prozess ab 
  (maskierte in CI als "OpenCV not installed" in shard 4/4). Jetzt: normaler Import + Monkeypatch-Fixtures mit 
  Auto-Restore; läuft in beiden Umgebungen (mit und ohne echtem OpenCV).
- **Requirements:** opencv↔numpy-Paarung nach Python-Version gestrickt — Python 3.11 (CI) bleibt bei der 
  ABI-kompatiblen opencv-4.x/NumPy-2.4-Kombination, 3.12+ (Lock/Docker/PC) bei opencv-5.x/NumPy-2.5+.
- **Diagnose-Canary (manuell):** CI-Probe-Job "Backend Probe (cancel-soak)" (Actions → Run workflow) — läuft nur 
  auf Bedarf; der zweimal betroffene shard-4-Lauf ist im Rerun bestätigt grün (Runner-Auslastungs-Rauschen).

## v2.0.3 (03.11.2026) — Update-Selbstheilung: Konflikt-Zustände am Gerät aufräumen

- **Update-Fluss (`updates.py`):** Vor dem Einspielen einer Version bricht der Updater offene Git-Operationen am Gerät
  explizit ab (`rebase`/`merge`/`cherry-pick`/`am --abort`) und macht erst danach den `reset --hard` auf den geprüften,
  signierten Tag. Hintergrund: ein hängender Rebase (z. B. nach einer händischen Git-Aktion auf dem Pi) hinterließ
  Konfliktmarker (`<<<<<<< HEAD`) in ausgelieferten Dateien — die Oberfläche stürzte mit `Unexpected token '<<'` ab,
  weil `reset --hard` allein den Sequencer-Zustand nicht entfernte. Update-Testsuite geprüft (255 grün).
- **Release-Werkzeug (`werkzeuge/release.py`):** `--force` löscht jetzt auch den Remote-Tag, bevor das `git fetch`
  den Verweis zurückholt; ein Tag, der nur auf origin existiert, wird erkannt und nur mit `--force` ersetzt.
  Behebt die „tag already exists"-Falle beim Neutaggen eines Releases.
- **`.gitignore`:** Laufzeit-Dateien am Projektstamm (`assistant.json` und die vorhandenen `service_secrets.key`,
  `wear_tracking.json`, `outbound_webhooks.json`) sind ignoriert, damit die Release-Prüfung am PC nicht an
  Entwickler-Laufzeitdaten hängt.

## v2.0.2 (03.11.2026) — Code-Review-Härtung: Webhook-Zustell-Lifecycle, Quote-Registry in SQLite & echte Flotten-Daten

Aus einem tiefen Review der v2.0-Erweiterungen (SSRF, Fleet, Portal, Verschleiß-Hooks): 15 Fehler behoben, die
Betriebslogik verfälscht oder Angriffsflächen offen gelassen haben. Details und die Testabdeckung stehen hinter dem
Verweis auf die Review-Tests (`tests/unit/test_v2_0_1_hardening.py`, `tests/integration/test_fork_routers_api.py`).

- **Outbound-Webhooks (`outbound_webhooks.py`) — SSRF, Zustell-Lifecycle & Geheimnisse:**
  - Zustellungszeit-DNS-Prüfung: vor jedem Versand wird der Host per `socket.getaddrinfo` aufgelöst und jede resultierende
    Adresse erneut validiert — Domains, die erst während der Zustellung auf private Adressen/Metadatendienste auflösen
    (DNS-Rebinding), laufen in die Sperre. Zahlenkodierungen (`http://2130706433/`, `http://0x7f000001/`, `127.1`)
    werden bei der Registrierung abgelehnt.
  - Zustell-Lifecycle: Backoff-Retry für transiente Fehler (Netzwerk, 5xx, 429 — mit steigender Pause, zweimal), 4xx gilt als
    dauerhaft; `follow_redirects=False` (keine Umleitungen ohne erneute SSRF-Prüfung); nur `200–299` zählt als ausgeliefert.
  - Zustellhistorie & Dead-Letter: jeder Hook führt `failure_streak`, `last_delivery_status/detail/at`; nach 5 Fehlern in
    Folge schaltet die Engine den Hook still (`dead_lettered`, `enabled=false`) — sichtbar in der Verwaltung, von Hand
    reaktivierbar. Backpressure (Semaphore 32) und Registrierungsdeckel (200) bleiben.
  - Geheimnisse: verschlüsselt persistiert über `secret_codec.py` (Fernet; Schlüssel in `service_secrets.key`, POSIX 0600,
    erstes Nutzen erzeugt ihn; Verlust deaktiviert Zustellungen mit klarer Meldung statt unsigniert zu senden). API/Liste
    liefert nur noch maskiertes `secret` + `secret_configured`. Event-Abos werden gegen `ALL_EVENTS` validiert
    (Tippfehler → klare 400 statt still toter Hooks); Persistenzfehler melden `503`.
- **Kunden-Selfservice-Portal (`portal_quote_store.py`):**
  - **Quote-Registry in SQLite:** neue Tabelle `portal_quotes`; `/portal/quote` speichert serverseitig kalkulierte Angebote,
    `/portal/checkout` rechnet ausschließlich registrierte ab (`404` bei unbekannt/abgelaufen) — der Zahlbetrag kommt nie
    aus dem Request, und Neustarts verlieren laufende Stripe-Angebote nicht. TTL 60 Minuten, `purge_expired` räumt auf.
  - **Rate-Limit** (Muster aus `quote_share.py`): pro IP und Endpunktart, 20 Kalkulationen und 6 Checkouts pro Minute (`429`).
  - **URL-Validierung vor der Suche:** ungültige Rückleitungen antworten `400`, bevor der Angebotszustand geprüft wird;
    Stripe-Mindestbetrag 0,50 € geprüft.
  - **Fix des v1.29-Verdrahtungsfehlers:** `success_url` landete im Parameter `customer_email`, `cancel_url` ging verloren —
    Checkout nutzt jetzt Keyword-Argumente.
- **Fleet (`fleet.py`, `fleet_load_balancer.py`):**
  `_gather_fleet_state` liest echte Daten statt Platzhalter: Betttemperatur aus `state.temperatures`, AMS-Trays aus
  `state.raw_data["ams"]` (dict- und list-Form, leere Slots übersprungen, `remain` ist Prozent → Umrechnung mit
  `ASSUMED_SPOOL_CAPACITY_G`), Düsentyp und Betriebsstunden aus dem Wear-Tracker, `plate_clear` als ehrliche Heuristik aus
  dem Druckerstatus. Der Balancer toleriert kaputte Payload-Werte (`_as_float`); `POST /fleet/dispatch` und
  `/fleet/fitness` validieren den Body über `DispatchJobRequest` (Pydantic).
- **Archiv-Hooks & Wear-Alarm (`archive.py`, `wear_tracker.py`):**
  Abschluss-Hooks (Verschleißbuchung + Webhook) laufen in `_emit_lifecycle_hooks()`; `update_archive_status` feuert nur bei
  echtem Statuswechsel — keine doppelten Stundebuchungen oder Webhooks mehr bei wiederholten Aufrufen; Fehler laufen auf
  Warnstufe statt unsichtbar. `maintenance.wear_alert` wird jetzt wirklich gesendet: `record_print_usage` vergleicht den
  Status vor/nach der Buchung (reine Funktion `_overview_from_data`, Reentrant-frei) und verteilt beim Übergang
  `OK → WARN/CRITICAL` genau einmal das Event mit betroffenen Bauteilen. Abrasivkennzeichnung ≠ CF-Filament
  (`DEFAULT_ABRASIVE_MULTIPLIER` 3.0), NaN/inf-Zeiten werden abgewiesen.
- **Plattenwechsel & Assistent (`hardware.py`, `hardware_extension.py`, `assistant_tools.py`):**
  Betttemperatur aus der echten Quelle `state.temperatures["bed"]`, `DEFAULT_MAX_SWAP_TEMP` statt Magiezahl;
  der KI-Not-Halt meldet ehrlich „kein Hardware-Kanal", statt eine nutzlose Instanz zu erschaffen und Erfolg vorzutäuschen.

## v2.0.1 (02.11.2026) — Production Hardening, SSRF Protection, Service Wiring & Wear Hooks

- **SSRF-Schutz & ThreadPool-Sicherheit für Outbound-Webhooks (`outbound_webhooks.py`):**
  Strikte Validierung aller Ziel-URLs gegen Server-Side Request Forgery (SSRF). Blockiert Cloud-Metadatendienste (AWS/GCP/Azure `169.254.169.254`, `metadata.google.internal`) und unberechtigte Loopback-/Privatnetz-Adressen. Ersetzt unbegrenzte Threads durch einen kontrollierten `ThreadPoolExecutor(max_workers=4)`.
- **Thermischer Cooldown-Interlock in Plattenwechsler integriert (`hardware_extension.py`, `hardware.py`):**
  Direkte Kopplung von `cooldown_guard.py` an `HardwareExtension.change_plate()`. Blockiert mechanische Wechselversuche bei Druckbett-Temperaturen über 36,0 °C zur Vermeidung von Verzug und PEI-Beschädigungen (mit explizitem `force`-Override für Notfälle).
- **Automatisches Verschleiß-Tracking bei Druckende (`archive.py`):**
  Erfolgreich beendete Druckaufträge buchen ihre Laufzeit und den Filament-Abrasivitätsfaktor automatisch in `wear_tracker.py` ein und triggern `print.completed` / `print.failed` Webhook-Events.
- **FastAPI-Routen für alle Kern-Dienste (`fork_routers.py`):**
  Neue modulare Endpunkte für Flottenmanagement (`/api/v1/fleet`), Verschleißüberwachung (`/api/v1/maintenance/wear`), Home Assistant Discovery (`/api/v1/discovery/homeassistant`), Kunden-Portal (`/api/v1/portal`) und Webhook-Administration (`/api/v1/webhooks/outbound`).
- **Touchscreen-Kiosk Route (`App.tsx`):**
  Einbindung der `/kiosk`-Route in das React-Frontend für Standalone-Touchdisplays am Raspberry Pi 5.

## v2.0.0 (02.11.2026) — Enterprise Flottenmanagement, Touchscreen-Kiosk & Granulare Rollen (RBAC)

- **Enterprise Flottenmanagement & Dynamisches Load Balancing (`fleet_load_balancer.py`):**
  Intelligente Zuweisung von Druckaufträgen an die optimale Maschine in einer Druckerflotte (P2S, P1S, X1C, A1). Bewertet Betriebsbereitschaft, Düsenkompatibilität (Größe und gehärteter Stahl), AMS-Material/Farb-Matching mit Restmengenprüfung und gleicht die Betriebsstunden der Maschinen gleichmäßig ab.
- **Raspberry Pi 5 Touchscreen-Kiosk-Modus (`KioskModePage.tsx`):**
  Speziell für 7-Zoll und 10-Zoll Pi-Displays am Druckergehäuse optimierte Vollbild-Touchoberfläche mit großen Bedienfeldern: 1-Touch Not-Aus-Schalter mit Quittierungs-Freigabe, Bauplatten-Bereitschaftsbestätigung, Live-Kamerastream, AMS-Slot-Übersicht und extragroße Temperatur- und Fortschrittsanzeige.
- **Rollenbasierte Zugriffskontrolle / RBAC (`rbac_engine.py`):**
  Unterscheidung von 4 strikten Benutzerrollen (`admin`, `operator`, `accounting`, `client_guest`). Schützt sensible Systemeinstellungen, Buchhaltungsdaten und Hardwaresteuerungen nach dem Least-Privilege-Prinzip mit automatischer Menüfilterung und Berechtigungsvalidierung.

## v1.29.0 (02.11.2026) — Live-Spaghetti-Erkennung, Kunden-Selfservice mit Stripe & Abkühl-Schutz

- **In-Print Spaghetti- & Fehldruck-Erkennung (`spaghetti_detector.py`):**
  Echtzeit-Überwachung laufender Druckaufträge über die P2S-Gehäusekamera mittels Kantenchaos-Entropie (Laplace-Varianz & Canny-Ratio). Rolling-Window-Mechanismus verhindert Fehlalarme und empfiehlt nach 3 auffälligen Schichten in Folge den automatischen Druck-Stopp.
- **Kunden-Selfservice-Portal & Sofortkalkulation (`customer_portal.py`):**
  Verbindliche Sofort-Preiskalkulation basierend auf Modellvolumen, Materialdichten (PLA, PETG, ABS, ASA, TPU, PLA-CF), Schichthöhe und Infill mit automatischer Mengenstaffel. Beinhaltet Stripe Checkout Session Generierung und sofortige Druckfreigabe nach Zahlungseingang.
- **Thermische Abkühlüberwachung vor Plattenwechsel (`cooldown_guard.py`):**
  Sicherheits-Interlock für den Plattenwechsler: Mechanische Fahrten und Plattenauswürfe werden blockiert, solange das Druckbett über 36 °C warm ist. Berechnet die verbleibende Abkühlzeit nach Newtons Abkühlungsgesetz und schützt PEI-Platte und Bauteile vor Verzug und Schäden.

## v1.28.0 (02.11.2026) — Agentic Tool-Calling, RAG-Wissensbasis, Verschleiß-Tracker & Webhooks

- **Agentic Tool-Calling Engine für KI-Assistenten (`assistant_tools.py`):**
  Der KI-Assistent kann strukturierte Aktionen und Funktionsaufrufe vorschlagen und ausführen: Not-Halt anfordern, Telemetriedaten auslesen, Druckbett- und Düsentemperatur setzen, HMS-Fehlerdatenbank durchsuchen, Verschleißstatus abfragen und Sofortkalkulationen erstellen.
- **RAG-Wissensbasis über Bambu Lab P2S & HMS-Fehlercodes (`hms_knowledge.py`):**
  Strukturierte Datenbank offizieller Reparatur- und Wartungsanleitungen (z. B. 0300-0100 Nozzle Malfunction, 0500-0300 AMS Overload, 0700-2000 Bed Leveling Fail, Z-Spindelschmierung) mit Schritt-für-Schritt-Anleitungen, benötigten Werkzeugen und Wiki-Referenzen.
- **Verschleißteil- & Predictive-Maintenance-Tracker (`wear_tracker.py`):**
  Präzise Erfassung von Druckstunden für Düsen (getrennt nach Messing und gehärtetem Stahl mit Abrasivitäts-Multiplikatoren für CF/Glow-Filamente), PTFE-Schläuche, Z-Gewindespindeln, Führungsstangen und Aktivkohlefilter mit Health-Status (`OK`, `WARN`, `CRITICAL`).
- **Outbound Webhooks Engine (`outbound_webhooks.py`):**
  Ereignisverteilung an externe Endpunkte (Discord, Slack, Make, Zapier, Home Assistant) bei Druckstart, Fertigstellung, Fehldruck, Plattenwechsel, Not-Aus und Wartungswarnungen mit kryptografischer HMAC-SHA256-Signaturprüfung (`X-PrintLab-Signature`).

## v1.27.0 (02.11.2026) — GiroCode (EPC-QR), G-Code-Viewer, Home Assistant MQTT Discovery & CLAHE

- **EPC-QR-Code (GiroCode) für E-Rechnungen & Angebote (`girocode.py`, `einvoice.py`):**
  Normkonforme Generierung von SEPA EPC-QR-Codes (EPC069-12 v002) als SVG und Base64-PNG für PrintLab-Rechnungen und -Angebote. Ermöglicht Kunden die sekundenschnelle Bezahlung per Banking-App ohne manuelles Eintippen von IBAN, Betrag und Rechnungsnummer.
- **Clientseitiger G-Code-Parser & Datei-Upload im 3D-Canvas (`GCode3DPreview.tsx`):**
  Die 3D-Vorschau unterstützt jetzt das Laden und Parsen beliebiger eigener `.gcode`- und `.3mf`-Dateien per Datei-Upload. Extrahiert Werkzeugbahnen, Schichthöhen, Verfahrwege und berechnet die realen Modellabmessungen in Millimetern.
- **Home Assistant MQTT Discovery Engine (`ha_discovery.py`):**
  Automatische Generierung und Bereitstellung aller Home Assistant MQTT Discovery Entitäten für Druckstatus, Düsen- und Betttemperatur, Fortschritt, Restzeit, Schichtzähler, Not-Halt-Schalter und Gehäusebeleuchtung nach dem `homeassistant/<component>/printlab_<id>/<sensor>/config` Standard.
- **CLAHE-Beleuchtungsfilter für optische Betterkennung (`plate_detection.py`):**
  Integration von Contrast Limited Adaptive Histogram Equalization im LAB-Farbraum vor der Bilddifferenz-Berechnung. Normalisiert schwankende Werkstattbeleuchtung, Schattenwurf und Sonnenlichteinfall zuverlässig.

## v1.26.0 (02.11.2026) — 3D-G-Code-Vorschau, OpenAPI/Postman-Export & Modularisierung der Druckerkarte

- **Interaktiver 3D-G-Code- & Layer-Visualisierer (`GCode3DPreview.tsx`):**
  Neuer interaktiver Canvas-3D-Viewer mit Bambu P2S Druckbett-Simulation (256x256 mm Federstahlplatte), Orbit-Kamera, Schichten-Scrubber, Düsen-Verfahrwegen und Filamentfarb-Umschaltung für geslicte Druckdateien. Direkt integriert auf der Einrichtungs-Seite (`/einrichtung` im Reiter Slicer & Verbindungen).
- **Automatischer OpenAPI 3.1 & Postman-Collection Export (`werkzeuge/export_api_docs.py`):**
  Exportiert die vollständige API-Spezifikation nach `docs/openapi.json`, `postman/schemas/printlab.openapi.json`, `postman/PrintLab.postman_collection.json` und `.postman/resources.yaml`. Getestet durch `test_api_docs_export.py`.
- **Modularisierung der Druckerkarte (`PrinterCard.tsx` -> `PrinterCardModals.tsx`):**
  Druckbett-Prüfungs-Dialog (`PlateCheckResultModal`) und AMS-Trocknungs-Popover (`AmsDryingPopover`) wurden in eigene wiederverwendbare Komponenten ausgelagert. Senkt die Dateigröße der Druckerkarte von 5.737 Zeilen auf unter 5.200 Zeilen und hält das Dateigrößen-Budget dauerhaft ein.

## v1.25.0 (02.11.2026) — KI-Einrichtungs-Assistent & 1-Klick-Autokonfiguration

- **Automatischer KI-Einrichtungs-Assistent (`assistant_autoconfig.py`, `fork_startup.py`):**
  Lokale Modell-Server (Ollama auf `127.0.0.1:11434` oder Host-PC) werden beim Start und in der Inbetriebnahme automatisch erkannt. Wählt das ressourcenschonendste und schnellste Chat-Modell (z. B. `qwen3.5:4b`, `qwen2.5:3b`, `llama3.2:3b`) sowie optionale Bild-Modelle (`qwen2.5vl:3b`) ohne manuelle Konfiguration aus und heizt das Modell im RAM vor (`keep_alive="30m"`), sodass Antworten sofort und ohne Wartezeit generiert werden.
- **Inbetriebnahme-Integration (`/einrichtung` SetupGuidePage & `AssistantPanel.tsx`):**
  Direkte Einbettung des KI-Assistenten in die Einrichtungsseite `/einrichtung` mit prominentem 1-Klick-Erkennungs-Banner, RAM-Vorheiz-Knopf und vorkonfigurierten Schnellstart-Vorschlägen für Drucker-Inbetriebnahme (Bambu Lab P2S LAN-Modus & Entwicklermodus), Slicer-Sidecar und Tailscale-Fernzugriff.
- **Live-Systemkontext für Setup-Fragen (`assistant_context.py`):**
  Der System-Prompt enthält jetzt einen strukturierten Snapshot über den aktuellen Einrichtungsstand (verbundene Drucker, Slicer-API-Status, Tailscale-Fernzugriff, Spoolman-Anbindung und Finanzen), damit die KI gezielt bei der Fehlersuche und den nächsten Schritten unterstützt.

## v1.24.0 (02.11.2026) — Integrierter Slicer (Auto-Start Port 3001/3003) & 10-Bereiche-Ausbau

- **Integrierter PrintLab-Slicer (`builtin_slicer.py`, `pc_slicer.py`, `fork_startup.py`):**
  Startet beim Start von PrintLab automatisch im Hintergrund auf `127.0.0.1:3001` (Bambu Studio API) und `127.0.0.1:3003` (OrcaSlicer API) und aktiviert `use_slicer_api` standardmäßig. Liefert mitgelieferte Standard-Profile (`BUNDLED_PROFILES`) für Bambu Lab P2S (`0.2`/`0.4`/`0.6` Düse), P1S, X1C, A1, A1 mini und H2D sowie Prozess- (`0.08mm`–`0.24mm`) und Filament-Profile (`PLA`, `PETG`, `ABS`, `ASA`, `TPU`). Unterstützt `/health`, `/profiles/bundled`, `/profiles/resolve`, `/slice/progress/{id}` und `/slice` (inkl. nativem Python-STL/3MF-Slicer als Fallback ohne externes Desktop-Slicer-Programm auf dem Raspberry Pi 5).
- **ZUGFeRD-Hybrid-PDF, Plattenwechsel-Bewegungsfolge, Kamera-Durchstich & Modul-Aufteilung:**
  Hybride ZUGFeRD-/Factur-X-PDF-Ausgabe (`embed_zugferd_xml` / `/zugferd.pdf`), G-Code- & Tür-Bewegungsfolge (`build_motion_sequence` / `/plate-wizard/sequence`), Tailscale-Dual-Port (`8000` + `8080 -> 8000`), Stufe 4.3 (Kamera) & Stufe 4.4 (Integrierter Slicer) im Komplett-Durchstich (`werkzeuge/abnahme.py --durchstich`) sowie Auslagerung von `SettingsUserModals.tsx` und `bambu_hms_dispatch.py`.

## v1.23.0 (02.11.2026) — Auto-Einrichtung, Einstellungs-Kompass, XRechnung 3.0 & Komplett-Abnahme

- **Aufgeräumte Einrichtungs-Zentrale (`/einrichtung`) & Einstellungs-Kompass (`QuickSetupHubCard.tsx`):**
  Alle 6 Hauptbereiche (Drucker/LAN/Zugang, PC-Slicer & Druckablauf, P2S-Mechanik & Kamera, Ausfall-Meldung & Tailscale, Lokale KI Ollama, Angebote/Firma/XRechnung inkl. 1-Klick-Aktivierung in der Seitenleiste) sind auf `/einrichtung` und `/settings` mit Live-Status-Ampeln und Direkt-Buttons gebündelt. Offene Punkte der Einrichtungs-Checkliste (`SetupChecklistCard.tsx`) springen per Klick direkt zur passenden Karte; Ausfall-Meldung, Tailscale-Fernzugriff, Slicer-Prüfung und System-Selbsttest liegen jetzt direkt auf `/einrichtung`. Die Einstellungssuche (`settingsSearch.ts`) findet auch deutsche PrintLab-/P2S-Begriffe seitenübergreifend.
- **XRechnung 3.0 (EN 16931), ZUGFeRD-Hybrid-PDF, Plattenwechsel-Bewegungsfolge & Angebots-Schutz:**
  E-Rechnungen (`einvoice.py`) schreiben vollständig die elektronischen Endpunkt-Adressen (`cbc:EndpointID` BT-34/BT-49), das Lieferdatum (`cac:Delivery/cbc:ActualDeliveryDate` BT-72) sowie den Netto-Einzelpreis (`cac:Price/cbc:PriceAmount` BT-146) und lassen sich als hybrides ZUGFeRD-/Factur-X-PDF (`embed_zugferd_xml` / `/zugferd.pdf`) herunterladen. Der Einmess-Assistent (`plate_wizard.py`) erzeugt nach abgeschlossener 5-Schritt-Kalibrierung die vollständige G-Code- und Tür-Bewegungsfolge (`build_motion_sequence` / `/plate-wizard/sequence`). Öffentliche Angebots-Links (`quote_share.py`) begrenzen Zugriffe pro IP (Rate-Limit).
  E-Rechnungen (`einvoice.py`) schreiben jetzt vollständig die elektronischen Endpunkt-Adressen (`cbc:EndpointID` BT-34/BT-49 mit `@schemeID="EM"`), das Lieferdatum (`cac:Delivery/cbc:ActualDeliveryDate` BT-72) sowie den Netto-Einzelpreis (`cac:Price/cbc:PriceAmount` BT-146). Öffentliche Angebots-Links (`quote_share.py`) begrenzen Zugriffe pro IP (Rate-Limit gegen Token-Scanning).
- **Komplett-Abnahme (`werkzeuge/abnahme.py --durchstich`) & Modul-Aufteilung:**
  `abnahme.py` prüft neben dem Systemzustand auch XRechnung-3.0-Konformität, GPIO-Pin-Konflikte (`gpio_mechanik.beispiel.json`), lokale Ollama-Modelle sowie im Komplett-Durchstich den gesamten Ablauf von Angebots-Freigabe über Hardware-Trockenlauf/Not-Halt bis zum 5-stufigen Einmess-Assistenten. Außerdem wurden `scheduler/watchdog.py` aus `print_scheduler.py` und `types_library_system.ts` aus `types.ts` ausgelagert und `release_pruefen.py` prüft nun auch `pyproject.toml`.

- **Auto-Einrichtung:** Auf der Seite **Einrichtung** steht über dem Assistenten eine Karte, die zeigt, was PrintLab
  ohne Zugangsdaten selbst einrichten kann, und es mit einem Knopf erledigt: Update-Schutz in die systemd-Unit
  eintragen, den lokalen Assistenten einschalten (nur wenn Ollama läuft und das Modell da ist) und den Fernzugriff
  über Tailscale einrichten (nur mit eingeschalteter Anmeldung; den Anmelde-Link öffnet weiter der Benutzer).
  Jeder Schritt ist wiederholbar, ein gescheiterter Schritt stoppt die anderen nicht, und die Meldung nennt nur die
  Fehlerart, nie den Text des Fehlers. Neue Routen `GET/POST /system/auto-setup` (Vorschau ändert nichts; Ausführen
  braucht die Einstellungsberechtigung und läuft nie doppelt). Bewusst nicht automatisch: Anmeldung (Passwort wählt
  der Benutzer), Drucker (Zugangscode), Meldewege (Token), Signaturschlüssel (der private Teil gehört nicht auf den Pi).
  17 Backend- und 4 Frontend-Tests, 13 neue Texte in allen 15 Sprachen (`autoSetup.*`).

## v1.22.0 (01.11.2026) — Nach dem Slicen direkt drucken; Ausfälle früher sichtbar

- **„Jetzt drucken“ nach dem Slicen:** Die Fertigmeldung trägt jetzt einen Knopf. Er öffnet den normalen Druckdialog
  mit dem geslicten `.gcode.3mf` (Bibliotheksdatei oder Archiv) — Druckerauswahl, AMS-Zuordnung und Zeitplan wie im
  Dateimanager. Die Meldung bleibt dafür 15 s stehen; ohne Ergebnis (ältere Aufträge) bleibt sie wie bisher.
- **Slicer-Ausfall in der Kopfzeile:** Antwortet das konfigurierte Sidecar nicht, steht auf jeder Seite ein gelber
  Hinweis mit der Adresse und einem Link zu den Slicer-Einstellungen. Alle 60 s nachgefragt; ein Fehler der Abfrage
  selbst (ältere Installation) zeigt nichts. Solange kein Slicer eingerichtet ist, erscheint nichts.
- **Fehlgeschlagene Slices per Browser-Meldung:** Läuft der Slice im Hintergrund und der Browser ist zu, meldet
  PrintLab den Fehlschlag per Web Push — bei „Sidecar nicht erreichbar“ und „Zeitlimit“ mit der Handlungsanweisung,
  sonst mit dem Dateinamen. Der Klick öffnet die Einstellungen bzw. den Dateimanager.
- **Aufgeräumt:** Die Listen- und Filterleiste der Drucker liegt in `PrinterToolbar.tsx` (497 Zeilen), die beiden
  Auswahlzweige des Planers in `scheduler/selection.py` (Mixin, `QueuePass` erbt). `PrintersPage.tsx` fällt von
  1 985 auf 1 614 Zeilen, `queue_pass.py` von 1 032 auf 582; die Größengrenzen sind nachgezogen.
- **Tests:** ein Frontend-Test für den Druck-Knopf in der Fertigmeldung, ein Backend-Test für die Push-Meldung; dazu
  die bestehenden 50 Layout-/Tracker-Tests und 98 Druckerseiten-Tests. Die 1 060 Planer- und Warteschlangen-Tests
  bleiben grün.
- **Abnahme:** [`docs/ABNAHME-PI.md`](docs/ABNAHME-PI.md) führt jetzt in Abschnitt 1b durch Slicer-Prüfung, 3MF-Drop,
  „Jetzt drucken“ und die Push-Meldung; alle Versionsangaben stehen auf 1.22.0.

## v1.21.3 (01.11.2026) — Slicer-Verbindung dort prüfen, wo man sie einträgt

- **„Verbindung prüfen“ bei den Slicer-Einstellungen:** Der Knopf fragt `/slicer/status` und zeigt die tatsächlich
  benutzte Adresse, die Version des Sidecars oder den Grund des Fehlschlags. Geprüft wird die **gespeicherte** Adresse;
  der Hinweis darunter sagt das. Damit findet man den `localhost`-Fehler auf dem Pi direkt neben dem Eingabefeld,
  statt erst beim Slicen.
- **Texte in allen 15 Sprachen**, drei Frontend-Tests für erreichbar, nicht erreichbar (mit Adresse) und nicht
  eingerichtet.

## v1.21.2 (01.11.2026) — Slicer sagt, was los ist; 3MF führt zum Slicen

- **Slicer wird vor dem Slicen geprüft:** `GET /slicer/status` fragt das Sidecar. Die Slice-Maske nennt die
  tatsächlich benutzte Adresse und sperrt „Slicen“, wenn der Dienst nicht antwortet — statt den Nutzer in einen
  Fehlschlag laufen zu lassen. Der Hinweis sagt auch, dass auf dem Pi die Adresse des PCs stehen muss und nicht
  `localhost`. Ein Fehler der Statusabfrage selbst (ältere Installation) sperrt nichts.
- **Fehlerursache wird übersetzt:** Fehlgeschlagene Slice-Aufträge tragen jetzt ein `error_kind`. Bei „Sidecar nicht
  erreichbar“ und „Zeitlimit“ steht eine Handlungsanweisung über der technischen Meldung, statt nur
  „Slicer sidecar unreachable: All connection attempts failed“ in Englisch (alle 15 Sprachen).
- **3MF-Projekt führt zum Slicen:** Wird eine noch nicht geslicte `.3mf` auf eine Druckerkarte gezogen oder im
  Druck-Dialog ausgewählt, wird sie hochgeladen und der Slicedialog geöffnet. Vorher blieb nur die Meldung „Nur
  .gcode- und .gcode.3mf-Dateien können gedruckt werden“ — eine Sackgasse, weil ein Projekt erst geslict werden muss.
- **Tests:** drei für den Status-Endpunkt, zwei für die Fehlerursache (Einheit und durchgereichter Auftrag), je einer
  für die Sperre der Maske und den 3MF-Drop; die bestehenden 93 Slice-Modal-Tests bleiben grün.

## v1.21.1 (01.11.2026) — Pfadprüfung nachgezogen

- **CI wieder grün:** Die Pfadprüfung (`test_no_unsafe_path_joins`) meldete die neuen Stellen in
  `services/factory_reset.py`. Die Konstanten-Joins sind mit `# SEC-PATH-OK:` und Begründung versehen; der Zielordner
  aus der Auftragsdatei wird jetzt zusätzlich per `RESET_NAME_RX` geprüft, damit ein manipulierter Eintrag keine
  Daten aus dem Datenordner heraus verschieben kann (neuer Test).
- **Pfadprüfung läuft jetzt auch unter Windows:** Der Test las die Quellen ohne Kodierung und brach dort mit cp1252
  ab; deshalb stand er auf der Windows-Skip-Liste und der Fehler fiel erst in der Linux-CI auf. Er liest jetzt UTF-8
  und ist von der Skip-Liste gestrichen.

## v1.21.0 (01.11.2026) — Schnellsuche, Browser-Meldungen, Wartung

- **Meldungssprache wirkt jetzt:** Die eingebauten Texte der fünf häufigsten Druck-Ereignisse (Fertig, Fehler,
  pausiert, abgebrochen, Fortschritt) gibt es in Deutsch, Englisch, Spanisch, Französisch, Italienisch, Japanisch und
  Chinesisch; selbst geschriebene Vorlagen bleiben unverändert. Bisher war die Einstellung ohne Wirkung.
- **Browser-Meldungen (Web Push):** Jedes Gerät schaltet sie in **Einstellungen → Benachrichtigungen** selbst ein;
  dafür ist kein Meldeweg wie Telegram nötig. Der Server verschlüsselt jede Meldung nach RFC 8291 und signiert den
  Versand mit VAPID (RFC 8292) — nur mit `cryptography` und `httpx`, ohne `pywebpush` auf dem Pi. Abos liegen in
  `push_subscriptions`, der Schlüssel in den Einstellungen; ein Abo, das der Browser verwirft (HTTP 404/410), fliegt
  nach dem fünften Fehlschlag raus. Die neue Karte schickt auf Wunsch eine Testmeldung. Voraussetzung ist HTTPS oder
  `localhost` auf demselben Gerät — über Tailscale funktioniert es ebenso.
- **Globale Suche (Strg+K / ⌘K):** Eine Befehlspalette springt zu jeder Seite und durchsucht Drucker, Bibliothek,
  Archiv und Warteschlange. Die Treffer öffnen die passende Liste bereits mit dem Suchbegriff (`?search=…`).
  Neue Route `GET /search`; sie prüft dieselben Besitzrechte wie die Listen (eigene statt aller Archive, Papierkorb
  bleibt draußen) und maskiert `%`/`_` als Literale.
- **Werkseinstellungen lassen sich zurückholen:** Die Karte listet vorhandene Reset-Ordner und stellt einen davon
  wieder her; der aktuelle Stand wandert dabei nach `before-restore-…`, wird also ebenfalls nicht gelöscht.
- **Datenbank-Wartung:** `quick_check` und `VACUUM` als Dienst und Route, mit Karte in **Wartung**.
- **Oberfläche wird komprimiert:** Der Static-Handler liefert große Textdateien als gzip mit `Vary: Accept-Encoding`
  und einem Cache; gehashte Build-Dateien bleiben unverändert ein Jahr im Browser.

## v1.20.0 (31.10.2026) — Sortierte Oberfläche, geübte lokale KI

- **Seitenleiste gegliedert:** Drucken, Material & Kosten, Betrieb und Verwaltung; die eigene Reihenfolge gilt weiter
  innerhalb der Gruppe, externe Links und künftige Einträge stehen sichtbar unter „Mehr“. Tastenkürzel 1–9 folgen der
  angezeigten Reihenfolge.
- **Systemzustand im Menü:** Die bisher nur über die direkte Adresse erreichbare Seite `/system` ist jetzt verlinkt
  (`settings:read`). Die ungenutzte Seite `UsersPage.tsx` ist entfernt.
- **Lokale Überwachung praxistauglicher:** Das Bildmodell bleibt bei Ollama 30 Minuten im Speicher (`keep_alive`), statt
  bei jeder Runde neu zu laden. Pro Prüfung werden 1–3 Bilder aufgenommen (Standard 2) und nach Mehrheit entschieden;
  ein einzelner Ausreißer löst nichts aus. Die Mindest-Sicherheit lässt sich je Fehlerbild festlegen.
- **Treffer führen zur Hilfe:** Jede Trefferzeile hat „Fehlerbild öffnen“ und springt zur passenden Karte mit Erklärung,
  Slicer-Hinweisen und Gegenmaßnahmen.
- **Systemprüfung** meldet zusätzlich die laufende Überwachung: aus, noch nicht gelaufen, letzter Fehler oder „läuft,
  zuletzt …“.

## v1.19.0 (30.10.2026) — Aufgeräumt: stille Fehler, große Dateien, feste Builds

- **Keine stillen Ausnahmen mehr:** Alle 43 `except Exception: pass` in Routen, Planer, virtuellem Drucker und
  Support-Code protokollieren jetzt mit `logger.debug(..., exc_info=True)`; das Budget in
  `test_error_handling_budget.py` steht auf 0. Ein Fehler bleibt sichtbar, ohne das Protokoll im Normalbetrieb
  zu fluten.
- **Fehlerhilfe vollständig einstellbar:** Abstand und Höchstzahl je Druck sind in der KI-Karte einstellbar
  (bisher nur die Schwellen). Der Server prüft die zusammengeführte Konfiguration und lehnt „zu warm“ ≥ „zu kalt“
  mit einer erklärenden Meldung ab — die Karte schickt immer nur ein Feld. Zwei neue Schlüssel in allen 15 Sprachen.
- **Druckplaner weiter geteilt:** `_select` ist nur noch eine Schleife; die Auswahl nach Anheftung und nach Modell
  liegen als `_select_pinned` und `_select_for_model` daneben, die `continue` der Auftragsschleife sind `return`
  geworden. `queue_pass.py` bleibt mit 1 032 Zeilen unter der Vorgabe.
- **Zwei große Frontend-Dateien zerlegt, Importe unverändert:** `PrintersPage.tsx` 9 656 → 1 985 Zeilen
  (`PrinterCard.tsx` 6 255, `PrinterCardParts.tsx` 1 134, `printerCardHelpers.ts` 290); `client.ts` 9 699 → 1 008
  (`core.ts` 270, `types.ts` 4 754, `endpoints.ts` 4 017). `client.ts` bleibt die Fassade, deshalb musste kein
  Import angefasst werden; das Größenbudget nennt die neuen Grenzen.
- **Docker-Image mit festen Versionen:** Der Bau installiert mit `-c requirements.lock`. Damit zieht ein frischer
  Build dieselbe Kombination wie die native Installation, statt jeweils die neuesten Wheels. (Auf diesem Rechner
  ohne Docker nicht gebaut.)
- **Weniger fehlschlagende Tests unter Last:** Die asynchronen Abfragen der Oberfläche warten 5 s statt 1 s;
  einzeln grüne Tests fielen im 334-Dateien-Lauf sonst gelegentlich durch die Standardwartezeit. `lokal_pruefen.py`
  bricht beim Umleiten der Ausgabe nicht mehr an Sonderzeichen der Windows-Konsole ab.
- **Übersetzungs-Glossar:** `docs/UEBERSETZUNG-GLOSSAR.md` sammelt Begriffe, Satzvorlagen und eine Prüfliste für die
  Gegenleser der 13 Nebensprachen.
- **Prüfstand:** 14 518 Backend-Tests bestanden (186 übersprungen), Frontend-Typprüfung, ESLint und alle
  Übersetzungen grün; die Kette MakerWorld → Bibliothek → Warteschlange ist mit 566 Integrationstests abgesichert.
  Slicer-Upload und der druckende Drucker brauchen weiterhin Gerät und Slicer (`docs/ABNAHME-PI.md`).

## v1.18.0 (30.10.2026) — Laufende Überwachung, Modellwahl und aufgeräumter Planer

- **Laufende Fehlerüberwachung auf dem Pi:** Während eines Drucks holt PrintLab im eingestellten Abstand
  (Standard 10 Minuten) ein Kamerabild und prüft es mit dem lokalen Bildmodell. Gehandelt wird erst nach mehreren
  gleichen Treffern in Folge — dann Bild in die Sammlung, Treffer für die Fehlerhilfe, Meldung und optional Pause,
  damit eine einzelne Fehlwarnung keinen Druck abbricht. Standardmäßig aus; Abstand und nötige Bestätigungen sind
  einstellbar. Neue Routen `GET/PUT /error-help/ai-watch` und `POST /error-help/ai-watch/check`; die KI-Karte hat
  Schalter, „Jetzt prüfen“ und den Zustand je Drucker. Abschnitt „Laufende Überwachung (lokal)“ in
  `docs/KI-EINRICHTUNG.md`.
- **Kameraaufnahme nur einmal beschrieben:** Die Obico-Erkennung und die lokale Überwachung teilen sich eine
  Aufnahmefunktion (Buffer bei aktivem Viewer, sonst externe Kamera), damit beide denselben Weg gehen.
- **Bildmodell als Auswahl:** Statt Freitext bietet die KI-Karte die auf dem Server installierten Modelle an und
  zeigt sie an; „Assistenten-Modell“ bleibt als leere Auswahl daneben bestehen.
- **„Hinweis als eigene Meldung“ ist ein sichtbarer Schalter** (`error_scan_notify`, Standard an, gespeichert mit
  den Assistenten-Einstellungen). Der Hinweis nennt den nötigen Kanal-Schalter „Nachrichten verbundener Apps“,
  sonst käme er nirgends an.
- **Angebots-Link ist immer absolut:** Ohne gepflegte Basis-URL bestand der kopierte Link nur aus dem Pfad und
  war damit unbrauchbar; jetzt springt die Adresse der Anfrage ein.
- **Planer aufgeräumt (intern):** `print_scheduler.py` von 8 740 auf 4 846 Zeilen. Filament- und AMS-Abgleich,
  Düsenprüfung, Kammergrenzen, Übertragung, Startbefehl und die Warteschlangen-Runde liegen in eigenen Modulen
  unter `backend/app/services/scheduler/`, Vorheizen und Trocknung als Mixins; alle Namen bleiben über
  `print_scheduler` erreichbar, Verhalten unverändert. Die Dateigrenze im Test wurde nachgezogen.
- `docs/ABNAHME-PI.md`: Arbeitsliste für eine Sitzung am Gerät (Update → Angebots-Link → Hardware) mit
  Erwartungen, Abbruchpunkten und Protokoll; README, Abnahme-Doku und `werkzeuge/abnahme.py` verweisen darauf.

## v1.17.1 (30.10.2026) — Fehlerbehebungen zu 1.17.0

- **Frontend-Typprüfung:** Die neuen API-Typen werden direkt aus `api/forkApi.ts` importiert; `client.ts` gibt sie
  nicht weiter und liegt am Zeilenbudget. `npm run typecheck` (das ist `tsc -b`, nicht `tsc --noEmit`) ist grün.
- **Englische Übersetzung:** Drei deutsche Meldungen aus Hardware und Wartung („Drucker ist nicht verbunden.“,
  „Während eines Drucks gesperrt.“) haben wieder eine Regel in `i18n/fork_messages.py`.
- **Sicherheit der neuen Download-Route:** Das MP4 aus den Schichtbildern verlangt jetzt `archives:read`; die
  Oberfläche lädt es mit Anmeldung statt über einen offenen Link. Die öffentliche Angebotsseite (GET/POST) steht
  mit Begründung in der Routen-Allowlist des Sicherheitstests.

## v1.17.0 (30.10.2026) — Angebots-Link, E-Rechnung, Zeitraffer und Einmess-Assistent

- **Plattenwechsel bricht bei unbekannter Betttemperatur ab.** Bisher lief er dann sofort los — bei getrennter
  MQTT-Verbindung auch auf einer heißen Platte. Jetzt fail-closed mit Eintrag im Audit-Log.
- **Türprüfung liest den Endschalter wirklich.** Mit konfiguriertem `door_status_command` wird vor dem Wechsel
  frisch gelesen; ohne Endschalter steht „ohne Endschalter“ im Ergebnis. Vorher galt der gespeicherte Zustand,
  nach einem Neustart immer „geschlossen“.
- **Plattenwechsel-Einstellungen je Drucker** (`hardware_{id}.json`); ein vorhandener globaler Bestand gilt
  weiter als Vorlage. Änderung an einem Drucker wirkt nicht mehr auf die anderen.
- **Fehlerbild-Aufräumen** rechnet die Obergrenze auf die verbliebenen Bilder: 600 Bilder mit 300 alten ergaben
  vorher 300 statt 500.
- **Magazin-Änderung ohne Teilwirkung:** eine abgelehnte Sammeländerung lässt den Zustand unverändert.
- **KI-Trefferquote je Fehlerbild** in der Fehlerhilfe (richtig/falsch/Quote); Bewertungen werden begrenzt und
  mit gelöschten Treffern entfernt.
- **KI:** Bild wird vor dem Umwandeln verkleinert (Speicher auf dem Pi), Hintergrundaufgaben werden gehalten,
  und die Bildanalyse hat ein Zeitbudget.
- **Geldbeträge** in Angebot und Rechnung werden in Cent (`Decimal`) gerechnet und einmal gerundet.
- **Assistent:** „Abbrechen“ stoppt eine laufende Antwort, „Neues Gespräch“ bricht sie ab.
- Fehlermeldungen der Hardware-, Wartungs-, Kalibrier- und Spaghetti-Routen sind jetzt deutsch.
- **Trainingsset-Export:** Die Fehlerbild-Sammlung lässt sich als ZIP herunterladen (Bilder, `labels.jsonl` mit
  Fehlerbild, Sicherheit, Begründung und eigener Bewertung, `meta.json`, `README.txt`) — direkt in der Fehlerhilfe.
- **KI-Hinweis als eigene Meldung:** Ist die KI-Erkennung eingeschaltet, kommt nach einer Fehlwarnung ein kurzer
  Hinweis mit Fehlerbild, Sicherheit und Begründung. Die Warnung selbst wartet nie auf das Bildmodell.
- **Filter für die Fehlerbild-Sammlung** in der Fehlerhilfe (Name, Anlass, Zeitpunkt) statt nur der letzten 20.
- `requirements.lock` mit festen Versionen; Installation: `pip install -r requirements.txt -c requirements.lock`.
- Neuer Test als Obergrenze für stille `except: pass`-Handler; MakerWorld-Hilfsfunktionen in ein eigenes Modul
  ausgelagert und geprüft.
- **Öffentlicher Angebots-Link:** Ein Angebot lässt sich als Link verschicken, den der Kunde ohne Anmeldung
  öffnet und dort zusagt oder ablehnt. Das Merkmal in der Adresse ist die Berechtigung, der Link läuft nach
  einer Frist ab, ein neuer Link macht den alten ungültig, und zurückziehen geht jederzeit. Die Seite zeigt nur
  Kundenangaben, Positionen und Gesamtpreis — nicht die interne Kalkulation. Antworten sind einmalig; ein
  doppelt abgeschicktes Formular dreht die Entscheidung nicht um.
- **Zeitraffer als MP4 aus den Schichtbildern:** Mit eingeschalteter Aufbewahrung bleiben die Schichtbilder
  nach dem Druck liegen (`data/timelapse_kept/`), und im Zeitraffer-Editor lässt sich daraus mit wählbarer
  Bildrate ein MP4 rendern (`data/timelapse_exports/`). Aufbewahrung mit Tages- und Anzahlgrenzen; auch ein
  fehlgeschlagenes automatisches Stechen kostet die Bilder dann nicht mehr.
- **Automatische Umverteilung:** Scheitert ein Auftrag (nicht: Abbruch durch den Benutzer), wird er einmal als
  neuer Eintrag auf ein anderes Gerät desselben Modells eingereiht. Je Auftragskette eine Merkliste in
  `data/auto_requeue_log.json`, Meldung über `queue_job_added`, Protokoll in der Oberfläche. Standardmäßig aus.
- **E-Rechnung (XRechnung, UBL):** Rechnungen lassen sich als XRechnung-XML herunterladen. Fehlende
  Pflichtangaben (Firma, Anschrift, Steuernummer/USt-IdNr., E-Mail, Kunde, Daten, Steuerhinweis) werden vorher
  als Liste gemeldet und es wird kein XML erzeugt. **Nicht** zertifiziert und nicht gegen den KoSIT-Validator
  geprüft; kein ZUGFeRD. Die rechtliche Prüfung bleibt bei der Steuerberatung.
- **Nachbestellvorschlag:** Auf Basis der vorhandenen Prognose (`stock_forecast`): fällige Materialien mit
  Bestellmenge in ganzen Rollen, günstigstem Lieferanten aus den gepflegten Angeboten und geschätzten Kosten;
  im Spoolman-Betrieb aus dem Spoolman-Bestand (ohne Preise). Zielbestand und Mindestmenge einstellbar.
- **Einmess-Assistent Plattenwechsel:** Referenz-, Aufnahme-, Ablage- und optionale Magazinposition, Tür- und
  Endschalterprüfung, Probelauf, Name der einmessenden Person; Abschluss nur mit allen Pflichtschritten und
  ohne doppelte Positionen. Ein begonnener, nicht abgeschlossener Assistent sperrt den Plattenwechsel — auch
  die Automatik. Protokoll als Textdatei. Der Assistent erzeugt **keine** Bewegungsfolge; die muss am Gerät
  erprobt werden.

## v1.16.0 (30.10.2026) — KI-Erkennung mit Rückmeldung und Anleitung

- **Rückmeldung pro Treffer:** Jeder erkannte Fehler lässt sich als richtig oder falsch bewerten; die letzte Bewertung zählt
  und die Summe steht in der KI-Karte. Damit lässt sich die Trefferquote mit eigenen Bildern messen.
- **Verlauf je Fehlerbild:** Von der Fehlerkarte aus die letzten 50 Treffer mit Datum, Sicherheit, Begründung und Bewertung.
- **Stapelprüfung der Sammlung:** Gesammelte Fehlerbilder im Hintergrund durchprüfen (zehn je Lauf), mit Fortschritt;
  bereits geprüfte Bilder werden übersprungen.
- **Systemprüfung** meldet jetzt auch die KI-Fehlererkennung: ausgeschaltet, Server weg, Bildmodell fehlt (mit
  `ollama pull …`) oder bereit — samt Dauer der letzten Bildprüfung.
- **Anleitung** `docs/KI-EINRICHTUNG.md`: Ollama einrichten, `qwen2.5:3b` als Text-Assistent und **`qwen2.5vl:3b` als
  Bildmodell**. In der Oberfläche steht der Hinweis, dass `qwen2.5:3b` keine Bilder sehen kann.
- Die aufgeklappte Fehlerkarte zeigt die Zeichnung groß statt nur als Miniatur.

## v1.15.0 (30.10.2026) — Fehlererkennung mit lokaler KI

- **KI-Fehlererkennung (lokal):** Ein Kamerabild wird vom lokalen Bildmodell (Ollama oder OpenAI-kompatibler Server,
  z. B. `qwen3.5:4b`) einem der zwölf Fehlerbilder zugeordnet. Treffer ab der eingestellten Mindest-Sicherheit landen in
  `data/ai_error_findings.jsonl`; die Fehlerkarte zeigt „N× erkannt“ samt letzter Begründung und Datum.
- **Prüfen per Klick:** In der Fehlerhilfe ein Bild hochladen oder ein gesammeltes Fehlerbild auswählen und analysieren.
  Die Karte nennt Modellstatus, fehlende Modelle (mit `ollama pull …`), Bildmodell und Mindest-Sicherheit.
- **Automatisch möglich:** Nach AI- und „Platte nicht frei“-Warnungen prüft PrintLab das Bild im Hintergrund — nur wenn die
  Erkennung ausdrücklich eingeschaltet ist. **Standardmäßig aus**; die Erkennung ist ein Hinweis, keine Diagnose.
- Live gegen den lokalen Server geprüft: gültiges JSON, ein Software-Screenshot ergab korrekt „kein Fehlerbild“. Ein
  Bildmodell braucht auf dem Entwicklungs-PC rund 85–150 s pro Bild (erster Aufruf inkl. Modellstart länger); für den Pi
  ist ein kleineres Vision-Modell sinnvoll.
- Intern: `services/ai_error_scan.py`, Endpunkte `/error-help/ai-scan/*`, Erweiterung der Assistenten-Einstellungen
  (`vision_model`, `error_scan_enabled`, `error_scan_min_confidence`).

## v1.14.1 (30.10.2026) — Bilder zur Fehlerhilfe

- **Jedes Fehlerbild hat eine Zeichnung:** zwölf schematische Darstellungen (Heat Creep, Unter-/Überextrusion, Stringing,
  Warping, Curling, Elefantenfuß, Schichtablösung, Layer Shift, Ghosting, Z-Wobble, Bauteil-Verlust) stehen links neben
  dem Titel der Fehlerkarte. Zeichnungen statt Fotos: keine Lizenzfragen, offline auf dem Pi verfügbar und in hellem wie
  dunklem Design lesbar.
- Intern: `CoverImage` (Titelbild mit Vollbild-Overlay) nach `components/printer/CoverImage.tsx` ausgelagert;
  `PrintersPage.tsx` fällt auf 9 656 Zeilen, das Budget sinkt auf 9 675.

## v1.14.0 (30.10.2026) — MakerWorld im MakerWorld-Layout

- **MakerWorld-Seite neu gestaltet:** Kopfleiste mit Logo, großer Suche, Sammlungsauswahl und Konto-Zugang; die Importe stehen
  als bildstarke Karten in einem responsiven Raster (zwei bis fünf Spalten). Beim Darüberfahren erscheinen die Aktionen
  „In der Bibliothek öffnen“, „Im Slicer öffnen/slicen“ und „Original auf MakerWorld öffnen“. Suche und Sammlungen filtern
  den Bestand, Trefferzahl und leerer Zustand sind beschriftet.
- Der Import über einen Modell-Link (URL einfügen → Platten → importieren) bleibt unverändert.
- Ehrliche Grenze: MakerWorlds Such-Schnittstelle liefert auch bei direkter Anfrage leere Ergebnisse (`total: 0`); die Seite
  zeigt deshalb die eigenen MakerWorld-Importe im MakerWorld-Layout, neue Modelle kommen über den Modell-Link.

## v1.13.1 (29.10.2026) — Schneller, aufgeräumt, sicher veröffentlicht

- **Deutlich schnellerer Start:** Jede Seite wird erst beim Aufruf geladen, und eingebündelt sind nur noch Deutsch und Englisch — die
  übrigen zwölf Sprachen kommen beim Umschalten nach. Das Startbündel schrumpft von rund 11 MB auf 1,4 MB; auf dem Pi, über
  Tailscale und am Handy ist die Oberfläche damit spürbar eher da.
- **Fehlerhilfe:** Die beiden Schwellen der Bauraum-Regeln („zu warm ab“, „zu kalt unter“) sind jetzt direkt in der Oberfläche
  einstellbar; gespeichert wird beim Verlassen des Feldes.
- **Release-Skript** (`werkzeuge/release.py`): prüft Version, Changelog und `static/`, verweigert einen unsauberen Arbeitsbaum
  und pusht den signierten Tag erst nach bestandener Prüfung. Der Fall vom Vormittag (Tag auf einer alten Version, kein Release)
  kann so nicht wieder passieren; `docs/VERSIONING.md` beschreibt den Weg.
- Intern: Anzeige-Bausteine der Druckerkarte ins eigene Modul `components/printer/StatusIndicators.tsx` ausgelagert
  (`PrintersPage.tsx` 10 130 → 9 754 Zeilen, Budget mitgesenkt).

## v1.13.0 (29.10.2026) — Fehlerhilfe

- **Fehlerhilfe** (neue Seite im Seitenmenü): zwölf Fehlerbilder aus der Werkstattpraxis in vier Gruppen — Extrusion,
  Thermik/Haftung, Mechanik, Slicer/Geometrie. Jedes nennt Erklärung, typische Ursachen, was im Slicer hilft und was am
  Drucker möglich ist; dazu eine durchsuchbare Liste und Kategoriefilter. Die Oberfläche ist in allen 15 Sprachen
  übersetzt, die Fließtexte liegen auf Deutsch vor (englische Titel und Kurzfassungen).
- **Sofort-Eingriffe am laufenden Druck:** Kammer-/Zusatz-/Bauteillüfter, Bett ±, Düse ±, Fluss ±, Silent-Tempo. Jeder
  Eingriff wird bestätigt, nur während eines Drucks angeboten und landet im Audit-Log. Rechte: `printers:control`.
- **Automatische Gegenmaßnahmen (optional):** zwei Regeln, die sich aus den Daten sicher ableiten lassen — Bauraum zu
  warm bei PLA/PETG/TPU (Lüfter auf, Bett etwas kühler) und Bauraum zu kalt bei ABS/ASA/PC/PA (Lüfter aus). Nur je
  Drucker freigeschaltet, nur mit echtem Bauraumfühler und eindeutigem Filament, höchstens drei Eingriffe je Regel und
  Druck im Abstand von mindestens zehn Minuten, mit Rückkopplung an das Audit-Log. **Standardmäßig Trockenlauf**: PrintLab
  protokolliert nur, was es getan hätte. Start, Pause und Abbruch bleiben immer Sache des Bedieners.
- Intern: Katalog in `services/error_patterns.py`, Regeln in `services/countermeasures.py` (reine Entscheidungsfunktion,
  testbar ohne Drucker), Router `api/routes/error_help.py`; Konfiguration in `data/countermeasures.json`.

## v1.12.1 (29.10.2026) — Meldungen, die ankommen

- **Fälligkeits-Meldung gilt erst als zugestellt, wenn ein Kanal bestätigt.** Bisher markierte sich ein Auftrag als
  gemeldet, sobald die Meldung abgeschickt war — fiel der Kanal in dem Moment aus, blieb der Hinweis aus und kam nie
  wieder. Jetzt zählt die Bestätigung mindestens eines Kanals; scheitert die Zustellung, wird sie wiederholt
  (nach 5 Minuten, danach mit verdoppeltem Abstand bis zu einer Stunde, höchstens fünf Versuche). Danach bleibt es
  ruhig, bis der Auftrag wieder in den Plan passt. Ist gar kein Kanal eingeschaltet, zählt das nicht als Fehlversuch:
  die Meldung geht nach, sobald einer eingerichtet ist.
- **Meldungen und Oberfläche zeigen lokale Zeit**, wenn auf dem Pi `TZ` gesetzt ist (`docs/INSTALLATION-PI.md`).
- Intern: `notification_service.py` wieder unter dem Zeilenbudget, indem die reinen Hilfsfunktionen nach
  `notification_utils.py` wanderten und die Ergebnisvariante des Versands die alte Schleife ersetzt (kein Duplikat
  mehr). Der fehlerhafte Entwurf `setup_firewall_rule.ps1` ist entfallen — `werkzeuge/firewall_regeln.ps1` deckt den
  PC-Slicer-Port bereits ab.

## v1.12.0 (29.10.2026) — Geschäft, Warteschlange und Assistent

- **Monats-Report** (Finanz-Seite → „Monats-Report"): Umsatz je Währung (Rechnungen ausgestellt/bezahlt/überfällig),
  Angebote, Fertigung (Drucke, Stunden, Filament, Material- und Energiekosten, je Drucker) und Gewinn aus der
  Nachkalkulation — als Zahlensammlung und als A4-PDF mit Firmenbriefkopf (de/en). Arbeitszeit zählt, wenn gebucht.
- **Angebot → Warteschlange:** Verhalten → Nachkalkulation kennt „Erneut einreihen" — die verknüpften Druckjobs eines
  Angebots landen wieder in der Warteschlange (Drucker oder „irgendein Modell", Priorität oder später zuweisen, Stückzahl).
  Dieselbe Rechteprüfung und Kostenkalkulation wie jede Einreihung; abgelehnte Archivliste erscheint einzeln.
- **Kunden-Stamm** (Finanz-Seite): Adressbuch für Angebote und Rechnungen (neue Tabelle, Liste/Anlegen/Ändern/Löschen).
  Belege behalten ihre Kopie von Kunde und Anschrift — Löschen ändert frühere Dokumente nicht.
- **Zahlungserinnerung:** überfällige, offene Rechnungen werden einmal je Rechnung gemeldet (neuer
  Meldeweg-Schalter „Zahlungserinnerung", Voreinstellung an; Prüfung alle 6 Stunden). Nach „bezahlt" und Wiederöffnen
  erinnert sie erneut; bezahlte und stornierte Rechnungen bleiben stumm.
- **Zeitbuchung:** die gebuchte Arbeitszeit eines Angebots (Minuten) ersetzt in der Nachkalkulation den Angebotsansatz
  (`labor_rate_per_hour`); der Gewinn wird gemessen statt geschätzt, ungebuchte Angebote bleiben wie bisher.
- **Fehlerbild-Sammlung** (Einstellungen → Fehlererkennung): Kamerabilder fehlgeschlagener Prüfungen (Platte nicht frei,
  erste Schicht, Spaghetti, Bauteil-Wächter) bleiben dauerhaft liegen (90 Tage, höchstens 500), mit Vorschau und Löschen —
  das Rohmaterial, das eine spätere KI-Fehlererkennung brauchte.
- **Assistent antwortet Wort für Wort** (SSE): der Text erscheint, während das Modell noch denkt; Aktionsvorschläge
  kommen weiterhin nur geprüft und bestätigungspflichtig im Abschluss. Hinweis zum Modell im Speicher
  (`OLLAMA_KEEP_ALIVE`) erscheint, sobald der Modell-Server erreichbar ist.
- Intern: eigene Router sind in einer Registry gebündelt (main.py wieder unter dem Zeilenbudget); Bestandswarnungen
  (`low_stock_threshold`) und automatische Trocknung nach AMS-Feuchte erwiesen sich als bereits vorhanden —
  Erprobung am Gerät bleibt offen.

## v1.11.0 (29.10.2026) — Systemprüfung und Sicherheit

- **Systemprüfung** (Wartung → System): Ein Knopf prüft in einem Durchlauf Datenbank, Druckplaner, Termin-Überwachung, Drucker,
  Prognose, Meldekanäle, Sicherungen, Gerätezustand, Anmeldung, Update-Schutz und den Assistenten. Jede Zeile zeigt Ampel,
  Befund und, wenn etwas nicht stimmt, was zu tun ist. Eine Prüfung, die selbst abstürzt, stoppt die anderen nicht.
- **Zwei Proben laufen bewusst mit:** eine **Testmeldung „Termin in Gefahr"** über die Kanäle, die sie wollen (pro Kanal
  einzeln ausgewertet, ein Fehler erscheint mit dem Kanalnamen), und eine **Probefrage an das Modell** des Assistenten mit
  Antwortzeit. So zeigt sich am echten Gerät, ob Meldungen ankommen und das Modell brauchbar antwortet.
- **Termin-Überwachung** merkt sich Start, letzten Durchlauf und letzten Fehler, damit die Prüfung sagen kann, ob sie lebt.
- Die Probefrage teilt sich die Sperre mit dem Chat; läuft gerade eine Antwort, wird die Probe übersprungen.

**Sicherheit** (Härtung aus der Gesamtanalyse, Parallel-Sitzung):

- **Externe-Link-Symbole härter:** Upload mit Größenlimit (2 MB) und Inhaltsprüfung statt nur Dateiname (Magic-Bytes für
  PNG/JPEG/GIF/WEBP/ICO); SVG nur noch ohne Skripte, Ereignis-Handler und Skript-URLs und nur als gültiges XML. Beim
  Ausliefern kommt `nosniff` dazu; ein ungültiger gespeicherter Symbolname wird verweigert.
- **Hardware-Befehle laufen ganz ohne Shell:** String-Befehle werden unter Windows jetzt zitatbewusst in Programm und
  Argumente aufgelöst statt über die Shell geschickt; Shell-Zeichen (`|`, `&`, `<`, `>`, `;`, Klammern) werden beim
  Speichern und beim Ausführen verweigert, mit dem Rat, den Befehl als Liste einzutragen. Umgebungsvariablen und
  Weiterleitungen funktionieren dadurch nicht mehr in String-Befehlen — dafür läuft der Befehl genau wie gespeichert.
- **Externe Sicherung kann die Zugangsdatei mitnehmen:** `PRINTLAB_BACKUP_INCLUDE_SECRETS=1` legt die Zugangsdatei
  `~/.config/printlab.env` als 0600-Kopie in jede externe Sicherung (Standard bleibt ohne; nur bei geschütztem Ziel
  einschalten, `docs/INSTALLATION-PI.md`).
- **Docker-Anmeldung vorgeschrieben:** `docker-compose.yml` setzt `PRINTLAB_REQUIRE_AUTH=1` (ausschaltbar), wie es der
  native Pi-Installer schon tut; eine Docker-Einrichtung startet nicht mehr offen.
- **CodeQL:** der breite Ausschluss von `py/full-ssrf` ist zurückgenommen (Meldungen wieder sichtbar); `py/path-injection`
  bleibt ausgeschlossen, weil der Repo-Test `test_no_unsafe_path_joins` denselben Fall hart abdeckt — beides begründet in
  `.codeql/codeql-config.yml`. Der überholte react-router-Hinweis in der security.yml-Liste ist korrigiert.
- **Dokumente:** `VERSIONING.md` nennt keine „aktuelle“ Version mehr (sie driftete, die Release-Prüfung übernimmt das),
  und kennzeichnet das Repository korrekt als öffentlich; `INSTALLATION-PI.md` dokumentiert die Zugangsdatei-Option und
  die Systemprüfung; `docs/ANALYSE-2026-10-28.md` hat eine Fortschreibung mit diesen Härtungen; die Randnotizen zur
  Fälligkeits-Meldung (Kanal-Ausfall gilt als gemeldet, UTC-Zeiten in der Meldung) stehen im `TODO.md`.

## v1.10.0 (29.10.2026) — Lokaler KI-Assistent

- **Assistent (Wartung → Reiter „Assistent")** mit einem lokalen Sprachmodell, das auf dem Pi (oder einem Rechner im Netz)
  läuft; nichts geht ins Internet. Er beantwortet Fragen zum Betrieb (Drucker, Warteschlange, Prognose), erklärt Fehler und
  Warte-Gründe und entwirft Texte (zum Beispiel Angebotsbeschreibungen).
- **Änderungen nur nach Bestätigung:** Der Assistent schlägt Änderungen vor (Priorität oder Liefertermin eines wartenden
  Auftrags); PrintLab prüft sie streng, beschriftet sie selbst und führt sie erst nach deinem Klick über die normalen
  Warteschlangen-Funktionen mit ihrer Rechteprüfung aus.
- **Einrichtung:** `werkzeuge/ki_einrichten.sh` prüft Ollama und Arbeitsspeicher, lädt das Modell und macht einen Test
  (optional mit `--installieren`). Die Adresse des Modell-Servers, das Modell und die Zeitgrenze sind einstellbar, jeder
  Server mit OpenAI-kompatibler Schnittstelle (Ollama, LM Studio, llama.cpp) geht.

## v1.9.6 (29.10.2026) — Termin-Meldung

- **Meldung „Termin in Gefahr":** Rechnet die Prognose damit, dass ein wartender Auftrag nach seinem Liefertermin fertig
  wird (oder ist der Termin schon verstrichen), geht einmal eine Meldung über deine Kanäle (ntfy, Telegram, Pushover, E-Mail
  …). Erst wenn der Auftrag zwischendurch wieder im Plan war, kann dieselbe Meldung erneut kommen. Der Schalter „Termin in
  Gefahr" steht bei jedem Kanal unter den Warteschlangen-Ereignissen und ist überall voreingestellt an; der Text lässt sich
  wie die anderen Vorlagen bearbeiten.
- **Prognose auf dem Server:** Dieselbe Rechnung wie in der Oberfläche (Priorität zuerst, Verteilung auf den zuerst freien
  Drucker), alle fünf Minuten für Aufträge mit Termin. Ohne Kanal, der die Meldung will, wird nichts als „gemeldet" markiert,
  ein später eingerichteter Kanal erfährt also noch von bereits gefährdeten Aufträgen.

## v1.9.5 (29.10.2026) — Sammel-Priorität

- **Priorität und Liefertermin für mehrere Aufträge auf einmal:** In der Warteschlange Aufträge markieren, „Auswahl
  bearbeiten", dort Priorität setzen und den Liefertermin setzen oder entfernen. Nur was du änderst, wird geändert
  (eine reine Prioritätsänderung lässt die Termine stehen). Aufträge, die nicht mehr wartend sind, werden übersprungen.
- **Schnittstelle:** Die Sammel-Änderung (`PATCH /queue/bulk`) kennt `priority` und `due_at`; ein ausdrückliches `null` bei
  `due_at` entfernt den Termin, bei `priority` wird es abgelehnt (422), auch beim Einzel-Update.
- **Intern:** Der Sammel-Dialog liegt jetzt in `QueueBulkEditModal.tsx`; `QueuePage.tsx` ist dadurch gut 230 Zeilen kürzer.

## v1.9.4 (28.10.2026) — Auslastung und Fertigzeit

- **Übersicht „Auslastung und Fertigzeit"** über der Warteschlange: je Drucker der laufende Druck mit Restzeit, „frei ab",
  Auslastung der nächsten 24 Stunden und die Aufträge in der Warteschlange; dazu eine Zeile mit der voraussichtlichen
  Fertigzeit aller Aufträge. Die Prognose folgt der Planer-Reihenfolge (Priorität zuerst) und verteilt Aufträge für „irgendein
  Drucker dieses Modells" auf den Drucker, der zuerst frei wird.
- **Fertigzeit je Auftrag:** Jede Zeile der Warteschlange zeigt „Fertig um …".
- **Termin-Warnung mit Warteschlange:** „Termin wird nicht gehalten" rechnet jetzt mit der Prognose (Aufträge davor
  eingerechnet) statt nur mit der Druckzeit ab jetzt. Die Schnittstelle behält ihre einfache Warnung für andere Programme.

## v1.9.3 (28.10.2026) — Mehrere Drucker

- **Auftrags-Priorität in der Warteschlange:** Stufen *Eilig*, *Standard* und *Niedrig* beim Einreihen (und später im
  Bearbeiten-Dialog). Eine höhere Stufe kommt immer zuerst dran, innerhalb einer Stufe gilt die bisherige Reihenfolge
  (oder „kürzeste zuerst", wenn aktiv). Plakette am Auftrag und Filter „Priorität" in der Warteschlange.
- **Liefertermin (optional):** beim Einreihen setzbar; warnt in der Warteschlange mit „Termin überschritten" oder „Termin
  wird nicht gehalten" (selbst bei sofortigem Start zu spät), ändert die Reihenfolge aber nicht.
- **Gleichmäßige Auslastung:** Passen mehrere freie Drucker („irgendein X1C"), bekommt der mit der geringsten
  Betriebszeit (gezählte Laufzeit plus eingetragener Sockel) den Auftrag; der Aufwecker per Steckdose nimmt ebenfalls den
  am wenigsten genutzten.

## v1.9.2 (28.10.2026) — Virtuelle Drucker und Filament-Profile

- **Virtuelle Drucker:** Beim Anlegen lässt sich der Zieldrucker jetzt für jeden Modus wählen (Archiv, Prüfen,
  Warteschlange; bei Proxy bleibt er Pflicht). So gibt es mehrere virtuelle Drucker mit unterschiedlichen Modi für
  denselben Zieldrucker. Ein Hinweis erklärt, dass jeder im Slicer eine eigene IP-Adresse (Bind-IP) braucht.
- **Filament-Profile den Spulen zuordnen** (Filamentverwaltung → „Profile zuordnen"): sucht für Spulen ohne Slicer-Profil
  das passende Profil aus Bambu Cloud, Orca Cloud, lokalen und eingebauten Profilen (nach Marke, Material und Sorte; bei
  Varianten wie „@BBL X1C" gewinnt das Modell eines vorhandenen Druckers). Vorschlagsliste zum Prüfen, „generisch" ist
  nicht vorangehakt, dann gesammelt übernehmen. Die Zuordnung der Profile braucht eine Anmeldung bei der Bambu Cloud, sonst
  gelten nur die eingebauten Standardprofile.

## v1.9.1 (28.10.2026) — Update-Prüfung

- **Update trotz GitHub-Limit:** Meldet GitHub „rate limit reached" (ohne Anmeldung 60 Abfragen pro Stunde und IP), liest
  PrintLab die Versionen jetzt über `git ls-remote --tags`, das nicht gegen dieses Limit zählt. Prüfen und Einspielen
  funktionieren dann weiter; es fehlen nur die Versionshinweise in der Anzeige. Ohne git oder bei Netzfehler bleibt die
  bisherige Meldung mit der Wartezeit.

## v1.9.0 (28.10.2026) — Angebote und Einrichtung

- **Wartungsseite in vier Reiter** (auch mit Handy bedienbar, waagerecht scrollbar): *Status* (Drucker und Wartung),
  *Hardware & Optik* (Wartungsprogramme, Tür/Wechsler, Kamera-Einmessung), *System & Betrieb* (Checkliste, Zustand des
  Geräts, Meldewege, Fernzugriff) und *Einstellungen*. Der Reiter steht in der Adresse (`?tab=system`).
- **Einrichtungsassistent** (Reiter *System & Betrieb*): führt durch die offenen Punkte der Checkliste, Pflicht zuerst, mit
  Erklärung und Knopf zur passenden Stelle; auf dem Status-Reiter weist ein Hinweis darauf, solange Pflichtpunkte offen sind.

- **Zusätzliche Positionen im Angebot** (Versand, Konstruktion, Nachbearbeitung …): Beschreibung, Menge, Einzelpreis, ohne
  Aufschlag auf die Summe; im Rechner, in der Druckansicht, im Angebots-PDF und in der Rechnung.
- **Nachkalkulation:** Druckjobs aus dem Archiv mit einem Angebot verknüpfen (Verlauf → „Nachkalkulation"); zeigt Ist-Kosten
  für Material und Energie gegen den Angebotspreis, Abweichung und Gewinn. Fehlende Archivkosten werden aus Gramm und
  Druckzeit geschätzt (als „geschätzt" markiert); die Arbeitszeit bleibt wie im Angebot.

## v1.8.0 (28.10.2026) — Verbesserungen im Alltag

- **Sicherungen vor Updates in der Oberfläche** (Einstellungen → System): Liste mit Größe und Dateien, „Wiederherstellen" mit
  Rückfrage. Die Wiederherstellung läuft beim nächsten Start, bevor die App die Datenbank öffnet; der Stand davor wird
  ebenfalls gesichert. Nur mit eingeschalteter Anmeldung und mit dem Update-Schutz im Dienst.
- **Meldewege in der Oberfläche** (Wartung → „Meldung bei Ausfall"): Telegram und ntfy eintragen, Testmeldung senden.
  Token und Adressen werden nur geschrieben und nie zurückgegeben; Überwachung und Sicherung nach außen nutzen sie mit.
  Gefährliche ntfy-Adressen (lokal, Link-Local) werden abgelehnt.
- **Kamera einmessen in der Oberfläche** (Wartung): Fotos mit leerem und belegtem Bett hochladen, Messwerte und Vorschlag
  ansehen, Schwellwert übernehmen oder zurücksetzen; die Bilder werden nicht gespeichert.
- **Angebote:** Kundenanschrift (im PDF), einstellbares Nummernformat (`{prefix}`, `{year}`, `{yy}`, `{seq}`, `{seq4}`,
  `{seq5}`) und Firmenlogo (PNG/JPEG, wird als sauberes PNG abgelegt) im Briefkopf.
- **Rechnungen** (Angebote → „Rechnungen"): aus einem Angebot per „Rechnung" erzeugen, eigene lückenlose Nummer
  (`invoice_prefix`/`invoice_format`), Zahlungsziel, Leistungsdatum, PDF (de/en), als bezahlt markieren, wieder öffnen,
  stornieren (Rechnungen werden nie gelöscht), Summen je Währung und Überfälliges. Keine elektronischen Formate
  (XRechnung, ZUGFeRD); Pflichtangaben klärt die Steuerberatung.
- **Inbetriebnahme-Checkliste** (Einstellungen → System): zeigt, was eingerichtet ist (Anmeldung, Drucker, Meldeweg, Sicherung
  nach außen, Update-Schutz, Signatur, SSD, Fernzugriff, HTTPS) und wie man Offenes erledigt; ändert nichts selbst.
- **Intern:** Erweiterungs-API aus `client.ts` in `forkApi.ts` ausgelagert (Dateigrößen-Budget sinkt).
- **Update ohne Absturz-Eindruck:** nach dem Update zeigt die Oberfläche „startet neu" und lädt sich von selbst neu, sobald
  PrintLab wieder antwortet.
- **Übersetzungen der Fehlermeldungen:** ein Test verlangt für jede deutsche Meldung der Erweiterungen eine englische Regel;
  dabei fehlende Regeln ergänzt, dazu die neuen Update-, Meldeweg- und Logo-Meldungen.

## v1.7.0 (28.10.2026) — Betriebssicherheit

- **Anmeldung vorgeschrieben** (`PRINTLAB_REQUIRE_AUTH=1`, vom Pi-Installer gesetzt): bis der Administrator mit Passwort
  angelegt ist, ist die Schnittstelle gesperrt (403, auch Bilder, Kamera und WebSocket); nur `/setup`, der Anmeldestatus
  und die Versionsabfrage bleiben offen, und die Einrichtung lässt sich nicht ohne Passwort abschließen. Die Oberfläche
  leitet auf `/setup` und sperrt die Wahl „ohne Anmeldung".
- **HTTPS über Tailscale** (Fernzugriff-Karte): verschlüsselter Zugang mit echtem Zertifikat, QR-Code nimmt die HTTPS-Adresse.
- **Zustand des Geräts** (Wartung): Temperatur, Unterspannung, Speicherplatz und -art (SD-Karte-Warnung), Arbeitsspeicher,
  Laufzeit, Sicherungen; Schnittstelle `GET /api/v1/system/pi-health`.
- **Sicherung nach außen** (`werkzeuge/sicherung_extern.py`, Tages-Timer): geprüfte Sicherung auf USB/NAS, legt das Ziel nie
  selbst an, meldet Fehler über den Überwachungs-Meldeweg.
- **Update-Schutz härter:** Sicherungen nur für den Besitzer lesbar (700/600), Rückbau spielt die Pakete des alten Stands neu
  ein, systemd-Startzeit dafür verlängert.
- **Abnahme-Check** (`werkzeuge/abnahme.py`, `docs/ABNAHME.md`): prüft auf dem Pi automatisch Dienst, Anmeldung, Dienst-Datei,
  Signatur, Überwachung, Sicherungen, Gerätezustand und Ports; dazu die Checkliste für alles mit Hardware.
- **Release-Automatik:** „Build static frontend" läuft automatisch bei Änderungen an `frontend/` und schreibt eine
  Quell-Prüfsumme; „Release gate" prüft beim Tag Version, Changelog und `static/` und legt erst dann das GitHub-Release an
  (Text aus dem Changelog). `werkzeuge/release_pruefen.py` macht dasselbe lokal.
- **Wartbarkeit:** Größen-Grenze für die riesigen Dateien (Test), eigene Start- und Torprüfungen aus `main.py` in
  `services/fork_startup.py`.
- **Lokale Prüfung:** `werkzeuge/lokal_pruefen.py` führt alles aus, was die CI prüft, und fängt die bekannten
  Windows-Eigenheiten ab.
- **Fehler behoben:** Die Support-Information (`psutil.open_files()`) konnte unter Windows den ganzen Prozess mit einer
  Zugriffsverletzung abstürzen lassen; dort wird jetzt die Handle-Zahl benutzt.
- **Pakete aktualisiert** (Frontend, innerhalb der erlaubten Versionsbereiche) und die letzten 3 Warnungen von `npm audit`
  behoben (vitest); `i18next` nicht mehr exakt festgenagelt.
- **Branding:** interne Kennungen von Bambuddy auf PrintLab umgestellt (Toast-Ereignis, E-Mail-Bild-Kennungen,
  Zertifikatsname, MQTT-Standardpräfix); Dokumente und Diagramm-Skript angepasst. Der Name `bambuddy.db` in alten
  Sicherungen bleibt für das Zurückspielen erhalten.
- **Übersetzungen:** Test, dass jede Sprache alle `{{Platzhalter}}` des englischen Textes behält.
- **Hardware-Befehle:** deutlicher Hinweis in der Karte, dass Änderungsrecht gleich „Programme auf dem Gerät starten" heißt.
- Einmal-Skripte `i18n_hwadmin.py` und `i18n_pricelist.py` entfernt; `TODO.md` neu geschrieben.

## v1.6.3 (28.10.2026) — Signierte Updates

- **Updates nur von signierten Tags** (optional, aber empfohlen): Liegt auf dem Pi die Datei `update_allowed_signers` im
  Datenordner (öffentlicher SSH-Schlüssel), spielt PrintLab nur Tags ein, die mit diesem Schlüssel signiert sind, und
  setzt genau auf den geprüften Tag zurück. Die Schlüssel liegen bewusst auf dem Pi, nicht im Repo und nicht bei GitHub:
  wer das GitHub-Konto übernimmt, kann dort eigene Schlüssel eintragen, aber nicht diese Datei ändern. Ohne Datei bleibt
  alles wie bisher; die Oberfläche zeigt, ob die Prüfung aktiv ist. Anleitung: `docs/UPDATE-SIGNATUR.md`.
- Release-Namen werden vor dem Update geprüft (nie als Option an git); der Installer nimmt den Schlüssel mit
  `PRINTLAB_UPDATE_PUBKEY` entgegen.
- Aus der Gesamtanalyse: Slicer-Dateiname wird auf den reinen Namen reduziert, Rückbau akzeptiert nur Git-Hashes,
  Überwachung öffnet nur http(s), CI-Korrekturen (siehe `docs/ANALYSE-2026-10-28.md`).

## v1.6.2 (28.10.2026) — Slicer von unterwegs (Versuch)

- **Slicer-Zugriff über Tailscale** (Wartung → Fernzugriff, nur nach der Freigabe der Weboberfläche): gibt die Ports des
  virtuellen Druckers (3000, 3002, 990, 8883 und den FTP-Datenbereich 50000–50029) nur im privaten Tailnet frei. In
  Bambu Studio / OrcaSlicer dann „Drucker per IP hinzufügen" mit der Tailscale-Adresse des Pi und dem 8-stelligen
  Zugangscode des virtuellen Druckers. **Noch nicht an echter Hardware erprobt**; ob der Slicer die Verbindung über
  Tailscale annimmt (Zertifikate, Passiv-Modus des FTP), zeigt erst ein Test.

## v1.6.1 (28.10.2026) — QR-Code für den Handy-Zugriff

- **QR-Code in der Fernzugriff-Karte:** Mit dem Handy scannen, um PrintLab über Tailscale zu öffnen (Tailscale auf dem
  Handy mit demselben Konto anmelden, Seite als Lesezeichen oder zum Home-Bildschirm hinzufügen). Die Bambu-Handy-App
  selbst lässt sich nicht mit PrintLab koppeln: Ihr QR-Code und die PIN laufen über die Bambu-Cloud.

## v1.6.0 (28.10.2026) — Sicherheit beim Update, Überwachung, Hardware, Angebote

- **Update mit Sicherung und Rückbau:** Vor jedem Update in PrintLab werden Datenbank und Einstellungsdateien gesichert
  (Ordner `update-backups` im Datenordner, die letzten 3 bleiben; die Kopie der Datenbank wird auf Integrität geprüft,
  sonst bricht das Update ab, bevor etwas verändert wurde). Startet die neue Version nicht stabil an (viermal ohne
  Bestätigung), baut `werkzeuge/update_guard.py` (systemd `ExecStartPre`) automatisch auf den alten Stand zurück und
  spielt die gesicherte Datenbank wieder ein. Unter „Einstellungen → System“ steht dann ein Hinweis. Ältere Installationen
  bekommen den Schutz beim nächsten Update in die systemd-Unit eingetragen (oder durch erneutes Ausführen des Installers).
- **Überwachung von außen** (`werkzeuge/ueberwachung.py`, systemd-Timer jede Minute, vom Installer eingerichtet): prüft,
  ob PrintLab antwortet, startet es bei Ausfall neu und meldet das per Telegram oder ntfy aufs Handy (auch „läuft wieder“
  und wenig Speicherplatz). Meldeweg über `PRINTLAB_ALERT_TELEGRAM_TOKEN`/`_CHAT` oder `PRINTLAB_ALERT_NTFY_URL` in
  `~/.config/printlab.env`.
- **GPIO-Treiber für Tür und Plattenwechsler** (`werkzeuge/gpio_mechanik.py`): Servo-Tür mit Endschaltern, Not-Halt,
  Selbsttest; meldet `DOOR:OPEN/CLOSED/UNKNOWN` für den Befehlsmodus. Kein stiller Simulationsmodus; der eigentliche
  Plattenwechsel bleibt gesperrt, bis die Mechanik vermessen ist.
- **Kamera einmessen** (`werkzeuge/kamera_kalibrieren.py`): aus Beispielbildern mit leerem und belegtem Bett einen
  Schwellwert und die Mindest-Sicherheit für „Platte frei automatisch bestätigen“ ableiten und speichern.
- **Angebote:** Firmendaten (Briefkopf, Bankverbindung, Umsatzsteuer, Gültigkeit), fortlaufende Angebotsnummer
  (`A-2026-0001`, Zähler fällt nie zurück) und **PDF** je gespeichertem Angebot (Deutsch/Englisch); Leistungstext beim
  Speichern.
- **Sicherungen prüfen:** `werkzeuge/backup_pruefen.py` (Windows, Linux, Pi) prüft Datenbanken und Einstellungsdateien.
- **CI repariert:** Format-Prüfung, unbekanntes Wartungsprogramm, Test-Verschmutzung durch neu geladene Konfiguration,
  Abhängigkeits-Warnung (dompurify); Windows-Installer läuft nur noch von Hand, Code-Scanning-Upload ist optional.

## v1.5.1 (28.10.2026) — Update-Funktion für das private Repo

- **Updates aus der Oberfläche** funktionieren jetzt mit dem privaten Repo: Der Token (`PRINTLAB_GITHUB_TOKEN`) wird
  auch für `git fetch` verwendet (als HTTP-Header über die Umgebung, nirgends gespeichert); vorher scheiterte das
  Holen des neuen Stands ohne hinterlegte Zugangsdaten.
- **Automatischer Neustart** nach dem Update, wenn der Dienst ihn erlaubt (`PRINTLAB_AUTO_RESTART=1`, systemd mit
  `Restart=always`); ohne die Variable bleibt es bei „bitte neu starten“.
- **Klarer Hinweis**, wenn das Repo privat ist und kein Token gesetzt ist (statt „keine Releases gefunden“).
- `werkzeuge/pi_neu_installieren.sh` richtet den Dienst dafür ein (`Restart=always`, optional gespeicherter Token).

## v1.5.0 (28.10.2026) — Fernzugriff

- **Fernzugriff über Tailscale** (Seite „Wartung“): Einrichten ohne Root, Anmelde-Link, Freigabe nur im privaten
  Tailnet, Abschalten; nur mit eingeschalteter Anmeldung. Meldungen auf Deutsch und Englisch, Oberfläche in 15 Sprachen.
- **`werkzeuge/pi_neu_installieren.sh`:** alte Versionen auf dem Pi entfernen, Daten sichern und neu aufspielen.

## v1.4.0 (28.10.2026) — Welle 1 der Erweiterungen

- **Erste-Schicht-Gate:** optionale Automatik „Bei Warnung drucken anhalten“ — pausiert den
  Druck einmalig nach der Inspektor-Warnung (Standard aus); Neuer Schalter in der
  Wartungskarte, Schlüssel `pause_on_warning` je Drucker.
- **Eigene Wartungsprogramme:** Ablaufpläne (home/z/xy/pause) frei definiert in
  `data/maintenance_plans.json` — API `GET/PUT /api/v1/printers/maintenance-plans`, Start
  über dieselbe Start-Route wie eingebaute Programme; harte Validierung (P2S-Grenzen
  20–236 mm, Pausen 1–600 s, max. 200 Schritte, Audit-Log). UI-Editor folgt in Welle 2.
- **Windows-Firewallregeln:** `werkzeuge/firewall_regeln.ps1` legt Portfreigaben für Web
  (8000) und PC-Slicer (3001) mit automatischer Subnetz-Ermittlung oder Geräteliste an
  (`-AllowedIps`), gilt nur für Private-/Domänennetzwerke; `-Remove` entfernt sie.
- **Backup-Integritätsprüfung:** `werkzeuge/backup_pruefen.ps1` prüft die neueste
  Sicherung (Datenbank in Temp kopieren, `PRAGMA integrity_check`); die
  Sicherungsroutine ruft die Prüfung nach jedem Backup automatisch auf.
- **Powershell-Skripte als UTF-8 mit BOM** (PowerShell 5.1 liest ohne BOM als ANSI und
  verliert Umlaute — drei Skripte korrigiert).
- **Tests:** Erste-Schicht-Gate (Konfig + Persistenz), eigene Programme (Validierung,
  Plan-Bau, Startpfad); Update-/Integration-Kontexte unverändert grün.

## v1.3.1 (28.10.2026)

- **Update-Prüfung bei privatem Repo:** die Update-Prüfung schickt jetzt einen GitHub-Token mit
  (Umgebungsvariable `PRINTLAB_GITHUB_TOKEN`); ohne Token antwortet GitHub bei einem privaten
  Repo mit 404 („keine Releases“), obwohl Releases existieren. `starte_printlab.bat` nimmt den
  Token automatisch aus der `gh`-Anmeldung; die Aufrufe haben damit auch ein höheres
  Rate-Limit (5000 statt 60 je Stunde). Dokumentiert in `docs/HILFE.md`.
- **Tests under Windows:** der nur POSIX-konforme Test zum externen Slicer-Ablageort
  (`os.geteuid`/chmod) wird auf Windows gesammelt nicht mehr gesammelt (Sammlungsfehler);
  ein über Socket-Flüchtigkeits-Schwankungen hinweg fehlgeschlagener Probe-Test ist in der
  Windows-Skip-Liste seiner Geschwister beigetreten. Beide laufen in der Linux-CI.
- **Gesamtsuite:** Backend 13.584 bestanden (die in Parallellauf verbleibenden Abbruch
  waren Windows-Timing-Flake — alle einzeln bestätigt grün); Frontend 4.176/4.177
  (ein flackender, bei Wiederholung grün).

## v1.3.0 (28.10.2026)

- **Sicherung repariert:** `werkzeuge\\backup_erstellen.ps1` sicherte seit dem Rebrand nur
  noch die alte `bambuddy.db`. Jetzt laufen `printlab.db` (+ Journal-Dateien), alle
  Hardware-/Magazin-Konfigurationen, `audit_log.jsonl`, Preisliste, Angebotsverlauf,
  Prüfungs-Konfigurationen sowie die Geheimnisse `data/.jwt_secret` und
  `data/.mfa_encryption_key` mit.
- **Tür-Status:** der bislang nur konfigurierbare `door_status_command` wird jetzt
  ausgeführt — neuer Endpunkt `POST /printers/{id}/hardware/door/status` und Button
  „Türstatus abfragen“ in der Wartungskarte; das Ergebnis setzt den Türzustand.
- **PC-Slicer-Token im Client:** der Slicer-Client im Backend schickt
  `Authorization: Bearer <PC_SLICER_TOKEN>` mit, wenn die Variable gesetzt ist —
  der Zugriffsschutz des PC-Slicers kann dann per Token statt nur per IP-Liste erfolgen
  (Doku in `docs/INSTALLATION-PI.md` und der Slicer-Hinweistext).
- **Audit-Log:** hängt Einträge jetzt an (O(1)) und kappt alle 250 Zeilen auf die
  letzten 2000; die Datei liegt einheitlich unter `data/` (bzw. DATA_DIR), eine
  bestehende Datei aus dem Projekt-Root wird beim ersten Schreiben mitgenommen.
- **Automatik:** der Tür-Check ist auf „ geschlossen bestätigt oder Abbruch“ vereinfacht;
  wenn die Warteschlangen-Prüfung wegen Datenbankfehlern nicht möglich ist, läuft der
  Wechsel weiterhin (fail-open, unverändert), aber das Ergebnis wird sichtbar
  protokolliert statt stillschweigend.
- **Kamera-Einmessung:** scheitert das Verzerren eines neuen Bildes, während eine
  Einmessung vorliegt, überspringen Bauteil-Wächter, Erste-Schicht-Inspektor und
  Spaghetti-Check die Prüfung, statt ein ungewarptes Bild gegen gewarpte Referenzen
  zu vergleichen (Fehlwarnquelle beseitigt).
- **Sicherheit/Start:** Warnung im Protokoll, wenn die Anmeldung aus ist und das Backend
  nicht nur am Loopback lauscht (Docker/systemd binden standardmäßig an 0.0.0.0).
- **Windows-Aufgabe:** die Anmeldeaufgabe heißt „PrintLab PC Slicer“ und entfernt eine
  alte Aufgabe namens „Bambuddy PC Slicer“ (einmalig, beim Einrichten).
- **CI:** Sicherheits-Aufträge (pip-audit, npm-audit) sind wieder harte Schwelle
  (kein `continue-on-error`); CodeQL scannt auch den Arbeitsbranch.
- **Aufräumen:** Installations-README beschreibt den Windows-Installer aus den Releases
  statt eines nicht vorhandenen Skripts; Postgres-Beispiel im compose warnt vor
  „changeme“; `TODO.md` bereinigt.
- **Oberfläche:** Abbruch der Automatik fragt mit Warnhinweis nach (laufende
  Hardware-Schritte stoppt nur der Not-Halt); die Konfigurations-Hilfe empfiehlt
  Befehle als Liste (ohne Shell). Zwei neue UI-Texte in allen 15 Sprachen.
- **Tests:** neue Backend-Tests für Tür-Status und chronologisches Audit-Log;
  Frontend-Tests für die Tür-Status- und Abbruch-Schaltflächen.

## v1.2.2 (27.10.2026)

- **Meldungen auf Englisch:** Die Erweiterungs-Endpunkte (Hardware, Wartung, Kamera-Prüfungen, Angebote)
  übersetzen ihre Meldungen ins Englische, wenn die Oberfläche nicht auf Deutsch steht; unbekannte Texte bleiben
  deutsch. Die Oberfläche schickt dafür die gewählte Sprache mit.
- **Fehler behoben:** Die Meldung zur gesperrten Befehls-Konfiguration enthielt statt `` ein Klingelzeichen
  (`werkzeugedmin_passwort_setzen.py`); relative Pfade in der Datenbank werden jetzt immer mit `/` gespeichert
  (Windows ↔ Linux/Pi austauschbar).
- **Name:** SpoolBuddy heißt in der Oberfläche jetzt „PrintLab Spool“ (Logo ersetzt).
- **Release-Workflow:** `.github/workflows/release.yml` baut beim Tag ein Image für amd64 und arm64 (ungetestet).
- **Tests:** Auf Windows übersprungene POSIX-Tests stehen in `backend/tests/windows_skips.txt` und laufen in der Linux-CI.

## v1.2.1 (27.10.2026)

- **Sicherheit:** Hardware-Befehle lassen sich nur noch mit eingeschalteter Anmeldung ändern; Befehle
  können als Liste (Programm + Argumente, ohne Shell) angegeben werden.
- **Not-Halt** beendet den laufenden Hardware-Befehl und sperrt danach alles, bis die Sperre aufgehoben wird.
- **Unvollständiger Wechsel** (z. B. Tür schließt nicht) wird erkannt, das Magazin nachgeführt und der
  nächste Wechsel gesperrt, bis die Mechanik als geprüft bestätigt ist.
- **Automatik:** Ergebnisse im Audit-Log (auch nach Neustart sichtbar), Benachrichtigung bei Fehlern und
  Magazin-Warnung, optional „Platte frei“ per Kamera automatisch bestätigen (Standard aus, nur bei sicherem
  Ergebnis), Schalter „Nur wenn ein Auftrag wartet“, „Wechsel abbrechen“.
- **PC-Slicer:** Zugriffsschutz (Loopback, `PC_SLICER_ALLOWED_IPS`, `PC_SLICER_TOKEN`).
- **Angebot:** als PDF drucken.
- **Fehler behoben:** fehlende Importe (`Response`, `Printer`), falsche Übersetzungsschlüssel in der
  Hardware-Karte und im Kalkulator, fehlende Schaltfläche „Einmessung löschen“.
- **Magazin pro Drucker:** Jeder Drucker hat sein eigenes Magazin und seine eigene Hardware-Konfiguration
  (`magazine_<id>.json`, `hardware_<id>.json`); der erste Drucker übernimmt den bisherigen gemeinsamen Stand.
- **Angebotsverlauf:** Angebote pro Kunde speichern, filtern, löschen, Summe je Kunde.
- **Statistik als PDF** drucken (Kennzahlen des gewählten Zeitraums).
- **Umbenennung nach innen:** Datenbank `printlab.db` (wird beim Start automatisch aus `bambuddy.db` umbenannt),
  Umgebungsvariablen `PRINTLAB_*` (die alten `BAMBUDDY_*` gelten weiter), Protokoll `printlab.log`, Sicherungen
  `printlab-backup-*` (ältere werden weiter erkannt), Prometheus-Kennzahlen `printlab_*`, MQTT-Standardpräfix
  `printlab`, HTTP-Header `X-PrintLab-*`, Windows-Installer und Dienst `PrintLab`, Docker-/systemd-Namen.
- **Eigene Hilfe** (`docs/HILFE.md`) statt externem Wiki; Pi-Anleitung (`docs/INSTALLATION-PI.md`).
- **Entfernt:** Spenden-Aufforderungen (Oberfläche und Dienst), Upstream-Veröffentlichungsskripte, Upstream-Changelog.
- **Eigenständig:** Update-Prüfung, Docker-Compose und Installationsskripte zeigen auf das eigene Repo; kein
  Fehlerbericht-Relay, kein Ankündigungs-Feed, keine Spendenhinweise des Upstream; PrintLab-Version getrennt
  vom Upstream-Basisstand; neue Screenshots.

## v1.2.0 (27.10.2026)

- Spaghetti-/Abbruch-Erkennung ab ca. 75 % der Schichten (nur Warnung).
- Bauteil-Wächter pro Auftrag: Regeln „Namensfragment → Schwelle/an/aus“.
- Angebot pro Warteschlangen-Auftrag (Hover) und Preisliste je Material.
- Automatischer Plattenwechsel: „Nur wenn Auftrag wartet“ wird jetzt wirklich gespeichert,
  Abbruch während der Abkühlwartezeit (Not-Halt, neuer Druck, `POST .../auto-plate-change/cancel`),
  Füllstand-Warnung bei wenig frischen Platten oder freien Ablagefächern.
- PC-Slicer: Zugriffsschutz (Loopback immer, andere Rechner nur über `PC_SLICER_ALLOWED_IPS`
  und/oder `PC_SLICER_TOKEN`, sonst 403).
- Tests: Wartungskarte (Frontend) und Zugriffsschutz/Automatik (Backend); 102 Fork-Backend-Tests.

## Enthalten (v1.0.0)

- Wartungsprogramme: Öl verteilen und Gewindestangen schmieren, mit Sicherheitsprüfung
  und Pflichtbestätigung „Platte frei“.
- Tür-Servo und Plattenwechsler/Magazin (Simulation oder konfigurierbare Befehle),
  inklusive Endschalterprüfung und Not-Halt.
- Wartungsdruck: Bewegungs-3MF aus dem neuesten geslicten Archiv, ohne Heizung/Filament.
- MakerWorld + PC-Slicen: FastAPI-Dienst, der Bambu Studio auf dem PC bedient und
  Bambuddys Sidecar-Schnittstelle erfüllt.
- Schicht-Stopp: Pause bei einer Zielschicht.
- Bauteil-Wächter: Kamera-Vergleich zwischen Schicht 2 und der Druckmitte, nur Warnung.
- Barrierefreiheit: WCAG-AA-Kontraste, Zoom wieder erlaubt, Axe ohne Verstöße auf der
  Wartungsseite.
- 56 neue Backend-Tests.

## Start

```powershell
.venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 --loop asyncio
starte_pc_slicer.bat
```

PC-Slicer optional als Aufgabe beim Anmelden: `install_pc_slicer_task.ps1`.

## Lizenz

Bambuddy und dieser Fork stehen unter **AGPL-3.0**. Bei einer Weitergabe muss der Quellcode
mit angeboten werden. Es wird kein Code von Bambu Lab oder aus der Bambu-Handy-App
übernommen.

## Offen

Kamera-Einmessung, Erste-Schicht-Inspektor, Queue-Integration, PC-Slicer-Fortschritt/
Plattenwahl, voller Linux-/CI-Testlauf, Docker-/ARM-Build und Deployment.
