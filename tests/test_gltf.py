import base64
import json
import math
import os
import struct
import sys
import zlib
from pathlib import Path

import pytest

from gameart import __main__ as cli
from gameart import gltf

ROOT = Path(__file__).resolve().parent.parent
VALIDATOR = os.environ.get("GAMEART_GLTF_VALIDATOR")
TOOLS_DIR = os.environ.get("GAMEART_TOOLS_DIR")
GLTFPACK = os.environ.get("GAMEART_GLTFPACK")

needs_validator = pytest.mark.skipif(not VALIDATOR, reason="GAMEART_GLTF_VALIDATOR is not set")

QUARTER_TURN_Z = [0, 0, math.sin(math.pi / 4), math.cos(math.pi / 4)]


def png(width, height):
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    rows = b"".join(b"\x00" + b"\x7f\x7f\x7f" * width for _ in range(height))
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(rows))
        + chunk(b"IEND", b"")
    )


def jpeg(width, height):
    app0 = b"\xff\xe0" + struct.pack(">H", 16) + b"JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00"
    sof0 = b"\xff\xc0" + struct.pack(">HBHHB", 11, 8, height, width, 1) + b"\x01\x11\x00"
    return b"\xff\xd8" + app0 + sof0


def geometry_document(nodes, roots, quad=False, **extra):
    """A glTF document with one mesh (a triangle or an indexed quad) and the given nodes."""
    positions = [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0)][: 4 if quad else 3]
    blob = struct.pack(f"<{3 * len(positions)}f", *(value for point in positions for value in point))
    accessors = [
        {
            "bufferView": 0, "componentType": 5126, "count": len(positions), "type": "VEC3",
            "min": [0, 0, 0], "max": [1, 1, 0],
        }
    ]
    views = [{"buffer": 0, "byteOffset": 0, "byteLength": len(blob)}]
    primitive = {"attributes": {"POSITION": 0}}
    if quad:
        indices = struct.pack("<6H", 0, 1, 2, 0, 2, 3)
        views.append({"buffer": 0, "byteOffset": len(blob), "byteLength": len(indices)})
        accessors.append({"bufferView": 1, "componentType": 5123, "count": 6, "type": "SCALAR"})
        primitive["indices"] = 1
        blob += indices
    return {
        "asset": {"version": "2.0"},
        "scene": 0,
        "scenes": [{"nodes": roots}],
        "nodes": nodes,
        "meshes": [{"primitives": [primitive]}],
        "accessors": accessors,
        "bufferViews": views,
        "buffers": [{"byteLength": len(blob)}],
        **extra,
    }, blob


def add_images(document, blob, images):
    """Append image files to the binary chunk and reference them from the document."""
    document.setdefault("images", [])
    for data, mime_type in images:
        document["bufferViews"].append({"buffer": 0, "byteOffset": len(blob), "byteLength": len(data)})
        document["images"].append({"bufferView": len(document["bufferViews"]) - 1, "mimeType": mime_type})
        blob += data + b"\x00" * (-len(data) % 4)
    document["buffers"][0]["byteLength"] = len(blob)
    return blob


def write_glb(path, document, blob):
    text = json.dumps(document).encode()
    text += b" " * (-len(text) % 4)
    blob += b"\x00" * (-len(blob) % 4)
    body = struct.pack("<I4s", len(text), b"JSON") + text + struct.pack("<I4s", len(blob), b"BIN\x00") + blob
    path.write_bytes(b"glTF" + struct.pack("<II", 2, 12 + len(body)) + body)
    return path


@pytest.fixture
def triangle_glb(tmp_path):
    document, blob = geometry_document([{"name": "SM_Triangle_01", "mesh": 0}], [0])
    return write_glb(tmp_path / "triangle.glb", document, blob)


def test_single_triangle(triangle_glb):
    document = gltf.measure(triangle_glb)

    assert document["asset"] == "SM_Triangle_01"
    assert document["source"] == "gltf"
    assert document["measurements"] == {
        "name": "SM_Triangle_01",
        "triangles": 1,
        "vertices": 3,
        "meshes": 1,
        "primitives": 1,
        "materials": 0,
        "material_names": [],
        "texture_count": 0,
        "texture_sizes": [],
        "texture_sizes_unknown": 0,
        "texture_max_size": 0,
        "textures_non_power_of_two": 0,
        "image_mime_types": [],
        "animations": 0,
        "animation_names": [],
        "animation_seconds": [],
        "animation_start_seconds": [],
        "skins": 0,
        "uv_sets_max": 0,
        "has_tangents": False,
        "has_vertex_colors": False,
        "extensions_used": [],
        "extensions_required": [],
        "file_size_bytes": triangle_glb.stat().st_size,
        "bounds_x": 1.0,
        "bounds_y": 1.0,
        "bounds_z": 0.0,
        "bounds_max": 1.0,
        "pivot_to_lowest_point": 0.0,
    }


