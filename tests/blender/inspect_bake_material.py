"""Print the links, images and material slots of a baked object as one JSON line starting with "inspect ".

    blender --background --factory-startup baked.blend --python inspect_bake_material.py -- --object Plane_Const
"""
import argparse
import json
import sys

import bpy


def main(argv):
    parser = argparse.ArgumentParser()
    parser.add_argument("--object", required=True)
    args = parser.parse_args(argv)

    obj = bpy.data.objects[args.object]
    material = obj.material_slots[0].material
    links = [
        [link.from_node.type, link.from_socket.identifier, link.to_node.type, link.to_socket.identifier]
        for link in material.node_tree.links
    ]
    images = {
        node.name: [node.image.filepath, node.image.colorspace_settings.name]
        for node in material.node_tree.nodes
        if node.type == "TEX_IMAGE"
    }
    print("inspect " + json.dumps({
        "slots": [slot.material.name for slot in obj.material_slots],
        "material_indices": sorted({polygon.material_index for polygon in obj.data.polygons}),
        "links": links,
        "images": sorted(images.values()),
        "image_datablocks": sorted(image.name for image in bpy.data.images),
    }))


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
