using System.Linq;
using UnityEngine;

namespace LuGG.GameArt.Editor
{
    /// <summary>
    /// Bounds of a set of renderers. The bounds of a skinned mesh renderer are a box that an importer widens until it
    /// holds every animation, so a skinned mesh is baked in the pose it stands in and its vertices are measured.
    /// </summary>
    static class RendererBounds
    {
        /// <summary>World-space bounds that enclose all renderers; empty bounds at the origin when there are none.</summary>
        internal static Bounds World(Renderer[] renderers)
        {
            if (renderers.Length == 0)
                return new Bounds();

            var bounds = World(renderers[0]);
            foreach (var renderer in renderers.Skip(1))
                bounds.Encapsulate(World(renderer));
            return bounds;
        }

        static Bounds World(Renderer renderer)
        {
            var points = SkinnedWorldPoints(renderer);
            if (points == null)
                return renderer.bounds;

            var bounds = new Bounds(points[0], Vector3.zero);
            foreach (var point in points)
                bounds.Encapsulate(point);
            return bounds;
        }

        /// <summary>World positions of the vertices of a skinned mesh in its current pose; null for any other renderer.</summary>
        static Vector3[] SkinnedWorldPoints(Renderer renderer)
        {
            if (!(renderer is SkinnedMeshRenderer skinned) || skinned.sharedMesh == null || skinned.sharedMesh.vertexCount == 0)
                return null;

            var baked = new Mesh();
            try
            {
                skinned.BakeMesh(baked, true);
                var toWorld = skinned.transform.localToWorldMatrix;
                return baked.vertices.Select(vertex => toWorld.MultiplyPoint3x4(vertex)).ToArray();
            }
            finally
            {
                Object.DestroyImmediate(baked);
            }
        }

        /// <summary>Box in the local space of <paramref name="root"/> that encloses all renderers.</summary>
        internal static Bounds InLocalSpace(Transform root, Renderer[] renderers)
        {
            var bounds = new Bounds();
            var first = true;
            foreach (var renderer in renderers)
            {
                var skinned = SkinnedWorldPoints(renderer);
                var toRoot = skinned == null ? root.worldToLocalMatrix * renderer.localToWorldMatrix : root.worldToLocalMatrix;
                foreach (var corner in skinned ?? Corners(renderer.localBounds))
                {
                    var point = toRoot.MultiplyPoint3x4(corner);
                    if (first)
                        bounds = new Bounds(point, Vector3.zero);
                    else
                        bounds.Encapsulate(point);
                    first = false;
                }
            }

            return bounds;
        }

        internal static Vector3[] Corners(Bounds bounds)
        {
            var corners = new Vector3[8];
            for (var i = 0; i < corners.Length; i++)
            {
                corners[i] = bounds.center + Vector3.Scale(bounds.extents, new Vector3(
                    (i & 1) == 0 ? -1 : 1,
                    (i & 2) == 0 ? -1 : 1,
                    (i & 4) == 0 ? -1 : 1));
            }

            return corners;
        }
    }
}
