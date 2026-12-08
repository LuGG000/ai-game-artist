using System.Collections.Generic;
using System.IO;
using System.Linq;
using UnityEditor;
using UnityEngine;
using Object = UnityEngine.Object;

namespace LuGG.GameArt.Editor
{
    /// <summary>
    /// Renders a model isolated in a preview scene with its own lights and a flat ambient colour, so the images
    /// do not depend on the lights, skybox, post-processing or shadow settings of the open scene or the project.
    /// </summary>
    static class ReviewRenderer
    {
        const float NearClipFraction = 0.02f;
        const float FarClipRadii = 2f;

        internal static List<ReviewImage> Render(ModelSource source, ReviewRequest request)
        {
            if (request.Width <= 0 || request.Height <= 0)
                throw ArtCommandException.InvalidUsage("--width and --height must be greater than zero.");
            if (request.TurntableFrames < 0)
                throw ArtCommandException.InvalidUsage("--turntable-frames must not be negative.");

            var views = ReviewViews.Parse(request.Views);
            var turntable = ReviewViews.Turntable(request.TurntableFrames);
            var background = request.ParseBackground();
            ReviewEnvironment.Validate(request.Environment);
            var directory = ArtPaths.ToAbsolute(request.OutputDirectory);
            Directory.CreateDirectory(directory);

            // Shaders compiled asynchronously draw nothing until they are ready, which would give empty images.
            var asyncCompilationAllowed = ShaderUtil.allowAsyncCompilation;
            ShaderUtil.allowAsyncCompilation = false;
            try
            {
                return RenderImages(source, request, views, turntable, background, directory);
            }
            finally
            {
                ShaderUtil.allowAsyncCompilation = asyncCompilationAllowed;
            }
        }

        static List<ReviewImage> RenderImages(ModelSource source, ReviewRequest request, List<ReviewView> views,
            List<ReviewView> turntable, Color background, string directory)
        {
            var rig = new PreviewRenderUtility();
            Cubemap environment = null;
            try
            {
                var bounds = PlaceModel(rig, source);
                ConfigureRig(rig, background);
                if (request.Environment == ReviewEnvironment.Studio)
                    rig.AddSingleGO(ReviewEnvironment.CreateStudioProbe(out environment));

                var aspect = (float)request.Width / request.Height;
                var turntableDistance = Distance(bounds, turntable, aspect);
                var images = new List<ReviewImage>();
                foreach (var view in views)
                    images.Add(Capture(rig, bounds, view, Distance(bounds, new[] { view }, aspect), request, directory, source.Name));
                foreach (var view in turntable)
                    images.Add(Capture(rig, bounds, view, turntableDistance, request, directory, source.Name));
                return images;
            }
            finally
            {
                rig.Cleanup();
                if (environment != null)
                    Object.DestroyImmediate(environment);
            }
        }

        /// <summary>Moves a copy of the model into the rig's scene and returns its bounds.</summary>
        static Bounds PlaceModel(PreviewRenderUtility rig, ModelSource source)
        {
            GameObject instance;
            using (var staging = new PreviewSceneScope())
            {
                instance = source.Instantiate(staging.Scene);
                rig.AddSingleGO(instance);
            }

            var renderers = instance.GetComponentsInChildren<Renderer>(true);
            if (renderers.Length == 0)
                throw ArtCommandException.Failed($"'{source.Name}' has no renderers to review.");
            return RendererBounds.World(renderers);
        }

        static float Distance(Bounds bounds, IEnumerable<ReviewView> views, float aspect)
        {
            return CameraFraming.Distance(bounds, views.Select(view => view.CameraRotation),
                ReviewDefaults.VerticalFieldOfView, aspect, ReviewDefaults.FrameFill);
        }

        static void ConfigureRig(PreviewRenderUtility rig, Color background)
        {
            rig.ambientColor = ReviewDefaults.Ambient;
            rig.camera.fieldOfView = ReviewDefaults.VerticalFieldOfView;
            rig.camera.clearFlags = CameraClearFlags.SolidColor;
            rig.camera.backgroundColor = background;

            ConfigureLight(rig.lights[0], ReviewDefaults.KeyLightIntensity);
            ConfigureLight(rig.lights[1], ReviewDefaults.FillLightIntensity);
        }

        static void ConfigureLight(Light light, float intensity)
        {
            light.type = LightType.Directional;
            light.color = Color.white;
            light.intensity = intensity;
            light.shadows = LightShadows.None;
        }

        static ReviewImage Capture(PreviewRenderUtility rig, Bounds bounds, ReviewView view, float distance,
            ReviewRequest request, string directory, string name)
        {
            var rotation = view.CameraRotation;
            rig.camera.transform.SetPositionAndRotation(bounds.center + view.Direction * distance, rotation);
            rig.camera.nearClipPlane = distance * NearClipFraction;
            rig.camera.farClipPlane = distance + bounds.extents.magnitude * FarClipRadii;
            rig.lights[0].transform.rotation = rotation * ReviewDefaults.KeyLightRotation;
            rig.lights[1].transform.rotation = rotation * ReviewDefaults.FillLightRotation;

            rig.BeginStaticPreview(new Rect(0, 0, request.Width, request.Height));
            rig.Render(true, false);
            var texture = rig.EndStaticPreview();

            var path = Path.Combine(directory, $"{FileSafe(name)}_{view.Name}.png");
            File.WriteAllBytes(path, texture.EncodeToPNG());
            Object.DestroyImmediate(texture);
            return new ReviewImage { View = view.Name, Path = path.Replace('\\', '/') };
        }

        static string FileSafe(string name)
        {
            var invalid = Path.GetInvalidFileNameChars();
            return string.Concat(name.Select(character => invalid.Contains(character) ? '_' : character));
        }
    }
}
