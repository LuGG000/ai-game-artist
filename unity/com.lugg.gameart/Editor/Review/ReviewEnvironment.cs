using UnityEngine;
using UnityEngine.Rendering;

namespace LuGG.GameArt.Editor
{
    /// <summary>
    /// What the asset can reflect in a review image. Flat has nothing, so metal and glossy paint look grey. Studio
    /// is a grey sky with a bright band at the horizon and a dark ground, the same ramp the Blender review
    /// pictures use (<c>gameart/blender/look.py</c>). It is part of the photo rig, not of what an asset must look
    /// like.
    /// </summary>
    static class ReviewEnvironment
    {
        internal const string Flat = "flat";
        internal const string Studio = "studio";

        const int FaceSize = 64;
        const float ProbeSize = 1e5f;

        /// <summary>Linear grey by height of the direction: 0 straight down, 0.5 the horizon, 1 straight up.</summary>
        static readonly Vector2[] StudioRamp =
        {
            new Vector2(0f, 0.08f), new Vector2(0.47f, 0.12f), new Vector2(0.5f, 1.6f), new Vector2(0.6f, 1.6f),
            new Vector2(0.68f, 0.45f), new Vector2(1f, 0.3f),
        };

        internal static void Validate(string environment)
        {
            if (environment != Flat && environment != Studio)
                throw ArtCommandException.InvalidUsage($"--environment: '{environment}' is not one of {Flat}, {Studio}.");
        }

        /// <summary>The grey of the studio environment in a direction.</summary>
        internal static float StudioValue(Vector3 direction)
        {
            var height = 0.5f + 0.5f * direction.normalized.y;
            for (var index = 1; index < StudioRamp.Length; index++)
            {
                var low = StudioRamp[index - 1];
                var high = StudioRamp[index];
                if (height <= high.x)
                    return Mathf.Lerp(low.y, high.y, Mathf.InverseLerp(low.x, high.x, height));
            }

            return StudioRamp[StudioRamp.Length - 1].y;
        }

        /// <summary>
        /// A reflection probe that holds the studio environment and reaches every renderer. The caller destroys
        /// the returned cubemap; the probe object belongs to the scene it is added to.
        /// </summary>
        internal static GameObject CreateStudioProbe(out Cubemap cubemap)
        {
            cubemap = new Cubemap(FaceSize, TextureFormat.RGBAHalf, true) { name = "GameArtReviewStudio" };
            var faces = new[]
            {
                CubemapFace.PositiveX, CubemapFace.NegativeX, CubemapFace.PositiveY, CubemapFace.NegativeY,
                CubemapFace.PositiveZ, CubemapFace.NegativeZ,
            };
            var pixels = new Color[FaceSize * FaceSize];
            foreach (var face in faces)
            {
                for (var row = 0; row < FaceSize; row++)
                {
                    for (var column = 0; column < FaceSize; column++)
                    {
                        var u = (column + 0.5f) / FaceSize * 2f - 1f;
                        var v = (row + 0.5f) / FaceSize * 2f - 1f;
                        var value = StudioValue(Direction(face, u, v));
                        pixels[row * FaceSize + column] = new Color(value, value, value, 1f);
                    }
                }

                cubemap.SetPixels(pixels, face);
            }

            cubemap.Apply(true);

            var holder = new GameObject("GameArtReviewEnvironment");
            var probe = holder.AddComponent<ReflectionProbe>();
            probe.mode = ReflectionProbeMode.Custom;
            probe.customBakedTexture = cubemap;
            probe.size = Vector3.one * ProbeSize;
            probe.boxProjection = false;
            probe.hdr = true;
            return holder;
        }

        /// <summary>Direction of a face texel; u runs to the right and v down, both from -1 to 1.</summary>
        static Vector3 Direction(CubemapFace face, float u, float v)
        {
            switch (face)
            {
                case CubemapFace.PositiveX: return new Vector3(1f, -v, -u);
                case CubemapFace.NegativeX: return new Vector3(-1f, -v, u);
                case CubemapFace.PositiveY: return new Vector3(u, 1f, v);
                case CubemapFace.NegativeY: return new Vector3(u, -1f, -v);
                case CubemapFace.PositiveZ: return new Vector3(u, -v, 1f);
                default: return new Vector3(-u, -v, -1f);
            }
        }
    }
}
