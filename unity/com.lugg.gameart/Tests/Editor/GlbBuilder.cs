using System;
using System.IO;
using System.Linq;
using System.Text;

namespace LuGG.GameArt.Editor.Tests
{
    /// <summary>Writes a minimal GLB: a one metre cube whose pivot is at the centre of its base, once per child node.</summary>
    static class GlbBuilder
    {
        const uint Magic = 0x46546C67;
        const uint JsonChunk = 0x4E4F534A;
        const uint BinaryChunk = 0x004E4942;

        static readonly float[] Positions =
        {
            -0.5f, 0f, -0.5f, 0.5f, 0f, -0.5f, 0.5f, 1f, -0.5f, -0.5f, 1f, -0.5f,
            -0.5f, 0f, 0.5f, 0.5f, 0f, 0.5f, 0.5f, 1f, 0.5f, -0.5f, 1f, 0.5f,
        };

        static readonly ushort[] Indices =
        {
            0, 2, 1, 0, 3, 2, 4, 5, 6, 4, 6, 7, 0, 1, 5, 0, 5, 4,
            3, 7, 6, 3, 6, 2, 0, 4, 7, 0, 7, 3, 1, 2, 6, 1, 6, 5,
        };

        /// <summary>
        /// Without <paramref name="childNames"/> the file holds one node named "Model". With them, a root node "Model"
        /// holds one child per name, each rendering the cube.
        /// </summary>
        internal static void Write(string path, params string[] childNames)
        {
            var binary = new MemoryStream();
            var writer = new BinaryWriter(binary);
            foreach (var position in Positions)
                writer.Write(position);
            foreach (var index in Indices)
                writer.Write(index);

            var nodes = childNames.Length == 0
                ? "{\"name\":\"Model\",\"mesh\":0}"
                : "{\"name\":\"Model\",\"children\":[" + string.Join(",", childNames.Select((_, i) => i + 1)) + "]}," +
                  string.Join(",", childNames.Select(name => "{\"name\":\"" + name + "\",\"mesh\":0}"));
            var json = "{\"asset\":{\"version\":\"2.0\"},\"scene\":0,\"scenes\":[{\"nodes\":[0]}]," +
                       "\"nodes\":[" + nodes + "]," +
                       "\"meshes\":[{\"primitives\":[{\"attributes\":{\"POSITION\":0},\"indices\":1}]}]," +
                       "\"accessors\":[{\"bufferView\":0,\"componentType\":5126,\"count\":8,\"type\":\"VEC3\",\"min\":[-0.5,0,-0.5],\"max\":[0.5,1,0.5]}," +
                       "{\"bufferView\":1,\"componentType\":5123,\"count\":" + Indices.Length + ",\"type\":\"SCALAR\"}]," +
                       "\"bufferViews\":[{\"buffer\":0,\"byteOffset\":0,\"byteLength\":" + Positions.Length * sizeof(float) + ",\"target\":34962}," +
                       "{\"buffer\":0,\"byteOffset\":" + Positions.Length * sizeof(float) + ",\"byteLength\":" + Indices.Length * sizeof(ushort) + ",\"target\":34963}]," +
                       "\"buffers\":[{\"byteLength\":" + binary.Length + "}]}";

            var jsonBytes = Pad(Encoding.UTF8.GetBytes(json), (byte)' ');
            var binaryBytes = Pad(binary.ToArray(), 0);
            using (var file = new BinaryWriter(File.Create(path)))
            {
                file.Write(Magic);
                file.Write(2u);
                file.Write((uint)(12 + 8 + jsonBytes.Length + 8 + binaryBytes.Length));
                file.Write((uint)jsonBytes.Length);
                file.Write(JsonChunk);
                file.Write(jsonBytes);
                file.Write((uint)binaryBytes.Length);
                file.Write(BinaryChunk);
                file.Write(binaryBytes);
            }
        }

        static byte[] Pad(byte[] bytes, byte filler)
        {
            var padded = new byte[(bytes.Length + 3) / 4 * 4];
            Array.Copy(bytes, padded, bytes.Length);
            for (var i = bytes.Length; i < padded.Length; i++)
                padded[i] = filler;
            return padded;
        }
    }
}
