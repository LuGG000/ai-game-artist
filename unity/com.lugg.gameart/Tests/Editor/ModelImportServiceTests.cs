using System.IO;
using NUnit.Framework;
using Unity.Pipeline.Commands;
using UnityEditor;
using UnityEngine;

namespace LuGG.GameArt.Editor.Tests
{
    public class ModelImportServiceTests
    {
        const string RealGlbVariable = "GAMEART_TEST_GLB";
        const string TestFolder = "Assets/GameArtTests";
        const double Tolerance = 1e-4;

        string sourceDirectory;

        [SetUp]
        public void SetUp()
        {
            AssetDatabase.DeleteAsset(TestFolder);
            sourceDirectory = Path.Combine(Path.GetTempPath(), "gameart-tests-" + System.Guid.NewGuid().ToString("N"));
            Directory.CreateDirectory(sourceDirectory);
        }

        [TearDown]
        public void TearDown()
        {
            AssetDatabase.DeleteAsset(TestFolder);
            Directory.Delete(sourceDirectory, true);
        }

        [Test]
        public void RealGlb_ScalesToTargetSizeAndAddsBoxCollider()
        {
            var source = System.Environment.GetEnvironmentVariable(RealGlbVariable);
            Assume.That(source != null && File.Exists(source), $"Set {RealGlbVariable} to a GLB file to run this test.");

            var result = ModelImportService.Import(new ModelImportRequest
            {
                Source = source,
                Destination = TestFolder + "/Real/Model.glb",
                PrefabPath = TestFolder + "/Real/Model.prefab",
                TargetSize = 2f,
                Collider = ColliderKind.Box,
            });

            var values = result.Measurement.Measurements;
            Assert.AreEqual(2.0, (double)values["bounds_max"], Tolerance);
            Assert.AreEqual(1, values["colliders"]);
            Assert.AreEqual("PrefabImporter", values["importer"]);
            Assert.IsNotNull(result.ScaleFactor);
            Assert.Greater(result.ScaleFactor.Value, 0f);
        }

        [Test]
        public void ImportWithoutPrefab_AssumesNothing()
        {
            var source = WriteGlb("Cube.glb");

            var result = ModelImportService.Import(new ModelImportRequest
            {
                Source = source,
                Destination = TestFolder + "/Cube.glb",
            });

            Assert.AreEqual(TestFolder + "/Cube.glb", result.ModelPath);
            Assert.IsNull(result.PrefabPath);
            Assert.IsNull(result.ScaleFactor);
            Assert.AreEqual("none", result.Collider);
            Assert.AreEqual(12, result.Measurement.Measurements["triangles"]);
            Assert.AreEqual(1.0, (double)result.Measurement.Measurements["bounds_max"], Tolerance);
            Assert.AreEqual(0, result.Measurement.Measurements["colliders"]);
            Assert.AreEqual(0, result.Measurement.Measurements["lod_levels"]);
            Assert.IsNull(AssetDatabase.LoadAssetAtPath<GameObject>(TestFolder + "/Cube.prefab"));
        }

        [Test]
        public void ScalingAndBoxCollider_ProduceAPrefabOfTheTargetSize()
        {
            var result = ModelImportService.Import(new ModelImportRequest
            {
                Source = WriteGlb("Cube.glb"),
                Destination = TestFolder + "/Cube.glb",
                PrefabPath = TestFolder + "/Cube.prefab",
                TargetSize = 3f,
                Collider = ColliderKind.Box,
            });

            Assert.AreEqual(3f, result.ScaleFactor.Value, Tolerance);
            Assert.AreEqual(3.0, (double)result.Measurement.Measurements["bounds_x"], Tolerance);
            Assert.AreEqual(3.0, (double)result.Measurement.Measurements["bounds_y"], Tolerance);
            Assert.AreEqual(0.0, (double)result.Measurement.Measurements["pivot_to_lowest_point"], Tolerance);
            Assert.AreEqual(1, result.Measurement.Measurements["colliders"]);
            Assert.AreEqual(new System.Collections.Generic.List<string> { "BoxCollider" }, result.Measurement.Measurements["collider_types"]);
        }

