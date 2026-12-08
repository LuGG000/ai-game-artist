"""Build the scenes of the palette tests.

    blender --background --factory-startup --python build_palette_scenes.py -- --output palette.blend --textures DIR

Cube_TwoColor   unit cube, top face red, the other faces white, with a blue cube hidden inside it
Cube_OffColor   unit cube, all faces a green that is in no palette
Plane_Textured  a quad seen from the top whose image texture is red on the left half and blue on the right
Cube_Noise      unit cube whose base colour comes from a noise texture node
"""
import argparse
import sys
from pathlib import Path

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from gameart.blender import capture  # noqa: E402

RED, WHITE, BLUE, GREEN = (255, 0, 0), (255, 255, 255), (0, 0, 255), (0, 200, 0)
CUBE_VERTICES = [
    (-0.5, -0.5, 0.0), (0.5, -0.5, 0.0), (0.5, 0.5, 0.0), (-0.5, 0.5, 0.0),
    (-0.5, -0.5, 1.0), (0.5, -0.5, 1.0), (0.5, 0.5, 1.0), (-0.5, 0.5, 1.0),
]
# Bottom, top, front, right, back, left.
CUBE_FACES = [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]


def shader(material):
    material.use_nodes = True
    return next(node for node in material.node_tree.nodes if node.type == "BSDF_PRINCIPLED")


def flat(name, srgb):
    material = bpy.data.materials.new(name)
    shader(material).inputs["Base Color"].default_value = (*capture.srgb_to_linear(srgb), 1.0)
    return material


def add(name, vertices, faces, materials, location=(0.0, 0.0, 0.0), scale=1.0, slots=None, parent=None, uvs=None):
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata([tuple(scale * value for value in vertex) for vertex in vertices], [], faces)
    for material in materials:
        mesh.materials.append(material)
    if slots:
        mesh.polygons.foreach_set("material_index", slots)
    if uvs:
        mesh.uv_layers.new(name="UVMap").uv.foreach_set("vector", [value for uv in uvs for value in uv])
    obj = bpy.data.objects.new(name, mesh)
    obj.location = location
    obj.parent = parent
    bpy.context.scene.collection.objects.link(obj)
    return obj


def build(textures):
    two = add("Cube_TwoColor", CUBE_VERTICES, CUBE_FACES, [flat("M_White", WHITE), flat("M_Red", RED)],
              slots=[0, 1, 0, 0, 0, 0])
    add("Cube_Hidden", CUBE_VERTICES, CUBE_FACES, [flat("M_Blue", BLUE)], location=(0.0, 0.0, 0.25), scale=0.5,
        parent=two)
    add("Cube_OffColor", CUBE_VERTICES, CUBE_FACES, [flat("M_Green", GREEN)], location=(3.0, 0.0, 0.0))

    pixels = np.zeros((8, 8, 4), np.float32)
    pixels[:, :4] = (1.0, 0.0, 0.0, 1.0)
    pixels[:, 4:] = (0.0, 0.0, 1.0, 1.0)
    image = bpy.data.images.new("T_Halves", width=8, height=8)
    image.pixels.foreach_set(pixels.ravel())
    image.filepath_raw = str(Path(textures) / "T_Halves.png")
    image.file_format = "PNG"
    image.save()
    textured = bpy.data.materials.new("M_Textured")
    principled = shader(textured)
    node = textured.node_tree.nodes.new("ShaderNodeTexImage")
    node.image = image
    textured.node_tree.links.new(node.outputs["Color"], principled.inputs["Base Color"])
    quad = [(-0.5, -0.5, 0.0), (0.5, -0.5, 0.0), (0.5, 0.5, 0.0), (-0.5, 0.5, 0.0)]
    add("Plane_Textured", quad, [(0, 1, 2, 3)], [textured], location=(6.0, 0.0, 0.0),
        uvs=[(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)])

    noise = bpy.data.materials.new("M_Noise")
    principled = shader(noise)
    texture = noise.node_tree.nodes.new("ShaderNodeTexNoise")
    noise.node_tree.links.new(texture.outputs["Color"], principled.inputs["Base Color"])
    add("Cube_Noise", CUBE_VERTICES, CUBE_FACES, [noise], location=(9.0, 0.0, 0.0))


def main(argv):
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True)
    parser.add_argument("--textures", required=True)
    args = parser.parse_args(argv)
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj)
    build(args.textures)
    bpy.ops.wm.save_as_mainfile(filepath=str(Path(args.output).resolve()))


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--") + 1:])
