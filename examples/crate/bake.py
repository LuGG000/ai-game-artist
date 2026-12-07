"""Bake the crate's procedural material to image textures and replace it with a baked material.

Writes <name>_BaseColor.png, <name>_Normal.png and <name>_ORM.png (occlusion, roughness, metallic).

    blender --background --factory-startup crate.blend --python bake.py -- \
        --output crate_baked.blend --textures-dir textures --size 1024 --samples 32
"""
import argparse
import sys
from pathlib import Path

import bpy
import numpy

OBJECT_NAME = "SM_Crate_01"
BAKED_MATERIAL_NAME = "M_Crate_01"
GLTF_OUTPUT_GROUP = "glTF Material Output"
BAKE_MARGIN_FRACTION = 1.0 / 32.0
GPU_DEVICE_TYPES = ("OPTIX", "CUDA")
SRGB = "sRGB"
NON_COLOR = "Non-Color"

# Texels no island covers keep these values, so mipmaps do not pull black into the islands.
FLAT_NORMAL = (0.5, 0.5, 1.0, 1.0)
UNOCCLUDED = (1.0, 1.0, 1.0, 1.0)


def enable_gpu():
    preferences = bpy.context.preferences.addons["cycles"].preferences
    for device_type in GPU_DEVICE_TYPES:
        try:
            preferences.compute_device_type = device_type
        except TypeError:
            continue
        preferences.refresh_devices()
        if any(device.type == device_type for device in preferences.devices):
            for device in preferences.devices:
                device.use = device.type == device_type
            return device_type
    return None


def configure_cycles(scene, samples):
    scene.render.engine = "CYCLES"
    scene.cycles.samples = samples
    device_type = enable_gpu()
    scene.cycles.device = "GPU" if device_type else "CPU"
    return device_type or "CPU"


def bake_pass(material, name, size, colorspace, fill=None, **bake_options):
    image = bpy.data.images.new(name, width=size, height=size, alpha=False)
    image.colorspace_settings.name = colorspace
    if fill is not None:
        image.generated_color = fill
    nodes = material.node_tree.nodes
    target = nodes.new("ShaderNodeTexImage")
    target.image = image
    nodes.active = target
    margin = max(1, round(size * BAKE_MARGIN_FRACTION))
    bpy.ops.object.bake(margin=margin, use_clear=False, **bake_options)
    nodes.remove(target)
    return image


def read_channel(image, channel):
    pixels = numpy.empty(image.size[0] * image.size[1] * 4, dtype=numpy.float32)
    image.pixels.foreach_get(pixels)
    return pixels.reshape(-1, 4)[:, channel]


def pack_orm(name, size, occlusion, roughness, metallic):
    pixels = numpy.ones((size * size, 4), dtype=numpy.float32)
    pixels[:, 0] = read_channel(occlusion, 0)
    pixels[:, 1] = read_channel(roughness, 0)
    pixels[:, 2] = metallic
    image = bpy.data.images.new(name, width=size, height=size, alpha=False)
    image.colorspace_settings.name = NON_COLOR
    image.pixels.foreach_set(pixels.ravel())
    return image


def save_png(image, path):
    image.filepath_raw = str(path)
    image.file_format = "PNG"
    image.save()


def gltf_output_group():
    """Node group the glTF exporter reads the occlusion texture from."""
    group = bpy.data.node_groups.get(GLTF_OUTPUT_GROUP)
    if group is None:
        group = bpy.data.node_groups.new(GLTF_OUTPUT_GROUP, "ShaderNodeTree")
        group.interface.new_socket(name="Occlusion", in_out="INPUT", socket_type="NodeSocketFloat")
        group.nodes.new("NodeGroupInput")
    return group


def build_baked_material(base_color, normal, orm):
    material = bpy.data.materials.new(BAKED_MATERIAL_NAME)
    material.use_nodes = True
    nodes = material.node_tree.nodes
    links = material.node_tree.links
    principled = next(n for n in nodes if n.type == "BSDF_PRINCIPLED")

    base_color_node = nodes.new("ShaderNodeTexImage")
    base_color_node.image = base_color
    links.new(base_color_node.outputs["Color"], principled.inputs["Base Color"])

    orm_node = nodes.new("ShaderNodeTexImage")
    orm_node.image = orm
    channels = nodes.new("ShaderNodeSeparateColor")
    links.new(orm_node.outputs["Color"], channels.inputs[0])
    links.new(channels.outputs["Green"], principled.inputs["Roughness"])
    links.new(channels.outputs["Blue"], principled.inputs["Metallic"])
    occlusion = nodes.new("ShaderNodeGroup")
    occlusion.node_tree = gltf_output_group()
    links.new(channels.outputs["Red"], occlusion.inputs["Occlusion"])

    normal_node = nodes.new("ShaderNodeTexImage")
    normal_node.image = normal
    normal_map = nodes.new("ShaderNodeNormalMap")
    links.new(normal_node.outputs["Color"], normal_map.inputs["Color"])
    links.new(normal_map.outputs["Normal"], principled.inputs["Normal"])
    return material


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, help="Path of the baked .blend file to write")
    parser.add_argument("--textures-dir", required=True, type=Path)
    parser.add_argument("--size", required=True, type=int, help="Texture edge length in pixels")
    parser.add_argument("--samples", required=True, type=int, help="Cycles samples for the occlusion bake")
    args = parser.parse_args(argv)
    args.textures_dir.mkdir(parents=True, exist_ok=True)

    scene = bpy.context.scene
    obj = bpy.data.objects[OBJECT_NAME]
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    procedural = obj.data.materials[0]
    principled = next(n for n in procedural.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    metallic = principled.inputs["Metallic"].default_value
    device = configure_cycles(scene, args.samples)

    prefix = OBJECT_NAME
    base_color = bake_pass(
        procedural, f"{prefix}_BaseColor", args.size, SRGB, type="DIFFUSE", pass_filter={"COLOR"}
    )
    normal = bake_pass(procedural, f"{prefix}_Normal", args.size, NON_COLOR, fill=FLAT_NORMAL, type="NORMAL")
    roughness = bake_pass(procedural, f"{prefix}_Roughness", args.size, NON_COLOR, type="ROUGHNESS")
    occlusion = bake_pass(procedural, f"{prefix}_Occlusion", args.size, NON_COLOR, fill=UNOCCLUDED, type="AO")
    orm = pack_orm(f"{prefix}_ORM", args.size, occlusion, roughness, metallic)

    for image in (base_color, normal, orm):
        save_png(image, args.textures_dir / f"{image.name}.png")
    bpy.data.images.remove(roughness)
    bpy.data.images.remove(occlusion)

    obj.data.materials[0] = build_baked_material(base_color, normal, orm)
    bpy.data.materials.remove(procedural)
    bpy.ops.wm.save_as_mainfile(filepath=args.output)
    print(f"bake device={device} size={args.size} samples={args.samples} saved={args.output}")


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
