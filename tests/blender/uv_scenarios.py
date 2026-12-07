"""Build the meshes of the UV tests, save them and run the UV steps on them in one Blender session.

    blender --background --factory-startup --python uv_scenarios.py -- --blend meshes.blend --result result.json

The blend file holds the meshes as they were built, so that the command line tests can start from them. The result
file holds what the steps returned and what gameart.blender.measure measured afterwards.
"""
import argparse
import hashlib
import json
import sys
from pathlib import Path

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from gameart.blender import measure, uv  # noqa: E402

CUBE_VERTICES = [
    (-0.5, -0.5, 0.0), (0.5, -0.5, 0.0), (0.5, 0.5, 0.0), (-0.5, 0.5, 0.0),
    (-0.5, -0.5, 1.0), (0.5, -0.5, 1.0), (0.5, 0.5, 1.0), (-0.5, 0.5, 1.0),
]
# Bottom, top, front, right, back, left.
CUBE_FACES = [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]


def rect(u0, v0, u1, v1):
    return [(u0, v0), (u1, v0), (u1, v1), (u0, v1)]


def add_object(name, vertices, faces, uvs, materials=(), material_indices=None):
    """Create an object; uvs holds one list of UV coordinates per face."""
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(vertices, [], faces)
    mesh.uv_layers.new(name="UVMap").uv.foreach_set("vector", [value for face in uvs for uv in face for value in uv])
    for material in materials:
        mesh.materials.append(bpy.data.materials.get(material) or bpy.data.materials.new(material))
    if material_indices is not None:
        mesh.polygons.foreach_set("material_index", material_indices)
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def quads(name, sizes, uvs, **kwargs):
    """Disconnected quads in the XY plane, one per (width, height) in sizes, a metre apart."""
    vertices, faces, x = [], [], 0.0
    for width, height in sizes:
        faces.append(tuple(range(len(vertices), len(vertices) + 4)))
        vertices += [(x, 0.0, 0.0), (x + width, 0.0, 0.0), (x + width, height, 0.0), (x, height, 0.0)]
        x += width + 1.0
    return add_object(name, vertices, faces, uvs, **kwargs)


def build_meshes():
    # Materials A on bottom, top and front, B on right, back and left: eight edges lie between them.
    cube = add_object(
        "UV_Cube_Materials", CUBE_VERTICES, CUBE_FACES, [rect(0.1, 0.1, 0.9, 0.9)] * 6,
        materials=("M_A", "M_B"), material_indices=[0, 0, 0, 1, 1, 1],
    )
    # Sharp: bottom/front and right/back (inside one material each) and bottom/right (a material border).
    sharp = {frozenset(pair) for pair in ((0, 1), (2, 6), (1, 2))}
    for edge in cube.data.edges:
        edge.use_edge_sharp = frozenset(edge.vertices) in sharp

    # Four islands whose densities differ: 205, 145, 290 and 410 pixels per metre at 1024 pixels.
    quads(
        "UV_Strips", [(1.0, 1.0), (2.0, 1.0), (1.0, 0.5), (0.5, 0.5)], [rect(0.1, 0.1, 0.3, 0.3)] * 4,
        materials=("M_A",),
    )
    # One island of 100 square metres: it cannot fit 0..1 at 256 pixels per metre on a 1024 pixel texture.
    quads("UV_Big", [(10.0, 10.0)], [rect(0.0, 0.0, 1.0, 1.0)])
    # Two squares of 500 pixels and sixteen strips of 55.5 x 500 pixels at 1024 pixels per metre, stacked on each
    # other. They fit 0..1 with 8 pixels of padding (the squares side by side, the strips in a row below them), but
    # Blender's pack operator does not find that.
    for name in ("UV_Boxes", "UV_Boxes_Blender"):
        quads(
            name, [(500 / 1024, 500 / 1024)] * 2 + [(55.5 / 1024, 500 / 1024)] * 16,
            [rect(0.0, 0.0, 500 / 1024, 500 / 1024)] * 2 + [rect(0.0, 0.0, 55.5 / 1024, 500 / 1024)] * 16,
        )
    # Stacked and outside islands on the first layer.
    add_object(
        "UV_Lightmap", CUBE_VERTICES, CUBE_FACES, [rect(0.0, 0.0, 0.5, 0.5)] * 5 + [rect(0.8, 0.8, 1.6, 1.6)]
    )
    quads(
        "UV_Trims", [(1.0, 1.0)] * 3, [rect(0.3, 0.3, 0.5, 0.4), rect(0.1, 0.5, 0.9, 0.6), rect(0.6, 0.6, 0.9, 0.9)],
        materials=("M_Trim", "M_Other"), material_indices=[0, 0, 1],
    )
    # Two faces of different materials that share their UV edge: one island.
    add_object(
        "UV_TrimMixed", [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0), (2, 0, 0), (2, 1, 0)],
        [(0, 1, 2, 3), (1, 4, 5, 2)], [rect(0.0, 0.0, 0.5, 1.0), rect(0.5, 0.0, 1.0, 1.0)],
        materials=("M_Trim", "M_Other"), material_indices=[0, 1],
    )
    # Two islands 0.05 UV units apart in x, and one island in the middle of the texture.
    quads("UV_Gap", [(1.0, 1.0), (1.0, 1.0)], [rect(0.1, 0.2, 0.4, 0.6), rect(0.45, 0.2, 0.8, 0.6)])
    quads("UV_Alone", [(1.0, 1.0)], [rect(0.25, 0.25, 0.75, 0.75)])
    add_object("UV_Other", CUBE_VERTICES, CUBE_FACES, [rect(0.0, 0.0, 1.0, 1.0)] * 6)


