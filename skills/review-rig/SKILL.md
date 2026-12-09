---
name: review-rig
description: Renders a 3D asset in Unity isolated from the open scene, with fixed cameras and neutral lighting, using `art review`, and inspects the resulting images. Use to look at a model's shape, texture and proportions, to compare versions, or when screenshots in a scene show shading that may come from the scene itself.
---

# Review rig

`art review` renders the object alone in a preview scene with its own key and fill light, a flat ambient colour and
no shadows. The open scene's lights, skybox, post-processing and shadow settings have no influence, so the same asset
gives the same picture in every project. Use it instead of scene screenshots whenever the question is about the asset.

## Steps

1. Make sure the Editor is open on the project and the package is installed:
   ```
   export UNITY_PROJECT_PATH=<project path>
   unity status --until-ready
   unity command art
   ```
2. Render. `--asset` is an asset path under `Assets/` or the name or hierarchy path of a scene object (a copy is
   rendered; the scene is not touched). `--output-dir` is created if needed:
   ```
   unity command art review --asset Assets/<folder>/<name>.prefab --output-dir <dir> [--views front,back,left,right,top,three_quarter] [--width <px>] [--height <px>] [--turntable-frames <n>] [--background <hex>] [--clip <name> --clip-frames <n>]
   ```
   The result lists the files written: `<name>_<view>.png` per view and `<name>_turntable_<nn>.png` per turntable
   frame (one turn around the vertical axis, starting at the front). With `--clip`, also
   `<name>_<clip>_<view>.png` per view: `--clip-frames` frames of that animation clip side by side, from a
   camera that holds the whole clip. The prefab needs an Animator Controller that plays the clip
   (`art import --animator-controller`); `art measure` lists the clips as `animation_clip_names`.
3. Open the images with the image-reading tool and look at them. The object faces +Z: `front` is the camera on
   +Z, `right` on +X, `top` looks straight down with +Z at the top of the image, `three_quarter` is front-right
   and above. The camera frames the bounds of the object, so size in the image is not size in the world; take
   sizes from `art measure`.
4. Describe what the pictures show and compare it with the intent (silhouette, proportions, texture, orientation,
   missing or pink materials). A pink or black result means a missing or unsupported material, not a lighting
   problem; run `art measure` and read `missing_materials` and `shader_names`.
5. After a change, render again into a new directory and compare the same views.

## Rules

- Defaults for image size, views and background are capture settings; change them freely for the question at hand.
- Judge pass or fail with the `validate-asset` skill and the game's art profile; the pictures are for understanding,
  not for budgets.
- Do not use screenshots of the open scene to judge an asset's shading; the scene's light and shadows change it.
