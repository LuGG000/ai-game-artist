"""Build small meshes with deliberate defects for the measuring tests.

    blender --background --factory-startup --python build_meshes.py -- --output meshes.blend
"""
import argparse
import math
import sys

import bpy
from mathutils import Matrix

CUBE_VERTICES = [
    (-0.5, -0.5, 0.0), (0.5, -0.5, 0.0), (0.5, 0.5, 0.0), (-0.5, 0.5, 0.0),
    (-0.5, -0.5, 1.0), (0.5, -0.5, 1.0), (0.5, 0.5, 1.0), (-0.5, 0.5, 1.0),
]
# Outward winding: bottom, top, front, right, back, left.
CUBE_FACES = [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]
UNIT_QUAD = [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)]


def add_object(name, vertices, faces, edges=(), uvs=None, location=(0.0, 0.0, 0.0), parent=None):
    """Create an object from raw data; uvs holds one list of UV coordinates per face."""
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(vertices, edges, faces)
    if uvs is not None:
        flat = [value for face in uvs for uv in face for value in uv]
        mesh.uv_layers.new(name="UVMap").uv.foreach_set("vector", flat)
    obj = bpy.data.objects.new(name, mesh)
    obj.location = location
    obj.parent = parent
    bpy.context.scene.collection.objects.link(obj)
    return obj


