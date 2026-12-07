using System.Collections.Generic;
using System.IO;
using UnityEditor;
using UnityEngine;
using UnityEngine.SceneManagement;
using Object = UnityEngine.Object;

namespace LuGG.GameArt.Editor
{
    /// <summary>
    /// The model a command works on: a prefab, GLB or FBX asset under the project, or a GameObject of an open scene.
    /// It never hands out the original; <see cref="Instantiate"/> makes a copy in a scene the caller owns.
    /// </summary>
    sealed class ModelSource
    {
        const string NoImporter = "none";

        readonly GameObject original;

        /// <summary>The file name without extension for assets, the object name for scene objects.</summary>
        internal string Name { get; }

        /// <summary>Type name of the importer of the asset, or "none" when the object has no source asset.</summary>
        internal string Importer { get; }

        ModelSource(GameObject original, string name, string importer)
        {
            this.original = original;
            Name = name;
            Importer = importer;
        }

        /// <summary>Resolves an asset path (starting with Assets/ or Packages/) or the name or hierarchy path of a scene object.</summary>
        internal static ModelSource Resolve(string target)
        {
            if (string.IsNullOrWhiteSpace(target))
                throw ArtCommandException.InvalidUsage("--asset is required.");

            var normalized = target.Trim().Replace('\\', '/');
            var isAssetPath = normalized.StartsWith("Assets/") || normalized.StartsWith("Packages/");
            return isAssetPath ? FromAsset(normalized) : FromScene(normalized);
        }

        internal static ModelSource FromSceneObject(GameObject sceneObject)
        {
            var assetPath = PrefabUtility.GetPrefabAssetPathOfNearestInstanceRoot(sceneObject);
            return new ModelSource(sceneObject, sceneObject.name, ImporterName(assetPath));
        }

        /// <summary>Instantiates a copy at the origin with identity rotation; the scale stays as authored.</summary>
        internal GameObject Instantiate(Scene scene)
        {
            GameObject instance;
            if (EditorUtility.IsPersistent(original))
            {
                instance = (GameObject)PrefabUtility.InstantiatePrefab(original, scene);
            }
            else
            {
                instance = Object.Instantiate(original);
                instance.name = original.name;
                SceneManager.MoveGameObjectToScene(instance, scene);
                instance.SetActive(true);
                instance.transform.localScale = original.transform.lossyScale;
            }

            instance.transform.SetPositionAndRotation(Vector3.zero, Quaternion.identity);
            return instance;
        }

        static ModelSource FromAsset(string assetPath)
        {
            var asset = AssetDatabase.LoadAssetAtPath<GameObject>(assetPath);
            if (asset == null)
                throw ArtCommandException.NotFound($"No model asset (prefab, GLB or FBX) at '{assetPath}'.");
            return new ModelSource(asset, Path.GetFileNameWithoutExtension(assetPath), ImporterName(assetPath));
        }

        static ModelSource FromScene(string nameOrPath)
        {
            var wanted = nameOrPath.TrimStart('/');
            var matches = new List<GameObject>();
            for (var i = 0; i < SceneManager.sceneCount; i++)
            {
                var scene = SceneManager.GetSceneAt(i);
                if (!scene.isLoaded)
                    continue;
                foreach (var root in scene.GetRootGameObjects())
                    foreach (var transform in root.GetComponentsInChildren<Transform>(true))
                        if (transform.name == wanted || HierarchyPath(transform) == wanted)
                            matches.Add(transform.gameObject);
            }

            if (matches.Count == 0)
                throw ArtCommandException.NotFound($"No asset or scene GameObject named '{nameOrPath}'. Asset paths start with Assets/.");
            if (matches.Count > 1)
                throw ArtCommandException.InvalidUsage($"{matches.Count} scene GameObjects match '{nameOrPath}'; pass the hierarchy path, e.g. Parent/Child.");
            return FromSceneObject(matches[0]);
        }

        static string HierarchyPath(Transform transform)
        {
            var path = transform.name;
            for (var parent = transform.parent; parent != null; parent = parent.parent)
                path = parent.name + "/" + path;
            return path;
        }

        static string ImporterName(string assetPath)
        {
            if (string.IsNullOrEmpty(assetPath))
                return NoImporter;
            var importer = AssetImporter.GetAtPath(assetPath);
            return importer != null ? importer.GetType().Name : NoImporter;
        }
    }
}
