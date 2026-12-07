"""Bake procedural materials to textures that tile, and check that textures tile.

A tiling texture repeats over a surface; a seam shows where its last pixel row or column meets its first. Nothing here
decides what a tile should look like: its world size, the maps, the resolution and everything else come from
arguments or from the game's art profile (`tile` and `bake` settings, see docs/settings.md); a value that is neither
given nor in the profile is an error. How the numbers are defined and which nodes are handled is in
docs/tiling-materials.md.

`tile_bake` bakes a material onto a flat plane of one tile, with the bake pipeline of bake.py. A procedural material
only repeats when its texture coordinates are periodic over the tile; `make_periodic` rewires the noise and Voronoi
textures of a material onto a 4D torus, and `check_periodic` says which nodes are known to repeat. `measure_tile`
measures a texture from its pixels.

Live Blender, also through the Blender MCP (a long bake belongs into a headless job, see docs/jobs.md):

    import bpy, sys
    sys.path.insert(0, r"<repo>")
    from gameart.blender import capture, tiling
    tiling.make_periodic(bpy.data.materials["M_Rock"], tile_size=2.0)
    tiling.measure_tile(capture.read_image("rock_base_color.png"))

Headless: `run.py -- tile-bake` and `run.py -- tile-check`, see run.py and add_command below.
"""
import argparse
import math
from pathlib import Path
from typing import NamedTuple

import bpy
import numpy as np

from gameart import profile as profiles
from gameart.blender import bake, capture, cli
from gameart.blender.measure import DECIMALS, scene_unit_scale

# The constants below are measuring precision and structure, not asset rules.
FLAT_PRECISION = 1e-6  # Pixel values (0..1) differing by less are equal; an image that varies less is flat.
PERIOD_PRECISION = 1e-6  # A cell count this close to a whole number is whole.
LOW_FREQUENCY_CYCLES = 2.0  # tile_low_frequency_ratio counts the variance at up to this many cycles per tile.
MIN_SIDE = 3  # Pixels per side an image needs for the seam error: the first, the last and one between.
TILE_UV_LAYER = "UVMap"  # Name of the UV layer of the tile plane.
TILE_COORDINATES_LABEL = "gameart_tile_coordinates"  # Labels of the nodes make_periodic adds.
TILE_VECTOR_LABEL = "gameart_tile_vector"
TILE_W_LABEL = "gameart_tile_w"
PREVIEW_REPEATS = 3

PERIODIC, REWIRE, REFUSED = "periodic", "rewire", "refused"
NOISE_TEXTURES = ("TEX_NOISE", "TEX_VORONOI")  # Both have a 4D mode, a Scale, a Vector and a W input.
TEXTURES = NOISE_TEXTURES + ("TEX_CHECKER", "TEX_BRICK")
COORDINATES = ("TEX_COORD", "UVMAP")
# Nodes whose result at a point depends on their inputs at that point only (or, for bump and normal map, on the
# neighbourhood of the point): they repeat when what feeds them repeats.
POINTWISE = frozenset({
    "OUTPUT_MATERIAL", "BSDF_PRINCIPLED", "BSDF_DIFFUSE", "EMISSION", "MIX_SHADER", "DISPLACEMENT", "BUMP",
    "NORMAL_MAP", "VALTORGB", "MATH", "VECT_MATH", "MIX", "MIX_RGB", "INVERT", "HUE_SAT", "BRIGHTCONTRAST", "GAMMA",
    "CURVE_RGB", "CURVE_FLOAT", "CURVE_VEC", "RGB", "VALUE", "SEPARATE_COLOR", "COMBINE_COLOR", "SEPXYZ", "COMBXYZ",
    "CLAMP", "MAP_RANGE", "RGBTOBW", "BLACKBODY", "REROUTE", "FRAME",
})


class _Finding(NamedTuple):
    node: object
    status: str  # PERIODIC, REWIRE (periodic once rewired) or REFUSED
    reason: str


def _number(value):
    return round(float(value), DECIMALS) + 0.0  # + 0.0 turns -0.0 into 0.0


# --- Measuring a texture -----------------------------------------------------------------------------------------


def _seam(values, axis):
    """(seam error, largest wrap step) along an axis of (H, W, 3) values."""
    wrap = np.abs(np.take(values, 0, axis) - np.take(values, -1, axis))
    interior = np.abs(np.diff(values, axis=axis)).mean()
    if wrap.mean() <= FLAT_PRECISION and interior <= FLAT_PRECISION:
        return 1.0, 0.0
    return wrap.mean() / max(interior, FLAT_PRECISION), wrap.max()


