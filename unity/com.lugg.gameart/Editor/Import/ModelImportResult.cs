using Newtonsoft.Json;

namespace LuGG.GameArt.Editor
{
    /// <summary>The result of <c>art import</c>: what was created and the measurements of the outcome.</summary>
    sealed class ModelImportResult
    {
        [JsonProperty("model_path")]
        public string ModelPath { get; set; }

        /// <summary>Null when no prefab was requested.</summary>
        [JsonProperty("prefab_path")]
        public string PrefabPath { get; set; }

        /// <summary>The uniform factor applied to the root scale; null when no target size was given.</summary>
        [JsonProperty("scale_factor")]
        public float? ScaleFactor { get; set; }

        [JsonProperty("collider")]
        public string Collider { get; set; }

        [JsonProperty("lod_levels")]
        public int LodLevels { get; set; }

        [JsonProperty("static")]
        public bool IsStatic { get; set; }

        /// <summary>Child objects that were turned from a rendered mesh into a mesh collider.</summary>
        [JsonProperty("collision_objects")]
        public int CollisionObjects { get; set; }

        /// <summary>The Animator Controller that was written; null when none was requested.</summary>
        [JsonProperty("animator_controller")]
        public string AnimatorController { get; set; }

        /// <summary>Names of the clips the controller plays, one state each.</summary>
        [JsonProperty("animation_clips")]
        public string[] AnimationClips { get; set; } = new string[0];

        /// <summary>Measurements of the prefab, or of the model asset when no prefab was requested.</summary>
        [JsonProperty("measurement")]
        public MeasurementDocument Measurement { get; set; }
    }
}
