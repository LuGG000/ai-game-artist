using UnityEngine;

namespace LuGG.GameArt.Editor
{
    /// <summary>
    /// Capture settings of the review rig. They describe how the object is photographed, not what it must look
    /// like, so they are not asset rules.
    /// </summary>
    static class ReviewDefaults
    {
        internal const string Views = "front,back,left,right,top,three_quarter";
        internal const int Width = 768;
        internal const int Height = 768;
        internal const int TurntableFrames = 0;
        internal const string Background = "#808080";
        internal const string Environment = ReviewEnvironment.Flat;

        internal const float VerticalFieldOfView = 30f;

        /// <summary>The object occupies this fraction of the limiting image dimension.</summary>
        internal const float FrameFill = 0.9f;

        internal const float ThreeQuarterAzimuth = 45f;
        internal const float ThreeQuarterElevation = 25f;
        internal const float TurntableElevation = 20f;

        internal static readonly Color Ambient = new Color(0.3f, 0.3f, 0.3f);

        /// <summary>Key and fill light rotations relative to the camera, so that every view is lit the same way.</summary>
        internal static readonly Quaternion KeyLightRotation = Quaternion.Euler(40f, 30f, 0f);
        internal static readonly Quaternion FillLightRotation = Quaternion.Euler(-15f, -60f, 0f);
        internal const float KeyLightIntensity = 1.2f;
        internal const float FillLightIntensity = 0.4f;
    }
}