def measure_tile(pixels):
    """Return the `tile_*` measurements of a texture given as (height, width, channels) floats; alpha is ignored.

    The ids and their definitions are in docs/measurements.md and docs/tiling-materials.md.
    """
    values = np.asarray(pixels, np.float64)[:, :, :3]
    height, width = values.shape[:2]
    if min(height, width) < MIN_SIDE:
        raise ValueError(f"An image of {width} x {height} pixels is too small; each side needs {MIN_SIDE} pixels")
    grey = values.mean(axis=2)
    contrast = grey.std()
    flat = bool(contrast <= FLAT_PRECISION)

    error_x, step_x = _seam(values, axis=1)
    error_y, step_y = _seam(values, axis=0)
    low_frequency = 0.0
    if not flat:
        power = np.abs(np.fft.fft2(grey - grey.mean())) ** 2
        cycles = np.hypot(*np.meshgrid(np.fft.fftfreq(width) * width, np.fft.fftfreq(height) * height))
        low_frequency = power[cycles <= LOW_FREQUENCY_CYCLES].sum() / power.sum()
    return {
        "tile_seam_error_x": _number(error_x),
        "tile_seam_error_y": _number(error_y),
        "tile_seam_max_step_x": _number(step_x),
        "tile_seam_max_step_y": _number(step_y),
        "tile_low_frequency_ratio": _number(low_frequency),
        "tile_mean": _number(grey.mean()),
        "tile_contrast": _number(contrast),
        "tile_flat": flat,
    }


def write_preview(pixels, path):
    """Write the texture repeated 3 x 3 times as an 8-bit PNG, to look at how it tiles."""
    tiled = np.tile(np.clip(np.asarray(pixels, np.float64)[:, :, :3], 0.0, 1.0), (PREVIEW_REPEATS, PREVIEW_REPEATS, 1))
    rgba = np.full((*tiled.shape[:2], 4), 255, np.uint8)
    rgba[:, :, :3] = np.round(tiled * 255.0)
    capture.write_png(path, rgba)


# --- Making a material periodic ----------------------------------------------------------------------------------


def _whole(value):
    return abs(value - round(value)) <= PERIOD_PRECISION


def _coordinate_length(node, tile_size):
    """(length of the tile in the node's texture coordinates, None), or (None, why the coordinates cannot be used).

    An unconnected Vector input means the Generated coordinates, which run from 0 to 1 over the plane; so do UV.
    Object coordinates are in Blender units, `tile_size` long over the plane.
    """
    socket = node.inputs["Vector"]
    if not socket.links:
        return 1.0, None
    source, output = socket.links[0].from_node, socket.links[0].from_socket
    if source.type == "TEX_COORD" and output.name in ("Generated", "UV"):
        return 1.0, None
    if source.type == "TEX_COORD" and output.name == "Object":
        return tile_size, None
    if source.type == "UVMAP" and source.uv_map in ("", TILE_UV_LAYER):
        return 1.0, None
    return None, f"its Vector comes from {source.bl_label} ({output.name}), which this tool cannot follow"


def _first_linked(node, *names):
    """The first of these inputs that has a link; unavailable sockets, like W in 3D mode, are looked at too."""
    return next((socket.name for socket in node.inputs if socket.name in names and socket.links), None)


def _classify_texture(node, tile_size):
    vector = node.inputs["Vector"].links
    if node.type in NOISE_TEXTURES and vector and vector[0].from_node.label == TILE_VECTOR_LABEL:
        return PERIODIC, "already on the 4D torus"
    length, reason = _coordinate_length(node, tile_size)
    if reason:
        return REFUSED, reason
    if node.type in NOISE_TEXTURES:
        linked = _first_linked(node, "Scale", "W")
        if linked:
            return REFUSED, f"its {linked} input is linked"
        return REWIRE, "not periodic as it is"
    if node.type == "TEX_CHECKER":
        return _classify_checker(node, length)
    return _classify_brick(node, length)


def _classify_checker(node, length):
    if _first_linked(node, "Scale"):
        return REFUSED, "its Scale input is linked"
    cells = node.inputs["Scale"].default_value * length
    if not _whole(cells / 2):
        return REFUSED, f"{cells:g} squares over the tile; a checker repeats over an even whole number"
    return PERIODIC, f"{cells:g} squares over the tile"


