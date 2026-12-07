using System.Linq;
using System.Text.RegularExpressions;
using UnityEngine;

namespace LuGG.GameArt.Editor
{
    /// <summary>Applies the settings of an import request to an instance of the model before it is saved as a prefab.</summary>
    static class PrefabAuthoring
    {
        /// <summary>Scales the root uniformly so that the largest side of the renderer bounds equals <paramref name="targetSize"/>.</summary>
        internal static float ScaleToTargetSize(GameObject root, float targetSize)
        {
            var size = RendererBounds.World(root.GetComponentsInChildren<Renderer>(true)).size;
            var largest = Mathf.Max(size.x, size.y, size.z);
            if (largest <= 0f)
                throw ArtCommandException.Failed("--target-size: the model has no renderer bounds to scale.");

            var factor = targetSize / largest;
            root.transform.localScale *= factor;
            return factor;
        }

        /// <summary>Adds a LODGroup built from the <c>_LODn</c> children, one transition height per level.</summary>
        internal static void AddLodGroup(GameObject root, LodLevels levels, float[] screenHeights)
        {
            if (levels.Count == 0)
                throw ArtCommandException.InvalidUsage(
                    "--lod-screen-heights: the model has no child objects named with the suffix _LOD0, _LOD1, ...");

            var renderers = levels.RenderersByLevel();
            if (renderers.Count != screenHeights.Length)
                throw ArtCommandException.InvalidUsage(
                    $"--lod-screen-heights: the model has {renderers.Count} LOD levels but {screenHeights.Length} heights were given.");
            for (var i = 1; i < screenHeights.Length; i++)
                if (screenHeights[i] >= screenHeights[i - 1])
                    throw ArtCommandException.InvalidUsage("--lod-screen-heights: the heights must decrease from LOD0 to the last level.");

            if (!root.TryGetComponent<LODGroup>(out var group))
                group = root.AddComponent<LODGroup>();
            group.SetLODs(renderers.Select((levelRenderers, i) => new LOD(screenHeights[i], levelRenderers)).ToArray());
            group.RecalculateBounds();
        }

        /// <summary>
        /// Adds the collider: a box around all renderers on the root, or mesh colliders on every object with a mesh.
        /// With LOD levels, only the <c>_LOD0</c> objects get a mesh collider.
        /// </summary>
        internal static void AddCollider(GameObject root, ColliderKind kind, LodLevels lods)
        {
            switch (kind)
            {
                case ColliderKind.None:
                    return;
                case ColliderKind.Box:
                    AddBoxCollider(root);
                    return;
                default:
                    AddMeshColliders(root, kind == ColliderKind.Convex, lods);
                    return;
            }
        }

        /// <summary>
        /// Turns the child objects whose name matches the glob from rendered meshes into mesh colliders: the collider
        /// uses the object's mesh, its renderer and mesh filter are removed. Returns how many were converted.
        /// </summary>
        internal static int ConvertCollisionObjects(GameObject root, string pattern, bool convex)
        {
            var name = new Regex("^" + Regex.Escape(pattern).Replace(@"\*", ".*").Replace(@"\?", ".") + "$");
            var filters = root.GetComponentsInChildren<MeshFilter>(true)
                .Where(filter => filter.transform != root.transform && filter.sharedMesh != null && name.IsMatch(filter.name))
                .ToList();
            if (filters.Count == 0)
                throw ArtCommandException.InvalidUsage($"--collision-objects: the model has no child object with a mesh named like '{pattern}'.");

            foreach (var filter in filters)
            {
                var collider = filter.gameObject.AddComponent<MeshCollider>();
                collider.sharedMesh = filter.sharedMesh;
                collider.convex = convex;
                if (filter.TryGetComponent<Renderer>(out var renderer))
                    Object.DestroyImmediate(renderer);
                Object.DestroyImmediate(filter);
            }

            return filters.Count;
        }

        internal static void MakeStatic(GameObject root)
        {
            foreach (var transform in root.GetComponentsInChildren<Transform>(true))
                transform.gameObject.isStatic = true;
        }

        static void AddBoxCollider(GameObject root)
        {
            var renderers = root.GetComponentsInChildren<Renderer>(true);
            if (renderers.Length == 0)
                throw ArtCommandException.Failed("--collider box: the model has no renderers to fit a box to.");

            var bounds = RendererBounds.InLocalSpace(root.transform, renderers);
            var collider = root.AddComponent<BoxCollider>();
            collider.center = bounds.center;
            collider.size = bounds.size;
        }

        static void AddMeshColliders(GameObject root, bool convex, LodLevels lods)
        {
            var filters = root.GetComponentsInChildren<MeshFilter>(true)
                .Where(filter => filter.sharedMesh != null && !lods.IsLowerDetail(filter.transform))
                .ToList();
            if (filters.Count == 0)
                throw ArtCommandException.Failed("--collider: the model has no meshes to build a mesh collider from.");

            foreach (var filter in filters)
            {
                var collider = filter.gameObject.AddComponent<MeshCollider>();
                collider.sharedMesh = filter.sharedMesh;
                collider.convex = convex;
            }
        }
    }
}
