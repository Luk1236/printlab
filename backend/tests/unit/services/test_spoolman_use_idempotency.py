"""Unit-Tests am SpoolmanClient für T7b-02 (idempotente Buchung) und
T7b-08 (kurzlebiger Tag-Match-Cache).

``use_spool_idempotent`` ist die Quittierungsstrecke der Usage-Outbox: 5xx
und Netzfehler werden mit Backoff wiederholt, 4xx nicht (Spoolman hat abgelehnt,
Wiederholen ändert die Antwort nicht), und ein Spoolman-seitiger
``bambu_last_use_note``-Eintrag verhindert den Doppel-Debit eines Prozesses,
der zwischen PUT und eigener Buchführung starb.
"""

from unittest.mock import AsyncMock, Mock, patch

import httpx
import pytest

from backend.app.services.spoolman import (
    BAMBU_LAST_USE_NOTE_KEY,
    SpoolmanClient,
    SpoolmanClientError,
    SpoolmanUnavailableError,
)


def _client() -> SpoolmanClient:
    return SpoolmanClient("http://localhost:7912")


@pytest.mark.asyncio
class TestUseSpoolIdempotent:
    async def test_charges_when_the_note_is_absent(self):
        client = _client()
        client.get_spool = AsyncMock(return_value={"id": 42, "extra": {"tag": '"AAAA"'}})
        client.use_spool = AsyncMock(return_value={"id": 42})
        client.merge_spool_extra = AsyncMock(return_value={"id": 42})

        charged = await client.use_spool_idempotent(42, 12.5, "printlab:7:slot:1")

        assert charged is True
        client.use_spool.assert_awaited_once_with(42, 12.5)
        # The quittung lands in extra — payload-driven field registration.
        client.merge_spool_extra.assert_awaited_once_with(42, {BAMBU_LAST_USE_NOTE_KEY: '"printlab:7:slot:1"'})

    async def test_skips_when_the_note_matches(self):
        """The debit already went through (previous attempt died before its
        own bookkeeping) — skip and report False."""
        client = _client()
        client.get_spool = AsyncMock(return_value={"id": 42, "extra": {BAMBU_LAST_USE_NOTE_KEY: '"printlab:7:slot:1"'}})
        client.use_spool = AsyncMock()

        charged = await client.use_spool_idempotent(42, 12.5, "printlab:7:slot:1")

        assert charged is False
        client.use_spool.assert_not_called()

    async def test_retries_5xx_with_backoff(self):
        """A 5xx on the debit is retried — Spoolman was down, not refusing."""
        client = _client()
        client.get_spool = AsyncMock(return_value={"id": 42, "extra": {}})
        client.merge_spool_extra = AsyncMock(return_value={"id": 42})

        responses = []
        for status in (502, 503, 200):
            response = Mock(status_code=status)
            if status == 200:
                response.json = Mock(return_value={"id": 42})
            responses.append(response)

        async def put(url, json=None):
            response = responses.pop(0)
            if response.status_code != 200:
                error = Mock(status_code=response.status_code, text="oops")
                raise httpx.HTTPStatusError(f"{response.status_code}", request=Mock(), response=error)
            return response

        client._get_client = AsyncMock(return_value=AsyncMock(get=AsyncMock(return_value=responses[0]), put=put))
        with (
            patch.object(client, "get_spool", AsyncMock(return_value={"id": 42, "extra": {}})),
            patch("backend.app.services.spoolman.asyncio.sleep", AsyncMock()) as sleep,
        ):
            charged = await client.use_spool_idempotent(42, 12.5, "printlab:7:slot:1")
        assert charged is True
        assert sleep.await_count == 2  # two 5xx attempts retried

    async def test_does_not_retry_4xx(self):
        """4xx is a refusal (negative remaining, deleted spool) — no retry."""
        client = _client()
        client.get_spool = AsyncMock(return_value={"id": 42, "extra": {}})

        error = Mock(status_code=422, text="remaining would go negative")

        async def put(url, json=None):
            # A real Spoolman answers 422 without raising; use_spool reads
            # the status itself, so return the answer rather than raising.
            return error

        inner = AsyncMock(put=put)
        client._get_client = AsyncMock(return_value=inner)
        with (
            patch("backend.app.services.spoolman.asyncio.sleep", AsyncMock()) as sleep,
            pytest.raises(SpoolmanClientError),
        ):
            await client.use_spool_idempotent(42, 9999.0, "printlab:7:slot:1")
        sleep.assert_not_called()


@pytest.mark.asyncio
class TestTagCache:
    async def test_second_lookup_without_new_listing(self):
        """T7b-08: one Spoolman listing, two matches within the TTL."""
        client = _client()
        spools = [{"id": 5, "extra": {"tag": '"AAAA"'}}]
        client.get_spools = AsyncMock(return_value=spools)

        assert (await client.find_spool_by_tag("AAAA"))["id"] == 5
        assert (await client.find_spool_by_tag("AAAA"))["id"] == 5
        client.get_spools.assert_awaited_once()

    async def test_write_invalidates_the_cache(self):
        client = _client()
        listing_one = [{"id": 5, "extra": {}}]
        listing_two = [{"id": 6, "extra": {"tag": '"AAAA"'}}]
        client.get_spools = AsyncMock(side_effect=[listing_one, listing_two])
        client.get_spool = AsyncMock(return_value={"id": 6, "extra": {}})
        client.update_spool_full = AsyncMock(return_value={"id": 6})

        assert await client.find_spool_by_tag("AAAA") is None
        await client.merge_spool_extra(6, {"tag": '"AAAA"'})
        assert (await client.find_spool_by_tag("AAAA"))["id"] == 6
        client.get_spools.assert_awaited()

    async def test_callers_listing_bypasses_the_cache(self):
        """cached_spools callers keep the old semantics: never read, never
        populated."""
        client = _client()
        client.get_spools = AsyncMock(return_value=[])
        cached = [{"id": 5, "extra": {"tag": '"AAAA"'}}]

        assert (await client.find_spool_by_tag("AAAA", cached_spools=cached))["id"] == 5
        client.get_spools.assert_not_called()
        assert client._tag_cache == {}
