"""Build the scene of the review picture tests.

    blender --background --factory-startup --python build_look_scene.py -- --output look.blend

Ball_Metal   a smooth sphere of polished metal
Ball_Asset   the same sphere as an asset root with a LOD level 1 and a collision object, both far to the side
"""
import argparse
import sys
from pathlib import Path

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from gameart.blender.asset import COLLISION_PROPERTY, LEVEL_PROPERTY  # noqa: E402


def ball(name, location, material, parent=None):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=32, ring_count=16, radius=0.5, location=location)
    obj = bpy.context.active_object
    obj.name = name
    obj.data.materials.append(material)
    for polygon in obj.data.polygons:
        polygon.use_smooth = True
    if parent is not None:
        obj.parent = parent
    return obj


def main(argv):
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True)
    args = parser.parse_args(argv)
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj)

    metal = bpy.data.materials.new("M_Metal")
    metal.use_nodes = True
    shader = next(node for node in metal.node_tree.nodes if node.type == "BSDF_PRINCIPLED")
    shader.inputs["Base Color"].default_value = (0.8, 0.8, 0.8, 1.0)
    shader.inputs["Metallic"].default_value = 1.0
    shader.inputs["Roughness"].default_value = 0.1

    ball("Ball_Metal", (0.0, 0.0, 0.0), metal)
    root = ball("Ball_Asset", (10.0, 0.0, 0.0), metal)
    ball("Ball_Asset_LOD1", (5.0, 0.0, 0.0), metal, parent=root)[LEVEL_PROPERTY] = 1
    ball("Ball_Asset_COL", (-5.0, 0.0, 0.0), metal, parent=root)[COLLISION_PROPERTY] = True
    bpy.ops.wm.save_as_mainfile(filepath=str(Path(args.output).resolve()))


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--") + 1:])
