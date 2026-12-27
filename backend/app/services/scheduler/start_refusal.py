"""Der Drucker lehnt einen Auftrag ab: was er dazu meldet (#3886).

Ein Drucker, der die Datei selbst nicht annimmt (etwa HMS 0502-4014 „Datei unvollständig“), antwortet auf den
Startbefehl mit ``FAILED``. Früher wartete die Überwachung dann das ganze Zeitfenster ab und schickte dieselbe Datei
erneut. Jetzt schlägt der Auftrag sofort fehl, mit dem Text, den der Drucker dazu liefert.
"""

from __future__ import annotations

from backend.app.services.bambu_mqtt import HMS_MQTT_VERIFY_FAILED


def format_fault_code(full_code: str) -> str:
    """Fehlercode in der Schreibweise des Druckerbildschirms: ``05024014`` wird ``0502-4014``."""
    return "-".join(full_code[i : i + 4] for i in range(0, len(full_code), 4))


def fault_codes(status) -> frozenset[str]:
    """Alle Fehlercodes, die der Druckerstand gerade enthält."""
    return frozenset(
        err.full_code for err in getattr(status, "hms_errors", None) or [] if getattr(err, "full_code", "")
    )


def start_failure_faults(status, pre_codes: frozenset[str] = frozenset()) -> list:
    """Die höchstens drei Fehler, die die Meldung nennt.

    Neue Fehler gehen vor solchen, die schon vor dem Senden anstanden (``pre_codes``), darunter wieder die, die den
    Druck stoppen (Stufe 1). Die abgelehnte Befehlsprüfung hat ihren eigenen Weg (#2732) und wird nie genannt.
    """
    faults = [
        err
        for err in getattr(status, "hms_errors", None) or []
        if getattr(err, "full_code", "") and err.full_code != HMS_MQTT_VERIFY_FAILED
    ]
    faults = [err for err in faults if err.full_code not in pre_codes] or faults
    stopping = [err for err in faults if getattr(err, "severity", 0) == 1]
    return (stopping or faults)[:3]


def start_failure_message(status, pre_codes: frozenset[str] = frozenset()) -> str:
    """Fehlertext des Auftrags, wenn der Drucker den Start mit ``FAILED`` beantwortet hat."""
    quoted = start_failure_faults(status, pre_codes)
    if not quoted:
        return (
            "The printer refused to start the print and reported no error code. "
            "Check the printer's screen, then start the job again."
        )
    parts = []
    for err in quoted:
        text = f"HMS {format_fault_code(err.full_code)}"
        description = getattr(err, "description", None)
        parts.append(f"{text}: {description}" if description else text)
    return (
        f"The printer refused to start the print ({'; '.join(parts)}). "
        "Sending the same file again would be refused the same way."
    )


class FailedWatch:
    """Erkennt ein ``FAILED``, das die Antwort auf genau diesen Start ist.

    Ein ``FAILED`` vom vorigen Druck steht dort, bis der Drucker die neue Datei annimmt. Es zählt deshalb erst,
    nachdem der Drucker seit dem Senden einen anderen Zustand gezeigt hat.
    """

    def __init__(self, pre_state: str | None):
        self._left_failed = pre_state != "FAILED"
        self.status = None

    def seen(self, status) -> bool:
        """Einen abgefragten Stand auswerten; True, sobald der Drucker den Start abgelehnt hat."""
        if status.state != "FAILED":
            self._left_failed = True
        elif self._left_failed:
            self.status = status
            return True
        return False
