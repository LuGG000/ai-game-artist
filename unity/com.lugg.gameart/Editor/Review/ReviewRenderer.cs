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
        const int MinimumClipFrames = 2;

        internal static List<ReviewImage> Render(ModelSource source, ReviewRequest request)
        {
            if (request.Width <= 0 || request.Height <= 0)
                throw ArtCommandException.InvalidUsage("--width and --height must be greater than zero.");
            if (request.TurntableFrames < 0)
                throw ArtCommandException.InvalidUsage("--turntable-frames must not be negative.");
            if (request.Clip == null ? request.ClipFrames != 0 : request.ClipFrames < MinimumClipFrames)
                throw ArtCommandException.InvalidUsage($"--clip and --clip-frames are given together, with at least {MinimumClipFrames} frames.");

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
                var instance = PlaceModel(rig, source);
                var renderers = instance.GetComponentsInChildren<Renderer>(true);
                var bounds = RendererBounds.World(renderers);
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
                if (request.Clip != null)
                    images.AddRange(CaptureClip(rig, instance, renderers, views, request, directory, source.Name));
                return images;
            }
            finally
            {
                rig.Cleanup();
                if (environment != null)
                    Object.DestroyImmediate(environment);
            }
        }

        /// <summary>Moves a copy of the model into the rig's scene and returns it.</summary>
        static GameObject PlaceModel(PreviewRenderUtility rig, ModelSource source)
        {
            GameObject instance;
            using (var staging = new PreviewSceneScope())
            {
                instance = source.Instantiate(staging.Scene);
                rig.AddSingleGO(instance);
            }

            if (instance.GetComponentsInChildren<Renderer>(true).Length == 0)
                throw ArtCommandException.Failed($"'{source.Name}' has no renderers to review.");
            return instance;
        }

        /// <summary>
        /// Renders frames of a clip side by side, one strip per view. The camera of a view holds the bounds of every
        /// frame and does not move, so movement shows as movement. A skinned mesh is baked in the pose of each frame
        /// and drawn as a plain mesh: the renderer itself does not follow several poses within one command (seen on
        /// a figure with 19 bones, whose frames all showed one pose).
        /// </summary>
        static List<ReviewImage> CaptureClip(PreviewRenderUtility rig, GameObject instance, Renderer[] renderers,
            List<ReviewView> views, ReviewRequest request, string directory, string name)
        {
            var clip = AnimationClips.Find(instance, request.Clip);
            var animated = instance.GetComponentsInChildren<Animator>(true)
                .First(animator => animator.runtimeAnimatorController != null && animator.runtimeAnimatorController.animationClips.Contains(clip))
                .gameObject;
            var times = Enumerable.Range(0, request.ClipFrames).Select(frame => clip.length * frame / (request.ClipFrames - 1)).ToList();
            var skinned = renderers.OfType<SkinnedMeshRenderer>().Where(renderer => renderer.sharedMesh != null).ToList();
            foreach (var renderer in skinned)
                renderer.forceRenderingOff = true;

            clip.SampleAnimation(animated, times[0]);
            var bounds = RendererBounds.World(renderers);
            foreach (var time in times.Skip(1))
            {
                clip.SampleAnimation(animated, time);
                bounds.Encapsulate(RendererBounds.World(renderers));
            }

            var aspect = (float)request.Width / request.Height;
            var images = new List<ReviewImage>();
            foreach (var view in views)
            {
                var distance = Distance(bounds, new[] { view }, aspect);
                var strip = new Texture2D(request.Width * times.Count, request.Height, TextureFormat.RGBA32, false);
                for (var frame = 0; frame < times.Count; frame++)
                {
                    clip.SampleAnimation(animated, times[frame]);
                    var baked = skinned.Select(Bake).ToList();
                    var picture = Shoot(rig, bounds, view, distance, request, () =>
                    {
                        for (var index = 0; index < skinned.Count; index++)
                            Draw(rig, baked[index], skinned[index]);
                    });
                    strip.SetPixels(frame * request.Width, 0, request.Width, request.Height, picture.GetPixels());
                    Object.DestroyImmediate(picture);
                    foreach (var mesh in baked)
                        Object.DestroyImmediate(mesh);
                }

                strip.Apply();
                var path = Path.Combine(directory, $"{FileSafe(name)}_{FileSafe(clip.name)}_{view.Name}.png");
                File.WriteAllBytes(path, strip.EncodeToPNG());
                Object.DestroyImmediate(strip);
                images.Add(new ReviewImage { View = view.Name, Clip = clip.name, Path = path.Replace('\\', '/') });
            }

            return images;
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

        static Mesh Bake(SkinnedMeshRenderer renderer)
        {
            var mesh = new Mesh();
            renderer.BakeMesh(mesh, true);
            return mesh;
        }

        static void Draw(PreviewRenderUtility rig, Mesh mesh, SkinnedMeshRenderer renderer)
        {
            var materials = renderer.sharedMaterials;
            for (var submesh = 0; submesh < mesh.subMeshCount && submesh < materials.Length; submesh++)
            {
                if (materials[submesh] != null)
                    rig.DrawMesh(mesh, renderer.transform.localToWorldMatrix, materials[submesh], submesh);
            }
        }

        static ReviewImage Capture(PreviewRenderUtility rig, Bounds bounds, ReviewView view, float distance,
            ReviewRequest request, string directory, string name)
        {
            var texture = Shoot(rig, bounds, view, distance, request);
            var path = Path.Combine(directory, $"{FileSafe(name)}_{view.Name}.png");
            File.WriteAllBytes(path, texture.EncodeToPNG());
            Object.DestroyImmediate(texture);
            return new ReviewImage { View = view.Name, Path = path.Replace('\\', '/') };
        }

        /// <summary>
        /// Renders the model as it stands from a view; the caller destroys the texture. <paramref name="draw"/> adds
        /// meshes to this one picture.
        /// </summary>
        static Texture2D Shoot(PreviewRenderUtility rig, Bounds bounds, ReviewView view, float distance, ReviewRequest request,
            System.Action draw = null)
        {
            var rotation = view.CameraRotation;
            rig.camera.transform.SetPositionAndRotation(bounds.center + view.Direction * distance, rotation);
            rig.camera.nearClipPlane = distance * NearClipFraction;
            rig.camera.farClipPlane = distance + bounds.extents.magnitude * FarClipRadii;
            rig.lights[0].transform.rotation = rotation * ReviewDefaults.KeyLightRotation;
            rig.lights[1].transform.rotation = rotation * ReviewDefaults.FillLightRotation;

            rig.BeginStaticPreview(new Rect(0, 0, request.Width, request.Height));
            draw?.Invoke();
            rig.Render(true, false);
            return rig.EndStaticPreview();
        }

        static string FileSafe(string name)
        {
            var invalid = Path.GetInvalidFileNameChars();
            return string.Concat(name.Select(character => invalid.Contains(character) ? '_' : character));
        }
    }
}
