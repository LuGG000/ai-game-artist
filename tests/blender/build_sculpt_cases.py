"""Apply brush strokes to a sphere of radius 1 and record what moved.

    blender --background --factory-startup --python build_sculpt_cases.py -- --output facts.json

Every case starts from a fresh sphere (64 x 32 segments) at the origin; strokes touch the point (0, -1, 0) on its
front unless a case says otherwise. The facts are the radial change of the vertices near that point.
"""
import argparse
import json
import sys
from pathlib import Path

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from gameart.blender import sculpt  # noqa: E402

FRONT = [0.0, -1.0, 0.0]
BASE = {"radius": 0.3, "strength": 0.1, "falloff": "smooth"}


def new_sphere(scale=1.0):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.mesh.primitive_uv_sphere_add(radius=1.0, segments=64, ring_count=32)
    obj = bpy.context.object
    obj.scale = (scale, scale, scale)
    bpy.context.view_layer.update()
    return obj


def points(obj):
    co = np.empty(len(obj.data.vertices) * 3)
    obj.data.vertices.foreach_get("co", co)
    return co.reshape(-1, 3)


def run(strokes, scale=1.0, **options):
    obj = new_sphere(scale)
    before = points(obj)
    results = sculpt.sculpt_object(obj, strokes, **options)
    after = points(obj)
    return obj, before, after, results


def radial(before, after):
    return np.linalg.norm(after, axis=1) - np.linalg.norm(before, axis=1)


def near(before, centre, radius):
    return np.linalg.norm(before - np.array(centre), axis=1) < radius


def error(strokes):
    path = Path(sys.argv[-1]).with_name("strokes.json")
    path.write_text(json.dumps(strokes), encoding="utf-8")
    try:
        sculpt.read_strokes(path)
    except ValueError as problem:
        return str(problem)
    return None


def main(output):
    facts = {}

    _, before, after, results = run([{"brush": "draw", "points": [FRONT], **BASE}])
    change = radial(before, after)
    centre = int(np.argmin(np.linalg.norm(before - np.array(FRONT), axis=1)))
    facts["draw_centre"] = float(change[centre])
    facts["draw_far_moved"] = bool(np.abs(change[~near(before, FRONT, 0.3)]).max() > 1e-9)
    facts["draw_result"] = results[0]

    _, before, after, _ = run([{"brush": "draw", "points": [FRONT], "invert": True, **BASE}])
    facts["draw_inverted_centre"] = float(radial(before, after)[centre])

    constant = {**BASE, "falloff": "constant"}
    _, before, after, _ = run([{"brush": "draw", "points": [FRONT], **constant}])
    inside = near(before, FRONT, 0.29)
    facts["constant_inside"] = [float(radial(before, after)[inside].min()), float(radial(before, after)[inside].max())]

    _, before, after, _ = run([{"brush": "draw", "points": [[0.0, -2.0, 0.0]], **BASE}], scale=2.0)
    facts["scaled_centre_world"] = float(radial(before, after)[centre]) * 2.0  # the sphere is twice as large

    _, before, after, _ = run([{"brush": "draw", "points": [FRONT], **BASE}], symmetry_x=True)
    off = [0.5, -0.866, 0.0]
    _, before, after, _ = run([{"brush": "draw", "points": [off], **BASE}], symmetry_x=True)
    left, right = near(before, off, 0.3), near(before, [-0.5, -0.866, 0.0], 0.3)
    facts["mirror_both_sides"] = [float(radial(before, after)[left].max()), float(radial(before, after)[right].max())]

    _, before, after, _ = run([{"brush": "inflate", "points": [FRONT], **BASE}])
    facts["inflate_centre"] = float(radial(before, after)[centre])

    obj = new_sphere()
    bump = [{"brush": "draw", "points": [FRONT], "radius": 0.3, "strength": 0.3, "falloff": "smooth"}]
    sculpt.sculpt_object(obj, bump)
    bumped = points(obj)
    wide = {"radius": 0.5, "strength": 0.8, "falloff": "smooth"}
    sculpt.sculpt_object(obj, [{"brush": "smooth", "points": [FRONT], **wide}])
    smoothed = points(obj)
    area = near(bumped, FRONT, 0.4)
    facts["smooth_lowers_bump"] = [float(bumped[:, 1][area].min()), float(smoothed[:, 1][area].min())]

    _, before, after, _ = run([{"brush": "grab", "points": [FRONT, [0.0, -1.5, 0.0]], **BASE, "strength": 1.0}])
    facts["grab_centre_y"] = float(after[centre, 1] - before[centre, 1])

    flat = {"radius": 0.5, "strength": 1.0, "falloff": "constant"}
    _, before, after, _ = run([{"brush": "flatten", "points": [FRONT], **flat}])
    patch = near(before, FRONT, 0.45)
    facts["flatten_y_spread"] = [float(np.ptp(before[:, 1][patch])), float(np.ptp(after[:, 1][patch]))]

    pinch = {"radius": 0.5, "strength": 0.5, "falloff": "linear"}
    _, before, after, _ = run([{"brush": "pinch", "points": [FRONT], **pinch}])
    ring = near(before, FRONT, 0.45) & ~near(before, FRONT, 0.2)
    facts["pinch_ring_closer"] = float(np.linalg.norm(before[ring] - FRONT, axis=1).mean()
                                       - np.linalg.norm(after[ring] - FRONT, axis=1).mean())

    line = [[-0.3, -1.0, 0.0], [0.3, -1.0, 0.0]]
    _, before, after, results = run([{"brush": "draw", "points": line, "spacing": 0.25, **BASE}])
    facts["line_stamps"] = results[0]["stamps"]

    obj = new_sphere()
    group = obj.vertex_groups.new(name="Right")
    group.add([v.index for v in obj.data.vertices if v.co.x > 0], 1.0, "REPLACE")
    before = points(obj)
    sculpt.sculpt_object(obj, [{"brush": "draw", "points": [FRONT], **BASE}], mask_group="Right")
    after = points(obj)
    change = radial(before, after)
    facts["mask_left_moved"] = bool(np.abs(change[before[:, 0] <= 0]).max() > 1e-9)
    facts["mask_right_moved"] = bool(np.abs(change[before[:, 0] > 0]).max() > 1e-9)

    obj = new_sphere()
    obj.location = (0.0, 0.0, 0.0)
    before = points(obj)
    sculpt.sculpt_object(obj, [{"brush": "draw", "points": [[0.0, -1.3, 0.0]], "snap": True, **BASE}])
    facts["snap_moved"] = bool(np.abs(points(obj) - before).max() > 0)

    facts["errors"] = {
        "missing_key": error([{"brush": "draw", "points": [FRONT], "radius": 0.3}]),
        "unknown_brush": error([{"brush": "carve", "points": [FRONT], **BASE}]),
        "unknown_falloff": error([{"brush": "draw", "points": [FRONT], **{**BASE, "falloff": "bell"}}]),
        "no_spacing": error([{"brush": "draw", "points": [FRONT, [0.1, -1.0, 0.0]], **BASE}]),
        "grab_one_point": error([{"brush": "grab", "points": [FRONT], **BASE}]),
        "unknown_key": error([{"brush": "draw", "points": [FRONT], "colour": 1, **BASE}]),
    }
    Path(output).write_text(json.dumps(facts), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True)
    main(parser.parse_args(sys.argv[sys.argv.index("--") + 1:]).output)
