using System.Collections.Generic;
using System.IO;
using Newtonsoft.Json;

namespace LuGG.GameArt.Editor
{
    /// <summary>The measurement document the toolkit's evaluator reads (docs/measurements.md).</summary>
    sealed class MeasurementDocument
    {
        internal const string UnitySource = "unity";

        [JsonProperty("asset")]
        public string Asset { get; }

        [JsonProperty("source")]
        public string Source => UnitySource;

        [JsonProperty("measurements")]
        public Dictionary<string, object> Measurements { get; } = new Dictionary<string, object>();

        internal MeasurementDocument(string asset)
        {
            Asset = asset;
        }

        internal void WriteTo(string absolutePath)
        {
            Directory.CreateDirectory(Path.GetDirectoryName(absolutePath));
            File.WriteAllText(absolutePath, JsonConvert.SerializeObject(this, Formatting.Indented));
        }
    }
}
