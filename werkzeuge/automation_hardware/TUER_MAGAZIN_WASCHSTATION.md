# PrintLab – Konstruktions- & Maßplan für Bambu Lab P2S (Baugruppen 1 bis 4 · Schrank-Teleskop)
> Abschnitt 4 bis 10: Wechselzyklus, Einzelteile, Elektrik, Antriebe, Fahrzeiten, Strom, Druckfreigabe & Aufbau. Die Tabellen erzeugen `bauteile.py --tabelle`, `sync_viewer.py --report --teleskop` und (SCARA-Option) `sync_viewer.py --plan`.

> [!IMPORTANT]
> **Ablauf: Die fertigen Teile bleiben auf der Platte.** Der Wechsler zieht die Platte samt Teilen auf seine Gabel und stellt sie
> ins Plattenregal; die Teile werden dort von Hand entnommen. Es wird nichts abgeschoben, deshalb gibt es
> **keinen Abschubkeil und keine Rutsche mit Schale**: Der Bauplan hat **4 Baugruppen**.
> **Stand 22.11.2026:** Baugruppe 3 ist das **Schrank-Teleskop** (Maßmodell `plate_changer_telescope.py`, Treiber `TelescopicCabinetDriver`,
> Standard `kinematics: "telescopic"`). Der SCARA-Arm bleibt als Software-Option; seine 11 Druckteile (3a–3k) sind entfallen. Die
> Teleskop-Druckteile werden noch gegen das Maßmodell neu konstruiert.

## Punkt-für-Punkt-Auslegung für den Bambu Lab P2S (`392 × 406 × 478 mm`): Türöffner (links über 5"-Touchscreen), Schrank rechts (Plattenregal, Schrank-Teleskop, Waschstation)

> [!IMPORTANT]
> **Spezifische Anpassungen für den Bambu Lab P2S (Stand Schrank-Teleskop – 4 Baugruppen):**
> * **Drucker-Außenmaße Bambu Lab P2S:** **$392\text{ mm}$ (Breite $X$) $\times 406\text{ mm}$ (Tiefe $Y$) $\times 478\text{ mm}$ (Höhe $Z$)** bei **$256 \times 256 \times 256\text{ mm}$** Bauraum ($257 \times 257\text{ mm}$ Federstahlplatten).
> * **Ursprung $(0, 0, 0)$:** Bodenmitte des Bambu Lab P2S ($X \in [-196{,}0, +196{,}0]\text{ mm}$, $Y \in [-203{,}0, +203{,}0]\text{ mm}$, $Z \in [0, 478{,}0]\text{ mm}$).
> * **Baugruppe 1 (P2S Glastür & Servo-Brücke links):** Scharnier links bei $X = -176{,}5\text{ mm}, Y = +205{,}0\text{ mm}$ (Türbreite $353\text{ mm}$). Der Servohalter auf $Z = 478\text{ mm}$ schließt bündig mit der Front ab, der Servo steht darauf und nur das Horn schwenkt über die Kante: Nichts hängt vor dem **5-Zoll-Touchscreen** des P2S ($Z = 444\dots 475\text{ mm}$).
> * **Baugruppen 2 & 4 (Schrank rechts, Plattenmitte $X = +391{,}25\text{ mm}$; die Druckteile stehen noch an der alten Turmmitte $X = +360$):**
>   * **Oben ($Z = 153\dots 320\text{ mm}$):** 4-Fach-Plattenregal (`Baugruppe 2`) mit **Fach 2 exakt auf P2S-Bettübergabehöhe ($Z = 220\text{ mm}$)**.
>   * **Unten ($Z = 0\dots 93\text{ mm}$):** Integrierte IPA-Waschstation (`Baugruppe 4`) auf 51-mm-Sockel direkt unter dem Plattenregal.
> * **Baugruppe 3 (Schrank-Teleskop):** Schrank $X = 207\dots 575{,}5\text{ mm}$, $Y = -186\dots +203\text{ mm}$, bündig mit der Druckerfront. Zwei Y-Teleskope neben den vorderen Pfosten, darauf ein Querauszug mit flachem Gabelwagen; ein Z-Hub mit zwei Tr8×2-Spindeln an einem Motor. Geparkt steht die Gabel im Parkfach über dem Trennboden, nichts ragt vor den Schrank.

---

## 1. P2S-Koordinatensystem & Maßvergleich (SCARA-Option vs. Schrank-Teleskop am P2S)

```mermaid
flowchart LR
    subgraph LINKS["Linke Seite (X = -326 .. -176,5 mm)"]
        D["Baugruppe 1: P2S Glastür + Servo-Brücke\nScharnier X = -176,5, Y = +205,0\nÜberbrückt P2S 5-Zoll-Touchscreen (115° Öffnung)"]
    end
    subgraph MITTE["Drucker-Zentrum (X = -196 .. +196 mm)"]
        P["Bambu Lab P2S\n392 × 406 × 478 mm (Bauraum 256³ mm)"]
    end
    subgraph RECHTS["Rechte Seite: Schrank (X = +207 .. +575,5 mm)"]
        M["Baugruppe 2: Plattenregal (OBEN)\nZ = 153 .. 320 mm (4 Fächer: 185/220/255/290 mm)"]
        S["Baugruppe 3: Schrank-Teleskop\n2× Y-Teleskop + Querauszug + Z-Hub\nParkfach Z = 126 .. 180,5 mm"]
        W["Baugruppe 4: IPA-Waschstation (UNTEN)\nSockel 51 mm, Walzen Z = 95 mm"]
        M --- S --- W
    end
    P <-->|"Gabel fährt vor der Druckerfront quer (Y-Weg 371 mm)"| S
```

| Systemgröße | SCARA-Arm (Option, Teile entfallen) | **Neu: Schrank-Teleskop** | Technische Begründung |
| :--- | :--- | :--- | :--- |
| **Drucker-Außenkorpus $(B \times T \times H)$** | $392 \times 406 \times 478\text{ mm}$ | **$392 \times 406 \times 478\text{ mm}$** | P2S Herstellerangabe |
| **Glastür-Scharnier (links) & Breite** | $(-176{,}5, +205{,}0)$, $353\text{ mm}$ | **$(-176{,}5, +205{,}0)$, $353\text{ mm}$** | Max. Tür-Ausladung bei $90^\circ$: $Y_{\max} = \mathbf{558{,}0\text{ mm}}$, max. $X = \mathbf{176{,}5\text{ mm}}$ |
| **Wechsler-Aufstellung** | Seitenschiene $X = +230$, $Y_{\text{Home}} = 400 \leftrightarrow Y_{\text{Work}} = 605$, Wagen bis $Y = 710$ | **Im Schrank, keine Tischschiene; ausgefahren bis $Y = 579$** | Geparkt steht nichts vor dem Schrank; vor dem Drucker nur während des Wechsels |
| **Plattentransport & Durchhang** | 300-mm-Gabel + Hakenschlitten | **300-mm-Gabel auf flachem Gabelwagen (39 mm hoch)** | Platte liegt vollflächig auf; Durchhang der Gabelspitze $1{,}2\text{ mm}$ |
| **Regal-/Schrankmitte $X_{\text{Mag}}$** | $X = +360{,}0\text{ mm}$ (Turm $X = 207\dots 513$) | **$X = +391{,}25\text{ mm}$ (Schrank $X = 207\dots 575{,}5$)** | Y-Teleskope laufen neben den Frontpfosten; die Druckteile von Regal und Wäsche stehen noch an der alten Mitte |
| **4 Regalfach-Höhen `SLOT_Z`** | $185 / 220 / 255 / 290\text{ mm}$ | **$185 / 220 / 255 / 290\text{ mm}$** | Fach 2 exakt auf P2S-Bettübergabehöhe $Z_{\text{Swap}} = 220{,}0\text{ mm}$ |

---

## 2. Punkt-für-Punkt-Planung der 4 Baugruppen für den Bambu Lab P2S

### Baugruppe 1: P2S Automatischer Türöffner (Scharnier links, über 5"-Touchscreen)
* **Einbauposition am P2S:** Oben links auf dem P2S-Rahmenprofil direkt über der linken Tür-Drehachse ($X = -186\dots -132\text{ mm}$, $Y = +170\dots +212\text{ mm}$, $Z = 478\dots 504\text{ mm}$).
* **Besonderheit beim Bambu Lab P2S (5-Zoll-Touchscreen):**
  * Der P2S besitzt oben links in der Frontblende ($X = -188\dots -92\text{ mm}, Z = 444\dots 475\text{ mm}$) das vorstehende **5-Zoll-Touchdisplay**.
  * Deshalb steht der Servo **auf** der Druckeroberseite, der Halter schließt bündig mit der Front ab. Nur das Servohorn schwenkt über die Kante, die Schubstange läuft schräg davor zur Glastür-Oberkante ($Z = 442\text{ mm}$).
* **Einzelteile & exakte Maße** (Druckdateien in `models_stl/bauteile/`):
  1. **P2S Servo-Halterblock (`tuer_servohalter.stl`, 1a):** $54 \times 42 \times 22\text{ mm}$ (**ASA**), mit 3M VHB auf der Druckeroberseite, Vorderkante bündig mit der Front; Tasche $23{,}2 \times 12{,}6\text{ mm}$ für **MG90S** (Laschenhöhe $16\text{ mm}$ angenommen, vor Druck am Servo messen).
  2. **Servohorn (Antriebshebel):** Wirksame Hebellänge $L_1 = 28{,}0\text{ mm}$ (Aluminium-Servoarm 25T auf MG90S-Abtriebswelle).
  3. **P2S Kniehebel-Schubstange (`tuer_schubstange.stl`, 1b):** Stichmaß **$L_2 = 90{,}0\text{ mm}$** (Gesamtlänge 102 mm, M3-Kugelgelenke).
  4. **Tür-Klemmclip (`tuer_klemmclip.stl`, 1c):** **$75{,}0\text{ mm}$** vom linken P2S-Scharnier entlang der Türoberkante ($Z = 442\text{ mm}$); nur außen und auf der Glaskante (4-mm-Glas angenommen, messen).
  5. **Endschalter „Tür offen“** (`tuer_endschalterhalter.stl`, 1d) am Scharnier; „Tür zu“ meldet der Türsensor des P2S.

---

