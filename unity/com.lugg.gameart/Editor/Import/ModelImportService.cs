using System;
using System.IO;
using UnityEditor;
using UnityEngine;

namespace LuGG.GameArt.Editor
{
    /// <summary>
    /// Copies a model file into the project, imports it and optionally saves a prefab variant of it with the
    /// requested settings. Running it again with the same arguments overwrites the files it wrote.
    /// </summary>
    static class ModelImportService
    {
        const string PrefabExtension = ".prefab";

        internal static ModelImportResult Import(ModelImportRequest request)
        {
            if (!File.Exists(request.Source))
                throw ArtCommandException.NotFound($"Source file '{request.Source}' does not exist.");

            var modelPath = ArtPaths.ResolveAssetPath(request.Destination, "destination");
            if (!string.Equals(Path.GetExtension(modelPath), Path.GetExtension(request.Source), StringComparison.OrdinalIgnoreCase))
                throw ArtCommandException.InvalidUsage($"--destination must keep the extension of the source file ({Path.GetExtension(request.Source)}).");

            var prefabPath = ResolvePrefabPath(request);
            if (request.TargetSize <= 0f)
                throw ArtCommandException.InvalidUsage("--target-size must be greater than zero.");
            if ((request.AnimatorController == null) != (request.AnimatorDefault == null))
                throw ArtCommandException.InvalidUsage(
                    "--animator-controller and --animator-default are given together: a controller needs the clip it starts in.");
            var controllerPath = request.AnimatorController == null ? null : AnimationClips.ResolveControllerPath(request.AnimatorController);

            var model = ImportModel(request.Source, modelPath);
            var result = new ModelImportResult
            {
                ModelPath = modelPath,
                Collider = request.Collider.ToString().ToLowerInvariant(),
                LodLevels = request.LodScreenHeights?.Length ?? 0,
                IsStatic = request.MakeStatic,
            };

            if (prefabPath != null)
            {
                SavePrefab(model, modelPath, prefabPath, controllerPath, request, result);
                result.PrefabPath = prefabPath;
            }

            result.Measurement = ModelMeasurer.Measure(ModelSource.Resolve(prefabPath ?? modelPath));
            return result;
        }

        static string ResolvePrefabPath(ModelImportRequest request)
        {
            if (request.PrefabPath == null)
            {
                if (request.ConfiguresPrefab)
                    throw ArtCommandException.InvalidUsage(
                        "--target-size, --collider, --lod-screen-heights, --static, --collision-objects and --animator-controller configure the prefab; pass --prefab.");
                return null;
            }

            var prefabPath = ArtPaths.ResolveAssetPath(request.PrefabPath, "prefab");
            if (!prefabPath.EndsWith(PrefabExtension, StringComparison.OrdinalIgnoreCase))
                throw ArtCommandException.InvalidUsage($"--prefab must end with {PrefabExtension}.");
            return prefabPath;
        }

        static GameObject ImportModel(string source, string modelPath)
        {
            ArtPaths.EnsureAssetFolder(Path.GetDirectoryName(modelPath).Replace('\\', '/'));
            var destination = ArtPaths.AssetToAbsolute(modelPath);
            if (!string.Equals(Path.GetFullPath(source), destination, StringComparison.OrdinalIgnoreCase))
                File.Copy(source, destination, true);
            AssetDatabase.ImportAsset(modelPath, ImportAssetOptions.ForceUpdate);

            var model = AssetDatabase.LoadAssetAtPath<GameObject>(modelPath);
            if (model == null)
                throw ArtCommandException.Failed($"Unity imported no GameObject from '{modelPath}'; check the Console for importer errors.");
            return model;
        }

        /// <summary>Saves an instance of the model with the requested settings as a prefab variant and records what was applied.</summary>
        static void SavePrefab(GameObject model, string modelPath, string prefabPath, string controllerPath,
            ModelImportRequest request, ModelImportResult result)
        {
            ArtPaths.EnsureAssetFolder(Path.GetDirectoryName(prefabPath).Replace('\\', '/'));
            using (var preview = new PreviewSceneScope())
            {
                var instance = (GameObject)PrefabUtility.InstantiatePrefab(model, preview.Scene);
                if (request.CollisionObjects != null)
                    result.CollisionObjects = PrefabAuthoring.ConvertCollisionObjects(instance, request.CollisionObjects, request.CollisionConvex);
                if (request.TargetSize.HasValue)
                    result.ScaleFactor = PrefabAuthoring.ScaleToTargetSize(instance, request.TargetSize.Value);

                var lods = LodLevels.Find(instance);
                if (request.LodScreenHeights != null)
                    PrefabAuthoring.AddLodGroup(instance, lods, request.LodScreenHeights);
                PrefabAuthoring.AddCollider(instance, request.Collider, lods);
                if (request.MakeStatic)
                    PrefabAuthoring.MakeStatic(instance);
                if (controllerPath != null)
                {
                    var controller = AnimationClips.Wire(instance, AnimationClips.OfModel(modelPath), controllerPath, request.AnimatorDefault);
                    result.AnimatorController = controllerPath;
                    result.AnimationClips = System.Linq.Enumerable.ToArray(System.Linq.Enumerable.Select(controller.animationClips, clip => clip.name));
                }

                PrefabUtility.SaveAsPrefabAsset(instance, prefabPath, out var success);
                if (!success)
                    throw ArtCommandException.Failed($"Unity could not save the prefab '{prefabPath}'.");
            }

            AssetDatabase.SaveAssets();
        }
    }
}
