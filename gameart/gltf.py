"""Measure glTF files and drive the free glTF tools (Khronos validator, glTF-Transform, gltfpack).

The tools only measure; every limit comes from the art profile. Standard library only.
"""
import base64
import csv
import io
import itertools
import json
import re
import shutil
import struct
import subprocess
from pathlib import Path
from urllib.parse import unquote, unquote_to_bytes

PRECISION = 6  # decimals kept for lengths, far below any modelling tolerance
GLB_MAGIC = b"glTF"
GLB_JSON_CHUNK = b"JSON"
GLB_BINARY_CHUNK = b"BIN\x00"
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
JPEG_SOF_MARKERS = frozenset((0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF))
MODE_TRIANGLES, MODE_TRIANGLE_STRIP, MODE_TRIANGLE_FAN = 4, 5, 6
SEVERITY_ERROR, SEVERITY_WARNING = 0, 1
IDENTITY = (1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0)


class GltfError(ValueError):
    """A glTF file or one of the glTF tools cannot be used."""


def validate(path, validator):
    """Run the Khronos glTF-Validator on a file and return its parsed JSON report."""
    try:
        result = subprocess.run(
            [str(validator), "-o", str(path)], capture_output=True, text=True, encoding="utf-8"
        )
    except OSError as error:
        raise GltfError(f"Cannot run the glTF validator '{validator}': {error}") from error
    try:
        return json.loads(result.stdout)
    except json.JSONDecodeError as error:
        raise GltfError(
            f"The glTF validator '{validator}' printed no JSON report (exit code {result.returncode}): "
            f"{result.stderr.strip()}"
        ) from error


def read_gltf(path):
    """Return the JSON of a .glb or .gltf file."""
    return _load(path)[0]


def measure(path, validator=None):
    """Return the measurement document of a glTF file; with a validator its report is added."""
    path = Path(path)
    document, binary = _load(path)
    accessors = document.get("accessors", [])
    scene_nodes = list(_scene_nodes(document))

    triangles = vertices = meshes = primitives = uv_sets_max = 0
    used_materials = set()
    with_tangents = with_vertex_colors = 0
    box = None
    for node, world in scene_nodes:
        if "mesh" not in node:
            continue
        meshes += 1
        for primitive in document["meshes"][node["mesh"]]["primitives"]:
            attributes = primitive["attributes"]
            position = accessors[attributes["POSITION"]]
            primitives += 1
            vertices += position["count"]
            triangles += _triangle_count(primitive, position["count"], accessors)
            if "material" in primitive:
                used_materials.add(primitive["material"])
            uv_sets_max = max(uv_sets_max, sum(name.startswith("TEXCOORD_") for name in attributes))
            with_tangents += "TANGENT" in attributes
            with_vertex_colors += "COLOR_0" in attributes
            if "min" in position and "max" in position:
                box = _extend_box(box, _world_corners(world, position["min"], position["max"]))

    sizes, unknown, non_power_of_two = _texture_sizes(document, path.parent, binary)
    material_documents = document.get("materials", [])
    animation_times = [_animation_times(document, animation) for animation in document.get("animations", [])]
    measurements = {
        "name": _asset_name(document, path),
        "triangles": triangles,
        "vertices": vertices,
        "meshes": meshes,
        "primitives": primitives,
        "materials": len(used_materials),
        "material_names": [material_documents[index].get("name", "") for index in sorted(used_materials)],
        "texture_count": len(document.get("images", [])),
        "texture_sizes": sizes,
        "texture_sizes_unknown": unknown,
        "texture_max_size": max(sizes, default=0),
        "textures_non_power_of_two": non_power_of_two,
        "image_mime_types": [image.get("mimeType", "") for image in document.get("images", [])],
        "animations": len(document.get("animations", [])),
        "animation_names": [animation.get("name", "") for animation in document.get("animations", [])],
        "animation_seconds": [round(end - start, 6) for start, end in animation_times],
        "animation_start_seconds": [round(start, 6) for start, _ in animation_times],
        "skins": len(document.get("skins", [])),
        "uv_sets_max": uv_sets_max,
        "has_tangents": 0 < primitives == with_tangents,
        "has_vertex_colors": 0 < primitives == with_vertex_colors,
        "extensions_used": document.get("extensionsUsed", []),
        "extensions_required": document.get("extensionsRequired", []),
        "file_size_bytes": path.stat().st_size,
    }
    if box is not None:
        low, high = box
        measurements.update(
            {
                "bounds_x": _round(high[0] - low[0]),
                "bounds_y": _round(high[1] - low[1]),
                "bounds_z": _round(high[2] - low[2]),
                "bounds_max": _round(max(high[axis] - low[axis] for axis in range(3))),
                "pivot_to_lowest_point": _round(low[1] - _root_origin_y(document)),
            }
        )
    if validator is not None:
        measurements.update(_validator_measurements(validate(path, validator)))
    return {"asset": measurements["name"], "source": "gltf", "measurements": measurements}


