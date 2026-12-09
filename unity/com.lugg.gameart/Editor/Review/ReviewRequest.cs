using Newtonsoft.Json;
using UnityEngine;

namespace LuGG.GameArt.Editor
{
    /// <summary>What <c>art review</c> was asked to render.</summary>
    sealed class ReviewRequest
    {
        internal string OutputDirectory { get; set; }

        internal string Views { get; set; } = ReviewDefaults.Views;

        internal int Width { get; set; } = ReviewDefaults.Width;

        internal int Height { get; set; } = ReviewDefaults.Height;

        internal int TurntableFrames { get; set; } = ReviewDefaults.TurntableFrames;

        internal string Background { get; set; } = ReviewDefaults.Background;

        internal string Environment { get; set; } = ReviewDefaults.Environment;

        /// <summary>Name of the animation clip to render as strips of frames; null renders none.</summary>
        internal string Clip { get; set; }

        /// <summary>Frames a strip of the clip shows.</summary>
        internal int ClipFrames { get; set; }

        internal Color ParseBackground()
        {
            if (!ColorUtility.TryParseHtmlString(Background, out var color))
                throw ArtCommandException.InvalidUsage($"--background: '{Background}' is not a colour; use a hex colour such as #808080.");
            return color;
        }
    }

    /// <summary>One image written by <c>art review</c>.</summary>
    sealed class ReviewImage
    {
        [JsonProperty("view")]
        public string View { get; set; }

        /// <summary>The animation clip a strip shows; absent for a picture of the rest pose.</summary>
        [JsonProperty("clip", NullValueHandling = NullValueHandling.Ignore)]
        public string Clip { get; set; }

        [JsonProperty("path")]
        public string Path { get; set; }
    }
}
