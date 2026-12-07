"""Build small objects with known materials and UV layouts for the bake tests.

    blender --background --factory-startup --python build_bake_scenes.py -- --output bake.blend

Plane_TwoColor   two quads, red on the left (x < 0) and blue on the right, in separate UV islands:
                 left U 0.1..0.4, right U 0.6..0.9, both V 0.1..0.9
Plane_Const      one quad in UV 0.1..0.9, roughness 0.25 and metallic 1.0
Plane_Slots      two quads like Plane_TwoColor, material slot 0 on the left and slot 1 on the right
Slab_Thin        a box 1 m x 1 m x 0.02 m, Cube_Thick a box of 1 m, both without material
Bumpy_high/low   a bumpy 1 m grid and the flat quad below it; Flat_high/low the same without the bumps
"""
import argparse
import math
import sys

import bpy
import bmesh

GRID_SEGMENTS = 24
BUMP_HEIGHT = 0.05
BUMPS_PER_METRE = 3.0


def add_object(name, vertices, faces, uvs, location=(0.0, 0.0, 0.0), materials=(), material_indices=None):
    """Create an object from raw data; uvs holds the UV coordinates of every face corner."""
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(vertices, [], faces)
    mesh.uv_layers.new(name="UVMap").uv.foreach_set("vector", [value for uv in uvs for value in uv])
    for material in materials:
        mesh.materials.append(material)
    if material_indices:
        mesh.polygons.foreach_set("material_index", material_indices)
    obj = bpy.data.objects.new(name, mesh)
    obj.location = location
    bpy.context.scene.collection.objects.link(obj)
    return obj


def rect(u0, v0, u1, v1):
    return [(u0, v0), (u1, v0), (u1, v1), (u0, v1)]


def principled(name, base_color=(0.8, 0.8, 0.8, 1.0), roughness=0.5, metallic=0.0):
    material = bpy.data.materials.new(name)
    node = next(n for n in material.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    node.inputs["Base Color"].default_value = base_color
    node.inputs["Roughness"].default_value = roughness
    node.inputs["Metallic"].default_value = metallic
    return material


def two_color_material(name, left, right):
    """Base colour that depends on the object-space X coordinate: `left` below 0, `right` above."""
    material = principled(name)
    nodes, links = material.node_tree.nodes, material.node_tree.links
    node = next(n for n in nodes if n.type == "BSDF_PRINCIPLED")
    coordinates = nodes.new("ShaderNodeTexCoord")
    position = nodes.new("ShaderNodeSeparateXYZ")
    links.new(coordinates.outputs["Object"], position.inputs[0])
    is_right = nodes.new("ShaderNodeMath")
    is_right.operation = "GREATER_THAN"
    is_right.inputs[1].default_value = 0.0
    links.new(position.outputs["X"], is_right.inputs[0])
    mix = nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    mix.inputs["A"].default_value = left
    mix.inputs["B"].default_value = right
    links.new(is_right.outputs[0], mix.inputs["Factor"])
    links.new(mix.outputs["Result"], node.inputs["Base Color"])
    return material


def two_quads(name, materials, material_indices=None):
    """Two quads side by side in the XY plane (x from -0.5 to 0.5) with an island each, left and right."""
    vertices = [(-0.5, -0.5, 0), (0.0, -0.5, 0), (0.0, 0.5, 0), (-0.5, 0.5, 0), (0.5, -0.5, 0), (0.5, 0.5, 0)]
    uvs = rect(0.1, 0.1, 0.4, 0.9) + rect(0.6, 0.1, 0.9, 0.9)
    return add_object(
        name, vertices, [(0, 1, 2, 3), (1, 4, 5, 2)], uvs, materials=materials, material_indices=material_indices
    )


def quad(name, size, uv, location, materials=()):
    half = size / 2
    vertices = [(-half, -half, 0), (half, -half, 0), (half, half, 0), (-half, half, 0)]
    return add_object(name, vertices, [(0, 1, 2, 3)], uv, location=location, materials=materials)


def grid(name, bump_height, location):
    """A 1 m grid with a UV layout over 0..1 whose height follows a sine in both directions."""
    count = GRID_SEGMENTS + 1
    coordinates = [(i / GRID_SEGMENTS, j / GRID_SEGMENTS) for j in range(count) for i in range(count)]
    phase = BUMPS_PER_METRE * math.tau
    vertices = [(u - 0.5, v - 0.5, bump_height * math.sin(u * phase) * math.sin(v * phase)) for u, v in coordinates]
    faces = [
        (j * count + i, j * count + i + 1, (j + 1) * count + i + 1, (j + 1) * count + i)
        for j in range(GRID_SEGMENTS) for i in range(GRID_SEGMENTS)
    ]
    uvs = [coordinates[index] for face in faces for index in face]
    return add_object(name, vertices, faces, uvs, location=location)


def box(name, size, location):
    mesh = bpy.data.meshes.new(name)
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bmesh.ops.scale(bm, vec=size, verts=bm.verts)
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    obj.location = location
    bpy.context.scene.collection.objects.link(obj)
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.uv.smart_project(angle_limit=math.radians(66.0), island_margin=0.02)
    bpy.ops.object.mode_set(mode="OBJECT")
    obj.select_set(False)
    return obj


def build():
    two_quads("Plane_TwoColor", [two_color_material("M_TwoColor", (1, 0, 0, 1), (0, 0, 1, 1))])
    quad("Plane_Const", 1.0, rect(0.1, 0.1, 0.9, 0.9), (3, 0, 0), [principled("M_Const", roughness=0.25, metallic=1.0)])
    slots = [principled("M_Slot0"), principled("M_Slot1")]
    two_quads("Plane_Slots", slots, material_indices=[0, 1]).location = (6, 0, 0)

    box("Cube_Thick", (1.0, 1.0, 1.0), (9, 0, 0))
    box("Slab_Thin", (1.0, 1.0, 0.02), (12, 0, 0))

    quad("Bumpy_low", 1.0, rect(0, 0, 1, 1), (0, 5, 0))
    grid("Bumpy_high", BUMP_HEIGHT, (0, 5, 0))
    quad("Flat_low", 1.0, rect(0, 0, 1, 1), (3, 5, 0))
    grid("Flat_high", 0.0, (3, 5, 0))


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, help="Path of the .blend file to write")
    args = parser.parse_args(argv)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    build()
    bpy.ops.wm.save_as_mainfile(filepath=args.output)


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
