using System.Collections.Generic;
using System.Linq;
using UnityEditor;
using UnityEditor.Animations;
using UnityEngine;

namespace LuGG.GameArt.Editor
{
    /// <summary>The animation clips of a model: which ones an object can play, and a controller that plays them.</summary>
    static class AnimationClips
    {
        const string ControllerExtension = ".controller";
        const string PreviewPrefix = "__preview__"; // Clips an FBX importer keeps for its own preview.

        /// <summary>The clips the Animators of an object and its children can play, each once, in the order of their controllers.</summary>
        internal static List<AnimationClip> Playable(GameObject root)
        {
            return root.GetComponentsInChildren<Animator>(true)
                .Where(animator => animator.runtimeAnimatorController != null)
                .SelectMany(animator => animator.runtimeAnimatorController.animationClips)
                .Where(clip => clip != null)
                .Distinct()
                .ToList();
        }

        /// <summary>The clip of the state a controller of the object starts in; empty when there is none.</summary>
        internal static string DefaultClip(GameObject root)
        {
            foreach (var animator in root.GetComponentsInChildren<Animator>(true))
            {
                var controller = animator.runtimeAnimatorController as AnimatorController;
                var state = controller != null && controller.layers.Length > 0 ? controller.layers[0].stateMachine.defaultState : null;
                if (state != null && state.motion != null)
                    return state.motion.name;
            }

            return string.Empty;
        }

        /// <summary>The clips stored in a model file.</summary>
        internal static List<AnimationClip> OfModel(string modelPath)
        {
            return AssetDatabase.LoadAllAssetsAtPath(modelPath).OfType<AnimationClip>()
                .Where(clip => !clip.name.StartsWith(PreviewPrefix))
                .OrderBy(clip => clip.name, System.StringComparer.Ordinal)
                .ToList();
        }

        /// <summary>
        /// Writes an Animator Controller with one state per clip and no transitions, starting in the state of
        /// <paramref name="defaultClip"/>, and gives it to the Animator on <paramref name="root"/> (added when missing).
        /// When to change the state is the game's logic. A controller at the path is replaced.
        /// </summary>
        internal static AnimatorController Wire(GameObject root, List<AnimationClip> clips, string controllerPath, string defaultClip)
        {
            if (clips.Count == 0)
                throw ArtCommandException.Failed("--animator-controller: the model has no animation clips.");
            if (clips.All(clip => clip.name != defaultClip))
                throw ArtCommandException.InvalidUsage(
                    $"--animator-default: the model has no clip '{defaultClip}'; it has {string.Join(", ", clips.Select(clip => clip.name))}.");

            ArtPaths.EnsureAssetFolder(System.IO.Path.GetDirectoryName(controllerPath).Replace('\\', '/'));
            AssetDatabase.DeleteAsset(controllerPath);
            var controller = AnimatorController.CreateAnimatorControllerAtPath(controllerPath);
            var machine = controller.layers[0].stateMachine;
            foreach (var clip in clips)
            {
                var state = machine.AddState(clip.name);
                state.motion = clip;
                if (clip.name == defaultClip)
                    machine.defaultState = state;
            }

            var animator = root.GetComponent<Animator>();
            if (animator == null)
                animator = root.AddComponent<Animator>();
            animator.runtimeAnimatorController = controller;
            return controller;
        }

        internal static string ResolveControllerPath(string controllerPath)
        {
            var resolved = ArtPaths.ResolveAssetPath(controllerPath, "animator-controller");
            if (!resolved.EndsWith(ControllerExtension, System.StringComparison.OrdinalIgnoreCase))
                throw ArtCommandException.InvalidUsage($"--animator-controller must end with {ControllerExtension}.");
            return resolved;
        }

        /// <summary>The clip of that name among those the object can play; the error lists the names there are.</summary>
        internal static AnimationClip Find(GameObject root, string name)
        {
            var clips = Playable(root);
            var clip = clips.FirstOrDefault(candidate => candidate.name == name);
            if (clip == null)
                throw ArtCommandException.NotFound(clips.Count == 0
                    ? $"--clip: '{root.name}' has no Animator with a controller, so it can play no clip. Import it with --animator-controller."
                    : $"--clip: '{root.name}' cannot play '{name}'; it can play {string.Join(", ", clips.Select(candidate => candidate.name))}.");
            return clip;
        }
    }
}
