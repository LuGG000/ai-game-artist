"""Build the materials of the tiling tests; every material has a fake user so that it is saved without an object.

    blender --background --factory-startup --python build_tile_scenes.py -- --output tiles.blend

M_Noise            base colour from a Noise Texture (scale 6, three octaves) through a colour ramp; Vector unconnected
M_Voronoi          base colour from a Voronoi Texture (scale 5) through a colour ramp
M_Noise_Object     a Noise Texture of scale 3 on the Object coordinates: 6 features over a tile of 2 m
M_Checker          Checker Texture with an even scale (4): repeats over the tile
M_Checker_Odd      Checker Texture with an odd scale (5): does not
M_Brick            Brick Texture, scale 4, 8 bricks across and 16 rows, no row offset: repeats
M_Brick_Offset     the same with a row offset and two brick colours: the halves of a brick at the edge differ
M_Wave             Wave Texture: not known to repeat
"""
import argparse
import sys

import bpy

DARK, LIGHT = (0.05, 0.12, 0.30, 1.0), (0.95, 0.80, 0.30, 1.0)
RAMP_RANGE = (0.35, 0.65)  # Noise values mostly lie in this band; the ramp stretches it over the full colour range.


def new_material(name):
    material = bpy.data.materials.new(name)
    material.use_fake_user = True
    nodes, links = material.node_tree.nodes, material.node_tree.links
    return material, nodes, links, next(node for node in nodes if node.type == "BSDF_PRINCIPLED")


def ramp_to_base_color(nodes, links, principled, source):
    ramp = nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].color = DARK
    ramp.color_ramp.elements[0].position = RAMP_RANGE[0]
    ramp.color_ramp.elements[1].color = LIGHT
    ramp.color_ramp.elements[1].position = RAMP_RANGE[1]
    links.new(source, ramp.inputs["Fac"])
    links.new(ramp.outputs["Color"], principled.inputs["Base Color"])


def textured(name, node_type, **settings):
    """A material whose base colour is the first output of a texture node with these input values."""
    _, nodes, links, principled = new_material(name)
    texture = nodes.new(node_type)
    for key, value in settings.items():
        texture.inputs[key].default_value = value
    ramp_to_base_color(nodes, links, principled, texture.outputs[0])
    return texture


def build():
    noise = textured("M_Noise", "ShaderNodeTexNoise", Scale=6.0, Detail=2.0, Roughness=0.5)
    noise.noise_dimensions = "3D"
    textured("M_Voronoi", "ShaderNodeTexVoronoi", Scale=5.0)
    in_metres = textured("M_Noise_Object", "ShaderNodeTexNoise", Scale=3.0, Detail=2.0, Roughness=0.5)
    coordinates = in_metres.id_data.nodes.new("ShaderNodeTexCoord")
    in_metres.id_data.links.new(coordinates.outputs["Object"], in_metres.inputs["Vector"])
    for name, scale in (("M_Checker", 4.0), ("M_Checker_Odd", 5.0)):
        _, nodes, links, principled = new_material(name)
        checker = nodes.new("ShaderNodeTexChecker")
        checker.inputs["Scale"].default_value = scale
        checker.inputs["Color1"].default_value = DARK
        checker.inputs["Color2"].default_value = LIGHT
        links.new(checker.outputs["Color"], principled.inputs["Base Color"])
    for name, offset in (("M_Brick", 0.0), ("M_Brick_Offset", 0.5)):
        _, nodes, links, principled = new_material(name)
        brick = nodes.new("ShaderNodeTexBrick")
        brick.offset = offset
        brick.inputs["Scale"].default_value = 4.0
        brick.inputs["Color1"].default_value = DARK
        brick.inputs["Color2"].default_value = LIGHT
        links.new(brick.outputs["Color"], principled.inputs["Base Color"])
    textured("M_Wave", "ShaderNodeTexWave", Scale=4.0)


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, help="Path of the .blend file to write")
    args = parser.parse_args(argv)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    build()
    bpy.ops.wm.save_as_mainfile(filepath=args.output)


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
