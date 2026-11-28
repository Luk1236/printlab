from datetime import datetime

from sqlalchemy import DateTime, Float, ForeignKey, String, func
from sqlalchemy.orm import Mapped, mapped_column

from backend.app.core.database import Base


class SpoolUsageHistory(Base):
    """Record of filament consumption for a spool during a print.

    One row is written per consumption event. Several rows per
    ``(spool_id, archive_id)`` are legitimate — reprints share the archive
    (#1378) and a tray-switch print can legitimately debit the same spool from
    two segments — so there is intentionally **no** unique constraint on
    ``(spool_id, archive_id)``; dedup of a *replayed* completion is done by the
    usage tracker in-process (T7a-01).
    """

    __tablename__ = "spool_usage_history"

    id: Mapped[int] = mapped_column(primary_key=True)
    spool_id: Mapped[int] = mapped_column(ForeignKey("spool.id", ondelete="CASCADE"))
    printer_id: Mapped[int | None] = mapped_column(ForeignKey("printers.id", ondelete="SET NULL"))
    print_name: Mapped[str | None] = mapped_column(String(500))
    archive_id: Mapped[int | None] = mapped_column(ForeignKey("print_archives.id"), nullable=True)
    weight_used: Mapped[float] = mapped_column(Float, default=0)
    # Share of the spool's label weight this booking represents, in percent
    # with **one decimal place** (T7a-07). Was an Integer rounded to a whole
    # percent — small tray-split segments (< 0.5 %) used to round to 0 and the
    # rounding error compounded across a print. SQLite stores floats as they
    # are and needs no column migration; PostgreSQL needs
    # ``ALTER TABLE spool_usage_history ALTER COLUMN percent_used
    # TYPE double precision`` (see the T7a handover report).
    percent_used: Mapped[float] = mapped_column(Float, default=0)
    status: Mapped[str] = mapped_column(String(20), default="completed")  # completed/failed/aborted
    cost: Mapped[float | None] = mapped_column(Float)  # Calculated cost for this usage event
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
