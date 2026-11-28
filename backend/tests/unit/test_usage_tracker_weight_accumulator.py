"""Atomic spool weight accumulator (T7a-04).

The booking sites used to do ORM read-modify-write
(``spool.weight_used = (spool.weight_used or 0) + g``); a concurrent writer —
a manual weight edit, the live-rest%-force-sync, another printer on the same
spool — committing between the read and the write dropped its debit. The
accumulator does ``UPDATE ... SET weight_used = COALESCE(weight_used, 0) + :g``
server-side, so two debits on one row always sum.
"""

from datetime import datetime, timezone

import pytest
from sqlalchemy import select

from backend.app.models.spool import Spool
from backend.app.services.usage_tracker import _charge_spool

pytestmark = pytest.mark.unit

NOW = datetime(2026, 11, 27, 12, 0, 0, tzinfo=timezone.utc)


def _spool(**kwargs) -> Spool:
    defaults = {
        "material": "PLA",
        "label_weight": 1000,
        "cost_per_kg": 25.0,
        "rgba": "616777FF",
        "weight_used": 0.0,
    }
    defaults.update(kwargs)
    return Spool(**defaults)


class TestTheAccumulator:
    @pytest.mark.asyncio
    async def test_two_chunks_add_up_instead_of_overwriting_each_other(self, db_session):
        """The point of the change: the second debit adds to the first's total, not to a stale read."""
        spool = _spool()
        db_session.add(spool)
        await db_session.commit()

        await _charge_spool(db_session, spool.id, 12.5, NOW)
        # Simulates a second writer committing its read-modify-write between
        # our two debits — with the ORM RMW, whoever committed last won.
        spool.weight_used = 112.5
        await db_session.commit()

        await _charge_spool(db_session, spool.id, 5.0, NOW)
        await db_session.commit()
        await db_session.refresh(spool)

        assert spool.weight_used == 117.5
        assert spool.last_used == NOW.replace(tzinfo=None)

    @pytest.mark.asyncio
    async def test_the_total_survives_a_round_trip_through_the_database(self, db_session):
        spool = _spool()
        db_session.add(spool)
        await db_session.commit()

        for grams in (10.0, 20.0, 33.333):
            await _charge_spool(db_session, spool.id, grams, NOW)
        await db_session.commit()

        row = (await db_session.execute(select(Spool).where(Spool.id == spool.id))).scalar_one()
        assert row.weight_used == pytest.approx(63.333)
        assert row.last_used == NOW.replace(tzinfo=None)
