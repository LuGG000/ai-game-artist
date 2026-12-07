"""Run setup_references on a scene and print what it left behind as one JSON line.

    blender --background --factory-startup scene.blend --python check_references.py -- --image-dir images

Needs the images of make_reference_images.py. The first call places three views, the second one view, so that
the output shows whether a repeated call replaces the earlier references.
"""
import argparse
import json
import sys
from pathlib import Path

import bpy
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from gameart.blender import reference  # noqa: E402


def empties():
    """Per empty: its image, display size, location, and the directions of the image's normal, right and up."""
    found = {}
    bpy.context.view_layer.update()
    for empty in bpy.data.collections[reference.COLLECTION_NAME].objects:
        axes = empty.matrix_world.to_3x3()
        found[empty.name] = {
            "type": empty.empty_display_type,
            "image": empty.data.name,
            "display_size": empty.empty_display_size,
            "location": list(empty.matrix_world.translation),
            "right": [round(value, 6) for value in axes @ Vector((1, 0, 0))],
            "up": [round(value, 6) for value in axes @ Vector((0, 1, 0))],
            "normal": [round(value, 6) for value in axes @ Vector((0, 0, 1))],
        }
    return found


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image-dir", required=True, type=Path)
    args = parser.parse_args(argv)
    flat = args.image_dir / "cube_flat.png"

    cube = bpy.data.objects["Cube_Clean"]
    cube.select_set(True)
    bpy.context.view_layer.objects.active = bpy.data.objects["Cube_Marked"]
    before = {"selected": [o.name for o in bpy.context.view_layer.objects if o.select_get()],
              "active": bpy.context.view_layer.objects.active.name}

    first = reference.setup_references(dict.fromkeys(("front", "back", "left", "right", "top"), flat), obj=cube)
    placed = empties()
    second = reference.setup_references({"front": args.image_dir / "square_alpha.png"}, height=2.0)
    collection = bpy.data.collections[reference.COLLECTION_NAME]
    errors = {}
    for name, call in {
        "no_height": lambda: reference.setup_references({"front": flat}),
        "bad_view": lambda: reference.setup_references({"three_quarter": flat}, height=1.0),
        "missing_file": lambda: reference.setup_references({"front": args.image_dir / "missing.png"}, height=1.0),
    }.items():
        try:
            call()
        except ValueError as error:
            errors[name] = str(error)

    print("state " + json.dumps({
        "first": first,
        "placed": placed,
        "second": second,
        "after_second": empties(),
        "hide_render": collection.hide_render,
        "linked_to_scene": collection.name in bpy.context.scene.collection.children,
        "reference_images": sorted(name for name in bpy.data.images.keys() if name.startswith(reference.IMAGE_PREFIX)),
        "collections": [c.name for c in bpy.data.collections],
        "errors": errors,
        "before": before,
        "after": {"selected": [o.name for o in bpy.context.view_layer.objects if o.select_get()],
                  "active": bpy.context.view_layer.objects.active.name},
    }), flush=True)


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