### Baugruppe 2: Plattenregal (4-Fach-Magazin im Kompakt-Turm oben)
* **Einbauposition:** Rechts neben dem Bambu Lab P2S im Obergeschoss des Kompakt-Turms ($X = +207\dots +513\text{ mm}$, Plattenmitte **$X = +360\text{ mm}$**, $Y = -145\dots +145\text{ mm}$, $Z = 153\dots 320\text{ mm}$).
* **Tragrahmen (Kompakt-Turm-Grundgestell für Baugruppe 2 + 4):**
  * **4× Vertikal-Steher:** Aluminiumprofil **2020 I-Typ Nut 5**, Länge jeweils **$320{,}0\text{ mm}$**, Außenkanten $X = 207$ und $513$, $Y = -145$ und $+145$.
  * **Zwischenboden (Dampfsperre über der Waschstation):** $306 \times 290 \times 8\text{ mm}$ PP-Platte auf Höhe $Z = 153\dots 161\text{ mm}$.
  * **Deckelplatte:** $306 \times 290 \times 8\text{ mm}$ (PP, Siebdruck- oder Alu-Platte) auf Höhe $Z = 312\dots 320\text{ mm}$.
* **Fächer-Geometrie:** 4 gedruckte **Fachkämme** (`fachkamm_vorne_rechts.stl`, `fachkamm_vorne_links.stl`, `fachkamm_hinten_rechts.stl`, `fachkamm_hinten_links.stl`; 2a/2b), je mit 2× M5 Senkkopf an der Innenseite eines Stehers.
  * **Lichte Innenbreite:** $266{,}0\text{ mm}$ zwischen den Stehern, Führungsflächen der Kämme auf $259\text{ mm}$, Auflageleisten 6 mm unter der Plattenkante, $45^\circ$-Einlaufschräge vorne, für die $257 \times 257 \times 0{,}5\text{ mm}$ Bambu-Federstahlplatten.
  * **Exakte P2S Slot-Höhen (Plattenoberkante $Z$):** Fach 1: **$185{,}0\text{ mm}$**, Fach 2: **$220{,}0\text{ mm}$** ($= Z_{\text{Swap}}$), Fach 3: **$255{,}0\text{ mm}$**, Fach 4: **$290{,}0\text{ mm}$**.
  * **Belegungssensorik:** 4× optische Gabellichtschranke **TCST2103** im hinteren rechten Kamm ($Y \approx -129\text{ mm}$), je 2× M3.

---

### Baugruppe 3: Schrank-Teleskop (`plate_changer_telescope.py`, Treiber `TelescopicCabinetDriver`)
* **Einbauposition:** Im Schrank rechts neben dem P2S, $X = 207\dots 578{,}7\text{ mm}$ ($371{,}7\text{ mm}$ breit statt $306$), $Y = -186\dots +203\text{ mm}$ ($389\text{ mm}$ tief), mit Dachfach etwa $402\text{ mm}$ hoch. Die Front ist bündig mit der Druckerfront, die Rückseite liegt $17\text{ mm}$ vor der Druckerrückseite: Der Drucker kann an der Wand bleiben. Seitlich $11\text{ mm}$ Luft zum Drucker, $30{,}6\text{ mm}$ zum Türbogen. Plattenmitte $X = 391{,}25\text{ mm}$, $Y = 58\text{ mm}$.
* **Aufteilung in X (je Seite, rechts gespiegelt):** Pfosten 2020 mit Z-Wagen dahinter | Y-Teleskop | 2 mm | Fachkamm 4 mm | Plattenführung. Das Y-Teleskop besteht aus drei Alu-Flachstäben nebeneinander (Stufe 0: 6 mm, Stufen 1 und 2: je 4 mm, alle 46 mm hoch), dazwischen je ein MGN9H seitlich (10 mm Spalt): links $X = 222\dots 256$, rechts $526{,}5\dots 560{,}5$. Stufe 0 sitzt am Hubwerk hinter dem Pfosten und endet bei $Y = 121$, vor ihr stehen Sechskantwelle, Z-Spindel und Z-Wagen. Stufen 1 und 2 fahren innen am Pfosten vorbei. Der rechte Pfosten steht $3{,}2\text{ mm}$ weiter außen, damit der X-Motor beim Ausfahren daran vorbeikommt.
* **Aufbau & Kinematik:**
  1. **Y-Teleskope (2×, je 3 Stufen nebeneinander auf MGN9H):** fahren Gabel und Querauszug nach vorn; Hub $376\text{ mm}$, Stufe 1 fährt die Hälfte. Stufe 1 läuft mit zwei Wagen auf der Schiene von Stufe 0 (Abstand $55\text{ mm}$), Stufe 2 mit einem Wagen vorne an Stufe 1. Die Stufen laufen $22\dots 68\text{ mm}$ unter der Zinkenoberkante, damit der Gabelwagen auf dem Weg zum Bett über das linke Teleskop hinwegfährt. Höhenbänder in den Spalten: oben die Zahnstange (GT2-Riemen auf Stufe 1), Mitte die MGN9H-Wagen, unten die 1:2-Riemen.
  2. **Y-Antrieb:** ein NEMA17 im Dachfach treibt über einen Riemen ($3:1$) beide senkrechten Sechskantwellen SW 8; so laufen beide Seiten zwangsweise gleich. Auf jeder Welle gleitet ein Ritzel (GT2, 44 Zähne) an der Hubwange mit und greift in die Zahnstange von Stufe 1. Zwei 1:2-Riemen über Umlenkrollen (20 Zähne, an Alu-Endwinkeln) an den Enden von Stufe 1, festgeklemmt an Stufe 0 und Stufe 2, nehmen Stufe 2 doppelt so weit mit.
  3. **Querauszug (2 Stufen):** eingefahren $270{,}5\text{ mm}$ zwischen den Y-Teleskopen, Hub $391{,}25\text{ mm}$ bis Bettmitte, voll ausgefahren $74{,}9\text{ mm}$ Überdeckung. Antrieb: NEMA11 (28HS51) hinten auf dem rechten Brückenende über dem rechten Teleskop, Riemen unter dem Querauszug.
  4. **Z-Hub:** MGN12H $300\text{ mm}$ an der Rückseite der vorderen Pfosten ($Z = 20\dots 320$), zwei Tr8×2-Spindeln (bei $X = 217$ / $565{,}5$, $Y = 156$) über einen Riemen im Dachfach an einem NEMA17. Der linke Z-Wagen sitzt $12{,}2\text{ mm}$ höher als der rechte, weil unter ihm der 1:2-Riemen und die vordere Umlenkrolle vorbeilaufen. Kippmoment am Wagen $7{,}4\text{ N}\cdot\text{m}$ (zulässig $20\text{ N}\cdot\text{m}$ angenommen).
  4. **Flacher Gabelwagen:** 300-mm-Alu-Gabel ($2\times 20 \times 5$) mit Hakenschlitten und Magnet; der Haken-Servo liegt flach neben der Gabel, alles zusammen $39\text{ mm}$ hoch. Durchhang der Gabelspitze $1{,}3\text{ mm}$.
  5. **Parken:** Parkfach $Z = 126\dots 180{,}5$ über dem Trennboden ($Z = 120\dots 126$), Parkhöhe $Z = 151{,}5$. Gabel, Wagen, Querauszug und Brücke sind $364\text{ mm}$ lang und passen in den Schrank; nichts steht vorn heraus.
* **Fahrwege (Y-Weg ab Parkstellung) und Sperren im Treiber:** Bett greifen $295{,}5\text{ mm}$, Fach greifen $353{,}5\text{ mm}$, Z-Fahrt erst ab $369\text{ mm}$, Querfahrt erst ab $371\text{ mm}$ (Platte und Gabel ganz vor Drucker und Schrank), höchstens $376\text{ mm}$. Weniger als $338{,}5\text{ mm}$ nur im Parkfach oder am Bett. Fährt die Platte links von $X = 320$, muss die Tür offen sein.
* **Druckteile (Tabelle A, 3a–3g):** Hubwange links/rechts (klemmt Stufe 0, trägt den Z-Wagen über eine 6-mm-Wagenplatte, die Tr8-Flanschmutter darunter und führt das Ritzel zwischen Gabel und Deckplatte), Ritzel GT2 44 Z mit Sechskantbohrung, Lagerköpfe im Dach (je ein 608ZZ für Spindel und Sechskantwelle in zwei Höhen), Motorhalter NEMA11 hinten an der Brücke, Brückenwinkel Stufe 2 → Brücke. Unten laufen Spindel und Sechskantwelle in Bundbuchsen Ø8 im Bodenprofil; die Enden der Sechskantwelle sind auf Ø8 abgedreht. Die Enden von Stufe 1 tragen je einen Alu-Endwinkel (Tabelle A1) mit einer gekauften Umlenkrolle GT2 20 Z mittig unter der Stufe; die 1:2-Riemen sitzen in den Klemmen 3h an Stufe 0 ($Y = 62$ und $76$) und an Stufe 2 ($Y = -126$ und $-35$, geparkt). Die Schiene auf Stufe 2 reicht nur von $Y = -27$ bis vorne. Der Trennboden muss vorne vor $Y = 181$ enden, dort fahren die Brückenwinkel durch.
* **SCARA-Option:** `kinematics: "scara"` schaltet auf den Arm (`plate_changer_arm.py`, `ScaraHardwareDriver`); seine Druckteile sind entfallen.

---