def uv_bytes(obj, layer_index=0):
    values = np.empty(len(obj.data.loops) * 2, np.float32)
    obj.data.uv_layers[layer_index].uv.foreach_get("vector", values)
    return values.tobytes()


def uv_values(obj):
    values = np.empty(len(obj.data.loops) * 2, np.float32)
    obj.data.uv_layers.active.uv.foreach_get("vector", values)
    return values.reshape(-1, 2)


def face_uvs(obj, face):
    """The UV coordinates of one face in the active layer as a list of pairs."""
    polygon = obj.data.polygons[face]
    return uv_values(obj)[polygon.loop_start:polygon.loop_start + polygon.loop_total].tolist()


def scene_state():
    view_layer = bpy.context.view_layer
    active = view_layer.objects.active
    return {
        "active": active.name if active else None,
        "mode": active.mode if active else None,
        "selected": sorted(obj.name for obj in view_layer.objects if obj.select_get()),
    }


def select_only(names, active):
    bpy.ops.object.select_all(action="DESELECT")
    for name in names:
        bpy.data.objects[name].select_set(True)
    bpy.context.view_layer.objects.active = bpy.data.objects[active]


def run_seams():
    obj = bpy.data.objects["UV_Cube_Materials"]
    results = {
        "sharp": uv.mark_seams(obj, True, False),
        "borders": uv.mark_seams(obj, False, True, clear=True),
        "both": uv.mark_seams(obj, True, True, clear=True),
        "kept": uv.mark_seams(obj, False, False),
        "angle_below": uv.mark_seams(obj, False, False, angle_degrees=89, clear=True),
        "angle_above": uv.mark_seams(obj, False, False, angle_degrees=91, clear=True),
    }
    uv.mark_seams(obj, True, True, clear=True)
    results["measured_seams_after_both"] = measure.measure_object(obj)["uv_seams"]
    results["unwrap"] = {
        method: uv.unwrap(obj, method, angle_degrees=30 if method == uv.SMART_PROJECT else None)["islands"]
        for method in uv.unwrap_methods()
    }
    results["methods"] = uv.unwrap_methods()
    try:
        uv.unwrap(obj, uv.SMART_PROJECT)
    except ValueError as error:
        results["smart_project_without_angle"] = str(error)
    return results


def run_density():
    strips = bpy.data.objects["UV_Strips"]
    results = {"before": measure.measure_object(strips, 1024)}
    results["normalize"] = uv.normalize_texel_density(strips, 256, 1024)
    results["normalized"] = measure.measure_object(strips, 1024)
    results["pack"] = uv.pack(strips, 8, 1024, True, True)
    results["packed"] = measure.measure_object(strips, 1024)
    results["pack_rescaled"] = uv.pack(strips, 8, 1024, True, False)
    results["rescaled"] = measure.measure_object(strips, 1024)

    big = bpy.data.objects["UV_Big"]
    results["big_normalize"] = uv.normalize_texel_density(big, 256, 1024)
    results["big_normalized"] = measure.measure_object(big, 1024)
    results["big_pack"] = uv.pack(big, 8, 1024, True, True)
    return results


def run_boxes():
    boxes, blender = bpy.data.objects["UV_Boxes"], bpy.data.objects["UV_Boxes_Blender"]
    uv._pack(blender, 8, 1024, True, scale=False)  # what the operator alone makes of it
    return {
        "blender_alone": measure.measure_object(blender, 1024),
        "pack": uv.pack(boxes, 8, 1024, True, True),
        "packed": measure.measure_object(boxes, 1024),
    }


