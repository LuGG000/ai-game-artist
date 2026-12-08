"""Simplify a mesh with gltfpack (meshoptimizer), which keeps the borders of the UV islands where they are.

Blender's edge collapse has no option for UV seams: it moves the UVs next to a seam, so a texture with a pattern
breaks on the lower LOD levels. meshoptimizer collapses a seam only along itself and weighs normals and UVs in its
error, so the texture stays where it was. The mesh takes a round trip through a temporary glTF file: export,
`gltfpack -si`, import. gltfpack is a program of its own; nothing is installed into Blender.

What the round trip carries: positions, normals (as custom normals), every UV layer and the material of every
face. Seams and sharp edges are marked again from the UVs and normals of the result. Shape keys, vertex groups and
colour attributes are not carried; a mesh that has them is refused.
"""
import subprocess
import tempfile
from pathlib import Path

import bmesh
import bpy
import numpy as np

from gameart.blender import capture

TEMPORARY_SCENE = "gameart_simplify"
PLACEHOLDER = "gameart_slot_{index}"  # Material that stands for a slot during the round trip.
WELD_DISTANCE = 1e-6  # Blender units; glTF stores a vertex once per UV and normal, the copies are welded again.
SAME_UV = 1e-6  # Largest difference at which the UVs of two corners are one UV.
SAME_NORMAL = 2e-3  # The same for unit normals (0.1 degrees); a custom normal is stored as two 16 bit angles.
NORMAL_LAYER = "gameart_corner_normal"  # Carries the normals of the corners through the weld.
TIMEOUT = 600  # Seconds gltfpack gets.


def simplified_mesh(source, ratio, error_limit, lock_borders, across_seams, gltfpack):
    """A new mesh: the evaluated mesh of source, reduced to about `ratio` of its triangles.

    error_limit: the largest error gltfpack may make, as a share of the size of the mesh (`-se`); it stops early
    rather than exceed it, so the ratio can stay above the request.
    lock_borders: open borders keep every vertex (`-slb`).
    across_seams: also collapse across UV seams and hard edges (`-sp`); without it they collapse only along
    themselves.
    gltfpack: path of the gltfpack executable.
    """
    if not gltfpack or not Path(gltfpack).is_file():
        raise ValueError(f"gltfpack was not found at '{gltfpack}'; name it with --gltfpack or in the machine file")
    if isinstance(error_limit, bool) or not isinstance(error_limit, (int, float)) or not 0 < error_limit <= 1:
        raise ValueError(f"Setting 'lod.error_limit' must be a number above 0 and at most 1, not {error_limit!r}")
    _refuse_what_is_not_carried(source)

    before = set(bpy.data.user_map())
    depsgraph = bpy.context.evaluated_depsgraph_get()
    mesh = bpy.data.meshes.new_from_object(
        source.evaluated_get(depsgraph), preserve_all_data_layers=True, depsgraph=depsgraph
    )
    materials = list(mesh.materials)
    uv_names = [layer.name for layer in mesh.uv_layers]
    window = bpy.context.window
    window_scene = window.scene if window else None
    scene = bpy.data.scenes.new(TEMPORARY_SCENE)
    result = None
    try:
        for index in range(len(materials)):  # replaced in place: clearing the list would reset the faces to slot 0
            mesh.materials[index] = bpy.data.materials.new(PLACEHOLDER.format(index=index))
        scene.collection.objects.link(bpy.data.objects.new(TEMPORARY_SCENE, mesh))
        with tempfile.TemporaryDirectory() as folder:
            full, reduced = Path(folder) / "full.glb", Path(folder) / "reduced.glb"
            with bpy.context.temp_override(scene=scene, view_layer=scene.view_layers[0]):
                bpy.ops.export_scene.gltf(
                    filepath=str(full), export_format="GLB", use_active_scene=True, export_apply=False,
                    export_tangents=False, export_image_format="NONE", export_vertex_color="NONE",
                    export_skins=False, export_animations=False, export_morph=False,
                )
            _run_gltfpack(gltfpack, full, reduced, ratio, error_limit, lock_borders, across_seams)
            known = set(scene.objects)
            with bpy.context.temp_override(scene=scene, view_layer=scene.view_layers[0]):
                bpy.ops.import_scene.gltf(filepath=str(reduced))
        imported = [obj for obj in scene.objects if obj not in known and obj.type == "MESH"]
        if len(imported) != 1:
            raise ValueError(f"gltfpack returned {len(imported)} meshes for '{source.name}' instead of one")
        result = imported[0].data
        _restore_materials(result, materials)
        for layer, name in zip(result.uv_layers, uv_names):
            layer.name = name
        _weld_and_mark(result)
    finally:
        if window:
            window.scene = window_scene
        bpy.data.batch_remove(set(bpy.data.user_map()) - before - {result})
    return result


