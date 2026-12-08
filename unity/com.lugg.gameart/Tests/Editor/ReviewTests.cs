using System.IO;
using System.Linq;
using NUnit.Framework;
using Unity.Pipeline.Commands;
using UnityEngine;
using UnityEngine.SceneManagement;

namespace LuGG.GameArt.Editor.Tests
{
    public class ReviewTests
    {
        const float Tolerance = 1e-3f;

        string outputDirectory;

        [SetUp]
        public void SetUp()
        {
            outputDirectory = Path.Combine(Path.GetTempPath(), "gameart-review-" + System.Guid.NewGuid().ToString("N"));
        }

        [TearDown]
        public void TearDown()
        {
            if (Directory.Exists(outputDirectory))
                Directory.Delete(outputDirectory, true);
        }

        [Test]
        public void Framing_PutsEveryCornerInsideTheFrameAndTouchesItsEdge()
        {
            var bounds = new Bounds(new Vector3(0f, 0.5f, 0f), new Vector3(2f, 1f, 0.5f));
            var view = ReviewViews.Parse("three_quarter")[0];
            const float aspect = 1.5f;
            const float fill = 1f;

            var distance = CameraFraming.Distance(bounds, new[] { view.CameraRotation },
                ReviewDefaults.VerticalFieldOfView, aspect, fill);

            var tanVertical = Mathf.Tan(ReviewDefaults.VerticalFieldOfView * 0.5f * Mathf.Deg2Rad);
            var cameraPosition = bounds.center + view.Direction * distance;
            var largestRatio = 0f;
            foreach (var corner in RendererBounds.Corners(bounds))
            {
                var inCamera = Quaternion.Inverse(view.CameraRotation) * (corner - cameraPosition);
                Assert.Greater(inCamera.z, 0f, "The corner must be in front of the camera.");
                largestRatio = Mathf.Max(largestRatio,
                    Mathf.Abs(inCamera.x) / (inCamera.z * tanVertical * aspect),
                    Mathf.Abs(inCamera.y) / (inCamera.z * tanVertical));
            }

            Assert.AreEqual(1f, largestRatio, Tolerance);
        }

        [Test]
        public void Framing_OfATurntableUsesTheLargestDistanceOfAllFrames()
        {
            var bounds = new Bounds(Vector3.zero, new Vector3(4f, 1f, 1f));
            var frames = ReviewViews.Turntable(8).Select(view => view.CameraRotation).ToList();

            var turntable = CameraFraming.Distance(bounds, frames, ReviewDefaults.VerticalFieldOfView, 1f, 1f);

            foreach (var frame in frames)
                Assert.LessOrEqual(CameraFraming.Distance(bounds, new[] { frame }, ReviewDefaults.VerticalFieldOfView, 1f, 1f), turntable + Tolerance);
        }

        [Test]
        public void Views_AreParsedByName()
        {
            var views = ReviewViews.Parse(" front, top ,three_quarter");

            CollectionAssert.AreEqual(new[] { "front", "top", "three_quarter" }, views.Select(view => view.Name));
            Assert.AreEqual(Vector3.forward, views[0].Direction);
            Assert.AreEqual(Vector3.up, views[1].Direction);
        }

        [Test]
        public void UnknownView_IsRejected()
        {
            var exception = Assert.Throws<ArtCommandException>(() => ReviewViews.Parse("front,diagonal"));

            Assert.AreEqual(ExitCode.InvalidUsage, exception.Code);
            StringAssert.Contains("diagonal", exception.Message);
        }

        [Test]
        public void Turntable_NamesFramesWithAtLeastTwoDigits()
        {
            CollectionAssert.AreEqual(new[] { "turntable_00", "turntable_01", "turntable_02" }, ReviewViews.Turntable(3).Select(view => view.Name));
            Assert.AreEqual("turntable_000", ReviewViews.Turntable(101)[0].Name);
            Assert.IsEmpty(ReviewViews.Turntable(0));
        }

        [Test]
        public void InvalidBackground_IsRejected()
        {
            var request = new ReviewRequest { Background = "not a colour" };

            Assert.Throws<ArtCommandException>(() => request.ParseBackground());
        }

        [Test]
        public void UnknownEnvironment_IsRejected()
        {
            var exception = Assert.Throws<ArtCommandException>(() => ReviewEnvironment.Validate("forest"));

            Assert.AreEqual(ExitCode.InvalidUsage, exception.Code);
            StringAssert.Contains("forest", exception.Message);
        }