        [Test]
        public void RunningTwice_OverwritesTheSamePrefab()
        {
            var request = new ModelImportRequest
            {
                Source = WriteGlb("Cube.glb"),
                Destination = TestFolder + "/Cube.glb",
                PrefabPath = TestFolder + "/Cube.prefab",
                TargetSize = 2f,
                Collider = ColliderKind.Box,
            };

            var first = ModelImportService.Import(request);
            var guid = AssetDatabase.AssetPathToGUID(first.PrefabPath);
            var second = ModelImportService.Import(request);

            Assert.AreEqual(guid, AssetDatabase.AssetPathToGUID(second.PrefabPath));
            Assert.AreEqual(first.ScaleFactor.Value, second.ScaleFactor.Value, Tolerance);
            Assert.AreEqual(1, second.Measurement.Measurements["colliders"]);
            Assert.AreEqual(2.0, (double)second.Measurement.Measurements["bounds_max"], Tolerance);
        }

        [Test]
        public void LodHeights_BuildALodGroupFromTheLodChildren()
        {
            var result = ModelImportService.Import(new ModelImportRequest
            {
                Source = WriteGlb("Lod.glb", "Model_LOD0", "Model_LOD1"),
                Destination = TestFolder + "/Lod.glb",
                PrefabPath = TestFolder + "/Lod.prefab",
                LodScreenHeights = new[] { 0.5f, 0.1f },
            });

            Assert.AreEqual(2, result.Measurement.Measurements["lod_levels"]);
            Assert.AreEqual(2, result.LodLevels);
            var group = AssetDatabase.LoadAssetAtPath<GameObject>(TestFolder + "/Lod.prefab").GetComponent<LODGroup>();
            Assert.AreEqual(0.5f, group.GetLODs()[0].screenRelativeTransitionHeight, Tolerance);
            Assert.AreEqual(0.1f, group.GetLODs()[1].screenRelativeTransitionHeight, Tolerance);
        }

        [Test]
        public void CollisionObjects_BecomeMeshCollidersAndAreNoLongerRendered()
        {
            var result = ModelImportService.Import(new ModelImportRequest
            {
                Source = WriteGlb("Collision.glb", "Model_LOD0", "Model_COL"),
                Destination = TestFolder + "/Collision.glb",
                PrefabPath = TestFolder + "/Collision.prefab",
                CollisionObjects = "*_COL",
                CollisionConvex = true,
            });

            Assert.AreEqual(1, result.CollisionObjects);
            Assert.AreEqual(1, result.Measurement.Measurements["renderers"]);
            Assert.AreEqual(1, result.Measurement.Measurements["colliders"]);
            var collision = AssetDatabase.LoadAssetAtPath<GameObject>(TestFolder + "/Collision.prefab").transform.Find("Model_COL");
            Assert.IsTrue(collision.GetComponent<MeshCollider>().convex);
            Assert.IsNull(collision.GetComponent<MeshFilter>());
        }

        [Test]
        public void CollisionObjects_WithoutAMatchingChild_IsAUsageError()
        {
            var exception = Assert.Throws<ArtCommandException>(() => ModelImportService.Import(new ModelImportRequest
            {
                Source = WriteGlb("Collision.glb", "Model_LOD0"),
                Destination = TestFolder + "/Collision.glb",
                PrefabPath = TestFolder + "/Collision.prefab",
                CollisionObjects = "*_COL",
            }));

            StringAssert.Contains("*_COL", exception.Message);
        }

        [Test]
        public void MeshCollider_GoesOnlyOnTheFirstLodLevel()
        {
            var result = ModelImportService.Import(new ModelImportRequest
            {
                Source = WriteGlb("Lod.glb", "Model_LOD0", "Model_LOD1"),
                Destination = TestFolder + "/Lod.glb",
                PrefabPath = TestFolder + "/Lod.prefab",
                Collider = ColliderKind.Convex,
            });

            Assert.AreEqual(1, result.Measurement.Measurements["colliders"]);
            Assert.AreEqual(new System.Collections.Generic.List<string> { "MeshCollider" }, result.Measurement.Measurements["collider_types"]);
        }

