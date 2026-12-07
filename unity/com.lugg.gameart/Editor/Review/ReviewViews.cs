using System.Collections.Generic;
using UnityEngine;

namespace LuGG.GameArt.Editor
{
    /// <summary>
    /// A fixed camera direction. The object faces +Z (Unity's forward): the front camera stands on +Z, the right
    /// camera on +X. The top camera looks down with +Z at the top of the image.
    /// </summary>
    readonly struct ReviewView
    {
        internal string Name { get; }

        /// <summary>Unit vector from the object's centre towards the camera.</summary>
        internal Vector3 Direction { get; }

        internal Vector3 Up { get; }

        internal ReviewView(string name, Vector3 direction, Vector3 up)
        {
            Name = name;
            Direction = direction;
            Up = up;
        }

        /// <summary>Camera on a circle around the Y axis; azimuth 0 is the front, 90 the right side.</summary>
        internal static ReviewView Orbit(string name, float azimuth, float elevation)
        {
            var yaw = azimuth * Mathf.Deg2Rad;
            var pitch = elevation * Mathf.Deg2Rad;
            var direction = new Vector3(Mathf.Sin(yaw) * Mathf.Cos(pitch), Mathf.Sin(pitch), Mathf.Cos(yaw) * Mathf.Cos(pitch));
            return new ReviewView(name, direction, Vector3.up);
        }

        internal Quaternion CameraRotation => Quaternion.LookRotation(-Direction, Up);
    }

    static class ReviewViews
    {
        const int MinimumTurntableDigits = 2;

        static readonly Dictionary<string, ReviewView> Known = new Dictionary<string, ReviewView>
        {
            ["front"] = ReviewView.Orbit("front", 0f, 0f),
            ["back"] = ReviewView.Orbit("back", 180f, 0f),
            ["left"] = ReviewView.Orbit("left", 270f, 0f),
            ["right"] = ReviewView.Orbit("right", 90f, 0f),
            ["top"] = new ReviewView("top", Vector3.up, Vector3.forward),
            ["three_quarter"] = ReviewView.Orbit("three_quarter", ReviewDefaults.ThreeQuarterAzimuth, ReviewDefaults.ThreeQuarterElevation),
        };

        internal static List<ReviewView> Parse(string names)
        {
            var views = new List<ReviewView>();
            foreach (var name in ArgumentLists.SplitNames(names))
            {
                if (!Known.TryGetValue(name, out var view))
                    throw ArtCommandException.InvalidUsage($"--views: unknown view '{name}'; known views: {string.Join(", ", Known.Keys)}.");
                views.Add(view);
            }

            if (views.Count == 0)
                throw ArtCommandException.InvalidUsage("--views: the list is empty.");
            return views;
        }

        /// <summary>Views of one full turn around the Y axis, starting at the front.</summary>
        internal static List<ReviewView> Turntable(int frames)
        {
            var digits = Mathf.Max(MinimumTurntableDigits, (frames - 1).ToString().Length);
            var views = new List<ReviewView>();
            for (var i = 0; i < frames; i++)
                views.Add(ReviewView.Orbit($"turntable_{i.ToString("D" + digits)}", 360f * i / frames, ReviewDefaults.TurntableElevation));
            return views;
        }
    }
}
