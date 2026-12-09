---
name: import-3d-asset
description: Imports a 3D model file (GLB, glTF or FBX) into a Unity project with the toolkit's `art import` command and optionally saves a prefab with scale, collider, LOD group and static flags. Use when a model has to be brought into Unity, or when the prefab settings of an imported model change.
---

# Import a 3D asset into Unity

`art import` copies the model into the project, imports it (GLB and glTF through glTFast) and, when asked, saves a
prefab variant of it. It assumes nothing: without a setting there is no scaling, no collider, no LOD group and the
prefab is not static. Every value comes from the game's art profile or from the user, never from this skill.

## Steps

1. Make sure the Editor is open on the game's project and the package is installed:
   ```
   export UNITY_PROJECT_PATH=<project path>
   unity status --until-ready
   unity command art
   ```
   If `art` is missing, add `com.lugg.gameart` to the project's `Packages/manifest.json` (see the toolkit README).
2. Decide the settings. Read the game's art profile (see `docs/profiles.md`) and take the target size, collider and
   LOD expectations from it. If the profile or the user does not state a value, leave the option out.
3. Run the import. `--source` is an absolute file path, `--destination` and `--prefab` are asset paths:
   ```
   unity command art import --source <file.glb> --destination Assets/<folder>/<name>.glb --prefab Assets/<folder>/<name>.prefab --target-size <metres> --collider <none|box|mesh|convex> --lod-screen-heights <h0,h1,...> --static true
   ```
   - `--target-size` scales the prefab uniformly so that the largest side of its bounds equals this many metres;
     the factor that was applied is reported as `scale_factor`.
   - `--collider box` puts one box collider on the root; `mesh` and `convex` put a mesh collider on each mesh
     object (on `_LOD0` objects only when the model has LOD levels).
   - `--collision-objects "*_COL"` turns the child objects whose name matches the glob into mesh colliders on
     those objects and removes their renderers; `--collision-convex true` makes the colliders convex. Use the
     pattern the game's profile names its collision meshes with (`collision.name`).
   - `--animator-controller Assets/<folder>/AC_<name>.controller --animator-default <clip>` writes an Animator
     Controller with one state per animation clip of the model and no transitions, and gives it to the
     prefab's Animator. The clips of a model are only stored in it; without a controller the prefab plays
     none. Which clip it starts in is the game's choice; when to change is the game's logic.
   - `--lod-screen-heights` needs child objects named `<name>_LOD0`, `<name>_LOD1`, ... in the model and exactly
     one decreasing height per level. Without such children the command fails; name the levels in the source
     model and export again.
   - The options after `--prefab` need `--prefab`. Without it only the model is imported.
4. Read the result: `model_path`, `prefab_path`, `scale_factor` and `measurement`, the measurement document of
   the prefab. Then check the Console is clean:
   ```
   unity command console status --result-only
   ```
5. Judge the result with the `validate-asset` skill.

## Rules

- The command overwrites the files it wrote on an earlier run, so repeat it after fixing the source model.
- A `.gltf` file must be self-contained (embedded buffers and images); only the one file is copied. Prefer GLB.
- Do not change a size, collider or LOD value to make a check pass. If the profile and the model disagree, report
  it and let the user decide.
- In PowerShell 5.1 double quotes are stripped from JSON arguments; run commands with JSON in Git Bash.
