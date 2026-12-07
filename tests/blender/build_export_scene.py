"""Build the objects of the export tests.

    blender --background --factory-startup --python build_export_scene.py -- --output export_scene.blend

Collection Props holds three assets: SM_Cube_01 (with a child that lives in the excluded collection Reference),
SM_Array_01 (a cube with an unapplied Array modifier, two cubes in the evaluated mesh) and SM_Box_01 (1 x 2 x 3
metres, lifted 0.25 m off the origin). Collection Reference holds REF_Plane, which must never be exported.
"""
import argparse
import sys
from pathlib import Path

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_meshes  # noqa: E402


def collection(name):
    created = bpy.data.collections.new(name)
    bpy.context.scene.collection.children.link(created)
    return created


def move_to(obj, target):
    for current in obj.users_collection:
        current.objects.unlink(obj)
    target.objects.link(obj)
    return obj


def box(name, size, z_min):
    x, y, z = size
    vertices = [(sx * x / 2, sy * y / 2, z_min + sz * z) for sz in (0, 1) for sy in (-1, 1) for sx in (-1, 1)]
    faces = [(0, 2, 3, 1), (4, 5, 7, 6), (0, 1, 5, 4), (1, 3, 7, 5), (3, 2, 6, 7), (2, 0, 4, 6)]
    uvs = build_meshes.cube_uvs()
    return build_meshes.add_object(name, vertices, faces, uvs=uvs)


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, help="Path of the .blend file to write")
    args = parser.parse_args(argv)

    bpy.ops.wm.read_factory_settings(use_empty=True)
    props, reference = collection("Props"), collection("Reference")

    cube = move_to(build_meshes.cube("SM_Cube_01"), props)
    cube.data.materials.append(bpy.data.materials.new("M_Cube"))
    child = move_to(build_meshes.cube("REF_Child", location=(3.0, 0.0, 0.0)), reference)
    child.parent = cube

    array = move_to(build_meshes.cube("SM_Array_01"), props)
    array.data.materials.append(bpy.data.materials.new("M_Array"))
    array.modifiers.new("Array", "ARRAY").count = 2

    move_to(box("SM_Box_01", (1.0, 2.0, 3.0), 0.25), props).data.materials.append(bpy.data.materials.new("M_Box"))
    move_to(build_meshes.plane("REF_Plane"), reference)

    bpy.ops.wm.save_as_mainfile(filepath=args.output)


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