### Baugruppe 4: IPA-Platten-Waschstation (im Schrank unten)
* **Einbauposition:** Im Untergeschoss direkt unter dem Plattenregal, $Y = -81\dots +81\text{ mm}$ um die Plattenmitte, auf 51-mm-Sockel. Die Druckteile stehen noch an der alten Turmmitte **$X = +360\text{ mm}$** ($X = 230\dots 490$); im Schrank rückt die Wanne auf die Plattenmitte $X = 391{,}25$ ($X = 261{,}25\dots 521{,}25$).
* **Einzelteile & exakte Maße:**
  1. **Chemikalienbeständige Waschwanne (PETG, 5 Wände), zwei Hälften (`waschwanne_links.stl` / `waschwanne_rechts.stl`, 4a/4b):** $260 \times 162 \times 42\text{ mm}$ (6 mm schmaler als im Turm, damit $5{,}2\text{ mm}$ Luft zu den Y-Teleskopen bleiben) auf sechs gedruckten Sockeln (`wannensockel_ecke.stl` / `wannensockel_fuge.stl`, 4g/4h, $51\text{ mm}$ hoch $\Rightarrow$ Walzenoberkante $Z = 95{,}0\text{ mm}$). Fuge bei $X = 360$ mit neutralem Silikon und 2× M4; Ablauf Ø 5 mit Schlauchtülle Ø 8 hinten unten an der Rückwand.
  2. **2× Gegenläufige Mikrofaser-Schrubbwalzen:** $Y = \pm 45{,}0\text{ mm}$, Ø 24 × 215 mm auf Ø 8 × 256 mm Edelstahlwellen in 4× Kugellagern **608ZZ**, angetrieben von **einem 12V N20-Getriebemotor** hinter der Wanne (Relais BCM 19).
  3. **Antrieb hinter der Wanne (Stand 23.11.2026):** Neben der Wanne darf nichts sitzen, weil die Y-Teleskope mit dem Hub von $Z = 26$ bis $267\text{ mm}$ über die ganze Schranktiefe fahren. Der N20 sitzt deshalb im Halter `n20_halter.stl` (4c) am Lagerbock der Rückwand und treibt über die Kupplung `antriebskupplung.stl` (4d) eine **Querwelle Ø 5 × 180 mm** in 2× **625ZZ**. Auf ihr sitzen zwei **gekreuzte Schrägradpaare 1:1** ($45^\circ$, Modul 1, 10 Zähne, Achsabstand $14{,}1\text{ mm}$): `walzenrad_rechts/links.stl` (4i/4j) auf den Walzenwellen, `wellenrad_rechts/links.stl` (4k/4l) auf der Querwelle. Das rechtssteigende Paar treibt die hintere, das linkssteigende die vordere Walze, deshalb drehen sie gegenläufig mit $150\text{ U/min}$. Die Räder laufen in einer **trockenen Getriebekammer** am rechten Ende (Stirnwand 9 | Kammer 19 | Trennwand 5 mm); 2× **Wellendichtring 8 × 14 × 4** (FKM) in der Trennwand halten das IPA im Bad. Die Walzenwellen werden von rechts durch 608ZZ, Walzenrad und Dichtring geschoben.
  4. **Preis der Kammer:** Die Walzen sind nur $215\text{ mm}$ lang. Ungewaschen bleiben links $9{,}5\text{ mm}$ und rechts $32{,}5\text{ mm}$ der 257-mm-Platte (Prüfung `wash_cover`: 83,7 %, „knapp“, bewusst so entschieden).
  5. **IPA-Sprühsystem & Trocknungsgebläse (außen am Schrank):** **12V Peristaltikpumpe** (BCM 6) + 250 ml IPA-Flasche + Silikonschlauch 2 × 4 (`schlauchclip.stl`, 4f) + **12V Radiallüfter 5015** mit Breitschlitzdüse (`luefterduese.stl`, 4e, BCM 13).
* **Prüfung:** N20-Halter $6{,}8\text{ mm}$ neben dem rechten Y-Teleskop, Antrieb und Ablauf $86\text{ mm}$ vor dem hinteren Querholm, Rad der Querwelle $3{,}3\text{ mm}$ über dem Kammerboden (`wash_drive`, `wash_drive_back`, `wash_gear_floor`). `bauteile.py` prüft im Zusammenbau, dass Räder, Halter und Sockel weder Wanne noch Plattenweg berühren. Dass die Räder kämmen, ist mit einer Drehprobe nachgerechnet (alle $6^\circ$ über eine Zahnteilung, mit $0{,}1\text{ mm}$ Flankenspiel ohne Berührung, mit $0{,}3\text{ mm}$ dickeren Zähnen gleichmäßige Durchdringung).
* **IPA-Füllstand:** höchstens bis knapp unter die Oberkante der Trennwand, sonst läuft die Kammer voll.

---

## 3. Vollständige Zuschnitt- & Stückliste (BOM für Bambu Lab P2S)

### A. 3D-Druckteile (alle 36 STL-Dateien, `werkzeuge/automation_hardware/models_stl/bauteile/`)

Erzeugt von `python werkzeuge/automation_hardware/bauteile.py`, Maße und Gewicht aus `bauteile.json`. Jedes der 36 Teile ist ein geschlossener Volumenkörper in Drucklage und passt auf das P2S-Druckbett (256 × 256 mm, 3 mm Rand). Druck: Düse 0,4 mm (gehärtet, beim P2S Serie), Schicht 0,2 mm. Die 11 Teile des SCARA-Arms (3a–3k) sind am 22.11.2026 entfallen; am 23.11.2026 kamen die vier Schrägräder 4i–4l dazu, und aus der Walzenkupplung wurde die Antriebskupplung. Seit diesem Tag baut der Generator Zylinder und Sechskanttaschen über `extrude`, weil `Manifold.cylinder` in manifold3d 3.5.5 eine Ecke auf $(r, r)$ setzt. Alle älteren STLs hatten deshalb an jeder Bohrung einen kleinen Keil und eine verzogene Ecke in jeder Muttertasche.

**Material:** **ASA** für Teile am Drucker und an warmen Bauteilen (NEMA17, Magnet). **PETG** für Regal, Klemmen und den IPA-Waschbereich. **PETG-CF** für tragende Teleskop-Strukturteile. Kein PLA.