def _classify_brick(node, length):
    linked = _first_linked(node, "Scale", "Brick Width", "Row Height")
    if linked:
        return REFUSED, f"its {linked} input is linked"
    scale = node.inputs["Scale"].default_value * length
    across = scale / node.inputs["Brick Width"].default_value
    rows = scale / node.inputs["Row Height"].default_value
    if not (_whole(across) and _whole(rows)):
        return REFUSED, f"{across:g} bricks across and {rows:g} rows over the tile; both must be whole numbers"
    if node.squash != 1.0:
        return REFUSED, "a squash other than 1 changes the width of some rows"
    if node.offset != 0.0 and node.offset_frequency:
        first, second = node.inputs["Color1"], node.inputs["Color2"]
        if first.links or second.links or tuple(first.default_value) != tuple(second.default_value):
            return REFUSED, "rows are offset and the two brick colours differ: the halves of a brick at the edge differ"
        if not _whole(rows / node.offset_frequency):
            return REFUSED, f"{rows:g} rows over the tile is not a multiple of the offset frequency"
    return PERIODIC, f"{across:g} bricks across and {rows:g} rows over the tile"


def _classify_coordinates(node):
    if node.label == TILE_COORDINATES_LABEL:
        return None
    for output in node.outputs:
        for link in output.links:
            if link.to_node.type not in TEXTURES or link.to_socket.name != "Vector":
                return REFUSED, (
                    f"its {output.name} output feeds {link.to_node.bl_label} ({link.to_socket.name}); "
                    "coordinates are only periodic as the Vector input of a texture"
                )
    return None


def _findings(material, tile_size):
    if material.node_tree is None:
        raise ValueError(f"Material '{material.name}' has no node tree")
    findings = []
    for node in material.node_tree.nodes:
        if node.type in TEXTURES:
            finding = _classify_texture(node, tile_size)
        elif node.type in COORDINATES:
            finding = _classify_coordinates(node)
        elif node.type in POINTWISE:
            finding = None
        else:
            finding = REFUSED, f"{node.bl_label} is not known to repeat over the tile"
        if finding:
            findings.append(_Finding(node, *finding))
    return findings


def _summary(findings, rewired=()):
    return {
        "rewired": sorted(rewired),
        "periodic": sorted(f.node.name for f in findings if f.status == PERIODIC),
        "needs_rewiring": sorted(f.node.name for f in findings if f.status == REWIRE and f.node.name not in rewired),
        "refused": [
            {"node": f.node.name, "type": f.node.bl_label, "reason": f.reason}
            for f in findings if f.status == REFUSED
        ],
    }


def check_periodic(material, tile_size):
    """Say which nodes of a material repeat over the tile, without changing it.

    tile_size: the length of the tile in Blender units, for Object coordinates. Returns `periodic` (node names known
    to repeat), `needs_rewiring` (noise and Voronoi textures `make_periodic` can fix), `refused` (nodes that are not
    known to repeat, with the reason) and `rewired` (always empty). The material tiles when `needs_rewiring` and
    `refused` are empty.
    """
    return _summary(_findings(material, tile_size))


def make_periodic(material, tile_size):
    """Make the noise and Voronoi textures of a material repeat over the tile; return the summary of check_periodic.

    Each of them is switched to its 4D mode and fed the point on a torus, (cos u, sin u, cos v) as Vector and sin v as
    W, where u and v run from 0 to 1 over the tile (the UV coordinates of the tile plane). Its Scale becomes the
    radius that keeps the number of features over the tile it had: scale times the tile length, over 2 pi. The result
    looks like the original at the same scale but is another pattern. Checker and brick textures are not changed;
    they are only reported when their scale makes them repeat. Nodes that are not known to repeat stay as they are
    and are listed as `refused`; `rewired` lists the nodes that were changed.
    """
    findings = _findings(material, tile_size)
    rewired = [finding for finding in findings if finding.status == REWIRE]
    if rewired:
        vector, w = _torus_sockets(material.node_tree)
        for finding in rewired:
            _rewire(material.node_tree, finding.node, vector, w, _coordinate_length(finding.node, tile_size)[0])
    return _summary(findings, [finding.node.name for finding in rewired])


