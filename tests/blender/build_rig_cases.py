"""Build the meshes of the rigging tests.

    blender --background --factory-startup --python build_rig_cases.py -- --output rig_cases.blend

Arm is a closed cylinder (8 sides, radius 0.1 m, from z = 0 to z = 2 m, cut into eight rings of segments and
capped with triangle fans) that a two-bone chain bends in the middle. Arm_Plain is a second copy of it. Arms holds
two such cylinders at x = -0.5 and x = +0.5, mirror images of each other across the plane x = 0.
"""
import argparse
import sys

import bmesh
import bpy

SIDES = 8
RADIUS = 0.1
LENGTH = 2.0
CUTS = 7  # Cuts per lengthwise edge: eight rings of segments.


def add_cylinder(bm, x):
    """Add a capped cylinder from z = 0 to z = LENGTH, centred on the axis through (x, 0)."""
    first = len(bm.verts)
    bmesh.ops.create_cone(
        bm, cap_ends=True, cap_tris=True, segments=SIDES, radius1=RADIUS, radius2=RADIUS, depth=LENGTH, calc_uvs=False
    )
    bm.verts.ensure_lookup_table()
    lengthwise = [
        edge for edge in bm.edges
        if edge.verts[0].index >= first and abs(edge.verts[0].co.z - edge.verts[1].co.z) > 1e-6
    ]
    bmesh.ops.subdivide_edges(bm, edges=lengthwise, cuts=CUTS, use_grid_fill=True)
    bm.verts.ensure_lookup_table()
    for vertex in bm.verts[first:]:
        vertex.co = (vertex.co.x + x, vertex.co.y, vertex.co.z + LENGTH / 2)


def add_mesh(name, positions):
    bm = bmesh.new()
    for x in positions:
        add_cylinder(bm, x)
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    bpy.context.scene.collection.objects.link(bpy.data.objects.new(name, mesh))


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, help="Path of the .blend file to write")
    args = parser.parse_args(argv)

    bpy.ops.wm.read_factory_settings(use_empty=True)
    add_mesh("Arm", [0.0])
    add_mesh("Arm_Plain", [0.0])
    add_mesh("Arms", [-0.5, 0.5])
    bpy.ops.wm.save_as_mainfile(filepath=args.output)


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