| Nr. | Teil | Datei | Menge | Material | Wände · Füllung | Drucklage | Größe (mm) | ca. g je Stück | Hinweis |
| :---: | :--- | :--- | :---: | :---: | :---: | :--- | :--- | ---: | :--- |
| **1a** | Servohalter Türöffner | `tuer_servohalter.stl` | 1 | ASA | 4 · 35 % Gyroid | Platte unten | 54 × 42 × 22 | 17 | Mit 3M VHB auf der Druckeroberseite, Vorderkante bündig mit der Front; Servo steht, nur das Horn schwenkt über die Kante (nichts vor dem Display). Laschenhöhe 16 mm angenommen, am Servo messen. |
| **1b** | Kniehebel-Schubstange | `tuer_schubstange.stl` | 1 | PETG | 5 · 50 % Linien | flach | 102 × 12 × 7 | 6 | M3-Kugelgelenke mit Mutter; Stichmaß 90 mm. |
| **1c** | Klemmclip Glastür | `tuer_klemmclip.stl` | 1 | PETG | 4 · 40 % Gyroid | Außenseite unten | 30 × 18 × 17 | 3 | Winkel nur außen und auf der Glaskante, mit VHB; keine Innenwand, passt bei jedem Spalt zum Rahmen. Obere Leiste 3 mm für 4-mm-Glas (Annahme, messen). |
| **1d** | Endschalterhalter Tür offen | `tuer_endschalterhalter.stl` | 1 | PETG | 3 · 30 % Gyroid | Fuß unten | 30 × 15 × 15 | 3 | KW12 mit 2× M2 selbstschneidend; „Tür zu“ meldet der Türsensor des P2S. |
| **2a** | Fachkamm vorne rechts | `fachkamm_vorne_rechts.stl` | 1 | PETG | 4 · 30 % Gyroid | Anlagefläche am Steher unten | 105 × 125 × 10,5 | 69 | 2× M5×10 Senkkopf mit Nutenstein; Einlaufschräge vorne. |
| **2a** | Fachkamm vorne links | `fachkamm_vorne_links.stl` | 1 | PETG | 4 · 30 % Gyroid | Anlagefläche am Steher unten | 105 × 125 × 10,5 | 69 | Spiegelbild von vorne rechts. |
| **2b** | Fachkamm hinten rechts mit Lichtschranken | `fachkamm_hinten_rechts.stl` | 1 | PETG | 4 · 30 % Gyroid | Anlagefläche am Steher unten | 105 × 125,5 × 24,5 | 81 | Anschlag hinter der Platte, 4 Taschen für TCST2103 (2× M3 je Sensor); Sensorlage am Aufbau prüfen. |
| **2b** | Fachkamm hinten links | `fachkamm_hinten_links.stl` | 1 | PETG | 4 · 30 % Gyroid | Anlagefläche am Steher unten | 105 × 125 × 10,5 | 72 | Anschlag hinter der Platte, ohne Sensoren. |
| **3l** | Z-Reibbremse (M18) | `z_reibbremse.stl` | 1 | PETG | 5 · 50 % Gyroid | Flansch unten | 40 × 44 × 48 | 32 | An der Seitenfläche der Säule; Filzklotz Ø6 mit Feder und M4-Madenschraube hält die Spindel bei Not-Halt. |
| **3m** | Motorhalter Schiene | `motorhalter.stl` | 1 | ASA | 5 · 40 % Gyroid | Fuß unten | 52 × 30 × 53 | 21 | NEMA17 für den Riemen der Tischschiene, am Schienenende (Home-Seite). |
| **3n** | Riemenspanner Schiene | `riemenspanner.stl` | 1 | PETG | 4 · 40 % Gyroid | flach | 30 × 26 × 14 | 8 | Umlenkrolle am vorderen Schienenende. |
| **3o** | Riemenklemme GT2 | `riemenklemme.stl` | 2 | PETG | 4 · 100 % Gyroid | Zähne oben | 20 × 12 × 8 | 2 | Beide Enden des Schienenriemens auf dem Riemenbock des Schienenwagens. |
| **3p** | Endschalterhalter | `endschalterhalter.stl` | 2 | PETG | 3 · 40 % Gyroid | flach | 30 × 15 × 14 | 3 | KW12 als Referenz: Schiene (Home) und Z oben. |
| **3q** | Schaltfahne | `schaltfahne.stl` | 2 | PETG | 3 · 100 % Gyroid | flach | 25 × 10 × 3 | 1 | Löst die Referenzschalter aus (Langloch zum Einstellen). |
| **3r** | Kettenaufnahme | `kettenaufnahme.stl` | 2 | PETG | 3 · 40 % Gyroid | flach | 25 × 30 × 8 | 5 | Energiekette 10 × 15 zwischen Tisch und Schienenwagen. |
| **4a** | Waschwanne links (Zunge, Ablauf) | `waschwanne_links.stl` | 1 | PETG | 5 · 40 % Gyroid | Boden unten | 142 × 174 × 42 | 235 | Lagersitze 608ZZ oben offen; Ablauf Ø5 mit Schlauchtülle Ø8 an der Rückwand; Fuge mit neutralem Silikon. |
| **4b** | Waschwanne rechts (Getriebekammer) | `waschwanne_rechts.stl` | 1 | PETG | 5 · 40 % Gyroid | Boden unten | 130 × 169 × 42 | 243 | Trennwand mit 2 Wellendichtringen 8 × 14 × 4 (Lippe zum Bad), trockene Getriebekammer, 608ZZ außen in der Stirnwand, Lagerbock hinten mit 625ZZ und 2 Inserts M3, 625ZZ blind vorne; 2× M4 durch die Überlappung. Kammer nie fluten: IPA nur bis unter die Oberkante der Trennwand. |
| **4c** | N20-Halter | `n20_halter.stl` | 1 | PETG | 4 · 40 % Gyroid | flach | 26 × 34 × 24 | 13 | Ein N20 (150 U/min) hinter der Rückwand treibt die Querwelle; die Schrägräder drehen die Walzen gegenläufig. |
| **4d** | Antriebskupplung | `antriebskupplung.stl` | 1 | PETG | 4 · 100 % Linien | stehend | 12 × 12 × 16 | 2 | 3-mm-D-Welle des N20 auf die Querwelle Ø5, je M3-Madenschraube. |
| **4i** | Walzenrad rechtssteigend | `walzenrad_rechts.stl` | 1 | PETG | 4 · 100 % Linien | Zahnkranz unten | 16,1 × 16,1 × 14,2 | 1 | Schrägrad 45°, Modul 1, 10 Zähne, auf die hintere Walze (D-Fläche 0,5 mm an die Welle feilen); kämmt mit 4k. |
| **4j** | Walzenrad linkssteigend | `walzenrad_links.stl` | 1 | PETG | 4 · 100 % Linien | Zahnkranz unten | 16,1 × 16,1 × 14,2 | 1 | Wie 4i, linkssteigend, auf die vordere Walze; kämmt mit 4l. |
| **4k** | Wellenrad rechtssteigend | `wellenrad_rechts.stl` | 1 | PETG | 4 · 100 % Linien | Zahnkranz unten | 16,1 × 16,1 × 13 | 2 | Schrägrad 45° auf der Querwelle Ø5, M3-Madenschraube in der Nabe; Nabe nach außen. |
| **4l** | Wellenrad linkssteigend | `wellenrad_links.stl` | 1 | PETG | 4 · 100 % Linien | Zahnkranz unten | 16,1 × 16,1 × 13 | 2 | Wie 4k, linkssteigend; kämmt mit 4j. |
| **4e** | Lüfterdüse 5015 | `luefterduese.stl` | 1 | PETG | 3 · 15 % Gyroid | Einlass unten | 150 × 18 × 60 | 34 | Breitschlitz 146 × 3 über der Platte. |
| **4f** | Schlauchclip IPA | `schlauchclip.stl` | 2 | PETG | 3 · 40 % Gyroid | flach | 20 × 10 × 8 | 1 | Silikonschlauch 2 × 4. |
| **4g** | Wannensockel Ecke | `wannensockel_ecke.stl` | 4 | PETG | 4 · 30 % Gyroid | Tasche oben | 22,4 × 40,4 × 55 | 22 | Hebt die Wanne auf die Waschhöhe (Sockel 51 mm); Eckfuß sitzt in der Tasche, 2× M4 in die Grundplatte. |
| **4h** | Wannensockel Fuge | `wannensockel_fuge.stl` | 2 | PETG | 4 · 30 % Gyroid | Tasche oben | 36,4 × 40,4 × 55 | 33 | Nimmt die Füße beider Wannenhälften an der Fuge auf und richtet sie zueinander aus. |
| **3a** | Hubwange links | `hubwange_links.stl` | 1 | PETG-CF | 5 · 45 % Gyroid | Wagenplatte unten | 30,6 × 57,1 × 69 | 54 | Verbindet Stufe 0 (Klemme, 4 × M4), den linken Z-Wagen MGN12H (4 × M3 von hinten, vor dem Ritzel einschrauben) und die Tr8-Flanschmutter (unter der Mutterplatte, 4 × M3 in die Platte). Führt das Ritzel zwischen unterer Gabel und oberer Platte; das Ritzel wird von außen eingeschoben, dann die Sechskantwelle von oben. Unter der Wagenplatte läuft der 1:2-Riemen durch. |
| **3b** | Hubwange rechts | `hubwange_rechts.stl` | 1 | PETG-CF | 5 · 45 % Gyroid | Wagenplatte unten | 34,3 × 53 × 69 | 55 | Spiegelbild von 3a, aber für den tiefer sitzenden rechten Z-Wagen am weiter außen stehenden Pfosten; Spindel mittig hinter dem Pfosten. Über Z −20 bleibt vorne innen Platz für den X-Motor. |
| **3c** | Ritzel GT2 44 Z | `ritzel_44z.stl` | 2 | PETG-CF | 4 · 100 % Gyroid | flach | 27,5 × 27,5 × 14,8 | 8 | Greift in die Zahnstange (GT2-Riemen 6 mm, Zähne nach außen) auf Stufe 1; Sechskantbohrung SW 8,3 gleitet auf der Welle. Zahnform angenähert, vor dem Einbau an einem Riemenstück prüfen. |
| **3d** | Lagerkopf Dach links | `lagerkopf_links.stl` | 1 | PETG-CF | 5 · 50 % Gyroid | Unterseite unten | 47,9 × 49 × 16 | 19 | Auf der Deckplatte (2 × M4): 608ZZ für die Z-Spindel unten, 608ZZ für die Sechskantwelle oben (Wellenende auf Ø8 abgedreht). Unten laufen beide Wellen in Bundbuchsen Ø8 im Bodenprofil. |
| **3e** | Lagerkopf Dach rechts | `lagerkopf_rechts.stl` | 1 | PETG-CF | 5 · 50 % Gyroid | Unterseite unten | 45,7 × 49 × 16 | 19 | Wie 3d für rechts (Spindel mittig hinter dem rechten Pfosten). |
| **3f** | Motorhalter NEMA11 (X) | `motorhalter_nema11.stl` | 1 | ASA | 5 · 50 % Gyroid | Motorplatte unten | 28,2 × 31,2 × 24 | 3 | Hinten an der Brücke (2 × M5 mit Nutenstein), Motor 28HS51 steht auf der Platte, Welle nach unten; Riemenrad 16 Z unter der Platte im Band des X-Riemens. |
| **3g** | Brückenwinkel | `brueckenwinkel.stl` | 2 | PETG-CF | 5 · 50 % Gyroid | Lasche unten | 24 × 20 × 63 | 10 | Verbindet das vordere Ende von Stufe 2 (innen, 4 × M3, Muttern im Spalt) mit der Brücke (M5 in die untere Nut). Rechts um 180° gedreht. |
| **3h** | Riemenklemme 1:2-Riemen | `riemenklemme_teleskop.stl` | 8 | PETG-CF | 4 · 100 % Gyroid | Boden unten | 8 × 12 × 11 | 1 | Je zwei an Stufe 0 und an Stufe 2 und Seite: Riemenende von oben in den Schlitz drücken (Rippen greifen in die Zähne), 2 × M3 von außen durch die Stufe. An Stufe 2 um 180° gedreht. |
| **3s** | Trennboden-Klemmschacht (6 mm) | `trennboden_halter_schacht.stl` | 4 | PETG | 4 · 40 % Gyroid | auf Stirnseite (U-Nut stehend) | 24 × 28 × 35 | 14 | Klemmt die 6-mm-Dampfsperre (Z=120..126 mm) zwischen IPA-Wäsche und Magazin mit 2x M5 zum Rahmen und 2x M3 Ruthex-Klemmschraube. |
| | **Summe** | 36 Dateien | 57 Teile | | | | | **1342** | ASA 41 g, PETG 1110 g, PETG-CF 191 g |

### A1. Alu-Teile (nicht gedruckt)

| Teil | Datei | Menge | Ausführung | Bohrungen | Dazu |
| :--- | :--- | :---: | :--- | :--- | :--- |
| Endwinkel Stufe 1 (je Ende eine Umlenkrolle) | `models_stl/alu/endwinkel_stufe1.stl` | 4 | Alu-Winkel 25 × 8 × 3 (EN AW-6060), 36 mm lang, z. B. aus 25 × 15 × 3 mit gekürztem Schenkel; mit den 4 Schrauben des MGN9H-Wagens an diesem Ende geklemmt | senkrecht 4 × Ø3,4 im Lochbild des MGN9H (15 × 16, Mitte 19,95 mm vom Ende, 13 mm über der Unterkante); waagrecht M3-Gewinde 9 mm vom Ende, 5 mm vom Außenrand | Stufe 1 an beiden Enden unten 13 × 36 mm ausklinken; Umlenkrolle GT2 20 Z mit Bord, Bohrung 3, an M3 × 12 ISO 7380 von unten |

### A2. Druckfreigabe für den Bambu Lab P2S (Stand 23.11.2026)

| Baugruppe | Status | Was sofort gedruckt werden kann | Was vorher am echten Bauteil geprüft werden muss |
| :--- | :---: | :--- | :--- |
| **BG 2 · Plattenregal** | **SOFORT FREIGABE** | `fachkamm_vorne_rechts/links.stl`, `fachkamm_hinten_rechts/links.stl` (2a/2b) | TCST2103-Lichtschranken (optional) nach Lieferung in der Tasche testen |
| **BG 4 · Waschstation** | **BEDINGT FREI** | `luefterduese.stl`, `schlauchclip.stl`, `wannensockel_ecke/fuge.stl` (4e–4h), die Schrägräder 4i–4l, `n20_halter.stl` (4c) und `antriebskupplung.stl` (4d) | Vor den Wannenhälften (4a/4b, zusammen rund 480 g) die Räder auf zwei Wellen probeweise kämmen lassen und die Sitze für 608ZZ, 625ZZ und Dichtring an einem Probestück messen; ungewaschener Rand rechts 32,5 mm |
| **BG 1 · Türöffner** | **BEDINGT FREI** | `tuer_schubstange.stl` (1b), `tuer_endschalterhalter.stl` (1d) | Bei `1a` Laschenhöhe am gekauften MG90S ($16\text{ mm}$ Annahme) und bei `1c` P2S-Glasdicke ($4\text{ mm}$ Annahme) + Abstand Tür–Display messen |
| **BG 3 · Schrank-Teleskop** | **NICHT FREI** | – | Neu gegen das Maßmodell konstruiert (23.11.2026): Hubwangen 3a/3b, Ritzel 3c, Lagerköpfe 3d/3e, Motorhalter NEMA11 3f, Brückenwinkel 3g, Riemenklemme 3h; der Generator prüft sie gegen Stufen, Riemen, Wellen, Pfosten und X-Motor (`pruefe_teleskop`). Riemenklemmen 3h und Alu-Endwinkel (A1) ebenfalls geprüft. Vorher prüfen: Lochbild am gekauften MGN9H-Wagen (15 × 16 angenommen), Ritzel an einem Stück GT2-Riemen, Bohrbild am gekauften MGN12H-Wagen und an der Tr8-Mutter. Die Kleinteile 3l–3r sind allgemein, die Reibbremse 3l stammt noch vom Arm. |

### B. Aluminium-Profile, Lineartechnik & Mechanik (SCARA-Option; die Teleskop-Liste folgt mit den Teilen)

M2 bis M8, M10 (Gelenklager), M12 (M8-Bolzen), M16 und M18 gehören zum SCARA-Arm. M1, M9 und M11 gelten auch für den Schrank.