def inspect_with_gltf_transform(path, tools_dir):
    """Run `gltf-transform inspect` installed in tools_dir; return its tables as {name: [row, ...]}."""
    command = [
        _npx(), "--no-install", "gltf-transform", "inspect", str(Path(path).resolve()), "--format", "csv",
    ]
    output = _run(command, cwd=tools_dir)
    tables = {}
    sections = re.split(r"^ ([A-Z]+)\n ─+\n", output, flags=re.MULTILINE)
    for name, body in zip(sections[1::2], sections[2::2]):
        tables[name.lower()] = list(csv.DictReader(io.StringIO(body.strip())))
    return tables


def _animation_times(document, animation):
    """(time of the first key, time of the last key) of an animation, from the time accessors of its samplers."""
    accessors = document.get("accessors", [])
    times = [accessors[sampler["input"]] for sampler in animation.get("samplers", []) if "input" in sampler]
    starts = [accessor["min"][0] for accessor in times if accessor.get("min")]
    ends = [accessor["max"][0] for accessor in times if accessor.get("max")]
    return min(starts, default=0.0), max(ends, default=0.0)


def pack_with_gltfpack(source, destination, gltfpack, extra_args=()):
    """Run gltfpack on source and return the file sizes and the command line."""
    command = [str(gltfpack), "-i", str(source), "-o", str(destination), *extra_args]
    _run(command)
    return {
        "source_bytes": Path(source).stat().st_size,
        "destination_bytes": Path(destination).stat().st_size,
        "command": command,
    }


def _run(command, cwd=None):
    try:
        result = subprocess.run(command, cwd=cwd, capture_output=True, text=True, encoding="utf-8")
    except OSError as error:
        raise GltfError(f"Cannot run '{command[0]}': {error}") from error
    if result.returncode != 0:
        raise GltfError(f"'{Path(command[0]).name}' failed with exit code {result.returncode}: {result.stderr.strip()}")
    return result.stdout


def _npx():
    npx = shutil.which("npx")
    if npx is None:
        raise GltfError("npx is not on PATH; Node.js is needed to run glTF-Transform")
    return npx


def _load(path):
    """Return (JSON document, binary chunk or None) of a .glb or .gltf file."""
    path = Path(path)
    try:
        data = path.read_bytes()
    except OSError as error:
        raise GltfError(f"Cannot read '{path}': {error}") from error
    if path.suffix.lower() != ".glb":
        return _parse_json(data, path), None
    if len(data) < 12 or data[:4] != GLB_MAGIC:
        raise GltfError(f"'{path}' is not a GLB file")
    document = binary = None
    offset = 12
    while offset + 8 <= len(data):
        size, kind = struct.unpack_from("<I4s", data, offset)
        body = data[offset + 8 : offset + 8 + size]
        if kind == GLB_JSON_CHUNK:
            document = _parse_json(body, path)
        elif kind == GLB_BINARY_CHUNK:
            binary = body
        offset += 8 + size
    if document is None:
        raise GltfError(f"'{path}' has no JSON chunk")
    return document, binary


def _parse_json(data, path):
    try:
        return json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise GltfError(f"'{path}' does not contain valid glTF JSON: {error}") from error


def _scene_roots(document):
    scenes = document.get("scenes")
    if not scenes:
        raise GltfError("The file has no scene")
    return scenes[document.get("scene", 0)].get("nodes", [])


def _scene_nodes(document):
    """Yield (node, world matrix) for every node of the default scene; instanced meshes appear once per node."""
    nodes = document.get("nodes", [])
    stack = [(index, IDENTITY) for index in reversed(_scene_roots(document))]
    while stack:
        index, parent = stack.pop()
        node = nodes[index]
        world = _multiply(parent, _local_matrix(node))
        yield node, world
        stack.extend((child, world) for child in reversed(node.get("children", [])))


def _asset_name(document, path):
    roots = _scene_roots(document)
    if len(roots) == 1:
        return document["nodes"][roots[0]].get("name") or path.stem
    return path.stem


def _root_origin_y(document):
    roots = _scene_roots(document)
    if len(roots) != 1:
        return 0.0
    return _local_matrix(document["nodes"][roots[0]])[13]


