---
name: asset-loop
description: Runs a 3D game asset through the whole loop of this toolkit, from a Blender model to a checked file for the engine, in Unity to a checked prefab, with pictures for sign-off. Use when asked to build, finish, fix or re-export a game asset end to end, or to find out at which step an asset breaks.
---

# Asset loop

Build, measure, fix, repeat. Numbers and pictures decide, not impressions. Every budget and every setting comes
from the game's art profile (`docs/profiles.md`, `docs/settings.md`); if the game has none yet, use the
`create-art-profile` skill first. Never fall back to numbers from an example profile. Load the game's rules and
documents with the `studio-rules` skill before the first step. If the game has no style guide, write one with the
`style-guide` skill before modelling: an asset built without a stated look comes out generic.

`BLENDER` is the Blender executable, `RUN` is `gameart/blender/run.py` of this toolkit, `P` the game's profile.
Headless commands look like:

```
"$BLENDER" --background --factory-startup <file.blend> --python-exit-code 1 --python "$RUN" -- <command> [options]
```

Commands that change the file take `--save <out.blend>`; without it the change is lost. Exit code 0 means done or
passed, 1 means a profile rule failed, 2 means a missing value or a usage error (the message names the argument
and the settings key).

## Steps

1. **Model** in the live Blender through the Blender MCP, with `look` after every larger change, or with a script;
   free `bpy` is welcome, the building blocks of `model-shapes` are one option. For a creature or character think
   of `source-organic` first. Name the object as the profile's class
   pattern asks. Save the file. Keep the model as a script so it can be rebuilt after a correction; for
   hard-surface parts use the building blocks of the `model-shapes` skill.
2. **Measure and look**, then fix until the report passes:
   - `measure --object NAME --profile P` (topology, normals, scale, pivot, materials, UVs).
   - `diagnose --object NAME --mode face_orientation,wireframe --output-dir DIR` and look at the pictures.
   - With reference images: `reference-setup`, then `reference-compare` for the silhouette overlap.
   - `palette --object NAME --profile P` when the profile has a palette (`style.palette`): the colour shares of
     the visible surface, judged by the profile's rules (`docs/palette.md`).
   - **Critique round** on the model before the UVs (`critique-asset` skill): answer the game's review
     checklist from pictures and fix what fails. Corrections are cheapest here.
3. **UVs**: `uv --object NAME --steps seams,unwrap,density,pack[,lightmap] --profile P --save uv.blend`. Check
   `fits_unit_square` in the result; if it is false the texel density and texture size of the profile do not fit
   this asset, which is a decision for the user, not something to shrink silently. Look at
   `diagnose --mode uv_checker,texel_density,uv_layout`.
4. **Bake** as a job, never through the MCP socket:
   `python -m gameart job start --jobs-dir JOBS -- "$BLENDER" --background --factory-startup uv.blend --python-exit-code 1 --python "$RUN" -- bake --object NAME --profile P --textures-dir TEX --material-name M_NAME --save baked.blend`,
   then `python -m gameart job wait --jobs-dir JOBS ID` (see the `long-jobs` and `bake-textures` skills).
   Check the baked images with `texture-check` (`check-textures` skill) when the profile has rules on them.
5. **LOD levels, collision, sockets** when the profile has settings for them: `lod`, then `collision`, then
   sockets (`lod-and-collision` skill). Build LOD levels first.
6. **Export and verify**: `export --object NAME --profile P --output-dir OUT`. It re-reads the file and compares
   it with the source; exit code 1 means the file is not what Blender measured.
7. **Check the file**: `python -m gameart gltf-measure --file OUT/NAME.glb --validator <gltf_validator> --profile P`.
8. **Engine**: with Unity, use the `art` commands as described here. With another engine the loop ends with the
   file that step 6 verified and the glTF report of step 7; importing and looking at it in the engine is up to a
   person, see `docs/engines.md` (there is no adapter for Godot or Unreal, and their example profiles were not
   tested inside the engine). Unity: `unity command art import --source <abs path>/NAME.glb --destination Assets/.../NAME.glb --prefab Assets/.../NAME.prefab`
   plus the options the asset needs (`--lod-screen-heights`, `--collision-objects`, `--collider`, `--target-size`,
   `--static`), then `unity command art measure --asset <prefab> --output m.json` and
   `python -m gameart evaluate --measurements m.json --profile P`. Check `unity command console status` for
   errors (`import-3d-asset` and `validate-asset` skills).
9. **Pictures and critique in the engine**: with Unity, `unity command art review --asset <prefab> --output-dir DIR`,
   then a critique round on those pictures (`critique-asset` skill). Colours, emission and shading differ from
   Blender; fix in the step that caused it and run the loop again.
10. **Sign-off**: `python -m gameart signoff --profile P --asset NAME --critique critique.json --report ...` with the
    final report of every source. Only exit code 0 is "finished". Then
    `python -m gameart review-sheet --title NAME --output review.html --group "Reference=..." --group "Blender=..." --group "Unity=..." --report <report.json>`
    for the person who has the final judgement of how the asset looks.

Put steps 3 to 9 into one script per asset (`examples/power_cell/run_loop.sh` is one): a correction then costs
one run, and the asset can be rebuilt from its model script and the profile.

## Other kinds of assets

- A dense or generated mesh first goes through `retopo` and `edge-flow` (`retopology` skill).
- A character or anything that deforms: `rig-build`, `rig-bind`, `rig-check`, `rig-pose-test` before the export
  (`rig-and-skin` skill). Animation clips: `clip-check` and `clip-look` on every action (`animation-clips`
  skill).
- A piece of a modular kit: `kit-check` for the piece and its seams (`modular-kit` skill).
- A tiling texture: `tile-bake` and `tile-check` (`tiling-material` skill).

## Rules

- A report with `not_measured` rules is not a pass for those rules: each source measures different things, so
  judge an asset by the Blender, the glTF and, with Unity, the Unity report together. `signoff` does that and
  fails when a rule was measured by none of them; the review sheet shows every rule once with its sources.
- When a step fails, fix the cause in the earliest step that produced it and run the later steps again. Do not
  patch the exported file or the Unity prefab by hand.
- A different class name can be passed with `--class` when one asset needs other rules than its name pattern
  gives it, for example a class that allows the triangles of all LOD levels in the exported file.
- Keep every intermediate file of a run in one folder so a failed step can be repeated from the file before it. It
  lies in the game's own folder, never in the toolkit folder or the Unity test project (`toolbox` skill, "Where to
  work"). Import into the Unity project of the profile's `engine.unity_project`.

`examples/crate/art-profile.json` and `tests/test_asset_loop.py` show the headless steps 2 to 7 on a test crate.
`examples/power_cell/` shows a whole asset built to a style guide: model script, profile with review settings,
style guide and loop script.