| Pos. | Bauteil / Halbzeug | Exakte P2S-Spezifikation & Zuschnittmaß | Menge | Verwendung |
| :---: | :--- | :--- | :---: | :--- |
| **M1** | Alu-Profil 2020 Nut 5 | Länge **$320{,}0\text{ mm}$** (stirnseitig M5 Gewinde) | 4 Stk. | Ecksteher Kompakt-Turm rechts neben P2S |
| **M2** | Alu-Profil 2020 Nut 5 | Länge **$350{,}0\text{ mm}$** | 1 Stk. | Basis der Y-Tischschiene (`X = +243 mm`) |
| **M3** | Alu-Profil 2040 Nut 5 | Länge **$360{,}0\text{ mm}$** (stirnseitig M5) | 1 Stk. | Vertikale Z-Säule auf dem Schienenwagen |
| **M4** | Linearschiene MGN12H | Länge **$350{,}0\text{ mm}$** inkl. **2× Wagen MGN12H** | 1 Satz | Y-Tischschiene (Hub $\Delta Y = 205\text{ mm}$) |
| **M5** | Linearschiene MGN12H | Länge **$300{,}0\text{ mm}$** inkl. **1× Wagen MGN12H** | 1 Satz | Z-Säule Vertikalhub (Hub $\Delta Z = 195\text{ mm}$) |
| **M6** | Trapezgewindespindel | **Tr8×2** (Steigung 2 mm), Länge **$350{,}0\text{ mm}$** + **Flanschmutter Messing** | 1 Satz | Z-Hub an der Säule (mit Reibbremse **M18**) |
| **M7** | Alu-Flachstab | **$20 \times 5\text{ mm}$**, Länge **$300{,}0\text{ mm}$** (je 2× M4 Bohrung) | 2 Stk. | Gabelzinken links & rechts |
| **M8** | GT2 Zahnriemen + Pulleys | Breite $6\text{ mm}$, **2 m** Rolle + 2× 20T Pulley ($\varnothing 5\text{ mm}$) + 2× 20T Umlenkrolle | 1 Satz | Antrieb Y-Tischschiene & Hakenschlitten auf der Gabel |
| **M9** | Edelstahlwellen $\varnothing 8\text{ mm}$ | Länge **$256{,}0\text{ mm}$** (Passung h6), rechts D-Fläche 0,5 mm × 15 mm | 2 Stk. | Walzenachsen in der IPA-Waschstation |
| **M10** | Kugellager 608ZZ | $\varnothing 8 \times \varnothing 22 \times 7\text{ mm}$ (gedichtet) | **11 Stk.** | 2× Schulter, 2× Ellbogen, 2× Handgelenk, 1× Spindel unten, 4× Waschstation |
| **M11** | Mikrofaser-Hülsen | $\varnothing_{\text{außen}} 24\text{ mm}$, $\varnothing_{\text{innen}} 8\text{ mm}$, Länge **$215\text{ mm}$** | 2 Stk. | Gegenläufige Reinigungs-Walzen (Bad zwischen Stirnwand und Trennwand 217 mm) |
| **M12** | Schraubensatz, Bolzen & Inserts | 3× **M8×50** Bolzen + Muttern (Gelenke), 1× M5×40 (Gabelriemen), Ruthex M3/M4 Inserts, M3/M4/M5 Schrauben + Nutensteine | 1 Satz | Gesamtverschraubung Baugruppen 1–4 |

### C. Aktuatorik, Steuerung & Elektronik (Standard-Beschaltung ohne Pi-Pin-Konflikt)

| Pos. | Komponente | Technische Daten | Anschluss / Steuerung | Funktion am Bambu Lab P2S |
| :---: | :--- | :--- | :--- | :--- |
| **E1** | Metall-Servo **MG90S** | $4{,}8\dots 6{,}0\text{ V}$, Stellmoment $2{,}2\text{ kg}\cdot\text{cm}$ | **BCM 18 (Pin 12)** – Pi Hardware-PWM | P2S-Türöffner links ($0^\circ \leftrightarrow 115^\circ$) |
| **E2** | **2×** Schrittmotor **NEMA17** + **1×** **NEMA11** (28HS51) | $1{,}8^\circ$, $1{,}5\text{ A}$ / $0{,}67\text{ A}$ | **USB-Stepper-Board** (`/dev/ttyACM0`, TMC2209) | Schrank-Teleskop: NEMA17 im Dachfach für Z (beide Spindeln) und Y (beide Sechskantwellen), NEMA11 auf der Brücke für X |
| **E3** | **4×** Bus-Servo **Feetech STS3215** | **12 V**, $30\text{ kg}\cdot\text{cm}$ Haltemoment, Daisy-Chain | **USB-UART-Servo-Adapter** (`/dev/ttyUSB0`, 1 Mbit/s) | ID 1 Schulter, ID 2 Ellbogen, ID 3 Handgelenk, ID 4 Hakenschlitten |
| **E4** | Elektromagnet-Greifer | 12V DC, $80\text{ N}$ Nennkraft ($\varnothing 25 \times 20\text{ mm}$) | MOSFET-Lüfterausgang am USB-Board (`M106 S255`/`M107`) | Greift die Vorderkante der 257-mm-Federstahlplatte |
| **E5** | **1×** Getriebemotor **N20 12V** | $150\text{ U/min}$, Welle 3 mm mit D-Fläche | **BCM 19 (Pin 35)** – Relais Kanal 1 | Treibt über Querwelle und Schrägräder beide Walzen gegenläufig |
| **E6** | **Peristaltikpumpe 12V** | $80\text{ ml/min}$, IPA-beständiger Silikonschlauch | **BCM 6 (Pin 31)** – Relais Kanal 2 | Dosiert Isopropanol ($99{,}9\,\%$) auf die Platte |
| **E7** | **Radiallüfter 5015 12V** | $50 \times 50 \times 15\text{ mm}$, $6000\text{ U/min}$ | **BCM 13 (Pin 33)** – Relais Kanal 3 | Trocknet die gewaschene Platte in $15\text{ s}$ |
| **E8** | 4× Lichtschranke **TCST2103** | Optischer Slot-Sensor $3{,}3\text{ V}$ | **BCM 4, 5, 12, 7** (Fächer 1–4) | Erkennt belegte/freie Fächer im Plattenregal |
| **E9** | Netzteil MeanWell **LRS-100-12** | 12V DC / $8{,}5\text{ A}$ ($100\text{ W}$) + 5V/3A Wandler | Primärversorgung | Versorgt Stepper-Board, STS3215-Bus, Magnet, Pumpe, Walzen, Lüfter & MG90S |

### D. Ergänzungen (Mechanik & Sicherheit)

| Pos. | Bauteil | Spezifikation | Menge | Verwendung |
| :---: | :--- | :--- | :---: | :--- |
| **M16** | Energiekette | innen $10 \times 15\text{ mm}$, ca. $300\text{ mm}$ | 1 Stk. | Tisch $\to$ Schienenwagen |
| **M18** | Z-Reibbremse | Filzklotz $\varnothing 6$ + Druckfeder + M4-Madenschraube | 1 Stk. | Bremsmoment ca. **$0{,}009\text{ N}\cdot\text{m}$** auf der Tr8×2-Spindel gegen Absinken bei Not-Halt |
| **E10** | USB-Stepper-Controllerboard | Kompaktes 2/3-Achs-Board mit **2× TMC2209** (z. B. BTT SKR Pico) | 1 Stk. | Führt Y-Schiene, Z-Spindel, Endschalter Y/Z (Öffner NC) und 12V-Magnet |
| **E11** | USB-UART-Bus-Adapter | Waveshare / Feetech Serial Bus Servo Driver Board (12V-Einspeisung) | 1 Stk. | Verbindet alle 4 STS3215 per 3-adrigem Buskabel in Reihe mit dem Pi |
| **E12** | Not-Halt-Taster | Pilzkopf, $\varnothing 22\text{ mm}$, Öffner, rastend | 1 Stk. | Hardware-EN-Unterbrechung + Software BCM 26 (Abschnitt 6.2) |
| **E13** | Sicherungen | 10 A träge (F1), 5 A (F3), 2 A (F2/F4), 1 A (F5) | 1 Satz | Abschnitt 6.1 |
| **M22** | Querwelle Edelstahl $\varnothing 5\text{ mm}$ | Länge $180\text{ mm}$, D-Fläche an beiden Rädern und an der Kupplung | 1 Stk. | Waschantrieb hinter der Wanne |
| **M23** | Kugellager 625ZZ | $\varnothing 5 \times \varnothing 16 \times 5\text{ mm}$ | 2 Stk. | Querwelle: Lagerbock hinten, blinder Sitz vorne |
| **M24** | Wellendichtring | $8 \times 14 \times 4\text{ mm}$, FKM (IPA-beständig) | 2 Stk. | Trennwand zwischen Bad und Getriebekammer |
| **E15/16** | Schwimmerschalter + Sammelflasche | 1 l IPA-beständig + Silikonschlauch 5 × 8 | 1 Satz | Ablauf der Waschwanne |
| **E17** | Pi-Netzteil | 5 V / 5 A USB-C | 1 Stk. | Raspberry Pi 5 getrennt von der 12V-Schiene |
| **M21** | Filament (Summe 1,76 kg) | ASA ~0,12 kg, PETG ~1,11 kg, PETG-CF ~0,54 kg | – | alle 47 Druckteile aus Tabelle 3A (Stand 23.11.2026) |

---

## 4. Wechselzyklus und Konstruktionsprüfung

Die Maße und Wegpunkte stehen **einmal** im Code: `backend/app/services/plate_changer.py`, `plate_changer_telescope.py` (Standard)
und `plate_changer_arm.py` (SCARA-Option). Die 3D-Ansicht trägt eine Kopie; `test_plate_changer.py`, `test_plate_changer_telescope.py`
und `test_plate_changer_arm.py` prüfen die Konsistenz. Nach Änderungen: `python werkzeuge/automation_hardware/sync_viewer.py`.
Der Treiber in `backend/app/services/plate_changer_driver.py` (`kinematics: "telescopic"` → `TelescopicCabinetDriver`, `"scara"` →
`ScaraHardwareDriver`) fährt die Phasen über `/api/v1/fleet/plate-station/swap` bzw. `/home` ab. 4.1 bis 4.3 beschreiben die SCARA-Option.

### 4.1 Die 11 Phasen eines Wechsels (`plate_changer_arm.pose_for_phase`)

