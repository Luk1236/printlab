from datetime import datetime

from sqlalchemy import DateTime, Float, ForeignKey, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column

from backend.app.core.database import Base


class PrintWaste(Base):
    """Spülabfall einer archivierten Druckdatei, einmal aus ihrem G-Code gemessen (``services/filament_waste.py``).

    Auch einfarbige und unlesbare Dateien bekommen eine Zeile (``changes`` 0), damit sie nur einmal angesehen werden.
    """

    __tablename__ = "print_waste"

    archive_id: Mapped[int] = mapped_column(ForeignKey("print_archives.id", ondelete="CASCADE"), primary_key=True)
    # Die gemessene Datei. SQLite räumt beim Löschen eines Archivs nicht mit auf und vergibt dessen id neu; eine
    # Messung gilt deshalb nur, solange beides passt.
    file_path: Mapped[str] = mapped_column(String(500))
    changes: Mapped[int] = mapped_column(Integer, default=0)
    flush_grams: Mapped[float] = mapped_column(Float, default=0.0)
    tower_grams: Mapped[float] = mapped_column(Float, default=0.0)
    # Weniger Spülabfall, wenn je Schicht in der günstigsten Farbreihenfolge gedruckt würde
    order_saving_grams: Mapped[float] = mapped_column(Float, default=0.0)
    # Teuerster Farbwechsel des Drucks: "#FFFFFF>#000000"
    worst_change: Mapped[str | None] = mapped_column(String(32))
    worst_change_grams: Mapped[float] = mapped_column(Float, default=0.0)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
