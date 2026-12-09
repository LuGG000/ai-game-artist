using System.Collections.Generic;
using System.Linq;
using NUnit.Framework;
using Unity.Pipeline.Commands;
using UnityEngine;
using UnityEngine.SceneManagement;

namespace LuGG.GameArt.Editor.Tests
{
    public class ModelMeasurerTests
    {
        const double Tolerance = 1e-5;

        PreviewSceneScope scope;

        [SetUp]
        public void SetUp()
        {
            scope = new PreviewSceneScope();
        }

        [TearDown]
        public void TearDown()
        {
            scope.Dispose();
        }

        [Test]
        public void Cube_ReportsPrimitiveCounts()
        {
            var values = Measure(Cube("Cube"));

            Assert.AreEqual(12, values["triangles"]);
            Assert.AreEqual(24, values["vertices"]);
            Assert.AreEqual(1, values["meshes"]);
            Assert.AreEqual(1, values["submeshes"]);
            Assert.AreEqual(1, values["renderers"]);
            Assert.AreEqual(1, values["materials"]);
            Assert.AreEqual("Cube", values["name"]);
            Assert.AreEqual("none", values["importer"]);
        }

        [Test]
        public void Cube_ReportsBoundsAndPivotDistances()
        {
            var values = Measure(Cube("Cube"));

            Assert.AreEqual(1.0, (double)values["bounds_x"], Tolerance);
            Assert.AreEqual(1.0, (double)values["bounds_y"], Tolerance);
            Assert.AreEqual(1.0, (double)values["bounds_z"], Tolerance);
            Assert.AreEqual(1.0, (double)values["bounds_max"], Tolerance);
            Assert.AreEqual(-0.5, (double)values["pivot_to_lowest_point"], Tolerance);
            Assert.AreEqual(0.0, (double)values["pivot_to_center_xz"], Tolerance);
        }

        [Test]
        public void OffsetChild_ReportsPivotRelativeToRoot()
        {
            var root = NewObject("Root");
            var child = Cube("Child");
            child.transform.SetParent(root.transform, false);
            child.transform.localPosition = new Vector3(3f, 0.5f, 4f);

            var values = Measure(root);

            Assert.AreEqual(0.0, (double)values["pivot_to_lowest_point"], Tolerance);
            Assert.AreEqual(5.0, (double)values["pivot_to_center_xz"], Tolerance);
        }

        [Test]
        public void Cube_ReportsMeshAttributes()
        {
            var values = Measure(Cube("Cube"));

            Assert.AreEqual(2, values["uv_sets_max"], "The built-in cube has a second UV set.");
            Assert.IsTrue((bool)values["has_uv2"]);
            Assert.IsTrue((bool)values["has_tangents"]);
            Assert.IsFalse((bool)values["has_vertex_colors"]);
            Assert.AreEqual(1, values["meshes_readable"]);
        }

        [Test]
        public void BareMesh_ReportsMissingAttributes()
        {
            var mesh = new Mesh
            {
                vertices = new[] { Vector3.zero, Vector3.right, Vector3.up },
                colors = new[] { Color.white, Color.white, Color.white },
                triangles = new[] { 0, 2, 1 },
            };
            var bare = NewObject("Bare");
            bare.AddComponent<MeshFilter>().sharedMesh = mesh;
            bare.AddComponent<MeshRenderer>();

            var values = Measure(bare);

            Assert.AreEqual(1, values["triangles"]);
            Assert.AreEqual(0, values["uv_sets_max"]);
            Assert.IsFalse((bool)values["has_uv2"]);
            Assert.IsFalse((bool)values["has_tangents"]);
            Assert.IsTrue((bool)values["has_vertex_colors"]);
            Object.DestroyImmediate(mesh);
        }

        [Test]
        public void Cube_ReportsBoxCollider()
        {
            var values = Measure(Cube("Cube"));

            Assert.AreEqual(1, values["colliders"]);
            Assert.AreEqual(new List<string> { "BoxCollider" }, values["collider_types"]);
        }

