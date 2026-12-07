using System;
using Unity.Pipeline.Commands;

namespace LuGG.GameArt.Editor
{
    /// <summary>An expected failure of an art command; carries the exit code the command returns.</summary>
    sealed class ArtCommandException : Exception
    {
        internal ExitCode Code { get; }

        ArtCommandException(ExitCode code, string message) : base(message)
        {
            Code = code;
        }

        internal static ArtCommandException InvalidUsage(string message) => new ArtCommandException(ExitCode.InvalidUsage, message);

        internal static ArtCommandException NotFound(string message) => new ArtCommandException(ExitCode.NotFound, message);

        internal static ArtCommandException Failed(string message) => new ArtCommandException(ExitCode.Failed, message);
    }
}