| Nr. | Phase | Was passiert | Magnet |
| :---: | :--- | :--- | :---: |
| 1 | `door_open` | MG90S öffnet die Glastür auf $115^\circ$; Arm bleibt in Parkstellung ($Y = 400$) | – |
| 2 | `bed_down` | Bett senkt sich auf $Z = 220$; Schienenwagen fährt auf $Y = 605$, Arm schwenkt vor den Turm | – |
| 3 | `to_printer` | Gabel fährt auf $Y = 210$ vor das Bett, schiebt sich bis $Y = 134{,}5$ unter die Platte, Haken auf $263\text{ mm}$ | – |
| 4 | `pull_old` | Magnet an, Haken zieht die Platte samt Teilen auf die Gabel, Gabel zieht bis $Y = 210$ vor den Drucker | an |
| 5 | `to_rack` | SCARA fährt den Korridor `transfer_path()` erst quer bis $X = 360$, dann auf Höhe leeres Fach vor den Turm | an |
| 6 | `store_old` | Gabel fährt ins Fach, Haken schiebt Platte samt Teilen ab, Magnet aus, Gabel zurück vor den Turm | aus |
| 7 | `lift_fresh` | Z-Säule verfährt auf die Höhe der frischen Platte | – |
| 8 | `pull_fresh` | Gabel fährt ins frische Fach, Magnet an, Haken zieht frische Platte auf die Gabel, zurück vor den Turm | an |
| 9 | `to_printer_fresh` | SCARA fährt rückwärts entlang `transfer_path()` aus dem Turm-Bereich und quer vor den Drucker auf $Z = 220$ | an |
| 10 | `place_fresh` | Gabel ins Bett, Haken schiebt frische Platte aufs Heizbett, Magnet aus, Gabel zurück vor den Drucker | aus |
| 11 | `park_close` | Arm schwenkt vor Turm, faltet bei $Y = 605$ auf Parkwinkel $(0^\circ, -140^\circ)$, Schiene fährt auf $Y = 400$, Tür zu | – |

### 4.2 Sperren (Software & Treiber)

* Tür öffnen und Plattenwechsel laufen nur, wenn **kein Druck läuft**, das **Bett höchstens $36\,^\circ\text{C}$** hat, der **Not-Halt nicht aktiv** ist und die Teilehöhe (`part_height_mm`) in das gewählte Fach passt (Fach 1–3 bis $29{,}5\text{ mm}$, Fach 4 bis $17{,}0\text{ mm}$).
* **Hardware-Sperre (`ScaraHardwareDriver`):** Solange in `plate_station_config.json` nicht `calibrated: true` gesetzt und zuvor eine Referenzfahrt (`POST /api/v1/fleet/plate-station/home`) gelaufen ist, verweigert der Hardware-Treiber jede Bewegung (`HardwareDriverError`).

### 4.3 Konstruktionsprüfung SCARA-Option (`python werkzeuge/automation_hardware/sync_viewer.py --report`)

Alle **22 Prüfungen** der SCARA-Auslegung stehen auf **ok** (0 `fail`, 0 `warn`):

| Prüfung | Wert | Empfohlen | Status | Hinweis |
| :--- | ---: | ---: | :---: | :--- |
| Reichweite Arm ↔ fernste Stellung | 87.8 mm | 20.0 mm | ok | Fernste Stellung: Am Bett greifen (272 mm von der Säule), Arm 360 mm. |
| Kleinste Reichweite (Arm nicht ganz eingeklappt) | 133.8 mm | 10.0 mm | ok | Nächste Stellung: Platte vor dem Turm (184 mm); Handgelenk darf nicht an die Säule. |
| Schiene, Wagen und Säule ↔ Tür (ganzer Öffnungsweg) | 53.7 mm | 15.0 mm | ok | Wagen ab X 193, die Tür überstreicht höchstens X 176.5. |
| Geparkter Arm ↔ Drucker, Turm und Tür | 24.3 mm | 15.0 mm | ok | Home-Station: Arm eingeklappt, Gabel zeigt nach rechts und liegt vor der Turmfront. |
| Ellbogen ↔ größter Knickwinkel | 10.0 ° | 10.0 ° | ok | Über 150° stoßen Handgelenk-Servo und oberes Glied zusammen. |
| Oberes Glied ↔ Säule (Winkel) | 10.7 ° | 10.0 ° | ok | Zwischen 25° und 135° stößt das obere Glied an die Platte des Z-Wagens; es arbeitet nur zur Drucker- und Turmseite. |
| Reserve Z-Schiene (Schiene − Wagen − Hub) | 59.6 mm | 5.0 mm | ok | Hub 195 mm auf MGN12H 300 mm; Säule bis Z 460, mit Motor 508 mm hoch. |
| Z-Wagen in der Wäsche ↔ Schienenwagen | 116.5 mm | 15.0 mm | ok | Unterkante Z-Wagen bei Z 160, Schienenwagen bis Z 43. |
| Tragzahl 608ZZ ÷ Lagerlast im Schultergelenk | 4.0 × | 2.0 × | ok | 344 N je Lager aus 7.9 N·m; der Servo trägt keine Last, nur das Drehmoment. |
| Arm in Wartestellung ↔ Tür (ganzer Öffnungsweg) | 78.0 mm | 15.0 mm | ok | Während die Tür auf- und zuschwenkt, wartet der Arm mit leerer Gabel vor dem Turm. |
| Glieder und Handgelenk ↔ Tür-Ebene (nur Gabel im Drucker) | 209.7 mm | 15.0 mm | ok | In den Drucker ragen nur Zinken und Haken; Glieder und Handgelenk bleiben davor. |
| Platte auf dem Weg zum Turm ↔ Druckerfront | 5.0 mm | 5.0 mm | ok | Platte wird erst ganz aus dem Drucker gezogen, dann quer zum Turm gefahren. |
| Platte auf dem Weg ↔ Turmfront | 5.0 mm | 5.0 mm | ok | Zur Turmfront geht es erst gerade hinein, wenn die Platte vor dem Fach steht. |
| Platte auf dem Weg ↔ Säule | 113.0 mm | 15.0 mm | ok | Wagen ab Y 580: Die Platte reicht auf der Gabel bis Y 467. |
| Glieder und Handgelenk ↔ Turmfront (nur Gabel im Fach) | 289.5 mm | 15.0 mm | ok | Beim Greifen im Fach und in der Wäsche bleiben Glieder und Handgelenk vor der Turmfront. |
| Glieder ↔ höchstes Teil auf der getragenen Platte | 25.0 mm | 15.0 mm | ok | Glieder 70 mm über der Gabel, Teile bis 29.5 mm hoch (Fachhöhe). |
| Glieder auf dem Weg ↔ Drucker und Turm | 203.4 mm | 15.0 mm | ok | Draufsicht; Drucker und Turm reichen höher als die Glieder. |
| Gabel ↔ Turmsteher (je Seite) | 18.0 mm | 15.0 mm | ok | Gabel 96 mm nach links und 115 mm nach rechts (Riemen), lichte Weite zwischen den Stehern 266 mm. |
| Zinkenlänge ↔ Hakenweg | 37.0 mm | 3.0 mm | ok | Haken zieht die Platte 263 mm weit auf die Gabel. |
| Dauermoment STS3215 ÷ Schulter beim Beschleunigen | 2.0 × | 2.0 × | ok | 0.48 N·m bei 2 rad/s² mit Platte. Ein Knickarm bräuchte gegen die Schwerkraft 6.8 N·m, das 4-Fache des Dauermoments: deshalb SCARA mit Spindel. |
| Zulässiges Kippmoment ÷ Moment am Z-Wagen | 2.5 × | 2.0 × | ok | 7.9 N·m bei größter Reichweite; zulässig 20 N·m angenommen. |
| Zugkraft des Hakens | 153.3 N | 50.0 N | ok | Dauermoment über ein GT2-Rad mit 20 Zähnen. Die Abzugskraft der Platte vom Magnetbett ist nicht gemessen. |


### 4.4 Konstruktionsprüfung Schrank-Teleskop (Standard · `sync_viewer.py --report --teleskop`)

Von den **38 Prüfungen** des Maßmodells `plate_changer_telescope.py` stehen 37 auf **ok** und eine auf **knapp** (`wash_cover`: Die Getriebekammer lässt rechts 32,5 mm der Platte ungewaschen, so entschieden am 23.11.2026); 0 `fail`. Die Fahrwege und Sperren im `TelescopicCabinetDriver` kommen aus diesem Modell; `test_plate_changer_telescope.py` prüft den Abgleich.

