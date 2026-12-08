"""Build the objects of the tests of LOD levels that keep the texture in place.

    blender --background --factory-startup --python build_simplify_cases.py -- --output cases.blend --textures DIR

Bumpy       UV sphere of 32 x 16 with a wavy surface, smooth, one material with a checker texture of 16 squares
Box_Two     unit cube with flat faces, top face red and the others white, a UV layer named Layout
Box_Groups  unit cube with a vertex group
"""
import argparse
import math
import sys
from pathlib import Path

import bmesh
import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_meshes  # noqa: E402
import build_palette_scenes  # noqa: E402

CHECKER_SIZE = 256
CHECKER_SQUARES = 16
WAVE_HEIGHT = 0.08
WAVES = 5


def checker_material(textures):
    cell = CHECKER_SIZE // CHECKER_SQUARES
    rows, columns = np.indices((CHECKER_SIZE, CHECKER_SIZE)) // cell
    pixels = np.ones((CHECKER_SIZE, CHECKER_SIZE, 4), np.float32)
    pixels[(rows + columns) % 2 == 0, :3] = 0.0
    image = bpy.data.images.new("T_Checker", width=CHECKER_SIZE, height=CHECKER_SIZE)
    image.pixels.foreach_set(pixels.ravel())
    image.filepath_raw = str(Path(textures) / "T_Checker.png")
    image.file_format = "PNG"
    image.save()
    material = bpy.data.materials.new("M_Checker")
    principled = build_palette_scenes.shader(material)
    node = material.node_tree.nodes.new("ShaderNodeTexImage")
    node.image = image
    material.node_tree.links.new(node.outputs["Color"], principled.inputs["Base Color"])
    return material


def bumpy(material):
    bm = bmesh.new()
    bm.loops.layers.uv.new("UVMap")
    bmesh.ops.create_uvsphere(bm, u_segments=32, v_segments=16, radius=1.0, calc_uvs=True)
    for vertex in bm.verts:
        angle = math.atan2(vertex.co.y, vertex.co.x)
        vertex.co *= 1.0 + WAVE_HEIGHT * math.sin(WAVES * angle) * math.sin(WAVES * vertex.co.z)
    for face in bm.faces:
        face.smooth = True
    mesh = bpy.data.meshes.new("Bumpy")
    bm.to_mesh(mesh)
    bm.free()
    mesh.materials.append(material)
    bpy.context.scene.collection.objects.link(bpy.data.objects.new("Bumpy", mesh))


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True)
    parser.add_argument("--textures", required=True)
    args = parser.parse_args(argv)

    bpy.ops.wm.read_factory_settings(use_empty=True)
    bumpy(checker_material(args.textures))

    box = build_meshes.cube("Box_Two", location=(4.0, 0.0, 0.0))
    box.data.uv_layers[0].name = "Layout"
    box.data.materials.append(build_palette_scenes.flat("M_White", build_palette_scenes.WHITE))
    box.data.materials.append(build_palette_scenes.flat("M_Red", build_palette_scenes.RED))
    box.data.polygons.foreach_set("material_index", [0, 1, 0, 0, 0, 0])

    build_meshes.cube("Box_Groups", location=(8.0, 0.0, 0.0)).vertex_groups.new(name="Group")

    bpy.ops.wm.save_as_mainfile(filepath=str(Path(args.output).resolve()))


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