        [Test]
        public void ObjectWithoutLodGroup_ReportsZeroLodLevels()
        {
            Assert.AreEqual(0, Measure(Cube("Cube"))["lod_levels"]);
        }

        [Test]
        public void ObjectWithLodGroup_ReportsLevelsAndSumsAllRenderers()
        {
            var root = NewObject("Rock");
            var high = Cube("Rock_LOD0");
            var low = Cube("Rock_LOD1");
            high.transform.SetParent(root.transform, false);
            low.transform.SetParent(root.transform, false);
            var group = root.AddComponent<LODGroup>();
            group.SetLODs(new[]
            {
                new LOD(0.5f, new[] { high.GetComponent<Renderer>() }),
                new LOD(0.1f, new[] { low.GetComponent<Renderer>() }),
            });

            var values = Measure(root);

            Assert.AreEqual(2, values["lod_levels"]);
            Assert.AreEqual(2, values["renderers"]);
            Assert.AreEqual(24, values["triangles"]);
        }

        [Test]
        public void NullMaterialSlot_CountsAsMissing()
        {
            var cube = Cube("Cube");
            cube.GetComponent<Renderer>().sharedMaterial = null;

            var values = Measure(cube);

            Assert.AreEqual(1, values["missing_materials"]);
            Assert.AreEqual(0, values["materials"]);
        }

        [Test]
        public void ErrorShaderMaterial_CountsAsMissing()
        {
            var cube = Cube("Cube");
            var errorShader = Shader.Find("Hidden/InternalErrorShader");
            Assert.IsNotNull(errorShader, "The built-in error shader must exist.");
            cube.GetComponent<Renderer>().sharedMaterial = new Material(errorShader);

            Assert.AreEqual(1, Measure(cube)["missing_materials"]);
        }

        [Test]
        public void ValidMaterial_IsNotMissing()
        {
            Assert.AreEqual(0, Measure(Cube("Cube"))["missing_materials"]);
        }

        [Test]
        public void SharedTexture_IsCountedOnceWithItsLargestSide()
        {
            var texture = new Texture2D(100, 50);
            var first = Cube("First");
            var second = Cube("Second");
            first.GetComponent<Renderer>().sharedMaterial = new Material(Shader.Find("Unlit/Texture")) { name = "A", mainTexture = texture };
            second.GetComponent<Renderer>().sharedMaterial = new Material(Shader.Find("Unlit/Texture")) { name = "B", mainTexture = texture };
            var root = NewObject("Root");
            first.transform.SetParent(root.transform, false);
            second.transform.SetParent(root.transform, false);

            var values = Measure(root);

            Assert.AreEqual(2, values["materials"]);
            Assert.AreEqual(new List<string> { "A", "B" }, values["material_names"]);
            Assert.AreEqual(new List<string> { "Unlit/Texture" }, values["shader_names"]);
            Assert.AreEqual(1, values["texture_count"]);
            Assert.AreEqual(new List<int> { 100 }, values["texture_sizes"]);
            Assert.AreEqual(100, values["texture_max_size"]);
            Assert.AreEqual(1, values["textures_non_power_of_two"]);
            Object.DestroyImmediate(texture);
        }

        [Test]
        public void SkinnedMesh_ReportsBones()
        {
            var root = NewObject("Skinned");
            var bones = new[] { NewObject("BoneA").transform, NewObject("BoneB").transform };
            foreach (var bone in bones)
                bone.SetParent(root.transform, false);
            var renderer = root.AddComponent<SkinnedMeshRenderer>();
            renderer.sharedMesh = Cube("Source").GetComponent<MeshFilter>().sharedMesh;
            renderer.bones = bones;

            var values = Measure(root);

            Assert.AreEqual(1, values["skinned_meshes"]);
            Assert.AreEqual(2, values["bones"]);
            Assert.AreEqual(0, values["blend_shapes"]);
        }

