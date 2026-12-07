"""Build the meshes of the retopology and edge-flow tests.

    blender --background --factory-startup --python build_retopo_cases.py -- --output retopo_cases.blend

Grid           4 x 4 quads of 1 m in the XY plane
Grid_Stretched like Grid, object scale (2, 1, 1)
Grid_Sheared   like Grid, every row shifted by its height: parallelograms with a 45 degree skew
Quad_Bent      one quad whose last corner is 1 m above the plane
Cube           the unit cube of build_meshes
Sphere_UV      UV sphere of radius 1 with 8 segments and 6 rings: 2 triangle fans, 4 rows of quads
Cylinder_Open  tube of radius 1 and 8 segments with 4 rings 1 m apart and no caps
Fan_5          five triangles around one interior vertex
Ngon_6         one hexagon
Tube_Joints    open tube, 8 segments, 8 rings 1 m apart, vertex groups Hip (blends over rings 2..4) and
               Knee (blends on ring 5), see JOINT_WEIGHTS
Dense          closed icosphere of 20480 triangles, radius 1, smoothly displaced by up to 10 percent
Ball           icosphere of 1280 triangles, radius 0.5, object scale 2 at (5, 0, 0)
Ball_Stretched like Ball, object scale (2, 1, 1)
Scraps         three triangles that share no edge: QuadriFlow cannot remesh them
"""
import argparse
import math
import sys
from pathlib import Path

import bmesh
import bpy

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_meshes  # noqa: E402

SEGMENTS = 8
TUBE_RINGS = 8
# Weight of ring 0 to 7 in each joint group: Hip is 0.25, 0.5, 0.75 on rings 2, 3, 4 and Knee 0.5 on ring 5.
JOINT_WEIGHTS = {
    "Hip": [0.0, 0.0, 0.25, 0.5, 0.75, 1.0, 1.0, 1.0],
    "Knee": [0.0, 0.0, 0.0, 0.0, 0.0, 0.5, 1.0, 1.0],
}


def grid_data(shear=0.0, size=4):
    vertices = [(x + shear * y, float(y), 0.0) for y in range(size + 1) for x in range(size + 1)]
    faces = [
        (y * (size + 1) + x, y * (size + 1) + x + 1, (y + 1) * (size + 1) + x + 1, (y + 1) * (size + 1) + x)
        for y in range(size) for x in range(size)
    ]
    return vertices, faces


def tube_data(rings):
    vertices = [
        (math.cos(2 * math.pi * s / SEGMENTS), math.sin(2 * math.pi * s / SEGMENTS), float(ring))
        for ring in range(rings) for s in range(SEGMENTS)
    ]
    faces = [
        (ring * SEGMENTS + s, ring * SEGMENTS + (s + 1) % SEGMENTS,
         (ring + 1) * SEGMENTS + (s + 1) % SEGMENTS, (ring + 1) * SEGMENTS + s)
        for ring in range(rings - 1) for s in range(SEGMENTS)
    ]
    return vertices, faces


def bmesh_object(name, build, **kwargs):
    bm = bmesh.new()
    build(bm)
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    for key, value in kwargs.items():
        setattr(obj, key, value)
    return obj


def displaced_icosphere(subdivisions, radius, bump):
    def build(bm):
        bmesh.ops.create_icosphere(bm, subdivisions=subdivisions, radius=radius)
        for vertex in bm.verts:
            x, y, z = vertex.co
            vertex.co *= 1 + bump * math.sin(4 * x) * math.sin(3 * y) * math.sin(2 * z)
    return build


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, help="Path of the .blend file to write")
    args = parser.parse_args(argv)

    bpy.ops.wm.read_factory_settings(use_empty=True)
    build_meshes.add_object("Grid", *grid_data())
    build_meshes.add_object("Grid_Stretched", *grid_data()).scale = (2.0, 1.0, 1.0)
    build_meshes.add_object("Grid_Sheared", *grid_data(shear=1.0))
    build_meshes.add_object(
        "Quad_Bent", [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 1)], [(0, 1, 2, 3)]
    )
    build_meshes.cube("Cube")
    bmesh_object("Sphere_UV", lambda bm: bmesh.ops.create_uvsphere(bm, u_segments=8, v_segments=6, radius=1.0))
    build_meshes.add_object("Cylinder_Open", *tube_data(4))
    build_meshes.add_object(
        "Fan_5",
        [(0, 0, 0)] + [(math.cos(2 * math.pi * i / 5), math.sin(2 * math.pi * i / 5), 0) for i in range(5)],
        [(0, 1 + i, 1 + (i + 1) % 5) for i in range(5)],
    )
    build_meshes.add_object(
        "Ngon_6", [(math.cos(i * math.pi / 3), math.sin(i * math.pi / 3), 0) for i in range(6)], [tuple(range(6))]
    )

    tube = build_meshes.add_object("Tube_Joints", *tube_data(TUBE_RINGS))
    for name, ring_weights in JOINT_WEIGHTS.items():
        group = tube.vertex_groups.new(name=name)
        for ring, weight in enumerate(ring_weights):
            group.add(list(range(ring * SEGMENTS, (ring + 1) * SEGMENTS)), weight, "REPLACE")

    bmesh_object("Dense", displaced_icosphere(6, 1.0, 0.1))
    bmesh_object("Ball", displaced_icosphere(4, 0.5, 0.0), location=(5.0, 0.0, 0.0), scale=(2.0, 2.0, 2.0))
    bmesh_object("Ball_Stretched", displaced_icosphere(4, 0.5, 0.0), location=(8.0, 0.0, 0.0), scale=(2.0, 1.0, 1.0))
    build_meshes.add_object(
        "Scraps", [(i * 3 + x, y, 0) for i in range(3) for x, y in ((0, 0), (1, 0), (0, 1))],
        [(i * 3, i * 3 + 1, i * 3 + 2) for i in range(3)],
    )
    bpy.ops.wm.save_as_mainfile(filepath=args.output)


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
