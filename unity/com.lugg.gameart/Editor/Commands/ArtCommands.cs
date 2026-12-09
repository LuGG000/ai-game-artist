using System;
using Unity.Pipeline.Commands;

namespace LuGG.GameArt.Editor.Commands
{
    /// <summary>
    /// The <c>art</c> commands of the game art pipeline. They measure and act on their arguments and never judge:
    /// budgets and rules come from the game's art profile, evaluated by the toolkit's <c>gameart</c> package.
    /// </summary>
    static class ArtCommands
    {
        const string Group = "art";

        [CliGroupCommand(Group,
            "Measure a model asset (prefab, GLB or FBX under Assets) or a scene GameObject and return a measurement document " +
            "for the toolkit's evaluator. Judges nothing; the project and the open scenes are not modified. " +
            "Lengths are metres; bounds are those of an instance at the origin.",
            Tags = new[] { "assets" }, Effect = CommandEffect.Idempotent)]
        internal static ExitCode Measure(CommandContext cmd,
            [CliArg("asset", "Asset path starting with Assets/ (or Packages/), or the name or hierarchy path of a scene GameObject.", Required = true)] string asset,
            [CliArg("output", "Optional file to write the measurement document to, as JSON. Relative paths start at the project root.")] string output = null)
        {
            return Run(cmd, () =>
            {
                var document = ModelMeasurer.Measure(ModelSource.Resolve(asset));
                if (!string.IsNullOrEmpty(output))
                    document.WriteTo(ArtPaths.ToAbsolute(output));
                cmd.Result.Write(document);
            });
        }

        [CliGroupCommand(Group,
            "Copy a GLB, glTF or FBX file into the project and import it (GLB and glTF through glTFast). With prefab, also save a prefab variant of " +
            "the model with the requested settings; without it the other options are refused. Nothing is assumed: no scaling, no collider, " +
            "no LOD group, not static, no collision objects, no Animator Controller. LOD levels are the child objects named with the suffix _LOD0, _LOD1, ... Overwrites the files it wrote " +
            "on an earlier run, so it can be repeated. Not undoable via Ctrl+Z.",
            Tags = new[] { "assets/import" }, Effect = CommandEffect.Destructive)]
        internal static ExitCode Import(CommandContext cmd,
            [CliArg("source", "Absolute path of the GLB, glTF (self-contained) or FBX file to import.", Required = true)] string source,
            [CliArg("destination", "Asset path to import it to, e.g. Assets/Art/Crate/SM_Crate_01.glb. Keeps the extension of the source.", Required = true)] string destination,
            [CliArg("target-size", "Scale the prefab uniformly so that the largest side of its bounds equals this many metres. The factor applied is reported. Needs prefab.")] float? targetSize = null,
            [CliArg("prefab", "Asset path of the prefab variant to create, ending in .prefab.")] string prefab = null,
            [CliArg("collider", "Collider to add to the prefab: none, box (on the root), mesh or convex (on each mesh object). Needs prefab.")] ColliderKind collider = ColliderKind.None,
            [CliArg("lod-screen-heights", "Comma separated screen-relative transition heights, one per LOD level, decreasing, e.g. 0.6,0.3,0.1. Builds a LODGroup from the _LOD0, _LOD1, ... child objects. Needs prefab.")] string lodScreenHeights = null,
            [CliArg("static", "Mark the prefab and its children static. Needs prefab.")] bool isStatic = false,
            [CliArg("collision-objects", "Glob on the names of child objects that are collision meshes, e.g. *_COL. Each becomes a mesh collider on that object and is no longer rendered. Needs prefab.")] string collisionObjects = null,
            [CliArg("collision-convex", "Make the mesh colliders created by collision-objects convex.")] bool collisionConvex = false,
            [CliArg("animator-controller", "Asset path, ending in .controller, of an Animator Controller to write for the animation clips of the model: one state per clip, no transitions. The prefab's Animator gets it. Needs prefab and animator-default.")] string animatorController = null,
            [CliArg("animator-default", "Name of the clip the controller starts in.")] string animatorDefault = null)
        {
            return Run(cmd, () =>
            {
                var request = new ModelImportRequest
                {
                    Source = source,
                    Destination = destination,
                    PrefabPath = prefab,
                    TargetSize = targetSize,
                    Collider = collider,
                    LodScreenHeights = lodScreenHeights == null ? null : ArgumentLists.ParseNumbers(lodScreenHeights, "lod-screen-heights"),
                    MakeStatic = isStatic,
                    CollisionObjects = collisionObjects,
                    CollisionConvex = collisionConvex,
                    AnimatorController = animatorController,
                    AnimatorDefault = animatorDefault,
                };
                cmd.Result.Write(ModelImportService.Import(request));
            });
        }

        [CliGroupCommand(Group,
            "Render a model or scene GameObject isolated in a preview scene with its own lights, flat ambient colour and no shadows, so the images " +
            "do not depend on the open scene. Writes <name>_<view>.png per view and <name>_turntable_<nn>.png per turntable frame, auto-framed " +
            "from the bounds, and returns the files written. With clip, also writes <name>_<clip>_<view>.png per view: clip-frames frames of that " +
            "animation clip side by side, from a camera that holds the whole clip. The object faces +Z: front is the camera on +Z, right on +X, top looks down with +Z up.",
            Tags = new[] { "capture" }, Effect = CommandEffect.Idempotent)]
        internal static ExitCode Review(CommandContext cmd,
            [CliArg("asset", "Asset path starting with Assets/ (or Packages/), or the name or hierarchy path of a scene GameObject.", Required = true)] string asset,
            [CliArg("output-dir", "Directory to write the PNG files to. Relative paths start at the project root.", Required = true)] string outputDir,
            [CliArg("views", "Comma separated views: front, back, left, right, top, three_quarter.")] string views = ReviewDefaults.Views,
            [CliArg("width", "Image width in pixels.")] int width = ReviewDefaults.Width,
            [CliArg("height", "Image height in pixels.")] int height = ReviewDefaults.Height,
            [CliArg("turntable-frames", "Number of turntable frames for one turn around the Y axis; 0 writes none.")] int turntableFrames = ReviewDefaults.TurntableFrames,
            [CliArg("background", "Background colour as a hex colour, e.g. #808080.")] string background = ReviewDefaults.Background,
            [CliArg("environment", "What the asset can reflect: flat (nothing; metal looks grey) or studio (a grey sky with a bright band at the horizon and a dark ground).")] string environment = ReviewDefaults.Environment,
            [CliArg("clip", "Name of an animation clip the asset's Animator can play; needs clip-frames.")] string clip = null,
            [CliArg("clip-frames", "Frames of the clip a strip shows, spread evenly from its start to its end; at least 2.")] int clipFrames = 0)
        {
            return Run(cmd, () =>
            {
                var request = new ReviewRequest
                {
                    OutputDirectory = outputDir,
                    Views = views,
                    Width = width,
                    Height = height,
                    TurntableFrames = turntableFrames,
                    Background = background,
                    Environment = environment,
                    Clip = clip,
                    ClipFrames = clipFrames,
                };
                foreach (var image in ReviewRenderer.Render(ModelSource.Resolve(asset), request))
                    cmd.Result.WriteRecord(image);
            });
        }

        static ExitCode Run(CommandContext cmd, Action action)
        {
            try
            {
                action();
                return ExitCode.Success;
            }
            catch (ArtCommandException exception)
            {
                cmd.Log.Error(exception.Message);
                return exception.Code;
            }
        }
    }
}
