using System.Collections.Generic;
using System.IO;
using System.Linq;
using NUnit.Framework;
using Unity.Pipeline.Commands;
using UnityEditor;
using UnityEditor.Animations;
using UnityEngine;
using UnityEngine.SceneManagement;

namespace LuGG.GameArt.Editor.Tests
{
    /// <summary>A root with a child cube and two clips that move the cube: Idle keeps it, Jump lifts it by one metre.</summary>
    public class AnimationTests
    {
        const string TestFolder = "Assets/GameArtAnimationTests";
        const string ControllerPath = TestFolder + "/AC_Figure.controller";

        PreviewSceneScope scope;
        string outputDirectory;
        GameObject figure;
        List<AnimationClip> clips;

        [SetUp]
        public void SetUp()
        {
            AssetDatabase.DeleteAsset(TestFolder);
            AssetDatabase.CreateFolder("Assets", "GameArtAnimationTests");
            scope = new PreviewSceneScope();
            outputDirectory = Path.Combine(Path.GetTempPath(), "gameart-animation-" + System.Guid.NewGuid().ToString("N"));

            figure = new GameObject("Figure");
            SceneManager.MoveGameObjectToScene(figure, scope.Scene);
            var child = GameObject.CreatePrimitive(PrimitiveType.Cube);
            child.name = "Child";
            child.transform.SetParent(figure.transform, false);
            clips = new List<AnimationClip> { Clip("Idle", 2f, 0f), Clip("Jump", 1f, 1f) };
        }

        [TearDown]
        public void TearDown()
        {
            scope.Dispose();
            AssetDatabase.DeleteAsset(TestFolder);
            if (Directory.Exists(outputDirectory))
                Directory.Delete(outputDirectory, true);
        }

        [Test]
        public void Wire_WritesOneStatePerClipWithoutTransitionsAndStartsInTheDefault()
        {
            var controller = AnimationClips.Wire(figure, clips, ControllerPath, "Jump");

            var machine = controller.layers[0].stateMachine;
            CollectionAssert.AreEqual(new[] { "Idle", "Jump" }, machine.states.Select(state => state.state.name));
            Assert.AreEqual("Jump", machine.defaultState.name);
            Assert.IsTrue(machine.states.All(state => state.state.transitions.Length == 0));
            Assert.AreSame(controller, figure.GetComponent<Animator>().runtimeAnimatorController);
            Assert.IsNotNull(AssetDatabase.LoadAssetAtPath<AnimatorController>(ControllerPath));
        }

        [Test]
        public void Wire_ReplacesTheControllerOfAnEarlierRun()
        {
            AnimationClips.Wire(figure, clips, ControllerPath, "Idle");
            var second = AnimationClips.Wire(figure, clips.Take(1).ToList(), ControllerPath, "Idle");

            Assert.AreEqual(1, second.layers[0].stateMachine.states.Length);
            Assert.AreEqual(1, AssetDatabase.FindAssets("t:AnimatorController", new[] { TestFolder }).Length);
        }

        [Test]
        public void Wire_ADefaultThatIsNoClipOfTheModel_IsRejectedWithTheNamesThereAre()
        {
            var exception = Assert.Throws<ArtCommandException>(() => AnimationClips.Wire(figure, clips, ControllerPath, "Run"));

            Assert.AreEqual(ExitCode.InvalidUsage, exception.Code);
            StringAssert.Contains("Idle, Jump", exception.Message);
        }

        [Test]
        public void Measure_ReportsTheClipsAnAnimatorCanPlay()
        {
            AnimationClips.Wire(figure, clips, ControllerPath, "Idle");

            var values = ModelMeasurer.Measure(figure, "Figure", "none").Measurements;

            Assert.AreEqual(2, values["animation_clips"]);
            CollectionAssert.AreEqual(new[] { "Idle", "Jump" }, (List<string>)values["animation_clip_names"]);
            CollectionAssert.AreEqual(new[] { 2.0, 1.0 }, (List<double>)values["animation_clip_seconds"]);
            Assert.AreEqual("Idle", values["animation_default_clip"]);
        }

        [Test]
        public void Measure_WithoutAController_ReportsNoClips()
        {
            var values = ModelMeasurer.Measure(figure, "Figure", "none").Measurements;

            Assert.AreEqual(0, values["animation_clips"]);
            Assert.AreEqual(string.Empty, values["animation_default_clip"]);
        }

