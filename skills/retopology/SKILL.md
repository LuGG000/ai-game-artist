---
name: retopology
description: Turns a dense or messy Blender mesh (sculpt, image-to-3D model, boolean result) into a low-poly with QuadriFlow, voxel remesh or collapse decimate, with optional shrinkwrap, normal transfer, merge and triangulate steps, then measures how far the result lies from the source and how good its edge flow is (poles, loops, quad quality, loops at joints). Use when a mesh is too dense or too irregular for the game's triangle budget, or when a low-poly must deform and shade well.
---

# Retopology and edge flow

`retopo` builds a new low-poly object from a source mesh and measures it; `edge-flow` measures how a mesh is
built. Both assume nothing: the recipe, the budget, the steps and every limit come from the game's art profile
(`settings` and `rules`, keys in `docs/settings.md`, ids in `docs/measurements.md`) or from the user, never from
this skill. A missing value stops the command with exit code 2 and names the key. Details and what is verified
are in `docs/retopo.md`.

Run every command as
`blender --background --factory-startup asset.blend --python gameart/blender/run.py -- <command> ...`.
The result goes to `--output` or to stdout as one line that starts with `gameart `. A headless run changes the
scene in memory only: add `--save low.blend` to `retopo` and give that file to the next command.

## Steps

1. Look at the source first: `measure --object SM_Rock_High` (triangles, `non_manifold_edges`, `scale_applied`).
   QuadriFlow needs a closed manifold mesh; voxel and the length settings need a uniform object scale (apply it with
   `apply-transforms --scale`).
2. Make the low-poly with the recipe and budget of the profile, the source stays untouched:
   ```
   retopo --object SM_Rock_High --recipe quadriflow --target-faces 1500 --name '{name}_low' --profile art-profile.json --save low.blend
   retopo --object SM_Rock_High --recipe voxel --voxel-size 0.02 --target-triangles 3000 --profile art-profile.json
   retopo --object SM_Rock_High --recipe decimate --ratio 0.1 --shrinkwrap --transfer-normals --profile art-profile.json
   ```
   Every option of a recipe is a setting that must be present (`retopo.quadriflow.*`, `retopo.voxel.*`,
   `retopo.decimate.*`); post steps run only when their switch is on, in the order merge, shrinkwrap, triangulate,
   normal transfer. UVs are not transferred: unwrap the result with the `uv-pipeline` skill and bake the detail
   with `bake-textures`.
3. Read the result: `requested` against `reached` (QuadriFlow ends below its face target, 5 to 20 percent in the
   tests; run again with a higher target if the budget demands more). A QuadriFlow failure names Blender's reason;
   try `voxel` or fix the mesh instead of retrying.
4. Judge the deviation with the profile's rules, not with your own eye: `retopo_max_distance` and
   `retopo_mean_distance` (metres; the source's vertices are tested against the result too, so a missing part
   shows), `retopo_volume_ratio` (closed meshes only), plus `triangles`, `non_manifold_edges`, `custom_normals`.
   With `--profile` the exit code is 1 when a rule fails.
5. Check the edge flow of the result, and of the mesh you are about to rig, with the profile's rules:
   ```
   edge-flow --object SM_Rock_High_low --profile art-profile.json
   edge-flow --object SM_Hero --joints Hip,Knee --joint-weight-min 0.1 --joint-weight-max 0.9
   ```
   `quad_ratio`, `poles_3`, `poles_5`, `poles_over_5`, `quad_aspect_max`, `quad_skew_max_degrees`,
   `face_planarity_max_degrees`, `edge_loops_closed`, and `joint_loops_min` (closed loops inside the weight
   transition zone of each joint, so a bend has loops to fold on). The joint groups and weights can come from
   `rig.joint_groups`, `edge_flow.joint_weight_min` and `edge_flow.joint_weight_max`.
6. Continue with `measure` and `export` (the `export-asset` skill) on the result object.

## Rules

- Never pick a recipe, target, voxel size, option or threshold because it looks reasonable. Ask the user, or read
  the profile; a missing value is an error with the key.
- Do not edit the source to make a recipe succeed; change the settings and build again. Building again with the
  same name replaces the result.
- Shrinkwrap helps only when something moved the vertices off the surface (a large merge distance); on the output
  of the recipes themselves it does not lower `retopo_max_distance`. Compare the numbers.
- `--set KEY=VALUE` is for one run; changes that should last belong in the profile.