        [Test]
        public void StudioEnvironment_IsBrightAtTheHorizonAndDarkBelow()
        {
            var justAboveHorizon = ReviewEnvironment.StudioValue(new Vector3(1f, 0.1f, 0f));

            Assert.Greater(justAboveHorizon, 1f);
            Assert.AreEqual(0.3f, ReviewEnvironment.StudioValue(Vector3.up), Tolerance);
            Assert.AreEqual(0.08f, ReviewEnvironment.StudioValue(Vector3.down), Tolerance);
            Assert.Less(ReviewEnvironment.StudioValue(new Vector3(0f, -0.2f, 1f)), 0.2f);
        }

        [Test]
        public void StudioEnvironment_GivesPolishedMetalContrastThatFlatDoesNot()
        {
            var shader = Shader.Find("Universal Render Pipeline/Lit");
            if (shader == null)
                Assert.Ignore("The project does not use the Universal Render Pipeline.");
            var ball = GameObject.CreatePrimitive(PrimitiveType.Sphere);
            var material = new Material(shader);
            try
            {
                ball.name = "ReviewBall";
                material.SetFloat("_Metallic", 1f);
                material.SetFloat("_Smoothness", 0.9f);
                ball.GetComponent<Renderer>().sharedMaterial = material;

                var flat = ObjectContrast(ball.name, ReviewEnvironment.Flat);
                var studio = ObjectContrast(ball.name, ReviewEnvironment.Studio);

                Assert.Greater(studio, 0.3f, "A polished ball must show the bright band and the dark ground.");
                Assert.Greater(studio, flat + 0.15f);
            }
            finally
            {
                Object.DestroyImmediate(ball);
                Object.DestroyImmediate(material);
            }
        }

        /// <summary>Brightest minus darkest grey on the vertical centre line of the object.</summary>
        float ObjectContrast(string name, string environment)
        {
            var images = ReviewRenderer.Render(ModelSource.Resolve(name), new ReviewRequest
            {
                OutputDirectory = Path.Combine(outputDirectory, environment),
                Views = "front",
                Width = 64,
                Height = 64,
                Environment = environment,
            });
            var texture = new Texture2D(2, 2);
            try
            {
                Assert.IsTrue(texture.LoadImage(File.ReadAllBytes(images[0].Path)), images[0].Path);
                var greys = Enumerable.Range(texture.height / 4, texture.height / 2)
                    .Select(row => texture.GetPixel(texture.width / 2, row).grayscale).ToList();
                return greys.Max() - greys.Min();
            }
            finally
            {
                Object.DestroyImmediate(texture);
            }
        }

        [Test]
        public void Render_WritesOneLitImagePerViewAndTurntableFrame()
        {
            var scene = SceneManager.GetActiveScene();
            var cube = GameObject.CreatePrimitive(PrimitiveType.Cube);
            try
            {
                cube.name = "ReviewCube";
                var rootCount = scene.rootCount;

                var images = ReviewRenderer.Render(ModelSource.Resolve("ReviewCube"), new ReviewRequest
                {
                    OutputDirectory = outputDirectory,
                    Views = "front,top",
                    Width = 64,
                    Height = 48,
                    TurntableFrames = 2,
                    Background = "#336699",
                });

                CollectionAssert.AreEqual(new[] { "front", "top", "turntable_00", "turntable_01" }, images.Select(image => image.View));
                foreach (var image in images)
                    AssertRenderedObjectOnBackground(image.Path, new Color32(0x33, 0x66, 0x99, 255));
                StringAssert.EndsWith("ReviewCube_turntable_01.png", images.Last().Path);
                Assert.AreEqual(rootCount, scene.rootCount, "The scene object must not be touched.");
            }
            finally
            {
                Object.DestroyImmediate(cube);
            }
        }

        static void AssertRenderedObjectOnBackground(string path, Color32 background)
        {
            var texture = new Texture2D(2, 2);
            try
            {
                Assert.IsTrue(texture.LoadImage(File.ReadAllBytes(path)), path);
                Assert.AreEqual(64, texture.width);
                Assert.AreEqual(48, texture.height);

                var corner = texture.GetPixel(0, 0);
                Assert.AreEqual(background.r / 255f, corner.r, 0.02f, "background red in " + path);
                Assert.AreEqual(background.g / 255f, corner.g, 0.02f, "background green in " + path);
                Assert.AreEqual(background.b / 255f, corner.b, 0.02f, "background blue in " + path);

                var center = texture.GetPixel(texture.width / 2, texture.height / 2);
                var differsFromBackground = Mathf.Abs(center.r - corner.r) + Mathf.Abs(center.g - corner.g) + Mathf.Abs(center.b - corner.b);
                Assert.Greater(differsFromBackground, 0.05f, "The object must be visible in the image centre of " + path);
            }
            finally
            {
                Object.DestroyImmediate(texture);
            }
        }
    }
}
