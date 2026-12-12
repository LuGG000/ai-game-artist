"""Sculpt brushes that run without a viewport: strokes written down as data, applied to the vertices of a mesh.

Blender's own sculpt operators need a 3D view and a pointer; in a headless Blender (and in most MCP sessions) they
cannot run. The same brushes are written here as functions of position, so an agent can shape a form where it sees
it is wrong: look at a picture, name the place and the brush, run, look again. Corrections are edits of a JSON file.

A strokes file is a list of strokes. Every key of a stroke except `snap`, `invert` and `spacing` is required:

    {"brush": "draw", "points": [[x, y, z], ...], "radius": 0.05, "strength": 0.1, "falloff": "smooth"}

points are world positions; `radius` is in world units. `strength` is the share of the radius a vertex under the
centre of the brush moves per stamp (draw, inflate, crease), or the share of the way it moves towards the target
(smooth, pinch, flatten). `spacing` (share of the radius between two stamps along the stroke) is needed when a
stroke has several points, except for `grab`, which moves the vertices under its first point by the vector from
its first to its last point. `snap` first moves every point onto the surface. `invert` pushes in instead of out.

The module has no look of its own: where and how hard to push is the caller's. docs/sculpt.md describes the brushes.
"""
import json

import bpy
import numpy as np

from gameart.blender import cli

BRUSHES = ("draw", "inflate", "smooth", "grab", "pinch", "crease", "flatten")
FALLOFFS = ("smooth", "linear", "sphere", "constant")
REQUIRED = ("brush", "points", "radius", "strength", "falloff")
OPTIONAL = ("spacing", "snap", "invert")
MOVE_DECIMALS = 6


def falloff_weights(kind, distance, radius):
    """The weight 0..1 of vertices at `distance` from the centre of a brush of `radius`; 0 outside it."""
    t = np.clip(distance / radius, 0.0, 1.0)
    if kind == "smooth":
        return (1.0 - t) ** 2 * (1.0 + 2.0 * t)
    if kind == "linear":
        return 1.0 - t
    if kind == "sphere":
        return np.sqrt(1.0 - t * t)
    if kind == "constant":
        return (distance < radius).astype(float)
    raise ValueError(f"Unknown falloff '{kind}'; the falloffs are {list(FALLOFFS)}")


def read_strokes(path):
    """The strokes of a JSON file, checked; a missing or unknown key is a ValueError that names the stroke."""
    with open(path, encoding="utf-8") as file:
        strokes = json.load(file)
    if not isinstance(strokes, list) or not strokes:
        raise ValueError(f"'{path}' must hold a non-empty list of strokes")
    for number, stroke in enumerate(strokes, start=1):
        name = f"Stroke {number}"
        missing = [key for key in REQUIRED if key not in stroke]
        unknown = [key for key in stroke if key not in REQUIRED + OPTIONAL]
        if missing or unknown:
            raise ValueError(f"{name}: missing {missing}, unknown {unknown}; keys are {list(REQUIRED + OPTIONAL)}")
        if stroke["brush"] not in BRUSHES:
            raise ValueError(f"{name}: unknown brush '{stroke['brush']}'; the brushes are {list(BRUSHES)}")
        if stroke["falloff"] not in FALLOFFS:
            raise ValueError(f"{name}: unknown falloff '{stroke['falloff']}'; the falloffs are {list(FALLOFFS)}")
        if not stroke["radius"] > 0 or not stroke["strength"] > 0:
            raise ValueError(f"{name}: radius and strength must be above 0")
        points = stroke["points"]
        if not points or any(len(point) != 3 for point in points):
            raise ValueError(f"{name}: points must be a list of [x, y, z]")
        if stroke["brush"] == "grab" and len(points) < 2:
            raise ValueError(f"{name}: a grab needs at least two points (where it takes hold, where it pulls to)")
        if len(points) > 1 and stroke["brush"] != "grab" and not stroke.get("spacing", 0) > 0:
            raise ValueError(f"{name}: a stroke with several points needs a spacing above 0")
    return strokes


