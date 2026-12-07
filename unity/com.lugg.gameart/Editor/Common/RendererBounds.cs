using System.Linq;
using UnityEngine;

namespace LuGG.GameArt.Editor
{
    /// <summary>Bounds of a set of renderers.</summary>
    static class RendererBounds
    {
        /// <summary>World-space bounds that enclose all renderers; empty bounds at the origin when there are none.</summary>
        internal static Bounds World(Renderer[] renderers)
        {
            if (renderers.Length == 0)
                return new Bounds();

            var bounds = renderers[0].bounds;
            foreach (var renderer in renderers.Skip(1))
                bounds.Encapsulate(renderer.bounds);
            return bounds;
        }

        /// <summary>Box in the local space of <paramref name="root"/> that encloses all renderers.</summary>
        internal static Bounds InLocalSpace(Transform root, Renderer[] renderers)
        {
            var bounds = new Bounds();
            var first = true;
            foreach (var renderer in renderers)
            {
                var toRoot = root.worldToLocalMatrix * renderer.localToWorldMatrix;
                var local = renderer.localBounds;
                foreach (var corner in Corners(local))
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
