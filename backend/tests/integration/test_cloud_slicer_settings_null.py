"""Die Bambu Cloud liefert für leere Preset-Bereiche null statt {} oder []: Das gab einen 500-Fehler (Pi, 27.11.2026)."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
@pytest.mark.integration
async def test_cloud_settings_tolerate_null_sections(async_client: AsyncClient):
    cloud = MagicMock(is_authenticated=True)
    cloud.close = AsyncMock()
    cloud.get_slicer_settings = AsyncMock(
        return_value={
            "filament": None,
            "printer": {"private": None, "public": None},
            "print": {"private": [{"setting_id": "P1", "name": "Mein Profil"}], "public": None},
        }
    )
    with patch("backend.app.api.routes.cloud.build_authenticated_cloud", AsyncMock(return_value=cloud)):
        response = await async_client.get("/api/v1/cloud/settings")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["filament"] == [] and body["printer"] == []
    assert [s["name"] for s in body["process"]] == ["Mein Profil"]
