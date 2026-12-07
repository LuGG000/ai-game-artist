"""Build the end-to-end test crate: mesh, UVs and a procedural wood material.

Live Blender: import this module and call build_crate().
Headless:     blender --background --factory-startup --python model_crate.py -- --output crate.blend
"""
import argparse
import math
import sys

import bmesh
import bpy

OBJECT_NAME = "SM_Crate_01"
MATERIAL_NAME = "M_Crate_01_Procedural"

BEVEL_ANGLE = math.radians(30.0)
SHARP_ANGLE = math.radians(40.0)
UV_ANGLE_LIMIT = math.radians(66.0)
UV_ISLAND_MARGIN = 0.02

PLANKS_PER_METER = 5.0
PLANK_GAP = 0.04
WOOD_DARK = (0.16, 0.085, 0.035, 1.0)
WOOD_LIGHT = (0.52, 0.33, 0.16, 1.0)
GAP_COLOR = (0.2, 0.15, 0.1, 1.0)


def socket(sockets, identifier):
    return next(s for s in sockets if s.identifier == identifier)


def build_mesh(size, frame_width, panel_depth, bevel_width, bevel_segments):
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=size)
    panels = bm.faces[:]
    bmesh.ops.inset_individual(bm, faces=panels, thickness=frame_width, use_even_offset=True)
    bmesh.ops.inset_individual(
        bm, faces=panels, thickness=panel_depth * 0.5, depth=-panel_depth, use_even_offset=True
    )
    bmesh.ops.translate(bm, verts=bm.verts[:], vec=(0.0, 0.0, size * 0.5))

    hard_edges = [e for e in bm.edges if e.is_manifold and e.calc_face_angle() > BEVEL_ANGLE]
    bmesh.ops.bevel(
        bm, geom=hard_edges, offset=bevel_width, segments=bevel_segments, profile=0.5, affect="EDGES"
    )
    for face in bm.faces:
        face.smooth = True

    mesh = bpy.data.meshes.new(OBJECT_NAME)
    bm.to_mesh(mesh)
    bm.free()
    mesh.set_sharp_from_angle(angle=SHARP_ANGLE)
    return mesh


def unwrap(obj):
    for other in bpy.context.selected_objects:
        other.select_set(False)
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.uv.smart_project(angle_limit=UV_ANGLE_LIMIT, island_margin=UV_ISLAND_MARGIN)
    bpy.ops.object.mode_set(mode="OBJECT")


def weight_normals(obj):
    """Let the large flat faces dominate the vertex normals so they do not shade towards the bevels."""
    modifier = obj.modifiers.new("WeightedNormal", "WEIGHTED_NORMAL")
    modifier.keep_sharp = True
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.modifier_apply(modifier=modifier.name)


def plank_line(nodes, links, coordinate):
    """Return a 0/1 socket that is 1 inside the gap between two planks along one axis."""
    scaled = nodes.new("ShaderNodeMath")
    scaled.operation = "MULTIPLY_ADD"
    scaled.inputs[1].default_value = PLANKS_PER_METER
    scaled.inputs[2].default_value = 0.5
    links.new(coordinate, scaled.inputs[0])

    fraction = nodes.new("ShaderNodeMath")
    fraction.operation = "FRACT"
    links.new(scaled.outputs[0], fraction.inputs[0])

    in_gap = nodes.new("ShaderNodeMath")
    in_gap.operation = "LESS_THAN"
    in_gap.inputs[1].default_value = PLANK_GAP
    links.new(fraction.outputs[0], in_gap.inputs[0])
    return in_gap.outputs[0]


