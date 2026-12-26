"""Rest drucken: Abbruchhöhe, Schnitt, Abgleich mit dem Druck und die Schnittstelle am Archiv."""

import io
import math
import zipfile

import numpy as np
import pytest
import trimesh

from backend.app.models.library import LibraryFile
from backend.app.services import print_remainder as pr
from backend.app.services.archive import ArchiveService

LH = 0.2


def _box(x=30, y=20, z=40):
    body = trimesh.creation.box((x, y, z))
    body.apply_translation((100, 100, z / 2 + 3))  # schwebt: die Unterkante zählt
    return body


def _stl(body) -> bytes:
    return body.export(file_type="stl")


def _gcode(x=30, y=20, z=40, *, circle=0.0) -> str:
    out = ["; HEADER_BLOCK_START", "G90", "M83"]
    for n in range(1, round(z / LH) + 1):
        out += ["; CHANGE_LAYER", f"; Z_HEIGHT: {n * LH:.4g}", f"G1 Z{n * LH:.4g}", "G1 X10 Y10 F9000"]
        out += ["; FEATURE: Outer wall"]
        if circle:
            out += [f"G1 X{10 + 2 * circle} Y10", f"G3 X{10 + 2 * circle} Y10 I-{circle} J0 E3"]
        else:
            out += [f"G1 X{10 + x} E1", f"G1 Y{10 + y} E1", "G1 X10 E1", "G1 Y10 E1"]
        out += ["; FEATURE: Sparse infill", "G1 X200 E5"]
    return "\n".join(out)


