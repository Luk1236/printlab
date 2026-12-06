"""Tests für Paket 3 (ONNX-URL-Installer & Katalog, Queue-Material-Precheck + CSV, Archive-Helper)."""

from __future__ import annotations

import hashlib
import json

import httpx
import pytest


@pytest.mark.asyncio
async def test_onnx_catalog_and_verified_url_installer(async_client, monkeypatch, tmp_path):
    from backend.app.services import edge_vision_pipeline

    model_dest = tmp_path / "spaghetti.onnx"
    monkeypatch.setattr(edge_vision_pipeline, "DEFAULT_ONNX_MODEL_PATH", model_dest)

    cat_resp = await async_client.get("/api/v1/error-help/edge/models/catalog")
    assert cat_resp.status_code == 200
    models = cat_resp.json()["models"]
    # Nur Einträge mit öffentlicher HTTPS-Adresse und fester Prüfsumme gehören in den Katalog.
    for model in models:
        assert str(model["default_url"]).startswith("https://")
        assert len(str(model["sha256"] or "")) == 64

    payload = b"ONNX-BINARY-TEST-MODEL-CONTENT"
    good_sha = hashlib.sha256(payload).hexdigest()

    def ok_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=payload)

    res = await edge_vision_pipeline.install_onnx_model_from_url(
        "https://huggingface.co/datasets/obico/test.onnx",
        expected_sha256=good_sha,
        target_path=model_dest,
        transport=httpx.MockTransport(ok_handler),
    )
    assert res["onnx_model_present"] is True
    assert res["sha256"] == good_sha
    assert model_dest.read_bytes() == payload

    # Falsche Prüfsumme lehnt Installation sauber ab
    with pytest.raises(ValueError, match="SHA-256"):
        await edge_vision_pipeline.install_onnx_model_from_url(
            "https://huggingface.co/datasets/obico/test.onnx",
            expected_sha256="0" * 64,
            target_path=model_dest,
            transport=httpx.MockTransport(ok_handler),
        )

    # Ohne Prüfsumme wird gar nicht erst geladen
    with pytest.raises(ValueError, match="Pflicht"):
        await edge_vision_pipeline.install_onnx_model_from_url(
            "https://huggingface.co/datasets/obico/test.onnx",
            target_path=model_dest,
            transport=httpx.MockTransport(ok_handler),
        )

    # SSRF-Schutz greift auf /model/install über die API-Route
    bad_ssrf = await async_client.post(
        "/api/v1/error-help/edge/model/install",
        json={"url": "http://127.0.0.1:9999/evil.onnx", "expected_sha256": "0" * 64},
    )
    assert bad_ssrf.status_code == 400


@pytest.mark.asyncio
async def test_queue_material_precheck_and_reorder_csv(async_client, db_session):
    from backend.app.models.archive import PrintArchive
    from backend.app.models.print_queue import PrintQueueItem
    from backend.app.models.spool import Spool

    archive_pla = PrintArchive(
        filename="pla_part.gcode.3mf",
        file_path="archive/pla_part.gcode.3mf",
        file_size=1024,
        filament_used_grams=400.0,
        filament_type="PLA",
    )
    archive_petg = PrintArchive(
        filename="=SUM(1,2)_petg.gcode.3mf",
        file_path="archive/petg_part.gcode.3mf",
        file_size=1024,
        filament_used_grams=650.0,
        filament_type="=PETG",
    )
    db_session.add_all([archive_pla, archive_petg])
    await db_session.commit()
    await db_session.refresh(archive_pla)
    await db_session.refresh(archive_petg)

    # Aktive Spulen: 500 g PLA frei (ausreichend für 400 g), 200 g =PETG frei (Engpass für 650 g!)
    db_session.add_all(
        [
            Spool(material="PLA", label_weight=1000, weight_used=500.0),
            Spool(material="=PETG", label_weight=1000, weight_used=800.0),
        ]
    )
    db_session.add_all(
        [
            PrintQueueItem(archive_id=archive_pla.id, position=0, status="pending"),
            PrintQueueItem(
                archive_id=archive_petg.id,
                position=1,
                status="pending",
                required_filament_types=json.dumps(["=PETG"]),
            ),
        ]
    )
    await db_session.commit()

    resp = await async_client.get("/api/v1/queue-precheck")
    assert resp.status_code == 200
    body = resp.json()
    assert body["queued_jobs_count"] == 2
    assert body["ready_for_overnight"] is False
    assert body["shortages_count"] == 1
    by_mat = {r["material"]: r for r in body["materials"]}
    assert by_mat["PLA"]["status"] == "ok"
    assert by_mat["=PETG"]["status"] == "shortage"
    assert by_mat["=PETG"]["deficit_grams"] == pytest.approx(450.0)

    csv_resp = await async_client.get("/api/v1/queue-precheck/reorder.csv")
    assert csv_resp.status_code == 200
    assert csv_resp.text.startswith("\ufeffMaterial;Benoetigt_g;")
    assert "'=PETG;650.0;200.0;450.0;shortage" in csv_resp.text
