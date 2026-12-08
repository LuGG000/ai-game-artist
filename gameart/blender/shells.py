"""Count the shells of a mesh and where surfaces cut through each other.

A shell is a piece of the surface that is connected through its triangles; vertices at the same place count as
one, so a part split along its hard edges is still one shell. Two kinds of intersection are told apart, because
they mean different things:

- between two shells: a part stuck into another one. Many games build that way on purpose, others want the parts
  welded or apart, so the count is only reported and the game's profile judges it.
- inside one shell: a surface folded through itself, which is a modelling defect in every style.

Runs inside Blender; the arrays may hold several mesh objects in one space.
"""
import numpy as np
from mathutils.bvhtree import BVHTree

WELD_DISTANCE = 1e-6  # Vertices closer than this, in the units of the points, are one vertex.


def measure_shells(points, triangles):
    """{"shells", "shell_intersections", "self_intersections"} of (V, 3) points and (T, 3) vertex indices.

    shells: connected pieces of the surface.
    shell_intersections: pairs of shells whose surfaces cut each other.
    self_intersections: pairs of triangles of one shell that cut each other and share no vertex. Triangles that
    share a vertex are never compared, so a fold between neighbours is not found.
    """
    welded = np.unique(np.round(points / WELD_DISTANCE), axis=0, return_inverse=True)[1].ravel()[triangles]
    shell_of_triangle = _labels(welded)
    tree = BVHTree.FromPolygons(points.tolist(), triangles.tolist())
    pairs = np.array(tree.overlap(tree), np.int64).reshape(-1, 2)
    pairs = pairs[pairs[:, 0] < pairs[:, 1]]
    first, second = welded[pairs[:, 0]], welded[pairs[:, 1]]
    pairs = pairs[~(first[:, :, None] == second[:, None, :]).any(axis=(1, 2))]
    shells = shell_of_triangle[pairs]
    apart = shells[:, 0] != shells[:, 1]
    return {
        "shells": int(shell_of_triangle.max()) + 1 if len(triangles) else 0,
        "shell_intersections": len(np.unique(np.sort(shells[apart], axis=1), axis=0)),
        "self_intersections": int((~apart).sum()),
    }


def _labels(triangles):
    """The shell of every triangle, numbered from 0: triangles that share a vertex are in one shell."""
    label = np.arange(int(triangles.max()) + 1 if triangles.size else 0)
    while True:  # every vertex takes the smallest label of its triangle until nothing changes
        lowest = label[triangles].min(axis=1)
        smaller = label.copy()
        for corner in range(3):
            np.minimum.at(smaller, triangles[:, corner], lowest)
        smaller = smaller[smaller]  # also follow the label's own label, which shortens the chains
        if (smaller == label).all():
            break
        label = smaller
    return np.unique(label[triangles[:, 0]], return_inverse=True)[1].ravel() if triangles.size else label