class Sculpt:
    """The vertices of one mesh object, shaped by strokes; `write` puts them back into the mesh."""

    def __init__(self, obj, mask=None, symmetry_x=False):
        if obj.type != "MESH":
            raise ValueError(f"Object '{obj.name}' is not a mesh")
        self.obj = obj
        self.mesh = obj.data
        count = len(self.mesh.vertices)
        self.co = np.empty(count * 3)
        self.mesh.vertices.foreach_get("co", self.co)
        self.co = self.co.reshape(-1, 3)
        edges = np.empty(len(self.mesh.edges) * 2, dtype=np.int64)
        self.mesh.edges.foreach_get("vertices", edges)
        self.edges = edges.reshape(-1, 2)
        self.mask = np.ones(count) if mask is None else mask
        self.symmetry_x = symmetry_x
        self.to_local = np.array(obj.matrix_world.inverted())
        self.local_scale = float(np.mean(obj.matrix_world.to_scale()))
        self.normals = self._read_normals()

    def _read_normals(self):
        normals = np.empty(len(self.mesh.vertices) * 3)
        self.mesh.vertex_normals.foreach_get("vector", normals)
        return normals.reshape(-1, 3)

    def write(self):
        self.mesh.vertices.foreach_set("co", self.co.ravel())
        self.mesh.update()
        self.normals = self._read_normals()

    def apply(self, stroke):
        """Apply one stroke; returns what it did."""
        before = self.co.copy()
        radius = stroke["radius"] / self.local_scale
        points = np.array([self._local(point, stroke.get("snap", False)) for point in stroke["points"]])
        sign = -1.0 if stroke.get("invert") else 1.0
        stamps = 0
        if stroke["brush"] == "grab":
            vector = self.to_local[:3, :3] @ (np.array(stroke["points"][-1]) - np.array(stroke["points"][0]))
            for centre, move in self._mirrored(points[0], vector):
                self._grab(centre, move, radius, stroke)
            stamps = 1
        else:
            for centre in _resample(points, stroke.get("spacing", 1.0) * radius):
                for place, _ in self._mirrored(centre, None):
                    self._stamp(stroke["brush"], place, radius, stroke, sign)
                stamps += 1
        moved = np.linalg.norm(self.co - before, axis=1)
        self.write()
        return {
            "brush": stroke["brush"], "stamps": stamps, "vertices_moved": int((moved > 0).sum()),
            "max_move": round(float(moved.max()) * self.local_scale, MOVE_DECIMALS),
        }

    def _local(self, point, snap):
        local = (self.to_local @ np.array([*point, 1.0]))[:3]
        if snap:
            found, location, _normal, _face = self.obj.closest_point_on_mesh(local.tolist())
            if found:
                return np.array(location)
        return local

    def _mirrored(self, centre, vector):
        yield centre, vector
        if self.symmetry_x:
            flip = np.array([-1.0, 1.0, 1.0])
            yield centre * flip, None if vector is None else vector * flip

    def _weights(self, centre, radius, stroke):
        distance = np.linalg.norm(self.co - centre, axis=1)
        inside = np.flatnonzero(distance < radius)
        weight = stroke["strength"] * falloff_weights(stroke["falloff"], distance[inside], radius) * self.mask[inside]
        return inside, weight

    def _area_normal(self, inside, weight):
        total = (self.normals[inside] * weight[:, None]).sum(axis=0)
        length = np.linalg.norm(total)
        return total / length if length > 0 else np.array([0.0, 0.0, 1.0])

    def _grab(self, centre, vector, radius, stroke):
        inside, weight = self._weights(centre, radius, {**stroke, "strength": 1.0})
        self.co[inside] += vector * weight[:, None]

    def _stamp(self, brush, centre, radius, stroke, sign):
        inside, weight = self._weights(centre, radius, stroke)
        if not len(inside):
            return
        area = self._area_normal(inside, weight)
        share = np.minimum(weight, 1.0)[:, None]
        position = self.co[inside]
        if brush == "draw":
            self.co[inside] += sign * area * (weight * radius)[:, None]
        elif brush == "inflate":
            self.co[inside] += sign * self.normals[inside] * (weight * radius)[:, None]
        elif brush == "smooth":
            self.co[inside] += (self._neighbour_mean()[inside] - position) * share
        elif brush == "flatten":
            self.co[inside] -= area * ((position - centre) @ area)[:, None] * share
        else:  # pinch and crease pull the vertices towards the stroke along the surface
            pull = centre - position
            normal = self.normals[inside]
            pull -= normal * (pull * normal).sum(axis=1)[:, None]
            self.co[inside] += pull * share
            if brush == "crease":
                self.co[inside] -= sign * area * (weight * radius)[:, None]

    def _neighbour_mean(self):
        total = np.zeros_like(self.co)
        count = np.zeros(len(self.co))
        for one, other in ((0, 1), (1, 0)):
            np.add.at(total, self.edges[:, one], self.co[self.edges[:, other]])
            np.add.at(count, self.edges[:, one], 1.0)
        has = count > 0
        mean = self.co.copy()
        mean[has] = total[has] / count[has, None]
        return mean