| Prüfung | Wert | Empfohlen | Status | Hinweis |
| :--- | ---: | ---: | :---: | :--- |
| Fahrende Y-Stufen ↔ Frontpfosten und Z-Wagen (seitlich) | 6.1 mm | 2.0 mm | ok | Stufen 1 und 2 mit Zahnstange bei X 236.6–256 und 526.5–545.9; Z-Wagen 27 mm breit bei X 203.5–230.5 und 555.2–582.2. Stufe 0 endet bei Y 121, hinter dem Z-Wagen. |
| Y-Teleskop ↔ Fachkamm (seitlich) | 2.0 mm | 2.0 mm | ok | Drei Stufen 6/4/4 mm nebeneinander, dazwischen je ein MGN9H seitlich (10 mm Spalt): links X 222–256. |
| Z-Wagen ↔ Druckerseite | 7.5 mm | 5.0 mm | ok | Der MGN12H-Wagen steht 3,5 mm über den Pfosten zum Drucker hin über und fährt nur auf und ab. |
| 1:2-Riemen ↔ fahrende Stufe 1 und Sechskantwelle | 3.7 mm | 3.0 mm | ok | Trum an Stufe 0 bei X 232.9–234.3, Rückstrum zu Stufe 2 bei 245.7–247.1; Umlenkrollen 20 Zähne. Unter dem linken Z-Wagen laufen Riemen und Rolle durch, der Wagen sitzt dort 11.4 mm höher. |
| Umlenkrolle an Stufe 1 ↔ Stufe 2, Pfosten und rechter Z-Wagen | 3.0 mm | 2.0 mm | ok | Rolle Ø18.0 mit Bordscheiben bei X 231.0–249.0 (rechts 533.5–551.5), Höhe Z -66.8…-58.3. |
| Endwinkel von Stufe 1: Rolle und Schraube ↔ Boden, Köpfe ↔ Z-Wagen und Schiene von Stufe 2 | 2.8 mm | 2.0 mm | ok | Alu-Winkel 25 × 8 × 3, 36 mm lang, mit den Schrauben des MGN9H-Wagens geklemmt; Rolle 20 Z Z -66.8…-58.3. Die Schiene auf Stufe 2 beginnt erst bei Y -27. |
| Platz für die Klemmen der 1:2-Riemen (an Stufe 0 / an Stufe 2) | 33.0 mm | 0.0 mm | ok | Je zwei Klemmen 12 mm; Reserve an Stufe 0 33 mm, an Stufe 2 77 mm. |
| Hubwange ↔ Sechskantwelle und Z-Spindel (Ritzel, Ende von Stufe 0) | 2.2 mm | 2.0 mm | ok | Sechskantwelle SW 8 bei X 223.6, Y 137.0; Ritzel 44 Zähne (Ø28.0); Z-Spindel bei X 217, Y 156; Z-Wagen ab Y 170. |
| MGN9H-Wagen bleiben auf ihren Schienen (Reserve am Schienenende) | 2.1 mm | 2.0 mm | ok | Stufe 0 von Y -164 bis 121, zwei Wagen an Stufe 1 im Abstand 55 mm; Stufe 1 fährt 188 mm. |
| Tragzahl C0 ÷ Last am MGN9H zwischen Stufe 0 und 1 | 13.5 × | 4.0 × | ok | 222 N am vorderen Wagen links, Platte vor dem Bett; C0 3.0 kN angenommen (Händler nennt 3,9 kN). |
| Zulässiges Moment ÷ Moment am MGN9H zwischen Stufe 1 und 2 | 14.0 × | 2.0 × | ok | 1.1 N·m, zulässig 15 N·m angenommen (Händler nennt 21,5 N·m). |
| X-Motor auf der Brücke ↔ rechter Pfosten, Querauszug und rechter Z-Wagen | 2.0 mm | 2.0 mm | ok | NEMA11 bei X 528.5–556.7 fährt mit der Brücke am Pfosten vorbei; dafür steht der rechte Pfosten 3.2 mm weiter außen. Riemenrad ab Z -18, über Z-Wagen und Teleskop. |
| Geparkt: Gabelwagen ↔ Trennboden | 7.9 mm | 5.0 mm | ok | Parkfach Z 126–180.5, Gabelwagen 39 mm hoch, Parkhöhe Z 151.5. |
| Geparkt: Gabelwagen ↔ Leiste von Fach 1 | 7.6 mm | 5.0 mm | ok | Der Haken-Servo liegt flach auf der Wagenplatte neben der Gabel. |
| Geparkt: Überstand vor dem Schrank (negativ = steht heraus) | 0.0 mm | 0.0 mm | ok | Die Brücke schließt bündig mit der Schrankfront ab. |
| Geparkt: Gabelspitze ↔ hinterer Querholm | 5.0 mm | 5.0 mm | ok | Gabel samt Wagen, Querauszug und Brücke 364 mm lang, Schrank 389 mm tief. |
| Schrankrückseite vor der Druckerrückseite | 17.0 mm | 0.0 mm | ok | Schrank Y -186–203, Drucker Y ±203: Der Drucker kann an der Wand stehen bleiben. |
| Schrank ↔ Drucker (seitlich) | 11.0 mm | 10.0 mm | ok | Wie heute der Turm. |
| Schrank ↔ Tür (ganzer Öffnungsweg) | 30.6 mm | 15.0 mm | ok | Die Tür überstreicht höchstens X 176.5. |
| Ausgefahrenes Teleskop am Schrank ↔ Tür (ganzer Öffnungsweg) | 61.5 mm | 15.0 mm | ok | Y-Teleskop bis Y 579 ausgefahren, Querauszug eingefahren. Die Tür darf dann auf- und zugehen; fährt die Platte links von X 320, muss sie offen sein. |
| Querfahrt: Zinkenspitze ↔ Tür-Ebene | 5.0 mm | 5.0 mm | ok | Querfahrt bei Y-Weg 371.0 mm: Platte und Gabel ganz vor Drucker und Schrank. |
| Querfahrt: Gabelwagen ↔ linkes Y-Teleskop (Höhe) | 5.0 mm | 5.0 mm | ok | Auf dem Weg zum Bett fahren Gabelwagen und Querauszug über das linke Y-Teleskop hinweg. |
| Z-Wagen ↔ Schienenende (Wäsche bis Fach 4) | 6.7 mm | 5.0 mm | ok | MGN12H 300 mm an der Rückseite der Frontpfosten, Z 20–320. |
| Y-Teleskop ↔ Bodenrahmen (Gabel an der Wäsche) | 6.4 mm | 5.0 mm | ok | Teleskop Z -68…-22 unter der Zinkenoberkante. |
| Y-Teleskop ↔ Deckel (Gabel an Fach 4) | 44.6 mm | 5.0 mm | ok | Deckel Z 312. |
| Wäsche: Magnet am Schlitten ↔ Trennboden | 5.0 mm | 3.0 mm | ok | Beim Einschieben in die Wäsche fährt die Schlittennase unter den Trennboden. |
| Wanne ↔ Y-Teleskop (seitlich, Gabel an der Wäsche) | 5.2 mm | 5.0 mm | ok | Wanne 260 mm breit; in der tiefsten Stellung reicht das Teleskop bis Z 72, die Wanne bis Z 93. |
| N20-Halter hinter der Wanne ↔ rechtes Y-Teleskop (seitlich) | 6.8 mm | 5.0 mm | ok | Halter bei X 485.8–519.8 hinter der Rückwand. Das Teleskop überstreicht X 526.5–560.5 über die ganze Tiefe von Z 26 bis 267; die Gabel kommt nicht hinter die Wanne. |
| Antrieb und Ablauf hinter der Wanne ↔ hinterer Querholm | 86.0 mm | 5.0 mm | ok | Lagerbock, Halter und N20 57 mm tief, Ablauftülle 12 mm. |
| Rad der Querwelle ↔ Kammerboden | 3.3 mm | 2.0 mm | ok | Schrägräder Ø16.1 (Kopfkreis), Achsabstand 14.1 mm, Kammerboden auf Z 57.5. |
| Gewaschene Breite der Platte | 83.7 % | 90.0 % | KNAPP | Walzen 215 mm lang; ungewaschen bleiben links 9.5 mm und rechts 32.5 mm (Getriebekammer). Bewusst in Kauf genommen (Entscheidung 23.11.2026). |
| Querauszug: Überdeckung der Stufen voll ausgefahren | 74.9 mm | 65.4 mm | ok | 2 Stufen, eingefahren 270.5 mm, Hub 391.2 mm bis Bettmitte. |
| Y-Teleskop: Überdeckung der Stufen voll ausgefahren | 179.0 mm | 65.4 mm | ok | 2 Stufen, eingefahren 367 mm, Hub 376.0 mm. |
| Zulässiges Kippmoment ÷ Moment am Z-Wagen | 2.7 × | 2.0 × | ok | 7.4 N·m am linken Wagen, Platte vor dem Bett; zulässig 20 N·m angenommen. |
| Einlaufschräge der Fachleiste − Durchhang der Gabelspitze | 0.7 mm | 0.5 mm | ok | Durchhang 1.26 mm (Zinke 0.97 mm, Rest Teleskop); Spiel in den Wagen nicht gerechnet. |
| Nutzbares Moment ÷ Moment am Z-Motor | 3.6 × | 3.0 × | ok | NEMA17 mit etwa 0,2 N·m bei Fahrt, zwei Tr8x2 über einen Riemen, Wirkungsgrad 0,3, mit Reibbremse. |
| Nutzbares Moment ÷ Moment am Y-Motor | 4.7 × | 2.0 × | ok | NEMA17 im Dach, 3:1 auf beide Sechskantwellen, Ritzel Ø28.0; 0.5 m/s², 0.5 N je Wagen angenommen. |
| Nutzbares Moment ÷ Moment am X-Motor | 2.1 × | 2.0 × | ok | NEMA11 (28HS51, etwa 0.06 N·m bei Fahrt), Riemenrad 16 Zähne, Gabelwagen über 1:2 an der Mittelstufe. |
---

## 5. Sicherheitshinweise für Aufbau & Betrieb (Kurzfassung)

* **IPA-Waschstation (Abschnitt 5.4):** IPA hat einen Flammpunkt von ca. 12 °C. Dosierung höchstens 3 s (4 ml), 250-ml-Flasche außerhalb der Wanne, Relais über dem PP-Zwischenboden ($Z > 161\text{ mm}$), 5015-Lüfter bläst nach außen, Waschen nur bei Bett-/Plattentemperatur $\le 36\,^\circ\text{C}$.
* **Alle gedruckten Gelenkteile** werden nach dem Messen eines realen **STS3215** freigegeben; bei der ersten Inbetriebnahme Z- und Y-Softlimits sowie `zero_offsets` der 4 Bus-Servos exakt eintragen.

---

## 6. Elektrik und Standard-Beschaltung (SCARA-Option)

> [!NOTE]
> **Abschnitte 6 bis 10 beschreiben noch die SCARA-Option.** Beschaltung, Antriebe, Fahrzeiten, Strom und Aufbau des
> Schrank-Teleskops werden mit seinen Druckteilen nachgetragen. Not-Halt, Pi-Pins und Waschstation gelten für beide.

### 6.1 Aufbau (wirtschaftlichste & konfliktfreie Architektur)

* **12-V-Schiene:** Netzteil **MeanWell LRS-100-12** (12 V / 8,5 A) $\to$ Sicherung **F1 10 A (träge)** $\to$ Verteiler:
  * **F2 2 A:** 12V-Elektromagnet $\varnothing 25 \times 20\text{ mm}$ (geschaltet über MOSFET-Ausgang des Stepper-Boards).
  * **F3 5 A:** USB-Stepper-Controllerboard (2× TMC2209 für Y und Z) + **USB-UART-Servo-Bus-Adapter** (versorgt alle 4 STS3215 in Reihe mit 12 V).
  * **F4 2 A:** Waschstation (2× N20 Walzen, Peristaltikpumpe, 5015 Lüfter über 3× Relais).
  * **F5 1 A:** 5V/3A DC-DC-Wandler für den Tür-Servo **MG90S** (nicht aus der Pi-5V-Schiene speisen).
* **Steuerverbindungen zum Raspberry Pi 5:**
  1. **USB `/dev/ttyACM0` (115200 Bd):** Stepper-Board (`GcodeStepperController`) steuert Y-Schiene, Z-Säule, liest Y/Z-Endschalter (Öffner NC) und schaltet den 12V-Magneten (`M106 S255` / `M107`).
  2. **USB `/dev/ttyUSB0` (1 Mbit/s):** Serieller Bus-Adapter (`Sts3215Bus`) steuert alle 4 STS3215 (ID 1 Schulter, ID 2 Ellbogen, ID 3 Handgelenk, ID 4 Hakenschlitten im Mehrfachumdrehungs-Modus).
  3. **Pi-GPIO-Leiste (40-Pin):** Tür-Servo, Tür-Endschalter, Not-Halt, Taster, Status-LED, Wasch-Relais und die 4 Regal-Lichtschranken (Tabelle 6.3).

### 6.2 Not-Halt

Ein rastender Pilzkopf-Not-Halt-Taster ($\varnothing 22$, Öffner NC) wirkt auf **zwei unabhängigen Wegen**:
1. **Hardware:** Trennt die Treiber-Freigabe (`EN`) am Stepper-Board, das 12V-Waschrelais sowie optional die 12V-Servo-Einspeisung.
2. **Software:** Derselbe Taster liegt auf **BCM 26** (`gpio_hardware`, `estop_pin`). `ScaraHardwareDriver.abort()` schaltet sofort alle 4 STS3215 drehmomentfrei (`TORQUE_ENABLE = 0`), sendet `M84` an das Stepper-Board und stoppt die GPIO-Ausgänge.

