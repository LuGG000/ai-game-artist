"""Measure which colours the visible surface of an asset shows, as shares of named palette colours.

A style guide states a palette and how much of each colour an object shows. The shares of a texture do not answer
that: hidden faces, the bake's margin and its fill value count there too. This measures the surface instead: points
spread evenly over the mesh, each with its base colour, counted for every view that sees it and weighted by how
squarely it faces that view. Lighting plays no part; it is the base colour, not a render.

The palette, the tolerance and the views are the game's (settings `style.*`, docs/palette.md); nothing is built in.
"""
import json
import re

import bpy
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree

from gameart import profile as profiles
from gameart.blender import capture, cli
from gameart.blender.asset import asset_root, unseen_parts

SAMPLES = 40000  # Points on the surface; a share is good to about 1 / sqrt(samples that are seen).
SEED = 0  # The same asset gives the same numbers.
SURFACE_OFFSET = 1e-4  # Blender units a visibility ray starts above its point.
UNMATCHED_LISTED = 5  # The most common colours outside the palette that are reported.
UNMATCHED_STEP = 16  # sRGB steps the colours outside the palette are grouped by.
NAME = re.compile(r"[a-z][a-z0-9_]*")
HEX = re.compile(r"#[0-9a-fA-F]{6}")


def parse_palette(palette):
    """{name: (r, g, b) in sRGB 0..255} from {name: "#rrggbb" or [r, g, b]}."""
    if not isinstance(palette, dict) or not palette:
        raise ValueError("style.palette must be an object of name -> colour with at least one entry")
    colours = {}
    for name, value in palette.items():
        if not NAME.fullmatch(name):
            raise ValueError(f"Palette name '{name}' must be lower snake case; it becomes part of a measurement id")
        if isinstance(value, str) and HEX.fullmatch(value):
            colours[name] = tuple(int(value[index:index + 2], 16) for index in (1, 3, 5))
        elif isinstance(value, list) and len(value) == 3 and all(isinstance(v, (int, float)) for v in value):
            colours[name] = tuple(float(v) for v in value)
        else:
            raise ValueError(f"Palette colour '{name}' must be \"#rrggbb\" or a list of 3 sRGB values of 0..255")
    return colours


def _base_colour_source(material, owner):
    """("constant", sRGB colour) or ("image", (H, W, 3) sRGB values) of a material's base colour."""
    if material is None:
        raise ValueError(f"Object '{owner}' has a face without a material")
    shader = None
    if material.node_tree is not None:
        shader = next((node for node in material.node_tree.nodes if node.type == "BSDF_PRINCIPLED"), None)
    if shader is None:
        raise ValueError(f"Material '{material.name}' has no Principled BSDF; its base colour cannot be read")
    base = capture.socket(shader.inputs, "Base Color")
    if not base.is_linked:
        return "constant", capture.linear_to_srgb(tuple(base.default_value)[:3])
    node = base.links[0].from_node
    if node.type != "TEX_IMAGE" or node.image is None:
        raise ValueError(
            f"The base colour of material '{material.name}' comes from a '{node.bl_idname}' node; bake it to a "
            "texture first"
        )
    path = bpy.path.abspath(node.image.filepath)
    file = capture.read_image_file(path)
    stored = file.pixels[:, :, :3].astype(np.float64)
    return "image", stored * 255.0 if file.colorspace == "sRGB" else capture.linear_to_srgb(stored)


