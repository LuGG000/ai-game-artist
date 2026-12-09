---
name: rig-and-skin
description: Builds the armature of a Blender mesh from a bones list or a Rigify metarig, binds the mesh with bone weights, checks bones and weights against the art profile, tests how the mesh deforms in poses with numbers and pictures, and exports the skinned asset to glTF. Use when a character or creature needs a skeleton and skin weights for the engine, when weights or deformation look wrong, or before exporting a rigged asset.
---

# Rig and skin an asset

The commands change the open Blender file and measure the rig. They assume nothing: bone positions, names, the
weighting method, the influence limit, the symmetry convention, the test poses and the export options come from the
user, the model or the game's art profile (`settings`, keys in `docs/settings.md`), never from this skill. Details,
the definitions of the pose measurements and what is verified are in `docs/rigging.md`.

Run every command as
`blender --background --factory-startup asset.blend --python gameart/blender/run.py -- <command> ...`. The result goes
to `--output` or to stdout as one line that starts with `gameart `. Headless, `rig-build` and `rig-bind` need
`--save changed.blend` for the next command to see their work.

## Steps

1. Measure the mesh and fix what the profile rejects first (`validate-asset` skill): apply scale and rotation, and
   make the surface closed and without self-intersections, since bone heat weights depend on it.
2. Write the bones as a JSON list, positions in the object space of the mesh, taken from the model (landmarks,
   bounds), not guessed:
   ```
   [{"name": "upper", "head": [0, 0, 0], "tail": [0, 0, 1], "parent": null, "connected": false, "deform": true}, ...]
   ```
   Build the armature (the profile gives `rig.roll` and `rig.armature_name`):
   ```
   rig-build --object SM_Arm_01 --bones bones.json --set rig.roll=GLOBAL_POS_Z --set rig.armature_name={name}_Armature --save rigged.blend
   ```
   For a humanoid or animal use a Rigify metarig when the user asks for it:
   `rig-build --object SM_Hero --rigify-metarig human --rigify-fit height --rigify-generate --set rig.armature_name={name}_Rig --set rig.rigify.metarig_name={name}_Meta`.
   Only the `DEF-` bones of a generated rig deform; the others are controls and stay out of the export.
3. Bind and clean the weights with the method and limits of the profile:
   ```
   rig-bind --object SM_Arm_01 --method automatic_weights --limit-influences 4 --normalize --save bound.blend
   ```
   `bound: false` (exit code 1) means vertices got no weight (`vertices_unweighted`): fix the mesh (holes, overlaps),
   the bones (inside the mesh, `deform` set) or choose another method; do not paint over it silently.
4. Check the rig and read every id against the profile's rules:
   ```
   rig-check --object SM_Arm_01 --profile art-profile.json
   ```
   Look at `vertices_unweighted`, `vertex_influences_max` and `vertices_over_influence_limit`,
   `weights_not_normalized`, `deform_bones_without_weights_names`, `vertex_groups_without_bone_names`,
   `mesh_armature_modifiers`, `root_bones` and, with `rig.symmetry.*`, `symmetry_weight_error_max`.
5. Test the deformation with poses the user or the profile names (`rig.test_poses`, or `--action` for a pose
   library), and look at the pictures:
   ```
   rig-pose-test --object SM_Arm_01 --poses poses.json --pictures review/poses --views front,left --profile art-profile.json
   ```
   Judge each document (`<mesh>|<pose>`): `pose_volume_ratio`, `pose_self_intersections` against `rest`,
   `pose_stretch_max`, `pose_compress_max`, `pose_face_flips`. Open the pictures: red faces are turned over, pinched
   or folded joints show where weights or topology need work. The armature's pose is restored.
6. Export the armature as the asset root with the `export-asset` skill; for a skinned glTF the profile needs
   `export.skinning`, `export.deform_bones_only`, `export.animations` and `export.rest_position`. Read `skins` and
   `joints` in `export_checks`.
7. When the asset gets animation clips, continue with the `animation-clips` skill.

## Rules

- Never pick a bone position, an influence limit, a method or a pose angle because it looks reasonable. Ask the user,
  or read the profile; a missing value is an error that names the key.
- Do not skip `vertices_unweighted` or a failed binding by adding weights by hand without telling the user.
- A number is a measurement: do not call a volume ratio or a stretch acceptable unless a rule or the user says so.
- Rigify needs its add-on, which the command enables for itself and switches off again; the generated rig has
  hundreds of bones, so check the export with `export.deform_bones_only`.
