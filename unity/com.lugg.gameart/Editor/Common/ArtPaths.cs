using System.IO;
using Unity.Pipeline.Editor.Authoring;
using UnityEditor;

namespace LuGG.GameArt.Editor
{
    /// <summary>Path handling shared by the art commands.</summary>
    static class ArtPaths
    {
        /// <summary>Confines a caller-supplied asset path to the authoring root through the Pipeline's <see cref="ProjectPaths"/>.</summary>
        internal static string ResolveAssetPath(string path, string argument)
        {
            var resolved = ProjectPaths.Resolve(path, out var error);
            if (resolved == null)
                throw ArtCommandException.InvalidUsage($"--{argument}: {error}");
            return resolved;
        }

        /// <summary>Turns a file system path into an absolute one; relative paths start at the project root.</summary>
        internal static string ToAbsolute(string path)
        {
            return Path.GetFullPath(Path.IsPathRooted(path) ? path : Path.Combine(ProjectPaths.ProjectRoot, path));
        }

        internal static string AssetToAbsolute(string assetPath)
        {
            return Path.GetFullPath(Path.Combine(ProjectPaths.ProjectRoot, assetPath));
        }

        internal static void EnsureAssetFolder(string folder)
        {
            if (AssetDatabase.IsValidFolder(folder))
                return;
            var parent = Path.GetDirectoryName(folder).Replace('\\', '/');
            EnsureAssetFolder(parent);
            AssetDatabase.CreateFolder(parent, Path.GetFileName(folder));
        }
    }
}
