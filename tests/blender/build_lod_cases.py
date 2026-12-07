"""Build the objects of the LOD, collision, pivot and socket tests.

    blender --background --factory-startup --python build_lod_cases.py -- --output lod_cases.blend

Ico        icosphere of radius 1 with 1280 triangles
Grid_Seam  8 x 8 grid of 2 x 2 metres in the XY plane with a seam along x = 0
Cube_Hull  cube of 1 m, base at z = 0
L_Shape    L-shaped prism: footprint (0,0) (2,0) (2,1) (1,1) (1,2) (0,2), height 2 m
Cube_Shifted  cube at (10, 0, 0) whose mesh is offset by 2, 1, 3 m, with the child empty Child_Marker
Asset_Sockets  empty at (1, 2, 3) with the sockets SOCKET_Hand and SOCKET_Head, another empty and a body mesh
"""
import argparse
import math
import sys
from pathlib import Path

import bmesh
import bpy
from mathutils import Matrix

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_meshes  # noqa: E402


def from_bmesh(name, build):
    bm = bmesh.new()
    build(bm)
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def l_shape():
    footprint = [(0, 0), (2, 0), (2, 1), (1, 1), (1, 2), (0, 2)]
    vertices = [(x, y, z) for z in (0.0, 2.0) for x, y in footprint]
    sides = [(i, (i + 1) % 6, 6 + (i + 1) % 6, 6 + i) for i in range(6)]
    return build_meshes.add_object("L_Shape", vertices, [(5, 4, 3, 2, 1, 0), (6, 7, 8, 9, 10, 11), *sides])


def empty(name, parent=None, location=(0.0, 0.0, 0.0), rotation_z=0.0):
    obj = bpy.data.objects.new(name, None)
    obj.location = location
    obj.rotation_euler.z = math.radians(rotation_z)
    obj.parent = parent
    bpy.context.scene.collection.objects.link(obj)
    return obj


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, help="Path of the .blend file to write")
    args = parser.parse_args(argv)

    bpy.ops.wm.read_factory_settings(use_empty=True)
    from_bmesh("Ico", lambda bm: bmesh.ops.create_icosphere(bm, subdivisions=4, radius=1.0))

    grid = from_bmesh("Grid_Seam", lambda bm: bmesh.ops.create_grid(bm, x_segments=8, y_segments=8, size=1.0))
    for edge in grid.data.edges:
        if all(abs(grid.data.vertices[index].co.x) < 1e-6 for index in edge.vertices):
            edge.use_seam = True

    build_meshes.cube("Cube_Hull")
    l_shape()

    shifted = build_meshes.cube("Cube_Shifted", location=(10.0, 0.0, 0.0))
    shifted.data.transform(Matrix.Translation((2.0, 1.0, 3.0)))
    empty("Child_Marker", shifted, (20.0, 0.0, 0.0))

    root = empty("Asset_Sockets", location=(1.0, 2.0, 3.0))
    empty("SOCKET_Hand", root, (0.5, 0.0, 1.0))
    empty("SOCKET_Head", root, (0.0, 0.0, 2.0), rotation_z=90.0)
    empty("Marker_Other", root, (4.0, 4.0, 4.0))
    build_meshes.cube("Asset_Sockets_Body", parent=root)

    bpy.ops.wm.save_as_mainfile(filepath=args.output)


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