def _torus_sockets(tree):
    """The (Vector, W) sockets that give the point on the torus of the tile; the nodes are made once."""
    labelled = {node.label: node for node in tree.nodes if node.label in (TILE_VECTOR_LABEL, TILE_W_LABEL)}
    if len(labelled) == 2:
        return labelled[TILE_VECTOR_LABEL].outputs["Vector"], labelled[TILE_W_LABEL].outputs[0]
    nodes, links = tree.nodes, tree.links
    coordinates = nodes.new("ShaderNodeTexCoord")
    coordinates.label = TILE_COORDINATES_LABEL
    uv = nodes.new("ShaderNodeSeparateXYZ")
    links.new(coordinates.outputs["UV"], uv.inputs["Vector"])

    def circle(source, operation):
        angle = nodes.new("ShaderNodeMath")
        angle.operation = "MULTIPLY"
        angle.inputs[1].default_value = math.tau
        links.new(source, angle.inputs[0])
        trigonometry = nodes.new("ShaderNodeMath")
        trigonometry.operation = operation
        links.new(angle.outputs[0], trigonometry.inputs[0])
        return trigonometry

    vector = nodes.new("ShaderNodeCombineXYZ")
    vector.label = TILE_VECTOR_LABEL
    links.new(circle(uv.outputs["X"], "COSINE").outputs[0], vector.inputs["X"])
    links.new(circle(uv.outputs["X"], "SINE").outputs[0], vector.inputs["Y"])
    links.new(circle(uv.outputs["Y"], "COSINE").outputs[0], vector.inputs["Z"])
    w = circle(uv.outputs["Y"], "SINE")
    w.label = TILE_W_LABEL
    return vector.outputs["Vector"], w.outputs[0]


def _rewire(tree, node, vector, w, length):
    dimensions = "noise_dimensions" if node.type == "TEX_NOISE" else "voronoi_dimensions"
    setattr(node, dimensions, "4D")
    node.inputs["Scale"].default_value *= length / math.tau
    tree.links.new(vector, node.inputs["Vector"])
    tree.links.new(w, node.inputs["W"])


# --- Baking a tile -----------------------------------------------------------------------------------------------


def _tile_plane(name, size, material):
    """A plane in the XY plane from 0 to size (Blender units) with UVs from 0 to 1, in the scene."""
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata([(0.0, 0.0, 0.0), (size, 0.0, 0.0), (size, size, 0.0), (0.0, size, 0.0)], [], [(0, 1, 2, 3)])
    mesh.uv_layers.new(name=TILE_UV_LAYER).uv.foreach_set("vector", [0.0, 0.0, 1.0, 0.0, 1.0, 1.0, 0.0, 1.0])
    mesh.materials.append(material)
    plane = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(plane)
    return plane


def _remove(plane, material):
    if plane is not None:
        mesh = plane.data
        bpy.data.objects.remove(plane)
        bpy.data.meshes.remove(mesh)
    if material is not None:
        bpy.data.materials.remove(material)
    bpy.context.view_layer.update()  # the view layer must not keep a base for the removed object


def bake_tile(material, tile_size_metres, make_options, periodic=False, require_seamless=False, keep=False,
              on_map=None):
    """Bake a material onto a plane of one tile and return the bake result with the tile measurements of every image.

    material: the material to bake; it is not changed, a copy is. tile_size_metres: the world size one repeat covers.
    make_options: a function (plane) -> bake.Options; the plane has the UV layer the bake needs. periodic: first
    run make_periodic on the copy. require_seamless: refuse, before baking, when a node is not known to repeat.
    keep: leave the plane and the copy of the material, named `<material>_tile`, in the file.

    The result is that of bake.bake_target plus `tile` (`size_metres`, `texel_density` in pixels per metre,
    `seamless`, and the summary of make_periodic or check_periodic) and the `measurements` of measure_tile for
    every image. `seamless` is True when every node is known to repeat; the measurements say how it came out.
    """
    if isinstance(tile_size_metres, bool) or not isinstance(tile_size_metres, (int, float)) or tile_size_metres <= 0:
        raise ValueError(f"Setting 'tile.size_metres' must be a number above 0, not {tile_size_metres!r}")
    tile_size = tile_size_metres / scene_unit_scale()
    work = plane = None
    succeeded = False
    try:
        work = material.copy()
        work.name = f"{material.name}_tile"
        summary = make_periodic(work, tile_size) if periodic else check_periodic(work, tile_size)
        seamless = not (summary["needs_rewiring"] or summary["refused"])
        if require_seamless and not seamless:
            raise ValueError(_refusal(material.name, summary))
        plane = _tile_plane(work.name, tile_size, work)
        options = make_options(plane)
        with cli.restored_selection():
            result = bake.bake_target(plane, [], options, on_map)
        for image in result["images"]:
            image["measurements"] = measure_tile(capture.read_image(image["path"]))
        result["tile"] = {
            "size_metres": tile_size_metres,
            "texel_density": options.size / tile_size_metres,
            "seamless": seamless,
            **summary,
        }
        succeeded = True
        return result
    finally:
        if not (keep and succeeded):
            _remove(plane, work)


