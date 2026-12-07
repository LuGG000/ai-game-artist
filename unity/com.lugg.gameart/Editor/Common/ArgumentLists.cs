using System.Collections.Generic;
using System.Globalization;
using System.Linq;

namespace LuGG.GameArt.Editor
{
    /// <summary>Parses comma separated command arguments.</summary>
    static class ArgumentLists
    {
        internal static List<string> SplitNames(string text)
        {
            return text.Split(',').Select(part => part.Trim()).Where(part => part.Length > 0).ToList();
        }

        internal static float[] ParseNumbers(string text, string argument)
        {
            var numbers = new List<float>();
            foreach (var part in SplitNames(text))
            {
                if (!float.TryParse(part, NumberStyles.Float, CultureInfo.InvariantCulture, out var number))
                    throw ArtCommandException.InvalidUsage($"--{argument}: '{part}' is not a number.");
                numbers.Add(number);
            }

            if (numbers.Count == 0)
                throw ArtCommandException.InvalidUsage($"--{argument}: the list is empty.");
            return numbers.ToArray();
        }
    }
}
