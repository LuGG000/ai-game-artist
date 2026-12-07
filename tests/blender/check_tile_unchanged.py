"""Record the state of the scene before and after tile-check and tile-bake ran, and print both as one JSON line.

    blender --background --factory-startup tiles.blend --python check_tile_unchanged.py -- --image a.png --output-dir d
"""
import argparse
import json
import sys
from pathlib import Path

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from gameart.blender import run  # noqa: E402

DATA_COLLECTIONS = (
    "scenes", "objects", "meshes", "materials", "images", "worlds", "cameras", "collections", "node_groups",
)


def state():
    scene = bpy.context.scene
    view_layer = bpy.context.view_layer
    return {
        "names": {name: sorted(getattr(bpy.data, name).keys()) for name in DATA_COLLECTIONS},
        "nodes": {
            material.name: sorted(node.name for node in material.node_tree.nodes) for material in bpy.data.materials
        },
        "selected": sorted(obj.name for obj in view_layer.objects if obj.select_get()),
        "active": view_layer.objects.active.name,
        "engine": scene.render.engine,
        "samples": scene.cycles.samples,
        "device": scene.cycles.device,
        "denoising": scene.cycles.use_denoising,
        "resolution": [scene.render.resolution_x, scene.render.resolution_y],
    }


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", required=True)
    parser.add_argument("--output-dir", required=True, type=Path)
    args = parser.parse_args(argv)

    bpy.data.objects.new("Marker", None)
    bpy.context.scene.collection.objects.link(bpy.data.objects["Marker"])
    bpy.data.objects["Marker"].select_set(True)
    bpy.context.view_layer.objects.active = bpy.data.objects["Marker"]
    before = state()

    checked = run.main(["tile-check", "--image", args.image, "--preview", str(args.output_dir / "preview.png")])
    baked = run.main([
        "tile-bake", "--material", "M_Noise", "--make-periodic", "--tile-size-metres", "2", "--size", "32",
        "--samples", "2", "--maps", "base_color", "--image-format", "PNG", "--device", "CPU",
        "--textures-dir", str(args.output_dir),
    ])
    print("state " + json.dumps({"before": before, "after": state(), "exit": [checked, baked]}), flush=True)


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
