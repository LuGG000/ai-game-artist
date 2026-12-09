using System;
using System.Linq;
using UnityEngine;

namespace LuGG.GameArt.Editor
{
    /// <summary>
    /// Measures an instantiated model. It only reports numbers; which numbers are acceptable is decided by the
    /// game's art profile. Lengths are metres.
    /// </summary>
    static class ModelMeasurer
    {
        const int Precision = 6;

        /// <summary>Measures a copy of the model in a preview scene that is closed afterwards.</summary>
        internal static MeasurementDocument Measure(ModelSource source)
        {
            using (var preview = new PreviewSceneScope())
                return Measure(source.Instantiate(preview.Scene), source.Name, source.Importer);
        }

        /// <summary>
        /// Measures <paramref name="root"/> where it stands: the bounds are the world-space renderer bounds and the pivot
        /// is the position of <paramref name="root"/>, so callers place the instance at the origin first.
        /// </summary>
        internal static MeasurementDocument Measure(GameObject root, string name, string importer)
        {
            var renderers = root.GetComponentsInChildren<Renderer>(true);
            var meshes = MeshStatistics.Collect(root);
            var materials = MaterialStatistics.Collect(renderers);
            var colliders = root.GetComponentsInChildren<Collider>(true);
            var skinned = root.GetComponentsInChildren<SkinnedMeshRenderer>(true);
            var lodGroups = root.GetComponentsInChildren<LODGroup>(true);

            var textureSizes = materials.Textures.Select(texture => Math.Max(texture.width, texture.height)).ToList();
            var bounds = RendererBounds.World(renderers);
            var pivot = root.transform.position;
            var toCenter = bounds.center - pivot;

            var document = new MeasurementDocument(name);
            var values = document.Measurements;
            values["name"] = name;
            values["triangles"] = meshes.Sum(MeshStatistics.Triangles);
            values["vertices"] = meshes.Sum(mesh => mesh.vertexCount);
            values["meshes"] = meshes.Count;
            values["submeshes"] = meshes.Sum(mesh => mesh.subMeshCount);
            values["renderers"] = renderers.Length;
            values["materials"] = materials.Materials.Count;
            values["material_names"] = materials.Materials.Select(material => material.name).ToList();
            values["shader_names"] = materials.Materials.Where(material => material.shader != null)
                .Select(material => material.shader.name).Distinct().ToList();
            values["texture_count"] = materials.Textures.Count;
            values["texture_sizes"] = textureSizes;
            values["texture_max_size"] = textureSizes.Count == 0 ? 0 : textureSizes.Max();
            values["textures_non_power_of_two"] = materials.Textures.Count(IsNonPowerOfTwo);
            values["bounds_x"] = Metres(bounds.size.x);
            values["bounds_y"] = Metres(bounds.size.y);
            values["bounds_z"] = Metres(bounds.size.z);
            values["bounds_max"] = Metres(Mathf.Max(bounds.size.x, bounds.size.y, bounds.size.z));
            values["pivot_to_lowest_point"] = Metres(bounds.min.y - pivot.y);
            values["pivot_to_center_xz"] = Metres(new Vector2(toCenter.x, toCenter.z).magnitude);
            values["uv_sets_max"] = meshes.Count == 0 ? 0 : meshes.Max(MeshStatistics.UvChannels);
            values["has_uv2"] = meshes.Count > 0 && meshes.All(MeshStatistics.HasLightmapUvs);
            values["has_tangents"] = meshes.Count > 0 && meshes.All(MeshStatistics.HasTangents);
            values["has_vertex_colors"] = meshes.Count > 0 && meshes.All(MeshStatistics.HasVertexColors);
            values["colliders"] = colliders.Length;
            values["collider_types"] = colliders.Select(collider => collider.GetType().Name).Distinct().OrderBy(type => type, StringComparer.Ordinal).ToList();
            values["lod_levels"] = lodGroups.Length == 0 ? 0 : lodGroups.Max(group => group.lodCount);
            values["skinned_meshes"] = skinned.Length;
            values["bones"] = skinned.SelectMany(renderer => renderer.bones).Where(bone => bone != null).Distinct().Count();
            values["blend_shapes"] = skinned.Where(renderer => renderer.sharedMesh != null).Sum(renderer => renderer.sharedMesh.blendShapeCount);
            var clips = AnimationClips.Playable(root);
            values["animation_clips"] = clips.Count;
            values["animation_clip_names"] = clips.Select(clip => clip.name).ToList();
            values["animation_clip_seconds"] = clips.Select(clip => Math.Round(clip.length, Precision)).ToList();
            values["animation_default_clip"] = AnimationClips.DefaultClip(root);
            values["meshes_readable"] = meshes.Count(mesh => mesh.isReadable);
            values["importer"] = importer;
            values["missing_materials"] = materials.MissingSlots;
            return document;
        }

        /// <summary>Rounds float noise (about a micrometre) so that a one metre cube reports 1 and not 0.9999999.</summary>
        static double Metres(float value) => Math.Round(value, Precision);

        static bool IsNonPowerOfTwo(Texture texture) => !Mathf.IsPowerOfTwo(texture.width) || !Mathf.IsPowerOfTwo(texture.height);
    }
}