def _zip(files: dict[str, str | bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    return buffer.getvalue()


def _printed(plate=1, **kwargs) -> bytes:
    return _zip({f"Metadata/plate_{plate}.gcode": _gcode(**kwargs), "3D/3dmodel.model": "<model/>"})


@pytest.fixture
def files(tmp_path):
    def write(name: str, data: bytes):
        path = tmp_path / name
        path.write_bytes(data)
        return path

    return write


def _mesh(stl: bytes) -> trimesh.Trimesh:
    return trimesh.load(io.BytesIO(stl), file_type="stl")


class TestLayers:
    def test_the_interrupted_layer_does_not_count(self, files):
        layers = pr.read_layers(files("a.gcode.3mf", _printed()))
        assert len(layers.heights) == 200
        assert layers.top == 40
        assert layers.printed_height(101) == 20
        assert layers.layer_at(20.05) == 100

    @pytest.mark.parametrize("last", [None, 0, 1, 201])
    def test_unknown_or_impossible_layer_gives_no_height(self, files, last):
        assert pr.read_layers(files("a.gcode.3mf", _printed())).printed_height(last) is None

    def test_the_printed_plate_is_read(self, files):
        data = _zip({"Metadata/plate_1.gcode": _gcode(z=10), "Metadata/plate_2.gcode": _gcode(z=30)})
        layers = pr.read_layers(files("a.gcode.3mf", data), 2)
        assert (layers.plate, layers.top) == (2, 30)

    def test_print_by_object_has_no_common_height(self, files):
        with pytest.raises(pr.RemainderError) as error:
            pr.read_layers(files("a.gcode", (_gcode(z=5) + "\n" + _gcode(z=5)).encode()))
        assert error.value.code == "by_object"

    @pytest.mark.parametrize("content", [None, {"x": "y"}, {"Metadata/plate_1.gcode": "G28"}])
    def test_file_without_layers(self, files, content):
        data = _zip(content) if content else b"kein zip"
        with pytest.raises(pr.RemainderError) as error:
            pr.read_layers(files("a.gcode.3mf", data))
        assert error.value.code == "no_gcode"


class TestMatch:
    def _layers(self, files, **kwargs):
        return pr.read_layers(files("a.gcode.3mf", _printed(**kwargs)))

    def test_same_model_even_when_turned_on_the_plate(self, files):
        layers = self._layers(files)
        body = _box()
        assert pr.matches_print(pr.load_triangles(files("a.stl", _stl(body))), layers, 20)
        body.apply_transform(trimesh.transformations.rotation_matrix(math.radians(30), (0, 0, 1)))
        assert pr.matches_print(pr.load_triangles(files("a.stl", _stl(body))), layers, 20)

    @pytest.mark.parametrize("size", [(20, 40, 30), (33, 22, 44), (60, 20, 40), (10, 20, 40)])
    def test_lying_scaled_or_different_model(self, files, size):
        triangles = pr.load_triangles(files("a.stl", _stl(_box(*size))))
        assert not pr.matches_print(triangles, self._layers(files), 20)

    def test_full_circles_have_their_length(self, files):
        layers = self._layers(files, circle=15)
        assert layers.wall_length(50)[0] == pytest.approx(2 * math.pi * 15)
        body = trimesh.creation.cylinder(15, 40, sections=128)
        assert pr.matches_print(pr.load_triangles(files("a.stl", _stl(body))), layers, 20)


class TestCut:
    def _triangles(self, files, body):
        return pr.load_triangles(files("a.stl", _stl(body)))

    @pytest.mark.parametrize("height", [0.4, 10, 25.3, 39.6])
    def test_only_the_upper_part_remains(self, files, height):
        """manifold3d 3.5.5 liefert mit ``trim_by_plane`` hier falsche Volumen."""
        result = pr.cut(self._triangles(files, _box()), height)
        rest = _mesh(result.model.stl)
        assert rest.is_watertight and result.closed
        assert rest.volume == pytest.approx(30 * 20 * (40 - height), rel=1e-3)
        assert rest.bounds[0][2] == pytest.approx(0, abs=1e-4)

    @pytest.mark.parametrize("height", [0.1, 39.9, 80])
    def test_height_outside_the_model(self, files, height):
        with pytest.raises(pr.RemainderError) as error:
            pr.cut(self._triangles(files, _box()), height)
        assert error.value.code == "height"

    def test_pins_have_wall_around_and_a_matching_template(self, files):
        result = pr.cut(self._triangles(files, _box()), 20, pins=True)
        rest, template = _mesh(result.model.stl), _mesh(result.template.stl)
        assert result.pins == 2
        assert rest.is_watertight and template.is_watertight
        hole = math.pi * (pr.PIN_HOLE_MM / 2) ** 2
        assert 30 * 20 * 20 - rest.volume == pytest.approx(2 * hole * pr.PIN_DEPTH_MM, rel=0.03)
        # Durchgehende Löcher an denselben Stellen: Vom Rest bleibt unten genau die Fläche der Schablone.
        assert 30 * 20 * pr.TEMPLATE_MM - template.volume == pytest.approx(2 * hole * pr.TEMPLATE_MM, rel=0.03)
        low = pr.outline_length(rest.triangles, 1)
        assert pr.outline_length(template.triangles, 1) == pytest.approx(low, rel=1e-2)

    def test_pin_holes_are_round(self, files):
        """Eckpunkte statt Volumen: ``Manifold.cylinder`` setzte je Ring eine Ecke auf (r, r)."""
        triangles = self._triangles(files, _box())
        result = pr.cut(triangles, 20, pins=True)
        middle = (triangles.min(axis=(0, 1)) + triangles.max(axis=(0, 1)))[:2] / 2
        for x, y in pr._pin_points(pr._solid(triangles), 20) - middle:
            for part in (result.model, result.template):
                points = _mesh(part.stl).vertices
                found = np.hypot(points[:, 0] - x, points[:, 1] - y)
                found = found[found < pr.PIN_HOLE_MM * 0.75]
                assert len(found) >= 64
                assert abs(found - pr.PIN_HOLE_MM / 2).max() < 2e-3

    def test_too_narrow_for_pins(self, files):
        result = pr.cut(self._triangles(files, _box(4, 4, 40)), 20, pins=True)
        assert (result.pins, result.template) == (0, None)

    def test_mesh_with_a_hole_is_cut_open(self, files):
        body = trimesh.creation.icosphere(subdivisions=3, radius=20)
        keep = np.ones(len(body.faces), bool)
        keep[[10, 300]] = False
        body.update_faces(keep)
        result = pr.cut(self._triangles(files, body), 15, pins=True)
        assert not result.closed and result.pins == 0
        assert result.model.size[2] == pytest.approx(25, abs=0.1)
        # Der Umriss knapp über dem Schnitt ist der des Originals.
        rest = _mesh(result.model.stl).triangles
        assert pr.outline_length(rest, 0.5) == pytest.approx(2 * math.pi * math.sqrt(20**2 - 4.5**2), rel=0.02)


def _object(number, x, y, z):
    body = trimesh.creation.box((x, y, z))
    body.apply_translation((0, 0, z / 2))
    points = "".join('<vertex x="{}" y="{}" z="{}"/>'.format(*p) for p in body.vertices)
    faces = "".join('<triangle v1="{}" v2="{}" v3="{}"/>'.format(*f) for f in body.faces)
    return (
        f'<object id="{number}" type="model"><mesh><vertices>{points}</vertices>'
        f"<triangles>{faces}</triangles></mesh></object>"
    )


def test_project_uses_the_printed_plate_without_helper_parts(files):
    """Platte 2 mit gedrehtem Teil; der Modifikator daneben wird nie gedruckt."""
    model = (
        '<model xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02"><resources>'
        + _object(1, 10, 10, 10)
        + _object(2, 40, 20, 30)
        + _object(3, 5, 5, 90)
        + '<object id="4" type="model"><components><component objectid="2"/><component objectid="3"/></components>'
        "</object></resources><build>"
        '<item objectid="1"/><item objectid="4" transform="0 0 1 0 1 0 -1 0 0 300 0 20"/></build></model>'
    )
    settings = (
        '<config><object id="4"><part id="2" subtype="normal_part"/><part id="3" subtype="modifier_part"/></object>'
        + "".join(
            f'<plate><metadata key="plater_id" value="{n}"/><model_instance>'
            f'<metadata key="object_id" value="{o}"/></model_instance></plate>'
            for n, o in ((1, 1), (2, 4))
        )
        + "</config>"
    )
    path = files("p.3mf", _zip({"3D/3dmodel.model": model, "Metadata/model_settings.config": settings}))
    triangles = pr.load_triangles(path, 2)
    size = triangles.max(axis=(0, 1)) - triangles.min(axis=(0, 1))
    assert size == pytest.approx([30, 20, 40])
    assert pr.load_triangles(path, 1)[..., 2].max() == pytest.approx(10)


@pytest.mark.asyncio
@pytest.mark.integration
class TestApi:
    @pytest.fixture
    async def failed(self, printer_factory, archive_factory, tmp_path):
        printer = await printer_factory()
        path = tmp_path / "Turm.gcode.3mf"
        path.write_bytes(_printed())

        async def make(**kwargs):
            return await archive_factory(
                printer.id,
                **{
                    "filename": "Turm.gcode.3mf",
                    "print_name": "Turm",
                    "file_path": str(path),
                    "status": "failed",
                    "extra_data": {"last_layer": 101},
                    **kwargs,
                },
            )

        return make

    @pytest.fixture
    def library(self, db_session, tmp_path):
        async def add(name: str, data: bytes = b"", **kwargs):
            path = tmp_path / f"lib_{name}"
            path.write_bytes(data or _stl(_box()))
            row = LibraryFile(
                filename=name, file_path=str(path), file_type=name.rsplit(".", 1)[-1].lower(), file_size=1, **kwargs
            )
            db_session.add(row)
            await db_session.commit()
            return row

        return add

    async def test_from_failed_print_to_saved_rest(self, async_client, failed, library):
        original = await library("Irgendwie.stl")
        sliced = await library("Turm.gcode.3mf", _printed(), file_metadata={"sliced_from_library_file_id": original.id})
        archive = await failed(library_file_id=sliced.id)
        url = f"/api/v1/archives/{archive.id}/remainder"
        info = (await async_client.get(url)).json()
        assert info == {
            "last_layer": 101,
            "total_layers": 200,
            "height": 20,
            "total_height": 40,
            "source": "Irgendwie.stl",
        }
        built = (await async_client.post(url, json={"height": 20, "pins": True})).json()
        assert built["matches"] is True
        assert built["pins"] == 2
        assert built["model"]["size"] == [30, 20, 20]
        for part in ("model", "template"):
            saved = await async_client.post(
                f"/api/v1/model-maker/build/{built[part]['id']}/save", json={"name": f"Turm {part}"}
            )
            assert saved.status_code == 200

    async def test_original_with_the_same_name_is_found(self, async_client, failed, library):
        await library("Turm.stl")
        archive = await failed()
        assert (await async_client.get(f"/api/v1/archives/{archive.id}/remainder")).json()["source"] == "Turm.stl"

    async def test_missing_original_can_be_chosen(self, async_client, failed, library):
        archive = await failed(extra_data=None)
        url = f"/api/v1/archives/{archive.id}/remainder"
        info = (await async_client.get(url)).json()
        assert (info["height"], info["source"]) == (None, None)
        missing = await async_client.post(url, json={"height": 20})
        assert (missing.status_code, missing.json()["detail"]["code"]) == (404, "remainder_no_source")
        other = await library("Anders.stl", _stl(_box(60, 50, 40)))
        built = await async_client.post(url, json={"height": 20, "source_file_id": other.id})
        assert built.status_code == 200
        assert built.json()["matches"] is False

    async def test_height_is_checked(self, async_client, failed, library):
        await library("Turm.stl")
        archive = await failed()
        url = f"/api/v1/archives/{archive.id}/remainder"
        assert (await async_client.post(url, json={"height": 90})).json()["detail"]["code"] == "remainder_height"
        assert (await async_client.post(url, json={"height": -1})).status_code == 422
        assert (await async_client.get("/api/v1/archives/999999/remainder")).status_code == 404

    async def test_last_layer_is_kept_only_for_unfinished_prints(self, failed, db_session):
        archive = await failed(extra_data={"bleibt": 1}, status="printing")
        service = ArchiveService(db_session)
        await service.update_archive_status(archive.id, "aborted", last_layer=77)
        await db_session.refresh(archive)
        assert archive.extra_data == {"bleibt": 1, "last_layer": 77}
        await service.update_archive_status(archive.id, "completed", last_layer=200)
        await db_session.refresh(archive)
        assert archive.extra_data == {"bleibt": 1}
