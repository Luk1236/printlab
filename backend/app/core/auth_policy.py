"""Vorgeschriebene Anmeldung (``PRINTLAB_REQUIRE_AUTH``).

Ab Werk ist die Anmeldung Pflicht: Solange keine eingerichtet ist, ist die Schnittstelle gesperrt; nur die Einrichtung
selbst und die Versionsabfrage bleiben erreichbar, und die Einrichtung lässt sich nicht ohne Administrator und Passwort
abschließen. ``PRINTLAB_REQUIRE_AUTH=0`` (oder ``false``/``no``/``off``) schaltet das bewusst ab und stellt das
Verhalten von Bambuddy her, in dem PrintLab offen im Netz steht, bis jemand die Anmeldung einschaltet.
"""

from __future__ import annotations

import os

SETUP_HINT = "Die Anmeldung muss zuerst eingerichtet werden (Seite /setup)."

_TRUTHY = {"1", "true", "yes", "on"}


def is_required() -> bool:
    value = os.environ.get("PRINTLAB_REQUIRE_AUTH", "").strip().lower()
    if value:
        return value in _TRUTHY
    return True