def test_read_gltf_returns_the_json_of_glb_and_gltf_files(tmp_path, triangle_glb):
    document, _ = geometry_document([{"mesh": 0}], [0])
    gltf_file = tmp_path / "triangle.gltf"
    gltf_file.write_text(json.dumps(document), encoding="utf-8")

    assert gltf.read_gltf(triangle_glb)["asset"] == {"version": "2.0"}
    assert gltf.read_gltf(gltf_file) == document


def test_name_is_the_file_stem_without_a_single_named_root(tmp_path):
    document, blob = geometry_document([{"mesh": 0}, {"mesh": 0}], [0, 1])

    measurements = gltf.measure(write_glb(tmp_path / "SM_Pair_01.glb", document, blob))["measurements"]

    assert measurements["name"] == "SM_Pair_01"
    assert measurements["pivot_to_lowest_point"] == 0.0


def test_bounds_follow_the_node_hierarchy(tmp_path):
    nodes = [
        {"name": "SM_Rig_01", "translation": [0, 2, 0], "children": [1]},
        {"mesh": 0, "scale": [2, 2, 2], "rotation": QUARTER_TURN_Z, "translation": [1, -1, 0]},
    ]
    document, blob = geometry_document(nodes, [0])

    measurements = gltf.measure(write_glb(tmp_path / "rig.glb", document, blob))["measurements"]

    # The triangle's box [0,1]x[0,1] is scaled to [0,2]^2, turned to x in [-2,0], moved to x in [-1,1],
    # y in [-1,1], then lifted by the root to y in [1,3]. The root origin is at y = 2.
    assert (measurements["bounds_x"], measurements["bounds_y"], measurements["bounds_z"]) == (2.0, 2.0, 0.0)
    assert measurements["bounds_max"] == 2.0
    assert measurements["pivot_to_lowest_point"] == -1.0


def test_bounds_accept_a_node_matrix(tmp_path):
    column_major = [1, 0, 0, 0, 0, 2, 0, 0, 0, 0, 1, 0, 5, 1, 0, 1]
    nodes = [{"name": "SM_Matrix_01", "children": [1]}, {"mesh": 0, "matrix": column_major}]
    document, blob = geometry_document(nodes, [0])

    measurements = gltf.measure(write_glb(tmp_path / "matrix.glb", document, blob))["measurements"]

    assert (measurements["bounds_x"], measurements["bounds_y"]) == (1.0, 2.0)
    assert measurements["pivot_to_lowest_point"] == 1.0


def test_instances_are_counted_once_per_node(tmp_path):
    nodes = [
        {"name": "SM_Fence_01", "children": [1, 2]},
        {"mesh": 0},
        {"mesh": 0, "translation": [3, 0, 0]},
    ]
    document, blob = geometry_document(nodes, [0], quad=True)

    measurements = gltf.measure(write_glb(tmp_path / "fence.glb", document, blob))["measurements"]

    assert measurements["triangles"] == 4
    assert measurements["vertices"] == 8
    assert measurements["meshes"] == 2
    assert measurements["primitives"] == 2
    assert measurements["bounds_x"] == 4.0


def test_unreferenced_nodes_are_not_measured(tmp_path):
    nodes = [{"name": "SM_Visible_01", "mesh": 0}, {"mesh": 0, "translation": [100, 0, 0]}]
    document, blob = geometry_document(nodes, [0])

    measurements = gltf.measure(write_glb(tmp_path / "visible.glb", document, blob))["measurements"]

    assert measurements["triangles"] == 1
    assert measurements["bounds_x"] == 1.0


