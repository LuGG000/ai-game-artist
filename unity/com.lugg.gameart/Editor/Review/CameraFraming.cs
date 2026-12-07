using System.Collections.Generic;
using UnityEngine;

namespace LuGG.GameArt.Editor
{
    /// <summary>Places a perspective camera so that the bounds of the object fill the image.</summary>
    static class CameraFraming
    {
        /// <summary>
        /// Distance from the centre of <paramref name="bounds"/> at which every bounds corner is inside the frame
        /// for each of the camera <paramref name="rotations"/>. Passing all rotations of a turntable keeps the
        /// distance constant over the turn.
        /// </summary>
        internal static float Distance(Bounds bounds, IEnumerable<Quaternion> rotations, float verticalFieldOfView, float aspect, float fill)
        {
            var tanVertical = Mathf.Tan(verticalFieldOfView * 0.5f * Mathf.Deg2Rad) * fill;
            var tanHorizontal = tanVertical * aspect;
            var distance = 0f;
            foreach (var rotation in rotations)
            {
                var toCamera = Quaternion.Inverse(rotation);
                foreach (var corner in RendererBounds.Corners(bounds))
                {
                    var view = toCamera * (corner - bounds.center);
                    var needed = Mathf.Max(Mathf.Abs(view.x) / tanHorizontal, Mathf.Abs(view.y) / tanVertical) - view.z;
                    distance = Mathf.Max(distance, needed);
                }
            }

            return distance;
        }
    }
}