def _refuse_what_is_not_carried(source):
    lost = []
    if source.data.shape_keys is not None:
        lost.append("shape keys")
    if source.vertex_groups:
        lost.append("vertex groups")
    if source.data.color_attributes:
        lost.append("colour attributes")
    if lost:
        raise ValueError(
            f"'{source.name}' has {' and '.join(lost)}; method 'meshopt' does not carry them. Remove them or use "
            "another method"
        )


def _run_gltfpack(gltfpack, full, reduced, ratio, error_limit, lock_borders, across_seams):
    command = [
        str(gltfpack), "-i", str(full), "-o", str(reduced), "-si", repr(float(ratio)), "-se",
        repr(float(error_limit)), "-noq", "-kn", "-km", "-kv",
    ]
    command += ["-slb"] if lock_borders else []
    command += ["-sp"] if across_seams else []
    completed = subprocess.run(command, capture_output=True, text=True, timeout=TIMEOUT, stdin=subprocess.DEVNULL)
    if completed.returncode != 0 or not reduced.is_file():
        raise ValueError(f"gltfpack failed ({completed.returncode}): {(completed.stdout + completed.stderr).strip()}")


def _restore_materials(mesh, materials):
    """Put the asset's materials back, in their order, where the placeholders of the round trip are."""
    prefix = PLACEHOLDER.format(index="")
    slot_of = {}
    for slot, material in enumerate(mesh.materials):
        if material is None or not material.name.startswith(prefix):
            raise ValueError("gltfpack returned a material that is not one of the mesh")
        slot_of[slot] = int(material.name[len(prefix):].split(".")[0])
    count = len(mesh.polygons)
    slots = capture.read_array(mesh.polygons, "material_index", np.int32)
    original = np.array([slot_of.get(slot, 0) for slot in range(max(len(slot_of), 1))], np.int32)[slots]
    mesh.materials.clear()
    for material in materials:
        mesh.materials.append(material)
    if count:
        mesh.polygons.foreach_set("material_index", original)


def _weld_and_mark(mesh):
    """Weld the vertices glTF had to split, keep the normals of the corners and mark seams and sharp edges."""
    normals = capture.read_array(mesh.corner_normals, "vector", np.float64, 3)
    bm = bmesh.new()
    try:
        bm.from_mesh(mesh)
        kept = bm.loops.layers.float_vector.new(NORMAL_LAYER)
        for face in bm.faces:
            for loop in face.loops:
                loop[kept] = normals[loop.index]
        bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=WELD_DISTANCE)
        uv = bm.loops.layers.uv.active
        for edge in bm.edges:
            if len(edge.link_loops) != 2:
                continue
            first, second = ({loop.vert: loop for loop in (side, side.link_loop_next)} for side in edge.link_loops)
            edge.smooth = all(
                (first[vert][kept] - second[vert][kept]).length <= SAME_NORMAL for vert in edge.verts
            )
            edge.seam = uv is not None and not all(
                (first[vert][uv].uv - second[vert][uv].uv).length <= SAME_UV for vert in edge.verts
            )
        bm.to_mesh(mesh)
    finally:
        bm.free()
    attribute = mesh.attributes[NORMAL_LAYER]
    mesh.normals_split_custom_set(capture.read_array(attribute.data, "vector", np.float64, 3).tolist())
    mesh.attributes.remove(attribute)
