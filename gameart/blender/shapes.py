"""Building blocks for hard-surface models: closed shells lofted from rounded outlines, and tubes.

A shell is a stack of rings with the same number of vertices, joined by quads and closed by two caps. Nothing is
cut by a boolean, so a shell has no n-gons and no open edges, and a model joined from several shells that overlap
stays clean. The module chooses no size, no shape and no look: every dimension is an argument.

Runs inside Blender, headless or live:

    builder = shapes.Builder()
    builder.loft((0.3, 0.2, 0.09, 8), [(0.0, 0.03), (0.02, 0.0), (0.4, 0.0)], ["base", "shell"], cap="grid")
    asset = builder.to_object("SM_Box_01", {"base": dark, "shell": white}, sharp_angle_degrees=40)

docs/shapes.md describes the parts and their arguments.
"""
import math
from typing import NamedTuple

import bmesh
import bpy
from mathutils import Matrix, Vector

CAPS = ("fan", "grid")
SAME_POINT = 1e-7  # Metres; outline points closer than this are one point.


class Outline(NamedTuple):
    """A closed, counter-clockwise outline in the XY plane."""

    points: tuple  # (x, y) of every vertex
    corners: tuple  # four indices that split the outline into the sides top, left, bottom, right of a grid cap


def rounded_rect(half_x, half_y, radius, corner_segments):
    """A rectangle with round corners. A radius equal to one half size gives a pill, equal to both a circle."""
    if radius <= 0 or radius > min(half_x, half_y) + SAME_POINT:
        raise ValueError(f"The corner radius {radius} must be above 0 and at most the smaller half size")
    if corner_segments < 2 or corner_segments % 2:
        raise ValueError(f"corner_segments must be an even number of at least 2, not {corner_segments}")
    points, corners = [], []
    for corner, (sign_x, sign_y) in enumerate(((1, 1), (-1, 1), (-1, -1), (1, -1))):
        for step in range(corner_segments + 1):
            angle = math.radians(90.0 * corner + 90.0 * step / corner_segments)
            point = (
                sign_x * (half_x - radius) + radius * math.cos(angle),
                sign_y * (half_y - radius) + radius * math.sin(angle),
            )
            if not points or math.dist(point, points[-1]) > SAME_POINT:
                points.append(point)
            if step == corner_segments // 2:
                corners.append(len(points) - 1)
    if math.dist(points[0], points[-1]) <= SAME_POINT:
        points.pop()
    return Outline(tuple(points), tuple(corners))


def inset(outline_arguments, distance):
    """The arguments of rounded_rect for the same outline moved inwards by a distance (outwards when negative)."""
    half_x, half_y, radius, corner_segments = outline_arguments
    return half_x - distance, half_y - distance, radius - distance, corner_segments


def fillet(z_start, inset_start, radius, segments, outward):
    """Quarter circle of (z, inset) profile points for Builder.loft.

    outward=True rounds a lower edge: the inset shrinks by the radius while z rises by it. outward=False rounds an
    upper edge: the inset grows by the radius while z rises by it.
    """
    points = []
    for step in range(segments + 1):
        angle = math.radians(90.0 * step / segments)
        if outward:
            points.append((z_start + radius * (1 - math.cos(angle)), inset_start - radius * math.sin(angle)))
        else:
            points.append((z_start + radius * math.sin(angle), inset_start + radius * (1 - math.cos(angle))))
    return points


def arch_path(half_span, foot_z, arc_z, arc_radius, arc_segments):
    """(point, tangent) pairs of an arch in the XZ plane for Builder.tube: up, over in two quarter arcs, down."""
    path = [(Vector((-half_span, 0.0, foot_z)), Vector((0.0, 0.0, 1.0)))]
    for side, start in ((-1, 180.0), (1, 90.0)):
        centre = Vector((side * (half_span - arc_radius), 0.0, arc_z))
        for step in range(arc_segments + 1):
            angle = math.radians(start - 90.0 * step / arc_segments)
            path.append((
                centre + arc_radius * Vector((math.cos(angle), 0.0, math.sin(angle))),
                Vector((math.sin(angle), 0.0, -math.cos(angle))),
            ))
    path.append((Vector((half_span, 0.0, foot_z)), Vector((0.0, 0.0, -1.0))))
    return path


