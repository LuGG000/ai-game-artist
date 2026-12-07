"""Record the state of the scene before and after the kit measurements ran and print both as one JSON line.

    blender --background --factory-startup kit_cases.blend --python check_kit_unchanged.py
"""
import hashlib
import json
import sys
from pathlib import Path

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from gameart.blender import kit  # noqa: E402

DATA_COLLECTIONS = ("scenes", "objects", "meshes", "materials", "images", "worlds", "cameras", "collections")


def state():
    view_layer = bpy.context.view_layer
    vertices = {}
    for mesh in bpy.data.meshes:
        coordinates = np.empty(len(mesh.vertices) * 3, np.float32)
        mesh.vertices.foreach_get("co", coordinates)
        vertices[mesh.name] = hashlib.sha1(coordinates.tobytes()).hexdigest()
    return {
        "names": {name: sorted(getattr(bpy.data, name).keys()) for name in DATA_COLLECTIONS},
        "locations": {obj.name: list(obj.location) for obj in bpy.data.objects},
        "vertices": vertices,
        "selected": sorted(obj.name for obj in view_layer.objects if obj.select_get()),
        "active": view_layer.objects.active.name,
        "mode": view_layer.objects.active.mode,
    }


def main():
    objects = bpy.data.objects
    objects["Wall_Match"].select_set(True)
    bpy.context.view_layer.objects.active = objects["Wall_Open"]
    before = state()

    grid, tolerance = [0.5, 0.25, 1.0], 0.005
    for name in ("Wall_Ok", "Wall_Off_Grid", "Wall_Lip"):
        kit.measure_kit_piece(objects[name], grid, tolerance, "base_center", 0.005)
    kit.measure_kit_seam(objects["Wall_Ok"], objects["Wall_Smooth"], "+x", tolerance)
    kit.measure_kit_seam(objects["Wall_Bump"], objects["Wall_Match"], "-z", tolerance, texture_size=1024)
    kit.measure_kit_seam(objects["Wall_Side"], objects["Wall_Ok"], "+x", tolerance, rotation_degrees=90)
    print("state " + json.dumps({"before": before, "after": state()}), flush=True)


if __name__ == "__main__":
    main()
