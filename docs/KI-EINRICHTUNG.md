# Lokale KI einrichten (Ollama)

PrintLab bringt kein Modell mit. Es spricht mit einem lokalen Modell-Server, der die
OpenAI-kompatible Schnittstelle anbietet — in der Regel **Ollama** auf demselben Gerät.
Zwei Rollen sind zu unterscheiden:

| Rolle | Modell | Kann Bilder? |
|---|---|---|
| **Assistent** (Fragen zur Werkstatt, Systemprüfung, Slice-Berater) | `lfm3` | nein, nur Text |
| **KI-Fehlererkennung** (Fehlerhilfe) | `lfm3-vl:2b` | **ja** |

> **Wichtig:** `lfm3` ist ein reines Textmodell. Es kann Kamerabilder nicht ansehen. Für die
> Fehlerhilfe braucht es ein Vision-Modell, z. B. `lfm3-vl:2b`.

Beide stammen von Liquid AI (LFM Open License v1.0, kostenlos, auch für den Betrieb in einer kleinen Werkstatt) und sind
für schwache Geräte und strukturierte Antworten gebaut. Sie haben einen Denkmodus; PrintLab schaltet ihn bei jeder Anfrage
ab, sonst denken sie minutenlang und antworten leer.

## 1. Ollama installieren

**Raspberry Pi / Linux:**

```bash
curl -fsSL https://ollama.com/install.sh | sh
sudo systemctl enable --now ollama
```

**Windows:** Installer von https://ollama.com/download herunterladen.

Prüfen:

```bash
ollama --version
curl -s http://127.0.0.1:11434/api/tags
```

## 2. Modelle laden

```bash
# Assistent und Slice-Berater (Text)
ollama pull lfm3

# Fehlererkennung (Bild/Video-Standbild) – das ist das Modell mit Sehen
ollama pull lfm3-vl:2b
```

Oder beides mit Test: `~/printlab/werkzeuge/ki_einrichten.sh`.

**Umstieg von Qwen:** Ein bereits eingerichteter PrintLab behält sein Modell. Nach dem Laden unter Wartung → Assistent das
Modell auf `lfm3` und unter Fehlerhilfe → KI-Fehlererkennung das Bildmodell auf `lfm3-vl:2b` stellen. Ollama zeigt `lfm3`
als `lfm3:latest` an; beide Schreibweisen gelten.

**Auswahl für den Raspberry Pi (Assistent / Text):**

| Modell | Tempo auf dem Pi | Speicher | Eignung |
|---|---|---|---|
| `lfm3` (Standard) | schnell | ~1,2 GB | Gutes Deutsch für die Größe, trifft beim Slice-Berater am besten |
| `qwen2.5:1.5b` | schnell (~10–25 s) | ~1,1 GB | Bisheriger Standard; beim Slice-Berater schneller (siehe unten), im Chat schwaches Deutsch |
| `gemma3:1b` / `llama3.2:1b` | maximal schnell | ~0,8–1,3 GB | Sehr kurze Antwortzeiten für knappe Statusfragen |
| `qwen2.5:3b` | spürbar langsamer | ~2,0 GB | Ausführlicher, braucht auf Pi-CPU aber deutlich länger |
| `qwen3.5:4b` / `qwen3:4b` | sehr träge auf dem Pi | ~2,7 GB | Denkmodelle; für Pi-Chat nicht empfohlen (nur mit `think: false`) |

Alternativen für die Bildprüfung: `qwen2.5vl:3b` (bisheriger Standard, auf dem Pi knapp 3 Minuten je Bild), `llava:7b`,
`moondream`, `qwen3.5:4b`. Auf einem Pi 4/5 ist ein 3B-Vision-Modell die vernünftige Obergrenze; größere Modelle brauchen
deutlich länger pro Bild.

**Vergleich vom 15.12.2026** (Entwicklungs-Laptop, nur Prozessor, Ollama 0.40; am Pi ist alles langsamer, das Verhältnis
bleibt ähnlich):