def test_material_attribute_and_extension_measurements(tmp_path):
    document, blob = geometry_document(
        [{"name": "SM_Detail_01", "mesh": 0}],
        [0],
        materials=[{"name": "M_Unused"}, {"name": "M_Used"}],
        animations=[{}],
        skins=[{}, {}],
        extensionsUsed=["KHR_texture_transform"],
        extensionsRequired=["KHR_texture_transform"],
    )
    primitive = document["meshes"][0]["primitives"][0]
    primitive["material"] = 1
    primitive["attributes"].update({"TEXCOORD_0": 0, "TEXCOORD_1": 0, "TANGENT": 0, "COLOR_0": 0})

    measurements = gltf.measure(write_glb(tmp_path / "detail.glb", document, blob))["measurements"]

    assert measurements["materials"] == 1
    assert measurements["material_names"] == ["M_Used"]
    assert measurements["animations"] == 1
    assert measurements["skins"] == 2
    assert measurements["uv_sets_max"] == 2
    assert measurements["has_tangents"] is True
    assert measurements["has_vertex_colors"] is True
    assert measurements["extensions_used"] == ["KHR_texture_transform"]
    assert measurements["extensions_required"] == ["KHR_texture_transform"]


def test_tangents_and_vertex_colors_must_be_on_every_primitive(tmp_path):
    document, blob = geometry_document([{"name": "SM_Mixed_01", "mesh": 0}], [0])
    primitives = document["meshes"][0]["primitives"]
    primitives.append({"attributes": {"POSITION": 0, "TANGENT": 0, "COLOR_0": 0}})

    measurements = gltf.measure(write_glb(tmp_path / "mixed.glb", document, blob))["measurements"]

    assert measurements["primitives"] == 2
    assert measurements["has_tangents"] is False
    assert measurements["has_vertex_colors"] is False


def test_triangle_strips_and_fans_count_triangles(tmp_path):
    document, blob = geometry_document([{"name": "SM_Strip_01", "mesh": 0}], [0], quad=True)
    primitive = document["meshes"][0]["primitives"][0]
    primitive["mode"] = 5

    assert gltf.measure(write_glb(tmp_path / "strip.glb", document, blob))["measurements"]["triangles"] == 4
    primitive["mode"] = 1
    assert gltf.measure(write_glb(tmp_path / "lines.glb", document, blob))["measurements"]["triangles"] == 0


def test_embedded_png_sizes_and_non_power_of_two_count(tmp_path):
    document, blob = geometry_document([{"name": "SM_Textured_01", "mesh": 0}], [0])
    blob = add_images(
        document, blob, [(png(4, 2), "image/png"), (png(6, 3), "image/png"), (b"RIFF....WEBP", "image/webp")]
    )

    measurements = gltf.measure(write_glb(tmp_path / "textured.glb", document, blob))["measurements"]

    assert measurements["texture_count"] == 3
    assert measurements["texture_sizes"] == [4, 6]
    assert measurements["texture_sizes_unknown"] == 1
    assert measurements["texture_max_size"] == 6
    assert measurements["textures_non_power_of_two"] == 1
    assert measurements["image_mime_types"] == ["image/png", "image/png", "image/webp"]


def test_images_from_data_uris_and_external_files(tmp_path):
    (tmp_path / "wide texture.jpg").write_bytes(jpeg(5, 3))
    data_uri = "data:image/png;base64," + base64.b64encode(png(8, 8)).decode()
    document, _ = geometry_document(
        [{"name": "SM_External_01", "mesh": 0}],
        [0],
        images=[{"uri": data_uri}, {"uri": "wide%20texture.jpg", "mimeType": "image/jpeg"}],
    )
    del document["buffers"][0]["byteLength"]
    gltf_file = tmp_path / "external.gltf"
    gltf_file.write_text(json.dumps(document), encoding="utf-8")

    measurements = gltf.measure(gltf_file)["measurements"]

    assert measurements["texture_sizes"] == [8, 5]
    assert measurements["textures_non_power_of_two"] == 1
    assert measurements["texture_sizes_unknown"] == 0


def test_a_file_without_a_scene_is_rejected(tmp_path):
    path = tmp_path / "empty.gltf"
    path.write_text(json.dumps({"asset": {"version": "2.0"}}), encoding="utf-8")

    with pytest.raises(gltf.GltfError, match="no scene"):
        gltf.measure(path)


def test_a_broken_container_is_rejected(tmp_path):
    path = tmp_path / "broken.glb"
    path.write_bytes(b"not a glb at all")

    with pytest.raises(gltf.GltfError, match="not a GLB"):
        gltf.measure(path)


def test_missing_validator_is_reported(triangle_glb, tmp_path):
    with pytest.raises(gltf.GltfError, match="Cannot run the glTF validator"):
        gltf.validate(triangle_glb, tmp_path / "no_validator.exe")


