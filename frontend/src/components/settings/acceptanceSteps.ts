/** Was am Drucker zu tun ist und woran man erkennt, dass es klappt. Reihenfolge: vom Harmlosen zum Aufwendigen. */
export const ACCEPTANCE_STEPS: Record<string, { de: [string, string, string]; en: [string, string, string] }> = {
  emergency_stop: {
    de: ['Not-Halt', 'Kleinen Testdruck starten und in PrintLab den Not-Halt drücken.', 'Der Drucker hält sofort an und PrintLab zeigt den Druck als abgebrochen.'],
    en: ['Emergency stop', 'Start a small test print and press the emergency stop in PrintLab.', 'The printer stops at once and PrintLab shows the print as cancelled.'],
  },
  pause_notice: {
    de: ['Meldung „Druck pausiert“', 'In den Benachrichtigungen einschalten und einen Druck am Drucker anhalten.', 'Die Meldung kommt einmal an und nennt den Grund.'],
    en: ['“Print paused” message', 'Switch it on under notifications and pause a print at the printer.', 'The message arrives once and names the reason.'],
  },
  fault_ignore: {
    de: ['Fehler vorab ignorieren', '„Falsche Druckplatte“ einschalten, für eine andere Platte slicen als eingelegt ist und starten.', 'Der Druck läuft ohne Nachfrage weiter und der Fehler steht unter „Zuletzt ignoriert“.'],
    en: ['Ignore errors in advance', 'Switch on “Wrong build plate”, slice for a different plate than the one loaded, and start.', 'The print continues without asking and the error is listed under “Recently ignored”.'],
  },
  build_plates: {
    de: ['Eigene Druckplatten', 'Platte mit eigener Betttemperatur anlegen, damit slicen und drucken.', 'Der Drucker heizt auf die eigene Temperatur und PrintLab zeigt die Platte als eingelegt.'],
    en: ['My build plates', 'Add a plate with its own bed temperature, slice with it, and print.', 'The printer heats to that temperature and PrintLab shows the plate as loaded.'],
  },
  loaded_first: {
    de: ['Eingelegtes zuerst', 'In der Warteschlange einschalten und zwei Aufträge einreihen, von denen nur der zweite zum eingelegten Filament passt.', 'Der passende Auftrag startet zuerst.'],
    en: ['Loaded filament first', 'Switch it on in the queue and add two jobs of which only the second matches the loaded filament.', 'The matching job starts first.'],
  },
  object_layout: {
    de: ['Objekte drehen, verschieben und kopieren', 'Beim Slicen ein Teil drehen und zwei Kopien wählen, dann drucken.', 'Lage und Anzahl auf der Platte stimmen mit der Vorschau überein.'],
    en: ['Rotate, move and copy objects', 'Rotate a part and choose two copies when slicing, then print.', 'Position and number on the plate match the preview.'],
  },
  small_tower: {
    de: ['Kleiner Spülturm', 'Kleines zweifarbiges Teil mit kleinem Spülturm drucken.', 'Der Turm bleibt stehen, die Düse streift ihn nicht und die Farben sind sauber.'],
    en: ['Small prime tower', 'Print a small two-colour part with the small prime tower.', 'The tower stays up, the nozzle does not touch it, and the colours are clean.'],
  },
  support_interface: {
    de: ['Stützen mit Trennschicht', 'PLA-Teil mit PETG als Trennschicht drucken.', 'Die Stützen lassen sich von Hand lösen und die Unterseite ist glatt.'],
    en: ['Supports with a separating layer', 'Print a PLA part with PETG as the separating layer.', 'The supports come off by hand and the underside is smooth.'],
  },
  spool_backup: {
    de: ['Ersatzrolle', 'Ersatzfach festlegen und eine fast leere Rolle leer laufen lassen.', 'Der Drucker wechselt von selbst ins Ersatzfach und druckt weiter.'],
    en: ['Backup spool', 'Set a backup slot and let an almost empty spool run out.', 'The printer switches to the backup slot by itself and continues.'],
  },
  print_rest: {
    de: ['Rest drucken', 'Einen Druck auf halber Höhe abbrechen, die Höhe messen und den Rest drucken.', 'Der Rest passt bündig auf das untere Teil.'],
    en: ['Print the rest', 'Cancel a print halfway, measure its height, and print the rest.', 'The rest sits flush on the lower part.'],
  },
};
