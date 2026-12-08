# Schichtanalyse: Normalprofil aus gelungenen Drucken

Stand: 2026-12-08 · Ansatz A, vom User gewählt

## Warum

Am 08.12. hat die Schichtanalyse den Druck „Backzutaten_Organizer“ achtmal pausiert (Schicht 4 bis 18),
obwohl er fehlerfrei lief. Der Prüfrahmen lag auf der strukturierten PEI-Platte; deren Körnchen haben Kanten
in alle Richtungen (Entropie 0,99), der Score stieg mit sinkendem Bett von 0,77 auf 0,95. Ein fester
Schwellwert kann das nicht von Filament-Salat trennen. Der User will, dass PrintLab aus seinen eigenen Daten
lernt, wie „normal“ an seinem Drucker aussieht, und nur bei echten Abweichungen pausiert.

## Ziele

- Jeder erfolgreich beendete Druck liefert automatisch Normalbeispiele, ohne dass der User Bilder bewerten muss.
- Pausiert wird nur, wenn ein Bild deutlich schlechter ist als das, was an diesem Drucker bei vergleichbarem
  Druckfortschritt bisher normal war.
- Ohne ausreichendes Profil (Lernphase) wird nur gemeldet, nie pausiert.
- Der User kann einen Alarm mit einem Klick als Fehlalarm markieren; der Wert zählt dann sofort als normal.

## Nicht-Ziele

- Kein neuronales Netz, kein ONNX-Training (zu wenige Bilder, keine echten Fehldrucke als Beispiele).
- Kein neuer Prüfrahmen über der Platte; das kommt mit der Plattenerkennung (Branch `feat/plate-bed-detection`).
- Keine Trennung nach Plattentyp (siehe Risiken).
- Die Qwen-KI-Überwachung bleibt unverändert.

## Anti-Ziele

- Das Profil darf nie so weit lernen, dass offensichtlicher Salat als normal gilt: Bilder aus abgebrochenen oder
  fehlgeschlagenen Drucken fließen nie ein.
- Keine Pause mehr allein wegen eines festen Schwellwerts.

## Ansätze (betrachtet)

| | Idee | Abwägung | Entscheidung |
|---|---|---|---|
| A | Normalprofil aus gelungenen Drucken + Fehlalarm-Button | lernt aus echten Daten ohne Bewertungsaufwand; braucht 1-2 Drucke Anlauf | **gewählt** |
| B | Ausgangswert der ersten Schichten im laufenden Druck | keine Daten nötig; hätte das langsame Ansteigen am 08.12. nicht verhindert | verworfen |
| C | Qwen-KI als Zweitmeinung vor jeder Pause | vorhandene Technik; 3-4 min je Bild, Qwen 3B urteilt unsicher | verworfen, evtl. später als Zusatz |

## Funktionsweise

**Messwerte je Prüfbild** (liefert `spaghetti_detector` schon): `chaos_score`, `orientation_entropy`,
`edge_density`. Dazu der Druckfortschritt in Prozent (0-100), weil sich das Bild mit der Betthöhe ändert.

**Sammeln:** Jede Prüfung eines laufenden Drucks legt ihre Messwerte als „vorläufig“ zum Druck (Schlüssel wie
heute: `task_name` je Drucker) ab.

**Übernehmen:** Meldet der Drucker das Druckende mit Status `completed`, werden die vorläufigen Werte dieses
Drucks ins Normalprofil übernommen. Bei `failed`, `cancelled` oder einem neuen Druck ohne Abschluss werden sie
verworfen.

**Profil:** Je Drucker höchstens 400 Normalwerte (älteste fallen raus), persistent in
`data/layer_inspection_profile.json` (atomar schreiben wie `layer_inspection.json`).

**Entscheidung** für ein neues Bild bei Fortschritt p:
1. Vergleichswerte = Normalwerte mit Fortschritt im Fenster p ± 10 %. Sind es weniger als 8, alle Normalwerte.
2. Grenze = 98. Perzentil der `chaos_score`-Vergleichswerte + 0,05 Abstand, mindestens der eingestellte
   Empfindlichkeits-Schwellwert.
3. Fehldruck-Verdacht nur, wenn `chaos_score` über der Grenze liegt und die bestehende Kantendichte-Untergrenze
   (`MIN_FAILURE_EDGE_DENSITY`) erfüllt ist.

**Lernphase:** Solange das Profil weniger als 2 gelungene Drucke oder weniger als 20 Werte hat, wird ein
Verdacht nur gemeldet (Verlauf + Benachrichtigung), `auto_pause` greift nicht. Der Verlauf zeigt dann
„Lernphase“ statt „paused“.

**Fehlalarm-Button:** In der Verlaufstabelle bei Einträgen mit Warnung/Alarm/Pause. Klick übernimmt den Wert
sofort ins Profil, setzt den Zähler zurück und markiert den Eintrag. Damit der Button nach einem Neustart
funktioniert, bekommt jeder Verlaufseintrag eine ID; der Verlauf selbst bleibt im Speicher wie heute.

**Oberfläche** (Karte „KI-Schichtanalyse“, Wartung → Hardware & Optik):
- Zeile „Normalprofil: 132 Werte aus 3 Drucken · aktiv“ bzw. „Lernphase (1 von 2 Drucken)“.
- Button „Profil zurücksetzen“ (mit Rückfrage), z. B. nach Plattenwechsel.
- Fehlalarm-Button in der Tabelle. Texte in allen 15 Sprachen.

**API:** `GET /printers/{id}/layer-inspection` liefert zusätzlich `profile` (Anzahl Werte, Drucke, Lernphase ja/nein).
Neu: `POST …/layer-inspection/history/{entry_id}/false-positive`, `DELETE …/layer-inspection/profile`.
Beide mit derselben Berechtigung wie das Speichern der Einstellungen.

## Risiken

- **Plattenwechsel:** Ein Profil von der strukturierten Platte erlaubt mehr Chaos; auf einer glatten Platte
  würde echter Salat später erkannt. Abhilfe: „Profil zurücksetzen“. Trennung nach Plattentyp später möglich.
- **Kameraposition geändert:** dasselbe, zurücksetzen.
- **Ein unbemerkt schlechter Druck endet als `completed`:** seine Werte machen das Profil toleranter. Das
  98. Perzentil statt Maximum dämpft Einzelausreißer.

## Festgelegt von Claude (bitte prüfen)

- Fortschrittsfenster ± 10 %, 98. Perzentil, Abstand 0,05, Profilgröße 400, Lernphase 2 Drucke / 20 Werte.
- Nur `chaos_score` wird gegen das Profil geprüft; Entropie und Kantendichte bleiben Zusatzbedingungen wie heute.
- Der heute laufende Druck fließt nicht ein: Er endet, bevor die Änderung auf dem Pi ist.

## Rahmen

- Entwicklung nur lokal am PC, Tests mit pytest, ruff sauber; Pi erst nach Freigabe des Users.
- Kein Commit ohne Zustimmung.
