using System;
using UnityEditor.SceneManagement;
using UnityEngine.SceneManagement;

namespace LuGG.GameArt.Editor
{
    /// <summary>A preview scene that is closed on dispose, so nothing leaks into the project or the open scenes.</summary>
    sealed class PreviewSceneScope : IDisposable
    {
        internal Scene Scene { get; } = EditorSceneManager.NewPreviewScene();

        public void Dispose()
        {
            EditorSceneManager.ClosePreviewScene(Scene);
        }
    }
}
