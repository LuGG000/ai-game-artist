"""Print what level_difference finds between two squares with hand-made differences.

    blender --background --factory-startup --python lod_difference.py

The red square lies 0.25 m above the blue one; a third square lies in the plane of the blue one and has no material.
"""
import json
import sys
from pathlib import Path

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import build_palette_scenes  # noqa: E402
from gameart.blender import lod  # noqa: E402

QUAD = [(-0.5, -0.5, 0.0), (0.5, -0.5, 0.0), (0.5, 0.5, 0.0), (-0.5, 0.5, 0.0)]


def main():
    blue = build_palette_scenes.add(
        "Blue", QUAD, [(0, 1, 2, 3)], [build_palette_scenes.flat("M_Blue", build_palette_scenes.BLUE)]
    )
    red = build_palette_scenes.add(
        "Red", QUAD, [(0, 1, 2, 3)], [build_palette_scenes.flat("M_Red", build_palette_scenes.RED)],
        location=(0.0, 0.0, 0.25),
    )
    bare = build_palette_scenes.add("Bare", QUAD, [(0, 1, 2, 3)], [])
    bpy.context.view_layer.update()
    print("difference " + json.dumps({
        "same": lod.level_difference(blue, blue),
        "moved": lod.level_difference(red, blue),
        "bare": lod.level_difference(bare, blue),
    }))


if __name__ == "__main__":
    main()