def build_material():
    material = bpy.data.materials.new(MATERIAL_NAME)
    material.use_nodes = True
    nodes = material.node_tree.nodes
    links = material.node_tree.links
    principled = next(n for n in nodes if n.type == "BSDF_PRINCIPLED")
    principled.inputs["Metallic"].default_value = 0.0

    coords = nodes.new("ShaderNodeTexCoord")
    position = nodes.new("ShaderNodeSeparateXYZ")
    links.new(coords.outputs["Object"], position.inputs[0])

    grain = nodes.new("ShaderNodeTexWave")
    grain.wave_type = "BANDS"
    grain.bands_direction = "Z"
    grain.inputs["Scale"].default_value = 9.0
    grain.inputs["Distortion"].default_value = 5.0
    grain.inputs["Detail"].default_value = 3.0
    links.new(coords.outputs["Object"], grain.inputs["Vector"])

    fibres = nodes.new("ShaderNodeTexNoise")
    fibres.inputs["Scale"].default_value = 40.0
    fibres.inputs["Detail"].default_value = 6.0
    links.new(coords.outputs["Object"], fibres.inputs["Vector"])

    wood_color = nodes.new("ShaderNodeValToRGB")
    wood_color.color_ramp.elements[0].color = WOOD_DARK
    wood_color.color_ramp.elements[1].color = WOOD_LIGHT
    links.new(grain.outputs[0], wood_color.inputs[0])

    # Side faces get horizontal planks, top and bottom faces get planks along X.
    normal = nodes.new("ShaderNodeSeparateXYZ")
    geometry = nodes.new("ShaderNodeNewGeometry")
    links.new(geometry.outputs["Normal"], normal.inputs[0])
    facing_up = nodes.new("ShaderNodeMath")
    facing_up.operation = "ABSOLUTE"
    links.new(normal.outputs["Z"], facing_up.inputs[0])
    is_horizontal = nodes.new("ShaderNodeMath")
    is_horizontal.operation = "GREATER_THAN"
    is_horizontal.inputs[1].default_value = 0.5
    links.new(facing_up.outputs[0], is_horizontal.inputs[0])

    gap = nodes.new("ShaderNodeMix")
    gap.data_type = "FLOAT"
    links.new(is_horizontal.outputs[0], socket(gap.inputs, "Factor_Float"))
    links.new(plank_line(nodes, links, position.outputs["Z"]), socket(gap.inputs, "A_Float"))
    links.new(plank_line(nodes, links, position.outputs["X"]), socket(gap.inputs, "B_Float"))
    gap_mask = socket(gap.outputs, "Result_Float")

    color = nodes.new("ShaderNodeMix")
    color.data_type = "RGBA"
    color.blend_type = "MULTIPLY"
    socket(color.inputs, "B_Color").default_value = GAP_COLOR
    links.new(gap_mask, socket(color.inputs, "Factor_Float"))
    links.new(wood_color.outputs["Color"], socket(color.inputs, "A_Color"))
    links.new(socket(color.outputs, "Result_Color"), principled.inputs["Base Color"])

    roughness = nodes.new("ShaderNodeMapRange")
    roughness.inputs["To Min"].default_value = 0.55
    roughness.inputs["To Max"].default_value = 0.85
    links.new(fibres.outputs[0], roughness.inputs["Value"])
    links.new(roughness.outputs["Result"], principled.inputs["Roughness"])

    height = nodes.new("ShaderNodeMath")
    height.operation = "SUBTRACT"
    links.new(fibres.outputs[0], height.inputs[0])
    links.new(gap_mask, height.inputs[1])
    bump = nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.4
    bump.inputs["Distance"].default_value = 0.01
    links.new(height.outputs[0], bump.inputs["Height"])
    links.new(bump.outputs["Normal"], principled.inputs["Normal"])
    return material


def build_crate(size=1.0, frame_width=0.1, panel_depth=0.03, bevel_width=0.012, bevel_segments=2):
    """Create the crate in the active scene with its origin at the centre of the base."""
    existing = bpy.data.objects.get(OBJECT_NAME)
    if existing is not None:
        bpy.data.objects.remove(existing, do_unlink=True)
    existing_material = bpy.data.materials.get(MATERIAL_NAME)
    if existing_material is not None:
        bpy.data.materials.remove(existing_material)

    mesh = build_mesh(size, frame_width, panel_depth, bevel_width, bevel_segments)
    obj = bpy.data.objects.new(OBJECT_NAME, mesh)
    bpy.context.scene.collection.objects.link(obj)
    unwrap(obj)
    weight_normals(obj)
    mesh.materials.append(build_material())
    return obj


def triangle_count(obj):
    return sum(len(polygon.vertices) - 2 for polygon in obj.data.polygons)


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, help="Path of the .blend file to write")
    parser.add_argument("--size", type=float, default=1.0, help="Edge length in metres")
    args = parser.parse_args(argv)

    bpy.ops.wm.read_factory_settings(use_empty=True)
    obj = build_crate(size=args.size)
    bpy.ops.wm.save_as_mainfile(filepath=args.output)
    print(f"crate object={obj.name} triangles={triangle_count(obj)} saved={args.output}")


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