| | `lfm3` | `qwen2.5:1.5b` | `lfm3-vl:2b` |
|---|---|---|---|
| Slice-Berater, 8 Beispielsätze | 7 richtig, kein falscher Wert | 6–7 richtig, kein falscher Wert | 6 richtig |
| Lesen / Schreiben | 53 / 35 Token/s | 57 / 37 Token/s | – |
| Slice-Berater je Satz | rund 6 s | rund 1,5 s | rund 6 s |
| Chat „PLA löst sich an den Ecken“ | zusammenhängendes Deutsch, fachlich dünn | Wiederholungsschleife, Wortfehler | knapp, fachlich dünn |
| Kamerabild der Fehlerhilfe | – | – | 3 s je Bild (erstes Bild mit Laden 68 s) |

Zum Vergleich: `qwen2.5vl:3b` brauchte auf demselben Laptop 85–150 s je Bild. Auf dem Raspberry Pi 5 brauchte `lfm3-vl:2b` am 16.12.2026
rund 14 s je Bild, das erste Bild mit Laden etwa eine Minute. Warum Qwen beim Slice-Berater schneller ist:
Es kann den gleichbleibenden Anfang der Anweisung zwischenspeichern und liest dann nur den neuen Satz. LFM3 kann das wegen
seines Aufbaus nicht und liest jedes Mal alles (rund 270 Token). Wem der Slice-Berater auf dem Pi zu langsam ist, nimmt für
den Assistenten `qwen2.5:1.5b` und behält `lfm3-vl:2b` für die Bilder.

Prüfen, welche Modelle da sind:

```bash
ollama list
```

## 3. In PrintLab eintragen

**Assistent:** Wartung → Assistent

- Adresse: `http://127.0.0.1:11434` (Standard)
- Modell: `lfm3`
- Assistent einschalten, speichern. Unter der Karte erscheint, ob Server und Modell
  gefunden wurden.

**Fehlererkennung:** Fehlerhilfe → KI-Fehlererkennung (lokal)

- **Bildmodell:** `lfm3-vl:2b` (leer lassen würde das Assistenten-Modell nehmen — das
  kann aber keine Bilder)
- **Mindest-Sicherheit:** 60 % ist ein guter Anfang
- Erkennung einschalten (der Schalter gilt für die automatische Prüfung nach Warnungen)
- Speichern

## 4. Testen

1. Ein Bild eines Drucks hochladen (oder ein gesammeltes Fehlerbild auswählen).
2. **Analysieren** drücken. Das Modell antwortet mit Fehlerbild, Sicherheit und Begründung.
3. Über die Daumen an der Trefferzeile festhalten, ob die Erkennung stimmt. Bei „falsch“ lässt sich
   gleich das richtige Fehlerbild auswählen — daraus entstehen Trefferquote und Verwechslungen.
   Die Karte zeigt beides unter „Qualität“ und schlägt je Fehlerbild eine Schwelle vor, die sich
   mit einem Klick übernehmen lässt.

Ein Software-Screenshot ergibt korrekt „kein Fehlerbild“ — das ist ein guter erster
Funktionstest, ohne dass ein Druck laufen muss.

**Dauer:** Das erste Bild lädt das Modell in den Speicher und kann eine bis mehrere Minuten dauern.
Danach braucht `lfm3-vl:2b` auf dem Laptop wenige Sekunden pro Bild (am Pi noch nicht gemessen); `qwen2.5vl:3b` liegt
bei etwa 1–3 Minuten pro Bild. Der Fortschritt der
Stapelprüfung steht in der Karte; bereits geprüfte Bilder werden übersprungen.

## 5. Automatik

Standardmäßig ist die automatische Prüfung **aus**. Wenn du sie einschaltest, prüft
PrintLab nach AI- und „Platte nicht frei“-Warnungen das Kamerabild im Hintergrund. Die
Erkennung ist ein Hinweis, keine Diagnose — erst mit eigenen Bildern gegenprüfen, dann
einschalten. Die Systemprüfung (Wartung → System) meldet, ob Server und Bildmodell bereit
sind, und nennt die Dauer der letzten Prüfung.

## 6. Laufende Überwachung während des Drucks (lokal)

Damit brauchst du Obico nicht: PrintLab holt im eingestellten Abstand selbst ein
Kamerabild, prüft es mit dem lokalen Bildmodell und handelt erst, wenn **dasselbe
Fehlerbild mehrfach hintereinander** erkannt wurde. Einstellungen in der Fehlerhilfe
unter „Laufende Überwachung (lokal)“:

| Einstellung | Bedeutung |
|---|---|
| Überwachung einschalten | Standard aus |
| Abstand | Minuten zwischen zwei Bildern (mindestens 2) |
| Treffer in Folge | Wie oft dasselbe Fehlerbild bestätigt werden muss (Standard 2) |
| Bilder je Prüfung | Aufnahmen pro Runde (1–3, Standard 2); entschieden wird nach Mehrheit |
| Erst ab Fortschritt | Erste Schichten/Aufheizen auslassen (Standard 5 %) |
| Pause zwischen Meldungen | Ruhezeit nach einer Meldung (Standard 30 Minuten) |
| Aktion | „Nur melden“ oder „Pausieren und melden“ |
| Schwellen je Fehlerbild | Eigene Mindest-Sicherheit je Fehlerbild; leer = allgemeiner Wert |

Damit das Modell nicht bei jeder Runde neu geladen wird, hält PrintLab es bei Ollama
30 Minuten im Speicher (`keep_alive`). Der erste Aufruf nach einem Neustart dauert
trotzdem länger.

Ablauf bei einem Treffer: Bild wird in der Fehlerbild-Sammlung abgelegt, ein Treffer für
die Fehlerhilfe festgehalten (zählt in „N× erkannt“), eine Meldung über die Kanäle
geschickt und bei „Pausieren“ der Druck angehalten. „Jetzt prüfen“ macht eine Runde
sofort — das dauert je nach Gerät ein bis drei Minuten pro Drucker.

Grenzen: Das lokale Modell ist deutlich langsamer als Obicos ML-API; deshalb ist der
Abstand großzügig und die Bestätigung über mehrere Bilder Pflicht. Es startet nie einen
Druck und bricht keinen ab. Obico bleibt als separate, schnellere Option erhalten.

## 7. Alle Prüfungen an einem Ort

Unter **Einstellungen → Fehlererkennung** zeigt die Karte „KI & Kameraprüfungen“ alle Erkennungen mit ihrem Schalter:
Assistent, KI-Fehlererkennung, KI-Überwachung, Platten-Erkennung, Erste-Schicht-Prüfung und Bauteil-Wächter. Obico und die
Erkennung des Druckers selbst werden dort nur angezeigt. Feineinstellungen bleiben an der verlinkten Stelle.

Die frühere Leerbett-Prüfung und die Spaghetti-Prüfung gibt es nicht mehr: Die Platte beim Start prüft die
Platten-Erkennung, den laufenden Druck die KI-Überwachung und die Erkennung des Druckers.

Gemessen am Pi 5 mit einem P2S (Bambu-Platte mit Muster, kein Druck):

| Prüfung | Ergebnis | Folge |
|---|---|---|
| Bildmodell | Ein neues Bild knapp 3 Minuten, der Kaltstart über 3 Minuten | Eine Runde mit 2 Bildern dauert rund 6 Minuten, danach folgt erst der eingestellte Abstand. Dauerlast ist nur mit einem passenden Netzteil sinnvoll |
| Erste-Schicht-Prüfung | Die leere Platte gilt als unauffällig | Sie warnt nur bei einem zu dunklen oder strukturlosen Bild, nicht bei fehlendem Material |
| Bauteil-Wächter | Rund 6 Unterschied bei unveränderter Szene, die Schwelle steht auf 1 | Er warnt mit der Vorgabe kaum |

## Fehlersuche

| Meldung | Ursache / Abhilfe |
|---|---|
| „Kein Modell-Server … erreichbar“ | Ollama läuft nicht: `sudo systemctl start ollama`, Adresse prüfen |
| „Bildmodell … fehlt“ | `ollama pull <modell>`; Name exakt wie in `ollama list` |
| „nur intern gedacht und keine Antwort“ | Denkmodell ohne Bildantwort — ein Vision-Modell wie `lfm3-vl:2b` nehmen |
| Antwort dauert sehr lange | Modell zu groß für das Gerät; kleineres Vision-Modell laden |
| Abbruch nach Minuten | Zeitgrenze des Assistenten erhöhen (Wartung → Assistent) |

## Datenschutz

Die Bilder verlassen das Gerät nicht: Ollama läuft lokal, PrintLab schickt das Bild nur an
den eingestellten Modell-Server. Treffer und Rückmeldungen liegen in
`data/ai_error_findings.jsonl` bzw. `data/ai_error_feedback.jsonl`; die Rohbilder in
`data/failure_images/` (90 Tage, höchstens 500).
