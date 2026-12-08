"""Build the scene of the paint tests and record what the building blocks did.

    blender --background --factory-startup --python build_paint_scene.py -- --output paint.blend --facts facts.json

Ball       a UV sphere with 32 x 16 faces and the UVs of the primitive, radius 0.5
Ball_high  its dense copy: pushed out by 0.01 everywhere, red above the equator and blue below
"""
import argparse
import json
import sys
from pathlib import Path

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from gameart.blender import paint  # noqa: E402

RED, BLUE = (255, 0, 0), (0, 0, 255)


def halves(points, normals):
    colours = np.where(points[:, 2:3] > 0, np.array(RED), np.array(BLUE))
    return np.full(len(points), 0.01), colours


def errors():
    def message(action):
        try:
            action()
        except ValueError as error:
            return str(error)
        return None

    high = bpy.data.objects["Ball_high"]
    return {
        "displacement_shape": message(lambda: paint.shape_and_colour(high, lambda p, n: (np.zeros(3), None))),
        "colour_shape": message(lambda: paint.shape_and_colour(high, lambda p, n: (None, np.zeros((len(p), 4))))),
        "not_a_mesh": message(lambda: paint.dense_copy(bpy.data.objects["Empty"], 1, "Nothing")),
    }


def main(argv):
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True)
    parser.add_argument("--facts", required=True)
    args = parser.parse_args(argv)
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj)

    bpy.ops.mesh.primitive_uv_sphere_add(segments=32, ring_count=16, radius=0.5)
    low = bpy.context.active_object
    low.name = "Ball"
    bpy.context.scene.collection.objects.link(bpy.data.objects.new("Empty", None))

    high = paint.dense_copy(low, 2, "Ball_high")
    radius_before = float(np.linalg.norm(np.array([vertex.co for vertex in high.data.vertices]), axis=1).mean())
    paint.shape_and_colour(high, halves)
    high.data.materials.append(paint.attribute_material("M_Ball_high", roughness=1.0))
    radius_after = float(np.linalg.norm(np.array([vertex.co for vertex in high.data.vertices]), axis=1).mean())

    points = np.random.default_rng(1).random((2000, 3)) * 4.0
    noise = paint.value_noise(points, 0.5, seed=3)
    fractal = paint.fractal_noise(points, 0.5, 4, seed=3)
    near = paint.value_noise(points + 1e-4, 0.5, seed=3)
    facts = {
        "low_vertices": len(low.data.vertices),
        "high_vertices": len(high.data.vertices),
        "low_unchanged": len(low.modifiers) == 0 and len(low.data.color_attributes) == 0,
        "push": radius_after - radius_before,
        "attribute": high.data.color_attributes.active_color.name,
        "noise_range": [float(noise.min()), float(noise.max())],
        "noise_spread": float(noise.std()),
        "noise_smooth": float(np.abs(near - noise).max()),
        "noise_repeats": bool(np.array_equal(noise, paint.value_noise(points, 0.5, seed=3))),
        "noise_seeds_differ": bool(np.abs(noise - paint.value_noise(points, 0.5, seed=4)).mean() > 0.1),
        "fractal_range": [float(fractal.min()), float(fractal.max())],
        "mix": paint.mix(RED, BLUE, np.array([0.0, 0.5, 2.0])).tolist(),
        "errors": errors(),
    }
    Path(args.facts).write_text(json.dumps(facts), encoding="utf-8")
    bpy.ops.wm.save_as_mainfile(filepath=str(Path(args.output).resolve()))


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--") + 1:])