        [Test]
        public void Review_WithAClip_WritesAStripWhoseFirstAndLastFrameDiffer()
        {
            AnimationClips.Wire(figure, clips, ControllerPath, "Idle");

            var images = ReviewRenderer.Render(ModelSource.FromSceneObject(figure), Request("Jump", 2));

            CollectionAssert.AreEqual(new[] { null, "Jump" }, images.Select(image => image.Clip));
            StringAssert.EndsWith("Figure_Jump_front.png", images[1].Path);
            var strip = new Texture2D(2, 2);
            strip.LoadImage(File.ReadAllBytes(images[1].Path));
            Assert.AreEqual(2 * 64, strip.width);
            Assert.AreEqual(64, strip.height);
            // The cube is low in the first frame and one metre higher in the last; the camera does not move.
            CollectionAssert.AreNotEqual(strip.GetPixels(0, 0, 64, 64), strip.GetPixels(64, 0, 64, 64));
            Object.DestroyImmediate(strip);
        }

        [Test]
        public void Review_WithAClip_ShowsASkinnedMeshInThePoseOfEachFrame()
        {
            var bone = new GameObject("Bone").transform;
            bone.SetParent(figure.transform, false);
            var child = figure.transform.Find("Child").gameObject;
            var mesh = Object.Instantiate(child.GetComponent<MeshFilter>().sharedMesh);
            mesh.boneWeights = Enumerable.Repeat(new BoneWeight { boneIndex0 = 0, weight0 = 1f }, mesh.vertexCount).ToArray();
            mesh.bindposes = new[] { Matrix4x4.identity };
            var material = child.GetComponent<MeshRenderer>().sharedMaterial;
            Object.DestroyImmediate(child.GetComponent<MeshRenderer>());
            Object.DestroyImmediate(child.GetComponent<MeshFilter>());
            var skinned = child.AddComponent<SkinnedMeshRenderer>();
            skinned.sharedMesh = mesh;
            skinned.sharedMaterial = material;
            skinned.bones = new[] { bone };
            skinned.rootBone = bone;
            var lift = new AnimationClip { name = "Lift" };
            lift.SetCurve("Bone", typeof(Transform), "localPosition.y", AnimationCurve.Linear(0f, 0f, 1f, 1f));
            AssetDatabase.CreateAsset(lift, $"{TestFolder}/Lift.anim");
            AnimationClips.Wire(figure, new List<AnimationClip> { lift }, ControllerPath, "Lift");

            var images = ReviewRenderer.Render(ModelSource.FromSceneObject(figure), Request("Lift", 2));

            var strip = new Texture2D(2, 2);
            strip.LoadImage(File.ReadAllBytes(images[1].Path));
            CollectionAssert.AreNotEqual(strip.GetPixels(0, 0, 64, 64), strip.GetPixels(64, 0, 64, 64));
            Object.DestroyImmediate(strip);
            Object.DestroyImmediate(mesh);
        }

        [Test]
        public void Review_AClipTheObjectCannotPlay_IsNotFoundWithTheNamesThereAre()
        {
            AnimationClips.Wire(figure, clips, ControllerPath, "Idle");

            var exception = Assert.Throws<ArtCommandException>(
                () => ReviewRenderer.Render(ModelSource.FromSceneObject(figure), Request("Run", 2)));

            Assert.AreEqual(ExitCode.NotFound, exception.Code);
            StringAssert.Contains("Idle, Jump", exception.Message);
        }

        [Test]
        public void Review_AClipWithoutFramesOrFramesWithoutAClip_IsRejected()
        {
            foreach (var request in new[] { Request("Jump", 1), Request(null, 3) })
            {
                var exception = Assert.Throws<ArtCommandException>(
                    () => ReviewRenderer.Render(ModelSource.FromSceneObject(figure), request));
                Assert.AreEqual(ExitCode.InvalidUsage, exception.Code);
            }
        }

        ReviewRequest Request(string clip, int frames)
        {
            return new ReviewRequest
            {
                OutputDirectory = outputDirectory,
                Views = "front",
                Width = 64,
                Height = 64,
                TurntableFrames = 0,
                Clip = clip,
                ClipFrames = frames,
            };
        }

        static AnimationClip Clip(string name, float seconds, float height)
        {
            var clip = new AnimationClip { name = name };
            clip.SetCurve("Child", typeof(Transform), "localPosition.y", AnimationCurve.Linear(0f, 0f, seconds, height));
            AssetDatabase.CreateAsset(clip, $"{TestFolder}/{name}.anim");
            return clip;
        }
    }
}
