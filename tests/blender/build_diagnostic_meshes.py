"""Build the objects of the diagnostics and reference tests: the meshes of build_meshes.py plus a few more.

    blender --background --factory-startup --python build_diagnostic_meshes.py -- --output scene.blend
"""
import argparse
import sys
from pathlib import Path

import bmesh
import bpy

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_meshes  # noqa: E402

SPHERE_RADIUS = 0.5


def add_uv_sphere(name):
    """A smooth sphere on the ground, so that its silhouette is a circle of SPHERE_RADIUS."""
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=96, v_segments=48, radius=SPHERE_RADIUS)
    bmesh.ops.translate(bm, verts=bm.verts[:], vec=(0.0, 0.0, SPHERE_RADIUS))
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def add_marked_cube(name):
    """A cube whose top edges are marked: front sharp, right seam, back both."""
    cube = build_meshes.cube(name)
    marks = {(4, 5): "sharp", (5, 6): "seam", (6, 7): "both"}
    for edge in cube.data.edges:
        mark = marks.get(tuple(sorted(edge.vertices)))
        edge.use_edge_sharp = mark in ("sharp", "both")
        edge.use_seam = mark in ("seam", "both")
    return cube


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, help="Path of the .blend file to write")
    args = parser.parse_args(argv)

    bpy.ops.wm.read_factory_settings(use_empty=True)
    build_meshes.build_defects()
    build_meshes.build_uv_cases()
    build_meshes.build_materials_and_modifiers()
    # A quarter of the UV square on one square metre: half the density of Plane_1m.
    build_meshes.plane("Plane_Half", uvs=[build_meshes.rect(0.0, 0.0, 0.5, 0.5)])
    add_marked_cube("Cube_Edges")
    add_uv_sphere("Sphere_Smooth")
    bpy.ops.wm.save_as_mainfile(filepath=args.output)


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
