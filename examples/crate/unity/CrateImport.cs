using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;

/// <summary>
/// Imports the test crate GLB, places it in the open scene and reports hard numbers.
/// Run with: unity command script run --file CrateImport.cs --entry CrateImport.Import --args "[...]"
/// </summary>
public static class CrateImport
{
    const float ScaleTolerance = 0.01f;

    public class TextureReport
    {
        public string property;
        public string name;
        public int width;
        public int height;
    }

    public class MaterialReport
    {
        public string name;
        public string shader;
        public List<TextureReport> textures = new List<TextureReport>();
    }

    public class Report
    {
        public string assetPath;
        public string importer;
        public int triangles;
        public int vertices;
        public int meshes;
        public float[] importedBoundsSize;
        public float scaleApplied;
        public float[] boundsSize;
        public float[] boundsCenter;
        public float pivotToLowestPoint;
        public List<MaterialReport> materials = new List<MaterialReport>();
    }

    public static Report Import(string sourceGlb, string assetPath, float targetSize)
    {
        string destination = Path.Combine(Directory.GetParent(Application.dataPath).FullName, assetPath);
        Directory.CreateDirectory(Path.GetDirectoryName(destination));
        File.Copy(sourceGlb, destination, true);
        AssetDatabase.ImportAsset(assetPath, ImportAssetOptions.ForceUpdate);

        var prefab = AssetDatabase.LoadAssetAtPath<GameObject>(assetPath);
        if (prefab == null)
            throw new InvalidOperationException($"No GameObject was imported at '{assetPath}'.");

        var previous = GameObject.Find(prefab.name);
        if (previous != null)
            UnityEngine.Object.DestroyImmediate(previous);
        var instance = (GameObject)PrefabUtility.InstantiatePrefab(prefab);

        var report = new Report
        {
            assetPath = assetPath,
            importer = AssetImporter.GetAtPath(assetPath).GetType().FullName,
        };
        foreach (var filter in instance.GetComponentsInChildren<MeshFilter>())
        {
            var mesh = filter.sharedMesh;
            report.meshes++;
            report.vertices += mesh.vertexCount;
            for (int subMesh = 0; subMesh < mesh.subMeshCount; subMesh++)
                report.triangles += (int)mesh.GetIndexCount(subMesh) / 3;
        }

        var renderers = instance.GetComponentsInChildren<Renderer>();
        var importedSize = CombinedBounds(renderers).size;
        report.importedBoundsSize = ToArray(importedSize);
        float largest = Mathf.Max(importedSize.x, importedSize.y, importedSize.z);
        report.scaleApplied = 1f;
        if (Mathf.Abs(largest - targetSize) > targetSize * ScaleTolerance)
        {
            report.scaleApplied = targetSize / largest;
            instance.transform.localScale *= report.scaleApplied;
        }

        var bounds = CombinedBounds(renderers);
        report.boundsSize = ToArray(bounds.size);
        report.boundsCenter = ToArray(bounds.center);
        report.pivotToLowestPoint = bounds.min.y - instance.transform.position.y;

        foreach (var material in renderers.SelectMany(r => r.sharedMaterials).Distinct())
            report.materials.Add(DescribeMaterial(material));

        EditorSceneManager.MarkSceneDirty(instance.scene);
        EditorSceneManager.SaveOpenScenes();
        return report;
    }

    /// <summary>Points the Main Camera and the Scene view at the object from a fixed position.</summary>
    public static string Frame(string objectName, float x, float y, float z, float verticalFieldOfView)
    {
        var target = GameObject.Find(objectName);
        if (target == null)
            throw new InvalidOperationException($"No GameObject named '{objectName}' in the open scene.");

        var bounds = CombinedBounds(target.GetComponentsInChildren<Renderer>());
        var position = new Vector3(x, y, z);
        var rotation = Quaternion.LookRotation(bounds.center - position);

        var camera = Camera.main;
        camera.transform.SetPositionAndRotation(position, rotation);
        camera.fieldOfView = verticalFieldOfView;

        var sceneView = SceneView.lastActiveSceneView;
        if (sceneView != null)
        {
            sceneView.LookAt(bounds.center, rotation, bounds.extents.magnitude);
            sceneView.Repaint();
        }

        EditorSceneManager.MarkSceneDirty(target.scene);
        EditorSceneManager.SaveOpenScenes();
        return $"framed {objectName} from {position}";
    }

    static float[] ToArray(Vector3 vector)
    {
        return new[] { vector.x, vector.y, vector.z };
    }

    static Bounds CombinedBounds(Renderer[] renderers)
    {
        var bounds = renderers[0].bounds;
        foreach (var renderer in renderers.Skip(1))
            bounds.Encapsulate(renderer.bounds);
        return bounds;
    }

    static MaterialReport DescribeMaterial(Material material)
    {
        var report = new MaterialReport { name = material.name, shader = material.shader.name };
        foreach (string property in material.GetTexturePropertyNames())
        {
            var texture = material.GetTexture(property);
            if (texture == null)
                continue;
            report.textures.Add(new TextureReport
            {
                property = property,
                name = texture.name,
                width = texture.width,
                height = texture.height,
            });
        }
        return report;
    }
}
