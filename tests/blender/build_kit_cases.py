"""Build the kit pieces of the modular kit tests.

    blender --background --factory-startup --python build_kit_cases.py -- --output kit_cases.blend

The grid of the tests is 0.5 x 0.25 x 1 m. Every wall is a closed box of 1 x 0.25 x 3 m, which is 2 x 1 x 3 cells,
with its origin at the centre of its base unless the name says otherwise. Each object sits at its own place.

Wall_Ok           the reference wall: exactly on grid
Wall_Match        the same wall at another place
Wall_Wide         3 mm too wide: 1.003 m
Wall_Off_Grid     one extra vertex in the middle of the +x, -y edge, 1 cm above the grid line at z = 1 m
Wall_Bump         like Wall_Off_Grid, but the vertex is also 1 cm inside the -y plane (a bump in the border)
Wall_Lip          the +x face is a fan around a vertex that sits 2 mm inside the +x plane
Wall_Open         the two faces on the +x and -x planes are missing
Wall_Smooth       like Wall_Ok with smooth shading
Wall_Tri          like Wall_Ok with every face split into two triangles, flat shaded
Wall_Side         like Wall_Ok turned by 90 degrees about z: 0.25 m in x, 1 m in y
Wall_Center       like Wall_Ok with the origin at the centre of the box
Wall_Min          like Wall_Ok with the origin at the minimum corner
Wall_Loose        like Wall_Ok at (1.2, 0.3, 2.4), off the grid
Wall_Loose_Vertex like Wall_Off_Grid at (1.2, 0.3, 2.4), where the extra vertex is the snapping case
Wall_UV_Coarse    like Wall_Ok with a UV layer of 0.5 UV units per metre
Wall_UV_Fine      like Wall_Ok with a UV layer of 0.25 UV units per metre
"""
import argparse
import math
import sys

import bpy
import numpy as np

WIDTH, THICKNESS, HEIGHT = 1.0, 0.25, 3.0
# Vertices 0-3 form the base, 4-7 the top; faces are bottom, top, -y, +x, +y, -x, wound outwards.
FACES = {
    "bottom": (0, 3, 2, 1), "top": (4, 5, 6, 7), "-y": (0, 1, 5, 4), "+x": (1, 2, 6, 5), "+y": (2, 3, 7, 6),
    "-x": (3, 0, 4, 7),
}


def box_vertices(width=WIDTH, origin="base_center"):
    half_x, half_y = width / 2, THICKNESS / 2
    vertices = [
        (-half_x, -half_y, 0.0), (half_x, -half_y, 0.0), (half_x, half_y, 0.0), (-half_x, half_y, 0.0),
        (-half_x, -half_y, HEIGHT), (half_x, -half_y, HEIGHT), (half_x, half_y, HEIGHT), (-half_x, half_y, HEIGHT),
    ]
    shift = {
        "base_center": (0.0, 0.0, 0.0), "center": (0.0, 0.0, -HEIGHT / 2), "bounds_min": (half_x, half_y, 0.0),
    }[origin]
    return [tuple(c + s for c, s in zip(vertex, shift)) for vertex in vertices], shift


def wall(
    name, location, width=WIDTH, origin="base_center", extra=None, fan=None, open_sides=(), smooth=False,
    triangulate=False, turn_degrees=0,
):
    """A wall box. extra: a vertex inserted into the +x and -y faces on their shared edge. fan: a vertex that the
    +x face is split around. open_sides: names of faces to leave out. triangulate: split every face along its first
    diagonal. turn_degrees: rotation of the object about z."""
    vertices, shift = box_vertices(width, origin)
    faces = {side: list(face) for side, face in FACES.items() if side not in open_sides}
    if extra is not None:
        vertices.append(tuple(c + s for c, s in zip(extra, shift)))
        faces["+x"].insert(faces["+x"].index(5) + 1, 8)  # the +x face runs 5 -> 1 along the edge
        faces["-y"].insert(faces["-y"].index(1) + 1, 8)  # the -y face runs 1 -> 5
    face_list = [tuple(face) for face in faces.values()]
    if fan is not None:
        vertices.append(tuple(c + s for c, s in zip(fan, shift)))
        face_list.remove(tuple(faces["+x"]))
        face_list += [(1, 2, 8), (2, 6, 8), (6, 5, 8), (5, 1, 8)]
    if triangulate:
        face_list = [(face[0], face[i], face[i + 1]) for face in face_list for i in range(1, len(face) - 1)]
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(vertices, [], face_list)
    mesh.polygons.foreach_set("use_smooth", [smooth] * len(mesh.polygons))
    obj = bpy.data.objects.new(name, mesh)
    obj.location = location
    obj.rotation_euler.z = math.radians(turn_degrees)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def add_uv(obj, units_per_metre):
    """Project the UVs along Y, so the faces that face the sides have exactly this density."""
    points = np.array([vertex.co for vertex in obj.data.vertices])
    loops = np.array([loop.vertex_index for loop in obj.data.loops])
    uv = obj.data.uv_layers.new(name="UVMap")
    uv.uv.foreach_set("vector", (points[loops][:, [0, 2]] * units_per_metre).ravel())


def build():
    wall("Wall_Ok", (0, 0, 0))
    wall("Wall_Match", (7, 3, 1))
    wall("Wall_Wide", (0, 5, 0), width=1.003)
    wall("Wall_Off_Grid", (0, 10, 0), extra=(0.5, -0.125, 1.01))
    wall("Wall_Bump", (0, 15, 0), extra=(0.5, -0.115, 1.5))
    wall("Wall_Lip", (0, 20, 0), fan=(0.498, 0.0, 1.5))
    wall("Wall_Open", (0, 25, 0), open_sides=("+x", "-x"))
    wall("Wall_Smooth", (7, 30, 0), smooth=True)
    wall("Wall_Tri", (14, 30, 0), triangulate=True)
    wall("Wall_Side", (21, 30, 0), turn_degrees=90)
    wall("Wall_Center", (0, 35, 0), origin="center")
    wall("Wall_Min", (0, 40, 0), origin="bounds_min")
    wall("Wall_Loose", (1.2, 0.3, 2.4))
    wall("Wall_Loose_Vertex", (1.2, 0.3, 2.4), extra=(0.5, -0.125, 1.01))
    add_uv(wall("Wall_UV_Coarse", (0, 50, 0)), 0.5)
    add_uv(wall("Wall_UV_Fine", (3, 50, 0)), 0.25)


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, help="Path of the .blend file to write")
    args = parser.parse_args(argv)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    build()
    bpy.ops.wm.save_as_mainfile(filepath=args.output)


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
