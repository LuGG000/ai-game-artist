"""Build the style example: a portable power cell in the look of style-guide.md, from gameart.blender.shapes.

Live Blender: run this file with exec(), then call build_power_cell().
Headless:     blender --background --factory-startup --python model_power_cell.py -- --output power_cell.blend
"""
import argparse
import sys
from pathlib import Path

import bpy
from mathutils import Matrix

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from gameart.blender import shapes  # noqa: E402

ASSET_NAME = "SM_PowerCell_01"
SHARP_ANGLE_DEGREES = 40.0
CAP = "grid"

# The palette of the style guide: sRGB colour, roughness, emission strength.
MATERIALS = {
    "white": ((232, 230, 224), 0.35, 0.0),
    "navy": ((30, 40, 62), 0.45, 0.0),
    "rubber": ((34, 36, 40), 0.8, 0.0),
    "vent": ((16, 18, 22), 0.6, 0.0),
    "orange": ((240, 122, 22), 0.35, 0.0),
    "light": ((95, 175, 240), 0.15, 0.5),
}

BODY = (0.30, 0.20, 0.09, 8)  # half width, half depth, corner radius, corner segments
FRONT = Matrix(((1, 0, 0, 0), (0, 0, -1, 0), (0, 1, 0, 0), (0, 0, 0, 1)))  # local Z points to -Y
RIGHT = Matrix(((0, 0, 1, 0), (1, 0, 0, 0), (0, 1, 0, 0), (0, 0, 0, 1)))  # local Z points to +X
LEFT = Matrix(((0, 0, -1, 0), (-1, 0, 0, 0), (0, 1, 0, 0), (0, 0, 0, 1)))  # local Z points to -X
DETAIL_HEIGHT = 0.272  # centre of the vents, the light and the port above the ground


def _linear(channel):
    value = channel / 255.0
    return value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4


def _material(name):
    srgb, roughness, emission = MATERIALS[name]
    material = bpy.data.materials.new(f"M_PowerCell_{name}")
    material.use_nodes = True
    shader = next(node for node in material.node_tree.nodes if node.type == "BSDF_PRINCIPLED")
    colour = (*(_linear(channel) for channel in srgb), 1.0)
    shader.inputs["Base Color"].default_value = colour
    shader.inputs["Roughness"].default_value = roughness
    shader.inputs["Metallic"].default_value = 0.0
    if emission:
        shader.inputs["Emission Color"].default_value = colour
        shader.inputs["Emission Strength"].default_value = emission
    return material


def _raised(start, height, radius, segments):
    """Profile of a part that stands on a surface: a straight wall from start, then a rounded top edge."""
    return [(start, 0.0), (start + height, 0.0), *shapes.fillet(start + height, 0.0, radius, segments, False)[1:]]


def _body(builder):
    """Navy base, recessed gasket, orange stripe on the shell's lower edge, off-white shell with a lid line."""
    profile = shapes.fillet(0.035, 0.047, 0.035, 4, True)
    materials = ["navy"] * 4
    for ring, material in (
        ((0.125, 0.012), "navy"), ((0.125, 0.028), "rubber"), ((0.143, 0.028), "rubber"),
        ((0.143, 0.006), "rubber"), ((0.149, 0.0), "orange"), ((0.185, 0.0), "orange"),
        ((0.350, 0.0), "white"), ((0.350, 0.005), "rubber"), ((0.357, 0.005), "rubber"), ((0.357, 0.0), "rubber"),
        ((0.385, 0.0), "white"),
    ):
        profile.append(ring)
        materials.append(material)
    top = shapes.fillet(0.385, 0.0, 0.075, 6, False)[1:]
    builder.loft(BODY, profile + top, materials + ["white"] * len(top), cap=CAP, seam_column=8)


def _vent(builder, matrix, half_x, half_y, slats):
    builder.loft((half_x, half_y, 0.022, 4), _raised(-0.01, 0.014, 0.004, 2), ["vent"] * 3, cap=CAP, matrix=matrix)
    pitch = 2 * (half_y - 0.014) / (slats - 1)
    for slat in range(slats):
        offset = Matrix.Translation((0.0, -(half_y - 0.014) + slat * pitch, 0.0))
        builder.loft(
            (half_x - 0.02, 0.007, 0.007, 4), _raised(0.004, 0.007, 0.003, 2), ["navy"] * 3,
            cap=CAP, matrix=matrix @ offset, cap_seams=(True, False),
        )


def build_power_cell():
    builder = shapes.Builder()
    _body(builder)

    for x in (-0.195, 0.195):  # stubby rubber feet
        for y in (-0.098, 0.098):
            builder.loft(
                (0.058, 0.058, 0.058, 6), [*shapes.fillet(0.0, 0.016, 0.016, 2, True), (0.05, 0.0)],
                ["rubber"] * 3, cap=CAP, matrix=Matrix.Translation((x, y, 0.0)),
            )

    builder.tube(shapes.arch_path(0.115, 0.44, 0.49, 0.05, 8), 0.023, 12, "orange", cap=CAP)  # chunky handle
    for x in (-0.115, 0.115):
        builder.loft(
            (0.038, 0.038, 0.038, 4), _raised(0.45, 0.018, 0.006, 2), ["rubber"] * 3,
            cap=CAP, matrix=Matrix.Translation((x, 0.0, 0.0)),
        )

    front = Matrix.Translation((0.0, -0.20, DETAIL_HEIGHT)) @ FRONT
    _vent(builder, front @ Matrix.Translation((-0.07, 0.0, 0.0)), 0.12, 0.058, 4)
    light = front @ Matrix.Translation((0.135, 0.0, 0.0))
    builder.loft((0.027, 0.058, 0.027, 4), _raised(-0.01, 0.013, 0.003, 2), ["rubber"] * 3, cap=CAP, matrix=light)
    builder.loft((0.017, 0.048, 0.017, 4), _raised(0.003, 0.003, 0.006, 4), ["light"] * 5, cap=CAP, matrix=light)

    port = Matrix.Translation((0.30, 0.0, DETAIL_HEIGHT)) @ RIGHT
    builder.loft((0.062, 0.062, 0.062, 4), _raised(-0.01, 0.014, 0.004, 2), ["rubber"] * 3, cap=CAP, matrix=port)
    builder.loft((0.046, 0.046, 0.046, 4), _raised(0.004, 0.01, 0.012, 4), ["orange"] * 5, cap=CAP, matrix=port)
    _vent(builder, Matrix.Translation((-0.30, 0.0, DETAIL_HEIGHT)) @ LEFT, 0.075, 0.047, 3)

    return builder.to_object(
        ASSET_NAME, {name: _material(name) for name in MATERIALS}, sharp_angle_degrees=SHARP_ANGLE_DEGREES
    )


def main(argv):
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True, help="Blend file to write")
    args = parser.parse_args(argv)
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj)
    build_power_cell()
    bpy.ops.wm.save_as_mainfile(filepath=str(Path(args.output).resolve()))


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
