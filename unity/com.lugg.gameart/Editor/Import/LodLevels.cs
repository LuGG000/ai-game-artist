using System.Collections.Generic;
using System.Linq;
using System.Text.RegularExpressions;
using UnityEngine;

namespace LuGG.GameArt.Editor
{
    /// <summary>
    /// The LOD levels of a model. A level is every child object whose name ends in <c>_LOD0</c>, <c>_LOD1</c>, ...;
    /// this suffix is the one naming convention of <c>art import</c>.
    /// </summary>
    sealed class LodLevels
    {
        static readonly Regex LevelSuffix = new Regex(@"_LOD(\d+)$");

        readonly SortedDictionary<int, List<Transform>> levels = new SortedDictionary<int, List<Transform>>();

        internal int Count => levels.Count;

        internal static LodLevels Find(GameObject root)
        {
            var found = new LodLevels();
            found.Collect(root.transform);
            return found;
        }

        /// <summary>The renderers of each level, ordered by level; the levels must be numbered 0, 1, 2, ... without gaps.</summary>
        internal List<Renderer[]> RenderersByLevel()
        {
            var indices = levels.Keys.ToList();
            if (indices.Where((index, position) => index != position).Any())
                throw ArtCommandException.InvalidUsage(
                    $"LOD objects must be numbered _LOD0, _LOD1, ... without gaps; found {string.Join(", ", indices.Select(index => "_LOD" + index))}.");

            return levels.Values
                .Select(transforms => transforms.SelectMany(transform => transform.GetComponentsInChildren<Renderer>(true)).ToArray())
                .ToList();
        }

        /// <summary>True for objects below a level other than <c>_LOD0</c>.</summary>
        internal bool IsLowerDetail(Transform transform)
        {
            return levels.Where(level => level.Key > 0)
                .Any(level => level.Value.Any(root => transform == root || transform.IsChildOf(root)));
        }

        void Collect(Transform parent)
        {
            foreach (Transform child in parent)
            {
                var match = LevelSuffix.Match(child.name);
                if (!match.Success)
                {
                    Collect(child);
                    continue;
                }

                var index = int.Parse(match.Groups[1].Value);
                if (!levels.TryGetValue(index, out var transforms))
                    levels[index] = transforms = new List<Transform>();
                transforms.Add(child);
            }
        }
    }
}
