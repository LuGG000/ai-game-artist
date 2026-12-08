"""Build shells with gameart.blender.shapes for the tests and record the errors of wrong arguments.

    blender --background --factory-startup --python build_shapes.py -- --output shapes.blend --errors errors.json
"""
import argparse
import json
import sys
from pathlib import Path

import bpy
from mathutils import Matrix

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from gameart.blender import shapes  # noqa: E402

WALL = [(0.0, 0.0), (0.1, 0.0)]


def shell(name, outline, cap, location):
    builder = shapes.Builder()
    builder.loft(outline, WALL, ["wall"], cap=cap, matrix=Matrix.Translation(location))
    return builder.to_object(name, {"wall": bpy.data.materials.new(f"M_{name}")}, sharp_angle_degrees=40.0)


def build():
    shell("Box_Fan", (0.3, 0.2, 0.05, 4), "fan", (0.0, 0.0, 0.0))
    shell("Box_Grid", (0.3, 0.2, 0.05, 4), "grid", (1.0, 0.0, 0.0))
    shell("Pill_Grid", (0.1, 0.3, 0.1, 4), "grid", (2.0, 0.0, 0.0))
    shell("Circle_Grid", (0.1, 0.1, 0.1, 4), "grid", (3.0, 0.0, 0.0))

    tube = shapes.Builder()
    tube.tube(shapes.arch_path(0.2, 0.0, 0.1, 0.05, 4), 0.02, 8, "wall", cap="grid")
    tube.to_object("Tube_Grid", {"wall": bpy.data.materials.new("M_Tube")}, sharp_angle_degrees=40.0)

    two = shapes.Builder()
    two.loft((0.2, 0.2, 0.05, 2), [(0.0, 0.02), (0.02, 0.0), (0.1, 0.0)], ["base", "body"], cap="fan",
             cap_seams=(True, False))
    materials = {name: bpy.data.materials.new(f"M_{name}") for name in ("body", "base")}
    two.to_object("Box_TwoMaterials", materials, sharp_angle_degrees=40.0)


def errors():
    def message(action):
        try:
            action()
        except ValueError as error:
            return str(error)
        return None

    def missing_material():
        builder = shapes.Builder()
        builder.loft((0.2, 0.2, 0.05, 2), WALL, ["wall"], cap="fan")
        builder.to_object("Unused", {}, sharp_angle_degrees=40.0)

    return {
        "odd_segments": message(lambda: shapes.rounded_rect(0.2, 0.2, 0.05, 3)),
        "radius_too_large": message(lambda: shapes.rounded_rect(0.2, 0.1, 0.15, 4)),
        "unknown_cap": message(lambda: shapes.Builder().loft((0.2, 0.2, 0.05, 2), WALL, ["wall"], cap="ngon")),
        "material_count": message(lambda: shapes.Builder().loft((0.2, 0.2, 0.05, 2), WALL, [], cap="fan")),
        "inset_past_radius": message(
            lambda: shapes.Builder().loft((0.2, 0.2, 0.05, 2), [(0.0, 0.0), (0.1, 0.05)], ["wall"], cap="fan")
        ),
        "missing_material": message(missing_material),
        "tube_segments": message(
            lambda: shapes.Builder().tube(shapes.arch_path(0.2, 0.0, 0.1, 0.05, 4), 0.02, 10, "wall", cap="fan")
        ),
    }


def main(argv):
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True)
    parser.add_argument("--errors", required=True)
    args = parser.parse_args(argv)
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj)
    build()
    Path(args.errors).write_text(json.dumps(errors()), encoding="utf-8")
    for name in [obj.name for obj in bpy.data.objects if obj.name == "Unused"]:
        bpy.data.objects.remove(bpy.data.objects[name])
    bpy.ops.wm.save_as_mainfile(filepath=str(Path(args.output).resolve()))


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--") + 1:])