def surface_triangles(mesh_objects, colours=True):
    """World-space triangles of evaluated meshes with, per triangle, its corner UVs and base colour source.

    colours=False reads no base colour: the list of sources is empty and the meshes need no materials.
    """
    depsgraph = bpy.context.evaluated_depsgraph_get()
    corners, uvs, source_of_triangle, sources = [], [], [], []
    for mesh_object in mesh_objects:
        evaluated = mesh_object.evaluated_get(depsgraph)
        mesh = evaluated.to_mesh()
        try:
            mesh.calc_loop_triangles()
            matrix = np.array(evaluated.matrix_world)
            points = capture.read_array(mesh.vertices, "co", np.float64, 3) @ matrix[:3, :3].T + matrix[:3, 3]
            loops = capture.read_array(mesh.loop_triangles, "loops", np.int32, 3)
            vertices = capture.read_array(mesh.loop_triangles, "vertices", np.int32, 3)
            slot = capture.read_array(mesh.loop_triangles, "material_index", np.int32)
            layer = mesh.uv_layers.active
            uv = None if layer is None else capture.read_array(layer.uv, "vector", np.float64, 2)
            slots = [slot_.material for slot_ in evaluated.material_slots]
            first = len(sources)
            for index in np.unique(slot) if colours else ():
                material = slots[index] if index < len(slots) else None
                source = _base_colour_source(material, mesh_object.name)
                if source[0] == "image" and uv is None:
                    raise ValueError(f"Object '{mesh_object.name}' has a base colour texture but no UV layer")
                sources.append(source)
            corners.append(points[vertices])
            uvs.append(np.zeros((len(loops), 3, 2)) if uv is None else uv[loops])
            source_of_triangle.append(first + np.searchsorted(np.unique(slot), slot))
        finally:
            evaluated.to_mesh_clear()
    return np.concatenate(corners), np.concatenate(uvs), np.concatenate(source_of_triangle), sources


def sample_surface(corners, uvs, source_of_triangle, sources, count):
    """Points spread evenly over the surface: (positions, unit normals, sRGB colours)."""
    normals = np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0])
    area = 0.5 * np.linalg.norm(normals, axis=1)
    if not area.sum() > 0:
        raise ValueError("The object has no surface")
    random = np.random.default_rng(SEED)
    triangle = random.choice(len(corners), size=count, p=area / area.sum())
    root, second = np.sqrt(random.random(count)), random.random(count)
    weights = np.stack([1 - root, root * (1 - second), root * second], axis=1)
    positions = np.einsum("ij,ijk->ik", weights, corners[triangle])
    coordinates = np.einsum("ij,ijk->ik", weights, uvs[triangle])
    unit = normals[triangle] / (2 * area[triangle])[:, None]
    return positions, unit, base_colours(sources, source_of_triangle[triangle], coordinates)


def base_colours(sources, source_of_point, coordinates):
    """sRGB base colour of points, each given by the index of its colour source and its UV."""
    colours = np.zeros((len(coordinates), 3))
    for index, (kind, value) in enumerate(sources):
        chosen = source_of_point == index
        if kind == "constant":
            colours[chosen] = value
        else:
            height, width = value.shape[:2]
            column = np.floor((coordinates[chosen, 0] % 1.0) * width).astype(int) % width
            row = np.floor((coordinates[chosen, 1] % 1.0) * height).astype(int) % height
            colours[chosen] = value[row, column]
    return colours


def surface_tree(corners):
    """A BVH tree of triangles given as (N, 3, 3) corners; triangle i of the tree is corners[i]."""
    return BVHTree.FromPolygons(
        [Vector(point) for point in corners.reshape(-1, 3)],
        [(3 * index, 3 * index + 1, 3 * index + 2) for index in range(len(corners))],
    )


def _seen_weight(positions, normals, corners, views):
    """How much every point counts: the sum over the views that see it of how squarely it faces them."""
    tree = surface_tree(corners)
    weight = np.zeros(len(positions))
    for view in views:
        to_eye = -Vector(capture.VIEWS[view][0]).normalized()
        facing = normals @ np.array(to_eye)
        for index in np.nonzero(facing > 0)[0]:
            origin = Vector(positions[index] + normals[index] * SURFACE_OFFSET)
            if tree.ray_cast(origin, to_eye)[0] is None:
                weight[index] += facing[index]
    return weight


