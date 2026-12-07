"""Build LOD levels of Ico twice in one session and print what the scene looked like after each run.

    blender --background --factory-startup lod_cases.blend --python lod_idempotence.py
"""
import json
import sys
from pathlib import Path

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from gameart.blender import lod  # noqa: E402


def snapshot(built):
    lod0 = bpy.data.objects["Ico_LOD0"]
    return {
        "objects": sorted(obj.name for obj in bpy.data.objects if obj.name.startswith("Ico")),
        "meshes": sorted(mesh.name for mesh in bpy.data.meshes if mesh.name.startswith("Ico")),
        "lod0_mesh": lod0.data.name,
        "lod0_vertices": [list(vertex.co) for vertex in lod0.data.vertices][:5],
        "parents": {obj.name: obj.parent.name if obj.parent else None for obj in bpy.data.objects if "Ico" in obj.name},
        "triangles": built["measurements"]["lod_triangles"],
    }


def main():
    shots = []
    for ratios in ([0.5, 0.25], [0.5, 0.25], [0.5]):
        levels = [{"ratio": ratio} for ratio in ratios]
        built = lod.build_lods(bpy.data.objects["Ico"], levels, "collapse", {}, "{name}_LOD{index}")
        shots.append(snapshot(built))
    print("shots " + json.dumps(shots))


if __name__ == "__main__":
    main()
