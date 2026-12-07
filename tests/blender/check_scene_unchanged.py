"""Record the state of the scene before and after the picture tools ran and print both as one JSON line.

    blender --background --factory-startup scene.blend --python check_scene_unchanged.py -- --output-dir pictures
"""
import argparse
import json
import sys
from pathlib import Path

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from gameart.blender import capture, diagnostics, reference  # noqa: E402

DATA_COLLECTIONS = (
    "scenes", "objects", "meshes", "materials", "images", "worlds", "cameras", "collections", "node_groups",
)


def state():
    scene = bpy.context.scene
    view_layer = bpy.context.view_layer
    return {
        "names": {name: sorted(getattr(bpy.data, name).keys()) for name in DATA_COLLECTIONS},
        "selected": sorted(obj.name for obj in view_layer.objects if obj.select_get()),
        "active": view_layer.objects.active.name,
        "hidden": sorted(obj.name for obj in view_layer.objects if not obj.visible_get()),
        "scene": scene.name,
        "engine": scene.render.engine,
        "world": scene.world.name if scene.world else None,
        "camera": scene.camera.name if scene.camera else None,
        "resolution": [scene.render.resolution_x, scene.render.resolution_y],
        "view_transform": scene.view_settings.view_transform,
        "film_transparent": scene.render.film_transparent,
        "filepath": scene.render.filepath,
        "is_dirty": bpy.data.is_dirty,
    }


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", required=True, type=Path)
    args = parser.parse_args(argv)
    args.output_dir.mkdir(parents=True, exist_ok=True)

    objects = bpy.data.objects
    objects["Cube_Clean"].select_set(True)
    bpy.context.view_layer.objects.active = objects["Cube_Marked"]
    objects["Plane_NoUV"].hide_set(True)
    before = state()

    diagnostics.render_diagnostics(
        objects["Asset_Root"], list(diagnostics.MODES), ["front", "three_quarter"], args.output_dir, size=64,
        texel_density=512, texture_size=1024,
    )
    square = np.zeros((32, 32, 4), np.uint8)
    square[8:24, 8:24] = 255
    capture.write_png(args.output_dir / "square.png", square)
    reference.compare_silhouette(objects["Sphere_Smooth"], args.output_dir / "square.png", "front",
                                 args.output_dir / "overlay.png")
    after = state()
    print("state " + json.dumps({"before": before, "after": after}), flush=True)


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