        [Test]
        public void SkinnedMesh_IsMeasuredByItsVerticesInTheirPoseNotByTheRendererBounds()
        {
            var root = NewObject("Skinned");
            var bone = NewObject("Bone").transform;
            bone.SetParent(root.transform, false);
            var mesh = Object.Instantiate(Cube("Source").GetComponent<MeshFilter>().sharedMesh);
            mesh.boneWeights = Enumerable.Repeat(new BoneWeight { boneIndex0 = 0, weight0 = 1f }, mesh.vertexCount).ToArray();
            mesh.bindposes = new[] { Matrix4x4.identity };
            var renderer = root.AddComponent<SkinnedMeshRenderer>();
            renderer.sharedMesh = mesh;
            renderer.bones = new[] { bone };
            renderer.rootBone = bone;
            renderer.localBounds = new Bounds(Vector3.zero, Vector3.one * 5f); // as an importer widens it for animations

            var rest = Measure(root);
            bone.localPosition = new Vector3(0f, 1f, 0f);
            var raised = Measure(root);

            Assert.AreEqual(1.0, (double)rest["bounds_max"], Tolerance);
            Assert.AreEqual(-0.5, (double)rest["pivot_to_lowest_point"], Tolerance);
            Assert.AreEqual(1.0, (double)raised["bounds_y"], Tolerance);
            Assert.AreEqual(0.5, (double)raised["pivot_to_lowest_point"], Tolerance);
            Object.DestroyImmediate(mesh);
        }

        [Test]
        public void ObjectWithoutRenderers_ReportsZeros()
        {
            var empty = NewObject("Empty");

            var values = Measure(empty);

            Assert.AreEqual(0, values["triangles"]);
            Assert.AreEqual(0, values["texture_max_size"]);
            Assert.AreEqual(0.0, (double)values["bounds_max"], Tolerance);
            Assert.IsFalse((bool)values["has_tangents"]);
        }

        [Test]
        public void DocumentNamesTheAssetAndTheUnitySource()
        {
            var document = ModelMeasurer.Measure(Cube("Cube"), "SM_Cube_01", "none");

            Assert.AreEqual("SM_Cube_01", document.Asset);
            Assert.AreEqual("unity", document.Source);
        }

        [Test]
        public void SceneObject_IsMeasuredWithoutTouchingTheScene()
        {
            var scene = SceneManager.GetActiveScene();
            var cube = GameObject.CreatePrimitive(PrimitiveType.Cube);
            try
            {
                cube.name = "GameArtTestCube";
                cube.transform.position = new Vector3(10f, 20f, 30f);
                var rootCount = scene.rootCount;
                var dirtyBefore = scene.isDirty;

                var document = ModelMeasurer.Measure(ModelSource.Resolve("GameArtTestCube"));

                Assert.AreEqual(12, document.Measurements["triangles"]);
                Assert.AreEqual(-0.5, (double)document.Measurements["pivot_to_lowest_point"], Tolerance);
                Assert.AreEqual(new Vector3(10f, 20f, 30f), cube.transform.position);
                Assert.AreEqual(rootCount, scene.rootCount);
                Assert.AreEqual(dirtyBefore, scene.isDirty);
            }
            finally
            {
                Object.DestroyImmediate(cube);
            }
        }

        [Test]
        public void UnknownTarget_IsNotFound()
        {
            var exception = Assert.Throws<ArtCommandException>(() => ModelSource.Resolve("Assets/DoesNotExist.glb"));
            Assert.AreEqual(ExitCode.NotFound, exception.Code);

            exception = Assert.Throws<ArtCommandException>(() => ModelSource.Resolve("NoSuchSceneObject"));
            Assert.AreEqual(ExitCode.NotFound, exception.Code);
        }

        static Dictionary<string, object> Measure(GameObject root)
        {
            return ModelMeasurer.Measure(root, root.name, "none").Measurements;
        }

        GameObject Cube(string name)
        {
            var cube = GameObject.CreatePrimitive(PrimitiveType.Cube);
            cube.name = name;
            SceneManager.MoveGameObjectToScene(cube, scope.Scene);
            return cube;
        }

        GameObject NewObject(string name)
        {
            var created = new GameObject(name);
            SceneManager.MoveGameObjectToScene(created, scope.Scene);
            return created;
        }
    }
}