def _resample(points, step):
    """Points every `step` along the polyline through `points`, starting with the first."""
    if len(points) == 1:
        return points
    stamps, carried = [points[0]], 0.0
    for start, end in zip(points[:-1], points[1:]):
        length = np.linalg.norm(end - start)
        position = step - carried
        while position <= length:
            stamps.append(start + (end - start) * (position / length))
            position += step
        carried = length - (position - step)
    return np.array(stamps)


def vertex_group_weights(obj, group_name, invert):
    """The weight 0..1 of every vertex in a vertex group; vertices outside the group have 0."""
    group = obj.vertex_groups.get(group_name)
    if group is None:
        raise ValueError(f"'{obj.name}' has no vertex group '{group_name}'")
    weights = np.zeros(len(obj.data.vertices))
    for vertex in obj.data.vertices:
        for membership in vertex.groups:
            if membership.group == group.index:
                weights[vertex.index] = membership.weight
    return 1.0 - weights if invert else weights


def sculpt_object(obj, strokes, symmetry_x=False, mask_group=None, invert_mask=False):
    """Apply the strokes to obj in order; returns one result per stroke."""
    mask = vertex_group_weights(obj, mask_group, invert_mask) if mask_group else None
    sculpt = Sculpt(obj, mask, symmetry_x)
    return [sculpt.apply(stroke) for stroke in strokes]


def add_command(commands):
    """Register `sculpt`."""
    parser = commands.add_parser("sculpt", help="Shape a mesh with brush strokes written in a JSON file")
    parser.add_argument("--object", required=True, help="Name of the mesh object")
    parser.add_argument("--strokes", required=True, type=cli.path_argument, help="JSON file with the strokes")
    parser.add_argument(
        "--symmetry-x", action="store_true", help="Also stamp every stroke mirrored at the local YZ plane"
    )
    parser.add_argument("--mask-group", help="Vertex group: a vertex moves by its weight in it")
    parser.add_argument("--invert-mask", action="store_true", help="With --mask-group: a vertex moves by 1 - weight")
    cli.add_save_argument(parser)
    parser.add_argument("--output", type=cli.output_path, help="JSON file to write; default: one line on stdout")
    parser.set_defaults(run=_run)


def _run(args):
    if args.object not in bpy.data.objects:
        raise ValueError(f"No object named '{args.object}' in the file")
    obj = bpy.data.objects[args.object]
    results = sculpt_object(obj, read_strokes(args.strokes), args.symmetry_x, args.mask_group, args.invert_mask)
    cli.save_if_asked(args)
    cli.write_result({"object": obj.name, "strokes": results}, args.output)
    return 0
