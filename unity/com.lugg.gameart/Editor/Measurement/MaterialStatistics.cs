using System.Collections.Generic;
using UnityEngine;

namespace LuGG.GameArt.Editor
{
    /// <summary>The distinct materials, shaders and textures of a set of renderers, and how many material slots are broken.</summary>
    sealed class MaterialStatistics
    {
        const string ErrorShaderName = "Hidden/InternalErrorShader";

        internal List<Material> Materials { get; } = new List<Material>();

        internal List<Texture> Textures { get; } = new List<Texture>();

        /// <summary>Renderer slots that are null or render with the error shader.</summary>
        internal int MissingSlots { get; private set; }

        internal static MaterialStatistics Collect(Renderer[] renderers)
        {
            var statistics = new MaterialStatistics();
            var seenMaterials = new HashSet<Material>();
            var seenTextures = new HashSet<Texture>();
            foreach (var renderer in renderers)
            {
                foreach (var material in renderer.sharedMaterials)
                {
                    if (material == null || material.shader == null || material.shader.name == ErrorShaderName)
                        statistics.MissingSlots++;
                    if (material == null)
                        continue;

                    if (seenMaterials.Add(material))
                        statistics.Materials.Add(material);
                    foreach (var texture in TexturesOf(material))
                        if (seenTextures.Add(texture))
                            statistics.Textures.Add(texture);
                }
            }

            return statistics;
        }

        static IEnumerable<Texture> TexturesOf(Material material)
        {
            if (material.shader == null)
                yield break;
            foreach (var property in material.GetTexturePropertyNames())
            {
                var texture = material.GetTexture(property);
                if (texture != null)
                    yield return texture;
            }
        }
    }
}