def measure_palette(obj, palette, tolerance, views):
    """Shares of the palette colours on the surface of an asset that the views see; see docs/palette.md."""
    unknown = [view for view in views if view not in capture.VIEWS]
    if unknown or not views:
        raise ValueError(
            f"style.palette_views must name views out of {list(capture.VIEWS)}, not {unknown or views}"
        )
    colours = parse_palette(palette)
    root = asset_root(obj)
    left_out = {part for hidden in unseen_parts(root) for part in (hidden, *hidden.children_recursive)}
    mesh_objects = [
        part for part in (root, *root.children_recursive) if part.type == "MESH" and part not in left_out
    ]
    if not mesh_objects:
        raise ValueError(f"Object '{obj.name}' has no mesh geometry")

    surface = surface_triangles(mesh_objects)
    positions, normals, sampled = sample_surface(*surface, SAMPLES)
    weight = _seen_weight(positions, normals, surface[0], views)
    total = weight.sum()
    if not total > 0:
        raise ValueError(f"No surface of '{root.name}' is seen from the views {views}")

    names = list(colours)
    distance = np.linalg.norm(sampled[:, None, :] - np.array([colours[name] for name in names])[None], axis=2)
    nearest = distance.argmin(axis=1)
    matched = distance.min(axis=1) <= tolerance
    measurements = {
        f"palette_share_{name}": float(weight[matched & (nearest == index)].sum() / total)
        for index, name in enumerate(names)
    }
    outside = ~matched & (weight > 0)
    measurements.update(
        palette_unmatched_share=float(weight[outside].sum() / total),
        palette_unmatched_colors=_common_colours(sampled[outside], weight[outside]),
        palette_visible_samples=int((weight > 0).sum()),
    )
    return measurements


def _common_colours(colours, weight):
    """The most common of some sRGB colours as "#rrggbb": similar colours form a group, named by its mean."""
    if not len(colours):
        return []
    groups, group_of = np.unique(np.floor(colours / UNMATCHED_STEP).astype(int), axis=0, return_inverse=True)
    group_of = group_of.ravel()
    group_weight = np.bincount(group_of, weight, minlength=len(groups))
    mean = np.stack(
        [np.bincount(group_of, weight * colours[:, channel], minlength=len(groups)) for channel in range(3)], axis=1
    ) / group_weight[:, None]
    order = np.argsort(-group_weight)[:UNMATCHED_LISTED]
    return ["#%02x%02x%02x" % tuple(np.round(mean[index]).clip(0, 255).astype(int)) for index in order]


def add_command(commands):
    """Register `palette`: the colour shares of the visible surface, judged when a profile is given."""
    parser = commands.add_parser(
        "palette", help="Measure the shares of the palette colours on the visible surface of an asset"
    )
    cli.add_object_arguments(parser)
    cli.add_profile_arguments(parser)
    parser.add_argument("--palette", help='JSON: {"white": "#e8e6e0", "accent": [240, 122, 22]} [style.palette]')
    parser.add_argument(
        "--tolerance", type=float,
        help="Largest sRGB distance (0..255 per channel) at which a colour counts as a palette colour "
        "[style.palette_tolerance]",
    )
    parser.add_argument(
        "--views", help=f"Comma separated views out of {', '.join(capture.VIEWS)} [style.palette_views]"
    )
    parser.add_argument("--output", type=cli.path_argument, help="JSON file to write; default: one line on stdout")
    parser.set_defaults(run=_run_command)


def _run_command(args):
    profile = profiles.load_profile(args.profile) if args.profile else None
    documents = []
    for obj in cli.select_objects(args):
        asset = asset_root(obj).name
        settings = cli.load_settings(args, asset)
        try:
            palette = json.loads(args.palette) if args.palette else None
        except json.JSONDecodeError as error:
            raise ValueError(f"--palette is not JSON: {error}") from error
        views = args.views.split(",") if args.views else None
        measurements = measure_palette(
            obj,
            cli.option(palette, settings, "style", "palette"),
            cli.option(args.tolerance, settings, "style", "palette_tolerance"),
            cli.option(views, settings, "style", "palette_views"),
        )
        if profile is None:
            documents.append({"asset": asset, "source": cli.SOURCE, "measurements": measurements})
        else:
            documents.append(
                profiles.build_report(asset, cli.SOURCE, measurements, profile, args.asset_class, args.target)
            )
    cli.write_result(documents[0] if cli.single_object(args) else documents, args.output)
    return cli.EXIT_FAILED if any(document.get("passed") is False for document in documents) else 0
