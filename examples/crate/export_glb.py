"""Export the baked crate as a GLB.

    blender --background --factory-startup crate_baked.blend --python export_glb.py -- --output SM_Crate_01.glb
"""
import argparse
import json
import sys

import bpy

OBJECT_NAME = "SM_Crate_01"


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, help="Path of the .glb file to write")
    args = parser.parse_args(argv)

    obj = bpy.data.objects[OBJECT_NAME]
    for other in bpy.context.selected_objects:
        other.select_set(False)
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)

    # use_active_scene: without it Blender may export a different scene of the file.
    bpy.ops.export_scene.gltf(
        filepath=args.output,
        export_format="GLB",
        use_active_scene=True,
        use_selection=True,
        export_apply=True,
        export_tangents=True,
    )

    mesh = obj.data
    stats = {
        "object": obj.name,
        "triangles": sum(len(polygon.vertices) - 2 for polygon in mesh.polygons),
        "vertices": len(mesh.vertices),
        "materials": [material.name for material in mesh.materials],
        "dimensions": [round(value, 4) for value in obj.dimensions],
        "origin": [round(value, 4) for value in obj.location],
        "lowest_z": round(min(vertex.co.z for vertex in mesh.vertices), 4),
    }
    print("export " + json.dumps(stats))


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
