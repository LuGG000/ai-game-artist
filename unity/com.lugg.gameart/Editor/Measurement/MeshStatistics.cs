using System.Collections.Generic;
using UnityEngine;
using UnityEngine.Rendering;

namespace LuGG.GameArt.Editor
{
    /// <summary>Counts of the meshes that an object renders, read from the mesh assets without making them readable.</summary>
    static class MeshStatistics
    {
        const int UvChannelCount = 8;

        /// <summary>One entry per mesh instance: every MeshFilter and SkinnedMeshRenderer with a mesh.</summary>
        internal static List<Mesh> Collect(GameObject root)
        {
            var meshes = new List<Mesh>();
            foreach (var filter in root.GetComponentsInChildren<MeshFilter>(true))
                if (filter.sharedMesh != null)
                    meshes.Add(filter.sharedMesh);
            foreach (var skinned in root.GetComponentsInChildren<SkinnedMeshRenderer>(true))
                if (skinned.sharedMesh != null)
                    meshes.Add(skinned.sharedMesh);
            return meshes;
        }

        internal static int Triangles(Mesh mesh)
        {
            var triangles = 0;
            for (var subMesh = 0; subMesh < mesh.subMeshCount; subMesh++)
            {
                var indices = (int)mesh.GetIndexCount(subMesh);
                switch (mesh.GetTopology(subMesh))
                {
                    case MeshTopology.Triangles:
                        triangles += indices / 3;
                        break;
                    case MeshTopology.Quads:
                        triangles += indices / 4 * 2;
                        break;
                }
            }

            return triangles;
        }

        internal static int UvChannels(Mesh mesh)
        {
            var channels = 0;
            for (var i = 0; i < UvChannelCount; i++)
                if (mesh.HasVertexAttribute(VertexAttribute.TexCoord0 + i))
                    channels++;
            return channels;
        }

        internal static bool HasLightmapUvs(Mesh mesh) => mesh.HasVertexAttribute(VertexAttribute.TexCoord1);

        internal static bool HasTangents(Mesh mesh) => mesh.HasVertexAttribute(VertexAttribute.Tangent);

        internal static bool HasVertexColors(Mesh mesh) => mesh.HasVertexAttribute(VertexAttribute.Color);
    }
}
