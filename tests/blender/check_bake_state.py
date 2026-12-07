"""Bake with every kind of map and check that the scene is exactly as it was before.

    blender --background --factory-startup bake.blend --python check_bake_state.py -- --textures-dir textures

Prints "STATE OK" or one line per difference and exits with 1.
"""
import argparse
import sys
from pathlib import Path

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from gameart.blender import run  # noqa: E402

SELF_ARGS = ["--object", "Plane_Const", "--object", "Plane_Slots", "--maps", "base_color,normal,ao,roughness,metallic,"
             "emission,curvature,thickness,material_id", "--thickness-distance", "0.5"]
HIGH_TO_LOW_ARGS = ["--low", "Bumpy_low", "--pair-suffixes", "_high,_low", "--cage-extrusion", "0.2",
                    "--max-ray-distance", "0.5", "--maps", "normal,material_id,ao,roughness,metallic"]
COMMON_ARGS = ["--size", "32", "--samples", "2", "--margin-pixels", "2", "--image-format", "PNG", "--device", "GPU",
               "--packing", '{"orm": ["ao", "roughness", "metallic"]}']


def snapshot():
    scene = bpy.context.scene
    view_layer = bpy.context.view_layer
    preferences = bpy.context.preferences.addons["cycles"].preferences
    return {
        "materials": sorted(material.name for material in bpy.data.materials),
        "images": sorted(image.name for image in bpy.data.images),
        "slots": {
            obj.name: [slot.material.name if slot.material else None for slot in obj.material_slots]
            for obj in bpy.data.objects
        },
        "nodes": {
            material.name: sorted(node.name for node in material.node_tree.nodes) for material in bpy.data.materials
        },
        "selected": sorted(obj.name for obj in view_layer.objects if obj.select_get()),
        "active": view_layer.objects.active.name,
        "render": (
            scene.render.engine, scene.cycles.samples, scene.cycles.device, scene.cycles.use_denoising,
            scene.render.image_settings.file_format,
        ),
        "compute_device_type": preferences.compute_device_type,
        "devices": [(device.name, device.use) for device in preferences.devices],
    }


def prepare_preferences():
    """Start from device preferences that differ from what the bake sets, where the machine has a GPU."""
    preferences = bpy.context.preferences.addons["cycles"].preferences
    try:
        preferences.compute_device_type = "CUDA"
    except TypeError:
        return
    preferences.refresh_devices()
    for device in preferences.devices:
        device.use = False


def main(argv):
    parser = argparse.ArgumentParser()
    parser.add_argument("--textures-dir", required=True)
    args = parser.parse_args(argv)

    prepare_preferences()
    bpy.ops.object.select_all(action="DESELECT")
    bpy.data.objects["Plane_Slots"].select_set(True)
    bpy.data.objects["Flat_high"].select_set(True)
    bpy.context.view_layer.objects.active = bpy.data.objects["Plane_Const"]
    before = snapshot()

    for bake_args in (SELF_ARGS, HIGH_TO_LOW_ARGS):
        code = run.main(["bake", *bake_args, *COMMON_ARGS, "--textures-dir", args.textures_dir,
                         "--output", str(Path(args.textures_dir) / "result.json")])
        if code != 0:
            print(f"bake exited with {code}")
            return 1

    after = snapshot()
    differences = [f"{key}: {before[key]} != {after[key]}" for key in before if before[key] != after[key]]
    print("\n".join(differences) if differences else "STATE OK")
    return 1 if differences else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []))
