"""Run the retopology recipes in one session and print what the scene looked like around them.

    blender --background --factory-startup retopo_cases.blend --python retopo_state.py

Prints one line `shots <json>`: the state of Dense and of the selection before and after the recipes, the result of
every recipe with its run time in seconds, and the objects that exist at the end.
"""
import hashlib
import json
import sys
import time
from pathlib import Path

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from gameart.blender import retopo  # noqa: E402

QUADRIFLOW = {
    "use_symmetry": False, "preserve_sharp": False, "preserve_boundary": False, "preserve_attributes": False,
    "smooth_normals": False, "seed": 0,
}
VOXEL = {"adaptivity": 0, "fix_poles": False, "preserve_volume": True, "preserve_attributes": False}
SHRINKWRAP = {
    "shrinkwrap": True, "shrinkwrap_method": "NEAREST_SURFACEPOINT", "shrinkwrap_mode": "ON_SURFACE",
    "shrinkwrap_offset": 0.0,
}
NORMALS = {"transfer_normals": True, "transfer_normals_mapping": "POLYINTERP_LNORPROJ"}
BASE = {"name": "{name}_low", "decimate": {"use_symmetry": False}, "quadriflow": QUADRIFLOW, "voxel": VOXEL}
RUNS = {
    "decimate": {"recipe": "decimate", "target_triangles": 2000},
    "voxel": {"recipe": "voxel", "voxel_size": 0.05},
    "quadriflow": {"recipe": "quadriflow", "target_faces": 2000},
    "voxel_decimated": {"recipe": "voxel", "voxel_size": 0.05, "target_triangles": 2000},
    # Merging pulls vertices off the surface; the shrinkwrap puts them back.
    "merged": {"recipe": "quadriflow", "target_faces": 2000, "merge_distance": 0.1},
    "merged_shrinkwrapped": {"recipe": "quadriflow", "target_faces": 2000, "merge_distance": 0.1, **SHRINKWRAP},
    "normals": {"recipe": "decimate", "target_triangles": 2000, **NORMALS},
    "triangulated": {"recipe": "quadriflow", "target_faces": 500, "triangulate": True,
                     "triangulate_quad_method": "BEAUTY", "triangulate_ngon_method": "BEAUTY"},
}


def source_state(obj):
    coordinates = np.array([vertex.co[:] for vertex in obj.data.vertices])
    return {
        "vertices": len(obj.data.vertices),
        "polygons": len(obj.data.polygons),
        "coordinates_sha256": hashlib.sha256(coordinates.tobytes()).hexdigest(),
        "matrix": [list(row) for row in obj.matrix_world],
        "name": obj.name,
    }


def scene_state():
    layer = bpy.context.view_layer
    return {
        "active": layer.objects.active.name if layer.objects.active else None,
        "selected": sorted(obj.name for obj in layer.objects if obj.select_get()),
        "mode": layer.objects.active.mode if layer.objects.active else None,
    }


def main():
    dense = bpy.data.objects["Dense"]
    cube = bpy.data.objects["Cube"]
    for obj in bpy.data.objects:
        obj.select_set(obj.name in ("Cube", "Grid"))
    bpy.context.view_layer.objects.active = cube

    before = {"source": source_state(dense), "scene": scene_state()}
    results = {}
    for label, run in RUNS.items():
        started = time.perf_counter()
        built = retopo.build_retopo(dense, {"retopo": {**BASE, **run}})
        built["seconds"] = round(time.perf_counter() - started, 3)
        results[label] = built
    after = {"source": source_state(dense), "scene": scene_state()}

    again = retopo.build_retopo(dense, {"retopo": {**BASE, **RUNS["decimate"]}})
    try:
        retopo.build_retopo(dense, {"retopo": {**BASE, **RUNS["decimate"], "name": "Cube"}})
        refused = None
    except ValueError as error:
        refused = str(error)
    print("shots " + json.dumps({
        "before": before, "after": after, "results": results, "again": again["name"], "refused": refused,
        "objects": sorted(obj.name for obj in bpy.data.objects if obj.name.startswith("Dense")),
    }))


if __name__ == "__main__":
    main()
