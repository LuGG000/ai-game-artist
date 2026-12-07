"""Render a three-quarter reference image of the baked crate.

    blender --background --factory-startup crate_baked.blend --python render_reference.py -- --output crate.png
"""
import argparse
import sys

import bpy
from mathutils import Vector

OBJECT_NAME = "SM_Crate_01"
CAMERA_POSITION = Vector((2.4, -2.4, 1.8))
SUN_ROTATION = (0.87, 0.0, 0.52)
SUN_STRENGTH = 3.0
WORLD_COLOR = (0.5, 0.55, 0.6, 1.0)
RESOLUTION = (1280, 720)
SAMPLES = 64


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, help="Path of the PNG to write")
    args = parser.parse_args(argv)

    scene = bpy.context.scene
    obj = bpy.data.objects[OBJECT_NAME]
    target = obj.matrix_world @ (sum((Vector(corner) for corner in obj.bound_box), Vector()) / 8.0)

    camera = bpy.data.objects.new("ReferenceCamera", bpy.data.cameras.new("ReferenceCamera"))
    scene.collection.objects.link(camera)
    camera.location = CAMERA_POSITION
    camera.rotation_euler = (target - CAMERA_POSITION).to_track_quat("-Z", "Y").to_euler()
    scene.camera = camera

    sun = bpy.data.objects.new("ReferenceSun", bpy.data.lights.new("ReferenceSun", type="SUN"))
    sun.data.energy = SUN_STRENGTH
    sun.rotation_euler = SUN_ROTATION
    scene.collection.objects.link(sun)

    world = bpy.data.worlds.new("ReferenceWorld")
    world.use_nodes = True
    background = next(n for n in world.node_tree.nodes if n.type == "BACKGROUND")
    background.inputs["Color"].default_value = WORLD_COLOR
    scene.world = world

    scene.render.engine = "CYCLES"
    scene.cycles.samples = SAMPLES
    scene.render.resolution_x, scene.render.resolution_y = RESOLUTION
    scene.render.filepath = args.output
    bpy.ops.render.render(write_still=True)
    print(f"render saved={args.output}")


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