def run_lightmap():
    obj = bpy.data.objects["UV_Lightmap"]
    before = hashlib.md5(uv_bytes(obj)).hexdigest()
    results = {"before": measure.measure_object(obj, 1024, lightmap_layer="Lightmap")}
    results["make"] = uv.make_lightmap_uv(obj, "Lightmap", 4, 256, True)
    results["after"] = measure.measure_object(obj, 1024, lightmap_layer="Lightmap")
    results["update"] = uv.make_lightmap_uv(obj, "Lightmap", 4, 256, True)
    results["layer_unchanged"] = hashlib.md5(uv_bytes(obj)).hexdigest() == before
    results["layers"] = [[layer.name, layer.active, layer.active_render] for layer in obj.data.uv_layers]
    results["lightmap_measure_without_layer"] = sorted(
        key for key in measure.measure_object(obj, 1024) if key.startswith("lightmap_")
    )
    return results


def run_trims():
    obj = bpy.data.objects["UV_Trims"]
    other_before = face_uvs(obj, 2)
    results = {"height": uv.fit_faces_to_trim(obj, "M_Trim", [0.0, 0.75, 1.0, 1.0], "height")}
    results["height_faces"] = [face_uvs(obj, 0), face_uvs(obj, 1)]
    results["width"] = uv.fit_faces_to_trim(obj, "M_Trim", [0.25, 0.0, 0.75, 0.5], "width")
    results["width_faces"] = [face_uvs(obj, 0), face_uvs(obj, 1)]
    results["stretch"] = uv.fit_faces_to_trim(obj, "M_Trim", [0.0, 0.5, 0.5, 1.0], "stretch")
    results["stretch_faces"] = [face_uvs(obj, 0), face_uvs(obj, 1)]
    results["other_untouched"] = face_uvs(obj, 2) == other_before
    for name, call in {
        "mixed": lambda: uv.fit_faces_to_trim(bpy.data.objects["UV_TrimMixed"], "M_Trim", [0, 0, 1, 1], "height"),
        "unknown_material": lambda: uv.fit_faces_to_trim(obj, "M_Missing", [0, 0, 1, 1], "height"),
        "unknown_fit": lambda: uv.fit_faces_to_trim(obj, "M_Trim", [0, 0, 1, 1], "tile"),
    }.items():
        try:
            call()
        except ValueError as error:
            results[name] = str(error)
    return results


def run_gaps():
    return {
        "gap": measure.measure_object(bpy.data.objects["UV_Gap"], 1024),
        "alone": measure.measure_object(bpy.data.objects["UV_Alone"], 1024),
        "alone_without_size": measure.measure_object(bpy.data.objects["UV_Alone"]),
    }


def run_restore():
    """Every step has to leave the selection, the active object, its mode and the face selection as it found them."""
    obj = bpy.data.objects["UV_Cube_Materials"]
    steps = {
        "seams": lambda: uv.mark_seams(obj, True, True),
        "unwrap": lambda: uv.unwrap(obj, "angle_based"),
        "density": lambda: uv.normalize_texel_density(obj, 100, 1024),
        "pack": lambda: uv.pack(obj, 4, 1024, False, True),
        "lightmap": lambda: uv.make_lightmap_uv(obj, "Lightmap", 4, 256, False),
    }
    # Select the bottom and the front face with their vertices and edges, so that the selection is consistent.
    mesh = obj.data
    for items in (mesh.vertices, mesh.edges, mesh.polygons):
        items.foreach_set("select", [False] * len(items))
    for polygon in (mesh.polygons[0], mesh.polygons[2]):
        polygon.select = True
        for loop in mesh.loops[polygon.loop_start:polygon.loop_start + polygon.loop_total]:
            mesh.vertices[loop.vertex_index].select = True
            mesh.edges[loop.edge_index].select = True
    results = {}
    for mode in ("OBJECT", "EDIT"):
        select_only(["UV_Other", "UV_Gap"], "UV_Other")
        if mode == "EDIT":
            select_only(["UV_Cube_Materials"], "UV_Cube_Materials")
            bpy.ops.object.mode_set(mode="EDIT")
        for name, step in steps.items():
            before = scene_state()
            step()
            results[f"{mode}_{name}"] = {"before": before, "after": scene_state()}
        if mode == "EDIT":
            bpy.ops.object.mode_set(mode="OBJECT")
    results["selected_faces"] = sum(polygon.select for polygon in obj.data.polygons)
    return results


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--blend", required=True, help="Path of the .blend file with the meshes")
    parser.add_argument("--result", required=True, help="Path of the JSON file to write")
    args = parser.parse_args(argv)

    bpy.ops.wm.read_factory_settings(use_empty=True)
    build_meshes()
    bpy.ops.wm.save_as_mainfile(filepath=args.blend)
    result = {
        "seams": run_seams(), "density": run_density(), "boxes": run_boxes(), "lightmap": run_lightmap(),
        "trims": run_trims(),
        "gaps": run_gaps(), "restore": run_restore(),
    }
    Path(args.result).write_text(json.dumps(result), encoding="utf-8")


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
