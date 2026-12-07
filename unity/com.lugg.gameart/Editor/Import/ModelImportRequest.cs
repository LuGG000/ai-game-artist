namespace LuGG.GameArt.Editor
{
    /// <summary>
    /// What <c>art import</c> was asked to do. Every field comes from a command argument; the defaults leave the
    /// model untouched: no scaling, no collider, no LOD group, not static.
    /// </summary>
    sealed class ModelImportRequest
    {
        internal string Source { get; set; }

        internal string Destination { get; set; }

        /// <summary>Asset path of the prefab to create; null imports the model only.</summary>
        internal string PrefabPath { get; set; }

        internal float? TargetSize { get; set; }

        internal ColliderKind Collider { get; set; } = ColliderKind.None;

        /// <summary>Screen-relative transition height of each LOD level; null adds no LOD group.</summary>
        internal float[] LodScreenHeights { get; set; }

        internal bool MakeStatic { get; set; }

        /// <summary>Glob on the names of the child objects that are collision meshes; null converts none.</summary>
        internal string CollisionObjects { get; set; }

        internal bool CollisionConvex { get; set; }

        internal bool ConfiguresPrefab =>
            TargetSize.HasValue || Collider != ColliderKind.None || LodScreenHeights != null || MakeStatic || CollisionObjects != null;
    }
}
