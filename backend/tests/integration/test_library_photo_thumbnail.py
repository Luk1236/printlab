"""Integration tests for promoting a printed-result photo to a library card thumbnail."""

from __future__ import annotations

import io
from pathlib import Path

import pytest
from httpx import AsyncClient
from PIL import Image

from backend.app.core.config import settings as app_settings
from backend.app.models.library import LibraryFile
from backend.app.utils.library_paths import library_photos_dir


def _png_bytes(size: tuple[int, int] = (240, 180)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, "#00ae42").save(buf, "PNG")
    return buf.getvalue()


@pytest.fixture
def isolated_storage(monkeypatch, tmp_path):
    monkeypatch.setattr(app_settings, "base_dir", tmp_path)
    monkeypatch.setattr(app_settings, "archive_dir", tmp_path / "archive")
    return tmp_path


@pytest.mark.asyncio
@pytest.mark.integration
async def test_set_photo_as_thumbnail_creates_cover_and_rejects_unknown(
    async_client: AsyncClient, db_session, isolated_storage
):
    photo_name = "abcd1234.png"
    row = LibraryFile(
        filename="benchy.stl",
        file_path="archive/library/files/benchy.stl",
        file_type="stl",
        file_size=1234,
        photos=[photo_name],
    )
    db_session.add(row)
    await db_session.commit()
    await db_session.refresh(row)

    photos_dir = library_photos_dir(row.id)
    photos_dir.mkdir(parents=True, exist_ok=True)
    (photos_dir / photo_name).write_bytes(_png_bytes())

    resp = await async_client.post(f"/api/v1/library/files/{row.id}/photos/{photo_name}/set-thumbnail")
    assert resp.status_code == 200, resp.text
    payload = resp.json()
    assert payload["status"] == "ok"
    assert payload["thumbnail_path"]

    await db_session.refresh(row)
    assert row.thumbnail_path == payload["thumbnail_path"]
    assert (Path(isolated_storage) / row.thumbnail_path).is_file()

    missing_resp = await async_client.post(f"/api/v1/library/files/{row.id}/photos/nope.png/set-thumbnail")
    assert missing_resp.status_code == 404
