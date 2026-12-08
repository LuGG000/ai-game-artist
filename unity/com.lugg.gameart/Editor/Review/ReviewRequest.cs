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

        [JsonProperty("path")]
        public string Path { get; set; }
    }
}