class Builder:
    """Collects shells in one mesh; to_object turns them into an object."""

    def __init__(self):
        self.bm = bmesh.new()
        self.materials = []  # names in the order of their slots
        self._seams = []

    def loft(
        self, outline_arguments, profile, materials, *, cap, matrix=None, seam_column=0, cap_seams=(True, True)
    ):
        """A shell whose rings are one rounded_rect outline, inset and lifted along a profile.

        outline_arguments: (half_x, half_y, radius, corner_segments) of rounded_rect at inset 0.
        profile: (z, inset) of every ring, from the first cap to the last.
        materials: one material name per band between two rings; the caps take the first and the last.
        cap: "fan" (fewest triangles, one vertex in the middle with an edge to every ring vertex) or "grid" (quads
            only, more triangles).
        matrix: places the shell; its local Z is the loft direction.
        seam_column: ring vertex whose column of edges becomes the UV seam of the bands.
        cap_seams: whether the rim of the first and of the last cap is a UV seam. Without it a cap stays in one
            UV island with its wall, which suits a narrow part.
        """
        if len(materials) != len(profile) - 1:
            raise ValueError(f"{len(profile)} rings need {len(profile) - 1} materials, not {len(materials)}")
        matrix = Matrix.Identity(4) if matrix is None else matrix
        outlines = [rounded_rect(*inset(outline_arguments, distance)) for _, distance in profile]
        rings = [
            [self.bm.verts.new(matrix @ Vector((x, y, z))) for x, y in outline.points]
            for outline, (z, _) in zip(outlines, profile)
        ]
        if len({len(ring) for ring in rings}) != 1:
            raise ValueError("An inset turns the outline into a pill or a circle on some rings only")
        self._bands(rings, materials, seam_column)
        for end, seam in ((0, cap_seams[0]), (-1, cap_seams[1])):
            self._cap(rings[end], outlines[end].corners, materials[end], cap, seam)

    def tube(self, path, radius, segments, material, *, cap, cap_seams=(True, True)):
        """A round tube swept along (point, tangent) pairs that lie in the XZ plane, as arch_path returns them."""
        if segments < 8 or segments % 4:
            raise ValueError(f"segments must be a multiple of 4 and at least 8, not {segments}")
        rings = []
        for point, tangent in path:
            normal = Vector((-tangent.z, 0.0, tangent.x))
            rings.append([
                self.bm.verts.new(
                    Vector(point)
                    + radius * math.cos(2 * math.pi * step / segments) * normal
                    + radius * math.sin(2 * math.pi * step / segments) * Vector((0.0, 1.0, 0.0))
                )
                for step in range(segments)
            ])
        self._bands(rings, [material] * (len(rings) - 1), segments // 4)
        corners = tuple(segments // 8 + side * segments // 4 for side in range(4))
        for ring, seam in ((rings[0], cap_seams[0]), (rings[-1], cap_seams[1])):
            self._cap(ring, corners, material, cap, seam)

    def to_object(self, name, materials, *, sharp_angle_degrees, collection=None):
        """Finish the mesh: outward normals, smooth faces, edges above the angle marked sharp, UV seams marked.

        materials: material name -> Blender material, for every name the shells used.
        """
        missing = [material for material in self.materials if material not in materials]
        if missing:
            raise ValueError(f"No material was given for {missing}")
        bm = self.bm
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        for first, second in self._seams:
            bm.edges.get((first, second)).seam = True
        for face in bm.faces:
            face.smooth = True
        sharp_angle = math.radians(sharp_angle_degrees)
        for edge in bm.edges:
            if len(edge.link_faces) == 2 and edge.calc_face_angle() > sharp_angle:
                edge.smooth = False
        mesh = bpy.data.meshes.new(name)
        bm.to_mesh(mesh)
        bm.free()
        for material in self.materials:
            mesh.materials.append(materials[material])
        obj = bpy.data.objects.new(name, mesh)
        (collection or bpy.context.scene.collection).objects.link(obj)
        return obj

    @staticmethod
    def _side_length(corners, side, count):
        return (corners[(side + 1) % 4] - corners[side]) % count

    def _slot(self, material):
        if material not in self.materials:
            self.materials.append(material)
        return self.materials.index(material)

    def _bands(self, rings, materials, seam_column):
        count = len(rings[0])
        for lower, upper, material in zip(rings, rings[1:], materials):
            slot = self._slot(material)
            for index in range(count):
                following = (index + 1) % count
                face = self.bm.faces.new((lower[index], lower[following], upper[following], upper[index]))
                face.material_index = slot
            self._seams.append((lower[seam_column], upper[seam_column]))

    def _cap(self, ring, corners, material, cap, seam):
        if cap not in CAPS:
            raise ValueError(f"cap must be one of {list(CAPS)}, not '{cap}'")
        slot = self._slot(material)
        count = len(ring)
        if seam:
            self._seams.extend((ring[index], ring[(index + 1) % count]) for index in range(count))
        if cap == "fan":
            centre = self.bm.verts.new(sum((vert.co for vert in ring), Vector()) / count)
            for index in range(count):
                self.bm.faces.new((centre, ring[index], ring[(index + 1) % count])).material_index = slot
            return
        top, left, bottom, right = (
            [ring[(corners[side] + step) % count] for step in range(self._side_length(corners, side, count) + 1)]
            for side in range(4)
        )
        if len(top) != len(bottom) or len(left) != len(right):
            raise ValueError("A grid cap needs opposite sides with the same number of vertices")
        columns, rows = len(bottom) - 1, len(right) - 1
        top, left = top[::-1], left[::-1]  # now bottom and top run the same way, and so do left and right
        grid = [[None] * (rows + 1) for _ in range(columns + 1)]
        for column in range(columns + 1):
            grid[column][0], grid[column][rows] = bottom[column], top[column]
        for row in range(rows + 1):
            grid[0][row], grid[columns][row] = left[row], right[row]
        for column in range(1, columns):
            for row in range(1, rows):
                u, v = column / columns, row / rows
                point = (
                    (1 - v) * bottom[column].co + v * top[column].co + (1 - u) * left[row].co + u * right[row].co
                    - (1 - u) * (1 - v) * bottom[0].co - u * (1 - v) * bottom[columns].co
                    - (1 - u) * v * top[0].co - u * v * top[columns].co
                )
                grid[column][row] = self.bm.verts.new(point)
        for column in range(columns):
            for row in range(rows):
                face = self.bm.faces.new(
                    (grid[column][row], grid[column + 1][row], grid[column + 1][row + 1], grid[column][row + 1])
                )
                face.material_index = slot