def _triangle_count(primitive, vertex_count, accessors):
    count = accessors[primitive["indices"]]["count"] if "indices" in primitive else vertex_count
    mode = primitive.get("mode", MODE_TRIANGLES)
    if mode == MODE_TRIANGLES:
        return count // 3
    if mode in (MODE_TRIANGLE_STRIP, MODE_TRIANGLE_FAN):
        return max(count - 2, 0)
    return 0


def _local_matrix(node):
    """Column-major 4x4 matrix of a node: its `matrix`, or translation * rotation * scale."""
    if "matrix" in node:
        return tuple(node["matrix"])
    x, y, z, w = node.get("rotation", (0.0, 0.0, 0.0, 1.0))
    sx, sy, sz = node.get("scale", (1.0, 1.0, 1.0))
    tx, ty, tz = node.get("translation", (0.0, 0.0, 0.0))
    return (
        (1 - 2 * (y * y + z * z)) * sx, 2 * (x * y + z * w) * sx, 2 * (x * z - y * w) * sx, 0.0,
        2 * (x * y - z * w) * sy, (1 - 2 * (x * x + z * z)) * sy, 2 * (y * z + x * w) * sy, 0.0,
        2 * (x * z + y * w) * sz, 2 * (y * z - x * w) * sz, (1 - 2 * (x * x + y * y)) * sz, 0.0,
        tx, ty, tz, 1.0,
    )


def _multiply(a, b):
    return tuple(sum(a[row + 4 * k] * b[k + 4 * column] for k in range(4)) for column in range(4) for row in range(4))


def _world_corners(matrix, low, high):
    return [
        tuple(matrix[row] * x + matrix[row + 4] * y + matrix[row + 8] * z + matrix[row + 12] for row in range(3))
        for x, y, z in itertools.product(*zip(low, high))
    ]


def _extend_box(box, points):
    lows = [min(point[axis] for point in points) for axis in range(3)]
    highs = [max(point[axis] for point in points) for axis in range(3)]
    if box is None:
        return lows, highs
    return [min(a, b) for a, b in zip(box[0], lows)], [max(a, b) for a, b in zip(box[1], highs)]


def _round(value):
    return round(value, PRECISION) + 0.0


def _texture_sizes(document, base, binary):
    """Return (max side per readable image, number of unreadable images, number of non-power-of-two images)."""
    sizes, unknown, non_power_of_two = [], 0, 0
    for image in document.get("images", []):
        dimensions = _image_dimensions(_image_bytes(document, image, base, binary))
        if dimensions is None:
            unknown += 1
            continue
        sizes.append(max(dimensions))
        non_power_of_two += any(side & (side - 1) for side in dimensions)
    return sizes, unknown, non_power_of_two


def _image_bytes(document, image, base, binary):
    if "uri" in image:
        return _read_uri(image["uri"], base)
    view = document["bufferViews"][image["bufferView"]]
    buffer = document["buffers"][view["buffer"]]
    data = _read_uri(buffer["uri"], base) if "uri" in buffer else binary
    start = view.get("byteOffset", 0)
    return data[start : start + view["byteLength"]]


def _read_uri(uri, base):
    if uri.startswith("data:"):
        header, _, payload = uri.partition(",")
        return base64.b64decode(payload) if header.endswith(";base64") else unquote_to_bytes(payload)
    try:
        return (base / unquote(uri)).read_bytes()
    except OSError as error:
        raise GltfError(f"Cannot read '{uri}': {error}") from error


def _image_dimensions(data):
    """Return (width, height) of a PNG or JPEG, or None for any other format."""
    if data.startswith(PNG_SIGNATURE) and len(data) >= 24:
        return struct.unpack(">II", data[16:24])
    if data.startswith(b"\xff\xd8"):
        return _jpeg_dimensions(data)
    return None


def _jpeg_dimensions(data):
    offset = 2
    while offset + 9 <= len(data) and data[offset] == 0xFF:
        if data[offset + 1] in JPEG_SOF_MARKERS:
            height, width = struct.unpack(">HH", data[offset + 5 : offset + 9])
            return width, height
        offset += 2 + struct.unpack(">H", data[offset + 2 : offset + 4])[0]
    return None


def _validator_measurements(report):
    issues = report["issues"]
    return {
        "validator_errors": issues["numErrors"],
        "validator_warnings": issues["numWarnings"],
        "validator_infos": issues["numInfos"],
        "validator_hints": issues["numHints"],
        "validator_messages": [
            f"{message['code']} {message.get('pointer', '')}".strip()
            for message in issues["messages"]
            if message["severity"] in (SEVERITY_ERROR, SEVERITY_WARNING)
        ],
    }