def _refusal(name, summary):
    problems = [f"'{node}' needs --make-periodic" for node in summary["needs_rewiring"]]
    problems += [f"'{item['node']}' ({item['type']}): {item['reason']}" for item in summary["refused"]]
    return f"Material '{name}' is not known to tile, nothing was baked: " + "; ".join(problems)


# --- Commands ----------------------------------------------------------------------------------------------------


def add_command(commands):
    """Register `tile-bake` and `tile-check`."""
    tile_bake = commands.add_parser("tile-bake", help="Bake a material to a tileable texture set on a plane")
    tile_bake.add_argument("--material", required=True, help="Name of the material to bake")
    tile_bake.add_argument(
        "--tile-size-metres", type=float, help="World size of one repeat in metres [tile.size_metres]"
    )
    tile_bake.add_argument(
        "--make-periodic", action="store_true", help="Rewire the noise and Voronoi textures of a copy to repeat"
    )
    tile_bake.add_argument(
        "--require-seamless", action="store_true", help="Refuse to bake when a node is not known to repeat"
    )
    tile_bake.add_argument("--maps", help=f"Comma separated maps: {', '.join(bake.MAP_IDS)} [bake.maps]")
    tile_bake.add_argument("--size", type=int, help="Texture edge in pixels [bake.size]")
    tile_bake.add_argument("--samples", type=int, help="Cycles samples [bake.samples]")
    tile_bake.add_argument("--packing", help='JSON: {"orm": ["ao", "roughness", "metallic"]} [bake.packing]')
    tile_bake.add_argument("--fill", help="JSON: map id to the value of texels no island covers [bake.fill]")
    tile_bake.add_argument("--image-format", help="Blender image format id, e.g. PNG [bake.image_format]")
    tile_bake.add_argument("--device", help="GPU or CPU [bake.device]")
    tile_bake.add_argument("--thickness-distance", type=float, help="Metres [bake.thickness_distance]")
    tile_bake.add_argument(
        "--textures-dir", required=True, type=cli.path_argument, help="Directory the images are written to"
    )
    cli.add_profile_arguments(tile_bake)
    cli.add_setting_arguments(tile_bake)
    cli.add_save_argument(tile_bake)
    tile_bake.add_argument("--output", type=cli.path_argument, help="JSON file to write; default: one line on stdout")
    tile_bake.set_defaults(run=_bake_command)

    check = commands.add_parser("tile-check", help="Measure whether textures tile, optionally with a 3 x 3 preview")
    check.add_argument(
        "--image", action="append", required=True, type=cli.path_argument,
        help="Image file; may be given several times",
    )
    check.add_argument(
        "--preview", metavar="OUT.png", type=cli.path_argument,
        help="Write the image repeated 3 x 3 here; needs one --image",
    )
    cli.add_profile_arguments(check)
    check.add_argument("--output", type=cli.path_argument, help="JSON file to write; default: one line on stdout")
    check.set_defaults(run=_check_command)


def _bake_command(args):
    if args.material not in bpy.data.materials:
        raise ValueError(
            f"No material named '{args.material}' in the file; a material without users is not saved in a .blend "
            "file, give it a fake user"
        )
    settings = cli.apply_setting_arguments(cli.load_settings(args, args.material), args)
    size = cli.option(args.tile_size_metres, settings, "tile", "size_metres")
    # The plane fills the whole UV square, so there is no island border to extend: no margin, no UV layer choice.
    namespace = argparse.Namespace(
        **vars(args), margin_pixels=0, uv_layer=None, cage=None, cage_extrusion=None, max_ray_distance=None,
        material_name=None,
    )
    result = bake_tile(
        bpy.data.materials[args.material], size,
        lambda plane: bake.resolve_options(namespace, settings, plane, []),
        args.make_periodic, args.require_seamless, keep=bool(args.save),
    )
    cli.save_if_asked(args)
    cli.write_result(result, args.output)
    return 0


def _check_command(args):
    if args.preview and len(args.image) != 1:
        raise ValueError("--preview needs exactly one --image")
    profile = profiles.load_profile(args.profile) if args.profile else None
    documents = []
    for path in args.image:
        pixels = capture.read_image(path)
        measurements = measure_tile(pixels)
        asset = Path(path).stem
        document = (
            {"asset": asset, "source": cli.SOURCE, "measurements": measurements} if profile is None
            else profiles.build_report(asset, cli.SOURCE, measurements, profile, args.asset_class, args.target)
        )
        documents.append({**document, "image": str(path)})
        if args.preview:
            write_preview(pixels, args.preview)
    cli.write_result(documents[0] if len(documents) == 1 else documents, args.output)
    return cli.EXIT_FAILED if any(document.get("passed") is False for document in documents) else 0