        [Test]
        public void LodHeightsWithoutLodChildren_AreRejected()
        {
            var exception = Assert.Throws<ArtCommandException>(() => ModelImportService.Import(new ModelImportRequest
            {
                Source = WriteGlb("Cube.glb"),
                Destination = TestFolder + "/Cube.glb",
                PrefabPath = TestFolder + "/Cube.prefab",
                LodScreenHeights = new[] { 0.5f },
            }));

            Assert.AreEqual(ExitCode.InvalidUsage, exception.Code);
            StringAssert.Contains("_LOD0", exception.Message);
            Assert.IsNull(AssetDatabase.LoadAssetAtPath<GameObject>(TestFolder + "/Cube.prefab"));
        }

        [Test]
        public void LodHeightsThatDoNotMatchTheLevels_AreRejected()
        {
            var exception = Assert.Throws<ArtCommandException>(() => ModelImportService.Import(new ModelImportRequest
            {
                Source = WriteGlb("Lod.glb", "Model_LOD0", "Model_LOD1"),
                Destination = TestFolder + "/Lod.glb",
                PrefabPath = TestFolder + "/Lod.prefab",
                LodScreenHeights = new[] { 0.5f },
            }));

            Assert.AreEqual(ExitCode.InvalidUsage, exception.Code);
        }

        [Test]
        public void Static_MarksTheWholePrefab()
        {
            ModelImportService.Import(new ModelImportRequest
            {
                Source = WriteGlb("Lod.glb", "Model_LOD0", "Model_LOD1"),
                Destination = TestFolder + "/Lod.glb",
                PrefabPath = TestFolder + "/Lod.prefab",
                MakeStatic = true,
            });

            var prefab = AssetDatabase.LoadAssetAtPath<GameObject>(TestFolder + "/Lod.prefab");
            foreach (var transform in prefab.GetComponentsInChildren<Transform>(true))
                Assert.IsTrue(transform.gameObject.isStatic, transform.name);
        }

        [Test]
        public void PrefabSettingsWithoutPrefab_AreRejected()
        {
            var exception = Assert.Throws<ArtCommandException>(() => ModelImportService.Import(new ModelImportRequest
            {
                Source = WriteGlb("Cube.glb"),
                Destination = TestFolder + "/Cube.glb",
                Collider = ColliderKind.Box,
            }));

            Assert.AreEqual(ExitCode.InvalidUsage, exception.Code);
            Assert.IsNull(AssetDatabase.LoadAssetAtPath<GameObject>(TestFolder + "/Cube.glb"));
        }

        [Test]
        public void MissingSource_IsNotFound()
        {
            var exception = Assert.Throws<ArtCommandException>(() => ModelImportService.Import(new ModelImportRequest
            {
                Source = Path.Combine(sourceDirectory, "missing.glb"),
                Destination = TestFolder + "/Missing.glb",
            }));

            Assert.AreEqual(ExitCode.NotFound, exception.Code);
        }

        [Test]
        public void DestinationOutsideTheProject_IsRejected()
        {
            var exception = Assert.Throws<ArtCommandException>(() => ModelImportService.Import(new ModelImportRequest
            {
                Source = WriteGlb("Cube.glb"),
                Destination = "../Cube.glb",
            }));

            Assert.AreEqual(ExitCode.InvalidUsage, exception.Code);
        }

        [Test]
        public void NonPositiveTargetSize_IsRejected()
        {
            var exception = Assert.Throws<ArtCommandException>(() => ModelImportService.Import(new ModelImportRequest
            {
                Source = WriteGlb("Cube.glb"),
                Destination = TestFolder + "/Cube.glb",
                PrefabPath = TestFolder + "/Cube.prefab",
                TargetSize = 0f,
            }));

            Assert.AreEqual(ExitCode.InvalidUsage, exception.Code);
        }

        string WriteGlb(string fileName, params string[] childNames)
        {
            var path = Path.Combine(sourceDirectory, fileName);
            GlbBuilder.Write(path, childNames);
            return path;
        }
    }
}