def cube_uvs():
    """One cell of a 3 x 2 grid per face: no overlap, everything inside 0..1."""
    return [
        [(0.05 + (index % 3) * 0.3 + u * 0.2, 0.05 + (index // 3) * 0.5 + v * 0.4) for u, v in UNIT_QUAD]
        for index in range(len(CUBE_FACES))
    ]


def cube(name, faces=CUBE_FACES, **kwargs):
    return add_object(name, CUBE_VERTICES, faces, uvs=cube_uvs()[: len(faces)], **kwargs)


def plane(name, x_range=(0.0, 1.0), uvs=None, **kwargs):
    """A quad in the XY plane at z = 0 with the given X extent and a height of one metre."""
    left, right = x_range
    vertices = [(left, 0.0, 0.0), (right, 0.0, 0.0), (right, 1.0, 0.0), (left, 1.0, 0.0)]
    return add_object(name, vertices, [(0, 1, 2, 3)], uvs=uvs, **kwargs)


def two_quads(name, first_uvs, second_uvs, **kwargs):
    vertices = [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0), (2, 0, 0), (2, 1, 0)]
    return add_object(name, vertices, [(0, 1, 2, 3), (1, 4, 5, 2)], uvs=[first_uvs, second_uvs], **kwargs)


def rect(u0, v0, u1, v1):
    return [(u0, v0), (u1, v0), (u1, v1), (u0, v1)]


def textured_material(name, width, height):
    material = bpy.data.materials.new(name)
    texture = material.node_tree.nodes.new("ShaderNodeTexImage")
    texture.image = bpy.data.images.new(name, width, height)
    return material


def build_defects():
    cube("Cube_Clean").data.materials.append(bpy.data.materials.new("M_Clean"))
    cube("Cube_NoFace", faces=CUBE_FACES[:1] + CUBE_FACES[2:])
    cube("Cube_Flipped", faces=[face[::-1] if index == 1 else face for index, face in enumerate(CUBE_FACES)])
    cube("Cube_InsideOut", faces=[face[::-1] for face in CUBE_FACES])

    hexagon = [(math.cos(i * math.pi / 3), math.sin(i * math.pi / 3), 0.0) for i in range(6)]
    # Vertex 6 belongs to nothing, vertices 7 and 8 are connected by an edge that belongs to no face.
    loose = [(5.0, 0.0, 0.0), (6.0, 0.0, 0.0), (7.0, 0.0, 0.0)]
    add_object("Mesh_Loose", hexagon + loose, [tuple(range(6))], edges=[(7, 8)])
    fan = [(0.0, 0.0, 0.0)] + [(math.cos(i * math.pi / 3), math.sin(i * math.pi / 3), 0.0) for i in range(6)]
    add_object("Fan_6", fan, [(0, 1 + i, 1 + (i + 1) % 6) for i in range(6)])
    add_object(
        "Mesh_ZeroArea",
        [(0, 0, 0), (1, 0, 0), (0, 1, 0), (2, 0, 0), (3, 0, 0), (4, 0, 0)],
        [(0, 1, 2), (3, 4, 5)],
    )


def build_transforms():
    scaled = cube("Cube_Scaled")
    scaled.scale = (2.0, 1.0, 0.5)
    rotated = cube("Cube_Rotated")
    rotated.rotation_euler = (0.0, 0.0, math.radians(45.0))
    mirrored = cube("Cube_Mirrored")
    mirrored.scale = (-1.0, 1.0, 1.0)
    # The origin stays where it is; the mesh is 3 m and 4 m away from it and spans 0.5 m below to 0.5 m above it.
    cube("Cube_Offset").data.transform(Matrix.Translation((3.0, 4.0, -0.5)))


def build_uv_cases():
    two_quads("Quads_UV_Overlap", rect(0, 0, 1, 1), rect(0, 0, 1, 1))
    two_quads("Quads_UV_Adjacent", rect(0, 0, 0.5, 1), rect(0.5, 0, 1, 1))
    two_quads("Quads_UV_Outside", rect(0, 0, 0.5, 1), rect(1.25, 0, 1.75, 1))
    two_quads("Quads_UV_Collapsed", rect(0, 0, 0.5, 1), rect(0.75, 0.5, 0.75, 0.5))
    plane("Plane_NoUV")
    # One face is a quarter of the UV square on one square metre, the other three metres with a smaller share.
    add_object(
        "Plane_Mixed",
        [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0), (4, 0, 0), (4, 1, 0)],
        [(0, 1, 2, 3), (1, 4, 5, 2)],
        uvs=[rect(0, 0, 0.5, 0.5), rect(0.5, 0, 1.25, 0.25)],
    )
    plane("Plane_1m", uvs=[UNIT_QUAD])
    textured = plane("Plane_Textured", uvs=[UNIT_QUAD])
    textured.data.materials.append(textured_material("M_Textured", 512, 128))


def build_materials_and_modifiers():
    materials = cube("Cube_Materials").data.materials
    materials.append(bpy.data.materials.new("M_Used"))
    materials.append(bpy.data.materials.new("M_Unused"))
    materials.append(None)

    array = cube("Cube_Array")
    array.modifiers.new("Array", "ARRAY").count = 2

    marked = cube("Cube_Marked")
    for edge in marked.data.edges[:3]:
        edge.use_edge_sharp = True
    for edge in marked.data.edges[3:5]:
        edge.use_seam = True
    marked.data.normals_split_custom_set_from_vertices([(0.0, 0.0, 1.0)] * len(marked.data.vertices))

    root = bpy.data.objects.new("Asset_Root", None)
    bpy.context.scene.collection.objects.link(root)
    cube("Asset_Part_A", parent=root)
    cube("Asset_Part_B", parent=root, location=(2.0, 0.0, 0.0))


def shifted(offset):
    return [tuple(value + shift for value, shift in zip(vertex, offset)) for vertex in CUBE_VERTICES]


def build_shells():
    # Three cubes in one mesh: the second is stuck half into the first, the third stands apart.
    add_object(
        "Mesh_ThreeCubes", CUBE_VERTICES + shifted((0.5, 0.5, 0.5)) + shifted((5.0, 0.0, 0.0)),
        [tuple(index + 8 * cube_index for index in face) for cube_index in range(3) for face in CUBE_FACES],
        location=(0.0, 20.0, 0.0),
    )
    # A cube whose faces share no vertex: one shell, because vertices at the same place count as one.
    add_object(
        "Cube_SplitFaces", [CUBE_VERTICES[index] for face in CUBE_FACES for index in face],
        [tuple(range(4 * face, 4 * face + 4)) for face in range(len(CUBE_FACES))], location=(0.0, 24.0, 0.0),
    )
    # A strip of triangles that runs along x, up, back and then down through its own first part at x = 1.
    path = [(0.0, 0.0), (3.0, 0.0), (3.0, 1.0), (1.0, 1.0), (1.0, -1.0)]
    strip = [(x, y, z) for x, z in path for y in (0.0, 1.0)]
    starts = [2 * step for step in range(len(path) - 1)]
    triangles = [face for start in starts for face in ((start, start + 2, start + 3), (start, start + 3, start + 1))]
    add_object("Strip_Folded", strip, triangles, location=(0.0, 28.0, 0.0))
    # Two objects of one asset, one stuck half into the other.
    root = bpy.data.objects.new("Asset_Stuck", None)
    root.location = (0.0, 32.0, 0.0)
    bpy.context.scene.collection.objects.link(root)
    cube("Asset_Stuck_A", parent=root)
    cube("Asset_Stuck_B", parent=root, location=(0.5, 0.5, 0.5))


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, help="Path of the .blend file to write")
    args = parser.parse_args(argv)

    bpy.ops.wm.read_factory_settings(use_empty=True)
    build_defects()
    build_transforms()
    build_uv_cases()
    build_materials_and_modifiers()
    build_shells()
    bpy.ops.wm.save_as_mainfile(filepath=args.output)


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
