"""Move the pivot of Cube_Shifted and apply its transforms; print where things are in world space around each step.

    blender --background --factory-startup lod_cases.blend --python pivot_state.py
"""
import json
import math
import sys
from pathlib import Path

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from gameart.blender import measure, pivot  # noqa: E402


def snapshot(shifted, marker):
    bpy.context.view_layer.update()
    measured = measure.measure_object(shifted)
    return {
        "origin": list(shifted.matrix_world.translation),
        "marker": list(marker.matrix_world.translation),
        "bounds": [measured["bounds_x"], measured["bounds_y"], measured["bounds_z"]],
        "lowest": measured["pivot_to_lowest_point"],
        "centre_xy": measured["pivot_to_center_xy"],
        "scale_applied": measured["scale_applied"],
        "rotation_applied": measured["rotation_applied"],
        "location": list(shifted.location),
        "scale": list(shifted.scale),
    }


def main():
    shifted, marker = bpy.data.objects["Cube_Shifted"], bpy.data.objects["Child_Marker"]
    shots = {"start": snapshot(shifted, marker)}
    shots["moved"] = pivot.set_pivot(shifted, "base_center") | snapshot(shifted, marker)

    shifted.scale = (2.0, 1.0, 0.5)
    shifted.rotation_euler.z = math.radians(90.0)
    shots["transformed"] = snapshot(shifted, marker)
    pivot.apply_transforms(shifted, location=False, rotation=True, scale=True)
    shots["applied"] = snapshot(shifted, marker)
    print("shots " + json.dumps(shots))


if __name__ == "__main__":
    main()
