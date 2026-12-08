"""Print what a level made by the method meshopt carries, and what the round trip left in the file.

    blender --background --factory-startup levels.blend --python simplify_state.py -- <level object>
"""
import json
import sys

import bpy


def main(name):
    mesh = bpy.data.objects[name].data
    face_normal = {polygon.index: polygon.normal for polygon in mesh.polygons}
    corners_flat = all(
        (mesh.corner_normals[corner].vector - face_normal[polygon.index]).length < 1e-3
        for polygon in mesh.polygons for corner in polygon.loop_indices
    )
    leftovers = [
        block.name
        for collection in (bpy.data.scenes, bpy.data.objects, bpy.data.materials, bpy.data.meshes)
        for block in collection if "gameart_s" in block.name
    ]
    print("state " + json.dumps({
        "uv_layers": [layer.name for layer in mesh.uv_layers],
        "corner_normals_are_face_normals": corners_flat,
        "leftovers": leftovers,
    }))


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--") + 1])