def test_validator_without_json_output_is_reported(triangle_glb):
    with pytest.raises(gltf.GltfError, match="printed no JSON report"):
        gltf.validate(triangle_glb, sys.executable)


@needs_validator
def test_measure_adds_the_validator_report(triangle_glb):
    measurements = gltf.measure(triangle_glb, VALIDATOR)["measurements"]

    assert measurements["validator_errors"] == 0
    assert isinstance(measurements["validator_warnings"], int)
    assert isinstance(measurements["validator_messages"], list)
    assert measurements["triangles"] == gltf.validate(triangle_glb, VALIDATOR)["info"]["totalTriangleCount"]


@needs_validator
def test_validator_errors_are_listed_as_code_and_pointer(tmp_path):
    document, blob = geometry_document([{"name": "SM_Broken_01", "mesh": 0}], [0])
    document["accessors"][0]["max"] = [5, 5, 5]

    measurements = gltf.measure(write_glb(tmp_path / "broken_bounds.glb", document, blob), VALIDATOR)["measurements"]

    assert measurements["validator_errors"] >= 1
    assert any(message.startswith("ACCESSOR_MAX_MISMATCH /accessors/0") for message in measurements["validator_messages"])


def test_cli_prints_the_measurement_document(triangle_glb, tmp_path):
    output = tmp_path / "measurements.json"

    assert cli.main(["gltf-measure", "--file", str(triangle_glb), "--output", str(output)]) == 0

    assert json.loads(output.read_text(encoding="utf-8")) == gltf.measure(triangle_glb)


def test_cli_judges_against_a_profile(triangle_glb, tmp_path, capsys):
    profile = tmp_path / "profile.json"
    arguments = ["gltf-measure", "--file", str(triangle_glb), "--profile", str(profile)]

    profile.write_text(json.dumps({"name": "game", "classes": {"prop": {"match": "SM_*", "rules": {"triangles": {"max": 1}}}}}))
    assert cli.main(arguments) == 0
    assert json.loads(capsys.readouterr().out)["passed"] is True

    profile.write_text(json.dumps({"name": "game", "classes": {"prop": {"match": "SM_*", "rules": {"triangles": {"max": 0}}}}}))
    assert cli.main(arguments) == 1
    report = json.loads(capsys.readouterr().out)
    assert (report["source"], report["errors"], report["passed"]) == ("gltf", 1, False)


def test_cli_usage_errors_exit_with_two(tmp_path, capsys):
    assert cli.main(["gltf-measure", "--file", str(tmp_path / "missing.glb")]) == 2
    assert "Cannot read" in capsys.readouterr().err


@pytest.mark.skipif(not TOOLS_DIR, reason="GAMEART_TOOLS_DIR is not set")
def test_gltf_transform_inspect_returns_tables(triangle_glb):
    tables = gltf.inspect_with_gltf_transform(triangle_glb, TOOLS_DIR)

    assert set(tables) == {"overview", "scenes", "meshes", "materials", "textures", "animations"}
    assert tables["scenes"][0]["rootName"] == "SM_Triangle_01"
    assert tables["meshes"][0]["glPrimitives"] == "1"
    assert tables["animations"] == []


@pytest.mark.skipif(not GLTFPACK, reason="GAMEART_GLTFPACK is not set")
def test_gltfpack_reports_both_sizes(triangle_glb, tmp_path):
    destination = tmp_path / "packed.glb"

    result = gltf.pack_with_gltfpack(triangle_glb, destination, GLTFPACK, extra_args=("-noq",))

    assert result["source_bytes"] == triangle_glb.stat().st_size
    assert result["destination_bytes"] == destination.stat().st_size
    assert result["command"][-1] == "-noq"


@pytest.mark.skipif(not (os.environ.get("GAMEART_BLENDER") and VALIDATOR), reason="needs Blender and the validator")
def test_crate_glb_passes_the_smoke_test_profile(crate_build, tmp_path):
    output = tmp_path / "report.json"

    exit_code = cli.main(
        [
            "gltf-measure", "--file", str(crate_build.glb), "--validator", VALIDATOR,
            "--profile", str(ROOT / "profiles" / "examples" / "smoke-test.json"), "--output", str(output),
        ]
    )

    report = json.loads(output.read_text(encoding="utf-8"))
    assert exit_code == 0, report["rules"]
    assert report["measurements"]["triangles"] == gltf.validate(crate_build.glb, VALIDATOR)["info"]["totalTriangleCount"]
    assert report["measurements"]["validator_errors"] == 0