Der **Elektromagnet bleibt bei Not-Halt bestromt**, damit eine gegriffene Platte nicht aus der Gabel fällt (`abort()` sendet bewusst kein `M107`). Fällt die 12-V-Versorgung komplett aus, ruht die Platte weiterhin auf den Aluzinken der Gabel (anders als beim alten Portal hängt sie nicht nur am Magneten!).

### 6.3 Pins am Raspberry Pi

| Signal | BCM | Pin | Richtung | Funktion |
| :--- | ---: | ---: | :---: | :--- |
| `door_servo` | 18 | 12 | PWM | Tür-Servo MG90S (Hardware-PWM) |
| `door_endstop_open` | 23 | 16 | in | Endschalter Tür offen |
| `door_endstop_closed` | 24 | 18 | in | Endschalter Tür zu |
| `plate_sensor` | 25 | 22 | in | Platte liegt plan auf dem Heizbett |
| `estop` | 26 | 37 | in | Not-Halt-Taster (Öffner), Software-Pfad |
| `button_ack` | 16 | 36 | in | Quittiertaste |
| `button_pause` | 20 | 38 | in | Pause-Taste |
| `status_led` | 21 | 40 | out | Status-LED |
| `washer_roller` | 19 | 35 | out | Relais Walzenmotor N20 |
| `washer_fan` | 13 | 33 | out | Relais Trocknungsgebläse |
| `washer_pump` | 6 | 31 | out | Relais Peristaltikpumpe (früher BCM 26, doppelt mit dem Not-Halt) |
| `slot1_sensor` | 4 | 7 | in | Gabellichtschranke Fach 1 |
| `slot2_sensor` | 5 | 29 | in | Gabellichtschranke Fach 2 |
| `slot3_sensor` | 12 | 32 | in | Gabellichtschranke Fach 3 |
| `slot4_sensor` | 7 | 26 | in | Gabellichtschranke Fach 4 |

---

## 7. Antriebe und Referenzfahrt (SCARA)

### 7.1 Antriebe (2× NEMA17 Stepper)

| Achse | Schritte/mm | Auflösung | Drehzahl | Schrittfrequenz | Moment nötig | Moment nutzbar | Reserve |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Y Tischschiene | 80.0 | 12.5 µm | 300 U/min | 16.0 kHz | 0.014 N·m | 0.15 N·m | 10.6 × |
| Z Säule (1 Spindel) | 1600.0 | 0.6 µm | 450 U/min | 24.0 kHz | 0.044 N·m | 0.15 N·m | 3.4 × |

### 7.2 Bus-Servos (4× Feetech STS3215 am USB-UART-Bus)

| Bus-ID | Achse | Gelenk / Aufgabe | Dauermoment | Haltemoment | Auflösung |
| :---: | :--- | :--- | ---: | ---: | ---: |
| 1 | Schulter-Servo | Z-Wagen ↔ oberes Glied (L1 = 180 mm) | 0.98 N·m | 2.94 N·m | 4096 Schritte/U |
| 2 | Ellbogen-Servo | oberes ↔ unteres Glied (L2 = 180 mm) | 0.98 N·m | 2.94 N·m | 4096 Schritte/U |
| 3 | Handgelenk-Servo | unteres Glied ↔ Gabelträger | 0.98 N·m | 2.94 N·m | 4096 Schritte/U |
| 4 | Hakenschlitten-Servo | Gabel-Riemen GT2 20T (Hub 263 mm) | 0.98 N·m | 2.94 N·m | 4096 Schritte/U |

**Selbsthemmung Z-Säule:** Steigungswinkel **Tr8×2** beträgt $5{,}2^\circ$. Bei geschmierter Mutter ($\mu = 0{,}05$) dreht die bewegte Last ($2{,}8\text{ kg}$) mit $0{,}0039\text{ N}\cdot\text{m}$ zurück. Die eingestellte **Reibbremse** (**M18**, $0{,}009\text{ N}\cdot\text{m}$) hält die einzelne Säule bei Not-Halt mit mehr als doppelter Reserve, während der Z-Motor sie mit $3{,}4\times$ Reserve überwindet.

### 7.3 Referenzfahrt (`POST /api/v1/fleet/plate-station/home`)

1. Hakenschlitten (ID 4) auf $0\text{ mm}$ einziehen.
2. **Z-Säule** nach oben auf den oberen Endschalter (`G28 Z` $\to Z = 292\text{ mm}$).
3. **Y-Tischschiene** nach hinten auf den Home-Endschalter (`G28 Y` $\to Y = 400\text{ mm}$).
4. **SCARA-Gelenke** auf Parkwinkel ($0^\circ, -140^\circ, +140^\circ$), danach Z auf Wechselhöhe $Z = 220\text{ mm}$.

---

## 8. Fahrzeiten SCARA (leeres Fach 1, frische Platte in Fach 2)

| Nr. | Phase | Dauer | Bewegt |
| :---: | :--- | ---: | :--- |
| 1 | Tür öffnet | 2.2 s | Tür-Servo MG90S |
| 2 | Bett fährt auf Wechselhöhe | 9.0 s | Drucker, Y-Schiene, Arm |
| 3 | Arm vor den Drucker | 3.0 s | Schulter, Ellbogen, Handgelenk, Haken |
| 4 | Alte Platte herausziehen | 2.8 s | Haken, Magnet, Arm |
| 5 | Zum Plattenregal | 2.8 s | Arm, Z-Spindel |
| 6 | Alte Platte ablegen | 2.8 s | Haken, Magnet, Arm |
| 7 | Zur frischen Platte | 2.8 s | Z-Spindel |
| 8 | Frische Platte holen | 2.8 s | Haken, Magnet, Arm |
| 9 | Zurück zum Drucker | 2.0 s | Arm, Z-Spindel |
| 10 | Platte auf das Bett legen | 2.8 s | Haken, Magnet, Arm |
| 11 | Parken, Tür schließt | 12.0 s | Y-Schiene, Arm, Tür-Servo, Drucker |
| | **Summe (SCARA)** | **44.8 s** | inkl. 11 Phasen |

---

## 9. Stromversorgung (12 V, Netzteil LRS-100-12 · 8,5 A)

### 9.1 SCARA-Auslegung (aktuell)

| Fall | Strom | Auslastung | Reserve 25 % |
| :--- | ---: | ---: | :---: |
| Wechsel (2× Stepper, 4× STS3215, Magnet) | 4.7 A | 55 % | ok |
| Waschen (Stepper/Servos haltend, Waschstation) | 3.35 A | 39 % | ok |
| Tür öffnen (Stepper/Servos haltend, MG90S) | 1.65 A | 19 % | ok |
| Alles gleichzeitig (nicht vorgesehen) | 7.3 A | 86 % | nein |

### 9.2 Referenzwerte der früheren Portal-Auslegung (Vergleich `plate_changer_plan.py`)

Früheres 4-Stepper-Portal (`45.8 s` Zyklus, **45.8 s** Referenzsumme):

| Fall | Strom | Auslastung | Reserve 25 % |
| :--- | ---: | ---: | :---: |
| Wechsel (alle Achsen und Magnet) | 4.1 A | 48 % | ok |
| Waschen (Achsen stehen unter Strom) | 3.85 A | 45 % | ok |
| Tür öffnen (Achsen stehen unter Strom) | 2.15 A | 25 % | ok |
| Alles gleichzeitig (nicht vorgesehen) | 6.7 A | 79 % | nein |

---

## 10. Aufbau und Inbetriebnahme

### 10.1 Reihenfolge

1. **Turm** (Baugruppe 2 und 4): Profile, Zwischenboden, Deckplatte, Fachkämme, Waschwanne auf Sockeln.
2. **SCARA-Tischschiene & Z-Säule** (Baugruppe 3): 350-mm-Tischschiene exakt parallel zum Drucker (`X = 243 mm`), Schienenwagen, 2040-Säule, MGN12H-Z-Schiene, Tr8×2-Spindel mit Reibbremse.
3. **SCARA-Arm & Gabel**: 608ZZ-Lager einsetzen, Armglieder + Gabelträger + Aluzinken + Hakenschlitten montieren, **4× STS3215 Nullpunkte (`zero_offsets`) im ausgebauten Zustand über Bus-ID 1–4 einmessen**.
4. **Türöffner** (Baugruppe 1) am Drucker anbringen (MG90S vorab per `gpio_mechanik.py servo 90` prüfen).
5. **Elektrik & Software-Freigabe**: Verkabelung ohne Motoren durchmessen, dann in PrintLab über `POST /api/v1/fleet/plate-station/driver` (`mode: "hardware"`, `calibrated: true`) aktivieren und `POST /api/v1/fleet/plate-station/home` testen.

### 10.2 Prüfungen vor dem ersten automatischen Wechsel

| Nr. | Prüfung | Bestanden, wenn |
| :---: | :--- | :--- |
| 1 | Sicherungen und Spannung | 12 V ± 0,3 V an der Verteilung, kein Kurzschluss |
| 2 | Not-Halt (Hardware & Software) | Taster drücken: Stepper (`M84`) und 4× STS3215 (`TORQUE_ENABLE = 0`) stromlos, Waschrelais fällt ab, Magnet bleibt an |
| 3 | Endschalter (Y & Z) | Jeder Öffner-Schalter von Hand auslösen: Stepper-Board meldet `TRIGGERED`; Kabel abziehen gilt als ausgelöst |
| 4 | Bus-Servos (ID 1–4) | `Sts3215Bus.ping(1..4)` erfolgreich; Nullpunkt und Drehrichtung jedes Gelenks vor Montage der Hörner geprüft |
| 5 | Referenzfahrt (`home`) | Hakenschlitten 0 mm $\to$ Z oben ($292\text{ mm}$) $\to$ Y hinten ($400\text{ mm}$) $\to$ Parkwinkel $(0^\circ, -140^\circ, +140^\circ)$ |
| 6 | Z-Säule mit Last & Bremse | 2,8 kg am Z-Wagen: Fahrt $95 \to 290\text{ mm}$ ohne Schrittverlust; Strom aus: Z-Wagen bleibt trocken wie geschmiert stehen |
| 7 | Magnet & Gabel-Einzug | Hakenschlitten zieht volle 257-mm-Platte sauber über die Vorderkante auf die Gabel |
| 8 | Tür | Öffnungswinkel $115^\circ$ + Endschalter „offen“ + P2S-Türsensor „zu“ geprüft; Schienenwagen bleibt $\ge 16{,}5\text{ mm}$ außerhalb Türbogen |
| 9 | Trockenlauf | Kompletter Wechsel mit Probeplatte (ohne Druck), **Hand am Not-Halt**, drei Mal |
| 10 | Waschen | Mit 2 ml Wasser statt IPA, dann mit IPA; Ablauf, Sammelflasche und Abluft prüfen |
