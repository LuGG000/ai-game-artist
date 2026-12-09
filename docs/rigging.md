# Rigging and skinning

`gameart/blender/rig.py` builds the armature of a mesh, binds the mesh to it, measures the rig and tests how the mesh
deforms. Nothing about the rig is built in: bone positions and names, the weighting method, the influence limit, the
symmetry convention and the test poses come from arguments or from `rig.*` settings of the art profile
(`docs/settings.md`); a value that is neither is an error (exit code 2) that names the key. Measurements are judged by
the profile's rules (`docs/measurements.md`).

All commands run as
`blender --background --factory-startup asset.blend --python gameart/blender/run.py -- <command> ...`. `rig-build`
and `rig-bind` change the scene and take `--save changed.blend`. Selection, active object and mode are restored, and
so is the pose of the armature after `rig-pose-test`. The functions (`build_rig`, `build_rigify_rig`, `bind_mesh`,
`measure_rig`, `pose_test`) also work in a live Blender.

## rig-build

```
rig-build --object SM_Arm_01 --bones bones.json --set rig.roll=GLOBAL_POS_Z --set rig.armature_name={name}_Armature --save rigged.blend
```

Creates the armature from a description. Two sources, exactly one of them:

**Bones list** (`--bones FILE` or `rig.bones`). A list of bones, all keys required:

```json
[
  { "name": "upper", "head": [0, 0, 0], "tail": [0, 0, 1], "parent": null, "connected": false, "deform": true },
  { "name": "lower", "head": [0, 0, 1], "tail": [0, 0, 2], "parent": "upper", "connected": true, "deform": true }
]
```

`head` and `tail` are in the object space of the mesh, in Blender units; the agent derives them from the model
(bounds, landmarks). A `connected` bone must start on its parent's tail (within 0.00001); the command refuses a
description where it does not, and also unknown parents, loops, zero length bones and repeated names. The armature
object has no transform of its own: the bones are placed in world space, so a mesh with a location, rotation or scale
still gets an armature that passes `armature_scale_applied` and `armature_rotation_applied`. `rig.roll` is `none`
(every roll stays 0) or a type of Blender's Calculate Roll operator applied to all bones (`GLOBAL_POS_Z`, `POS_X`,
...; the types that need a viewport, the active bone or the cursor are refused). The armature is named by
`rig.armature_name`, `{name}` being the mesh; an existing object of that name is an error.

**Rigify metarig** (`--rigify-metarig TYPE` or `rig.rigify.metarig`): adds the metarig that the Add menu offers
(`human`, `basic_human`, `cat`, `horse`, ... the command lists them when the type is unknown). `rig.rigify.fit` is
`none` (the metarig stays where Blender adds it) or `height` (uniform scale to the height of the mesh, feet at the
lowest point of the mesh, centre under the centre of the mesh, transform applied). `rig.rigify.generate` also runs
Rigify's generate: the generated rig is named by `rig.armature_name` and the metarig by `rig.rigify.metarig_name`;
without `generate` the metarig itself is named `rig.armature_name`. The Rigify add-on that ships with Blender is
enabled for the command only and switched off again if it was off, so the preferences stay as found.

Game engines need the deform bones only. In a generated Rigify rig these are the bones named `DEF-...`
(`use_deform` is set on exactly those; the control, mechanism and tweak bones do not deform). `rig-check` lists them
as `deform_bone_names`, and the export writes only them as joints with `export.deform_bones_only` (see below), so the
control rig stays in Blender.

The result is the measurement document of the armature (`rig-check` ids) with `mesh` and, for Rigify, `metarig`.

## rig-bind

```
rig-bind --object SM_Arm_01 --method automatic_weights --limit-influences 4 --normalize --clean-threshold 0.01 --save bound.blend
```

Binds each `--object` mesh to the armature `--armature NAME` (default: `rig.armature_name` for the mesh). Several
`--object` bind several meshes, for example a body and its eyes. `rig.bind.method` / `--method`:

| Method | Result |
|---|---|
| `automatic_weights` | Bone heat weights on the deform bones |
| `envelope` | Weights from the bone envelopes; vertices outside every envelope get none |
| `empty_groups` | One empty vertex group per deform bone; the weights are painted or set afterwards |

The mesh becomes a child of the armature with one Armature modifier; the world position does not change. Binding
again replaces the modifier and the groups of this armature's bones. Then the optional steps, each only when its value
is given (argument, else setting), in this order, on the deform groups only:

1. `rig.bind.clean_threshold` removes weights below it. A vertex whose only weights are below it ends up unweighted.
2. `rig.bind.limit_influences` keeps the strongest N bones per vertex. This is an engine constraint (Unity's skin
   weights, mobile limits), so it comes from the profile.
3. `rig.bind.normalize` makes the weights of every vertex sum to 1. Bone heat does not: on the test arm the vertices
   next to the joint sum to 0.98.

The result is a measurement document of the mesh (`rig-check` ids) with `armature`, `method` and `bound`. `bound` is
false, and the exit code 1, when `automatic_weights` or `envelope` left vertices without any weight
(`vertices_unweighted`): bone heat can fail ("failed to find solution for one or more bones") on non-manifold or
self-intersecting meshes, and an envelope misses what lies outside of it. The mesh is left as it is so that it can
be inspected; `empty_groups` is never a failed binding.

## rig-check

```
rig-check --object SM_Arm_01 --profile art-profile.json
```

Measures a mesh with its armature, or an armature with every mesh that uses it; with a profile the rules judge the
numbers. The ids are in `docs/measurements.md`: `bones`, `deform_bones`, `bone_names`, `deform_bone_names`,
`bone_chain_depth_max`, `root_bones`, `bones_invalid_transform`, `armature_scale_applied`,
`armature_rotation_applied`, `vertices_unweighted`, `vertex_influences_max`, `vertices_over_influence_limit`,
`weights_not_normalized`, `deform_bones_without_weights` (and `_names`), `vertex_groups_without_bone` (and `_names`),
`mesh_armature_modifiers`, `mesh_parented_to_armature`, `shape_keys`, and the symmetry ids. A rule on a list uses
`pattern` for naming (`"bone_names": {"pattern": "[a-z]+(\\.[LR])?"}`) or `allowed` for required names.

- A weight counts when it is above 0.000001 (float32 storage); weights are normalised when they sum to 1 within
  0.0001.
- `vertices_over_influence_limit` needs `--influence-limit` or `rig.bind.limit_influences`.
- The symmetry ids need `rig.symmetry.axis`, `.left` and `.right` (or the three arguments). A left bone is a deform
  bone whose name ends with the left suffix and whose name with the right suffix is a deform bone as well. The mesh
  must be symmetric across the plane through the origin of the mesh object on that axis; the vertex at the mirrored
  position (within 0.0001) is the mirror vertex. `symmetry_weight_error_max` is the largest difference between a
  vertex's weight for a left bone and its mirror vertex's weight for the right bone; `symmetry_vertices_unmatched`
  counts vertices with no mirror, so an error of 0 over no pairs is not mistaken for symmetry.

## rig-pose-test

```
rig-pose-test --object SM_Arm_01 --poses poses.json --pictures review/poses --views front,left --profile art-profile.json
```

The deformation test. The poses come from `--poses FILE` or `rig.test_poses`:

```json
[
  { "name": "elbow90",  "bones": { "lower": { "rotation_euler_degrees": [90, 0, 0] } } },
  { "name": "elbow135", "bones": { "lower": { "rotation_euler_degrees": [135, 0, 0] } } }
]
```

Every pose starts from the rest pose; the rotations are Euler XYZ in the space of the pose bone. Or `--action NAME`:
one test per pose marker of the action (a pose library is such an action), or per keyframe when it has no markers;
the pose is what the action gives the armature at that frame. The armature's pose, rotation modes, pose position,
action, slot and the scene frame are restored afterwards, also when the armature was bent in rest position or in
quaternion mode.

The result is one measurement document per mesh and pose, asset `<mesh>|<pose>`, so the profile's rules and
overrides can judge each pose (`"match": "*|elbow135"`). The ids, measured on the evaluated mesh:

| Id | Definition |
|---|---|
| `pose_volume_ratio` | Volume of the posed mesh over the volume at rest, for closed meshes (every edge has two faces): joints that collapse lose volume |
| `pose_self_intersections` | Pairs of triangles that intersect and share no vertex, from a BVH tree overlap of the posed mesh with itself. Vertices at the same rest position count as one vertex, so the split vertices of hard edges do not count. Pairs that exist at rest are included: the document's `rest.self_intersections` tells how many |
| `pose_stretch_max`, `pose_compress_max` | Largest ratio of an edge's length in the pose over its length at rest, and its inverse (rest over pose). An edge that collapses to a point gives a very large number |
| `pose_face_flips` | Faces whose normal turned by more than 90 degrees from the rest normal moved by the face's dominant bone. The dominant bone is the deform bone with the largest sum of weights over the face's corners, its movement the rotation its pose gives it in world space; a face without weights is expected to keep its normal |

The cost is a tree build and an overlap query over the triangles plus the work for every intersecting pair, so a
mesh that folds into itself in many places takes longer; the weights are read vertex by vertex in Python. Triangles
that share a vertex are never compared, so a fold between neighbouring triangles is not found.

With `--pictures DIR` every pose is rendered into `DIR/<pose>/` with `gameart.blender.diagnostics` (mode
`--picture-mode`, default `face_orientation`: blue front faces, red back faces, so a turned-over face is red; views
`--views`, default all; `--size`) from the posed mesh, so the agent and the human can look at the deformation.

## Skinned export

`run.py -- export` exports an armature with its skinned meshes as one asset: pass the armature (the asset root) with
`--object`; the meshes are its children. A glTF export of an asset with an armature or an Armature modifier needs
`export.skinning`, `export.deform_bones_only`, `export.animations` and `export.rest_position` (`docs/export.md`). FBX
is not supported for skinned assets. The verification compares triangles, materials and bounds in rest pose and adds
`skins` and `joints` checks read from the glTF: one skin per armature, and as many joints as the armature's deform
bones (all bones without `export.deform_bones_only`). A mesh whose groups carry no weights is not skinned by the
exporter and gets no skin, which the `skins` check reports.

## Verified and not verified

Verified by tests, on a two-bone cylinder "arm" (8 sides, 0.1 m radius, 2 m long, 74 vertices, rest volume
0.056569 m3), on a two-arm mesh and on a Rigify human rig:

- Building from a bones list, with a mesh transform, and from the profile; `connected`, parent and roll checks.
- `automatic_weights` weights every vertex with at most 2 bones and leaves 32 vertices below a sum of 1; the cleaning
  steps give 1 influence, sums of 1 and no unweighted vertex; `envelope` against bones 0.4 m away leaves all 74
  vertices unweighted and fails; binding again keeps one modifier.
- A vertex with weights 0.2 and 0.3 is a weight sum that is not normalised; a removed group leaves a deform bone
  without weights; a stray group is named; a bone with a roll that is not a number is counted with its child.
- The symmetry error of the two-arm mesh is 0 within 0.00001; after lowering one weight by 0.25 it is 0.25.
- Poses: bending the lower bone by 90 degrees gives a volume ratio of 0.9375, 0 self-intersections, 0 face flips,
  stretch 1.2166 and compression 1.3208; 170 degrees gives 0.876 and 35 self-intersecting pairs. The pictures show an
  L with a pinched inner elbow at 90 degrees and an arm folded into itself at 170. Poses from the pose markers of an
  action give the same numbers as the same poses as data, and the pose, the action and the frame are restored.
- Rigify headless: the add-on is enabled by `addon_utils.enable("rigify", default_set=True)` (without
  `default_set`, its preferences entry is missing and its register fails), the human metarig is added and fitted, and
  `bpy.ops.pose.rigify_generate()` generates 706 bones of which 160 are deform bones named `DEF-...`. Exporting with
  `export.deform_bones_only` writes one skin with 160 joints, glTF-Validator without errors.
- Skinned export of a bent armature (rest pose), with and without deform bones only, and the missing-setting errors.

Not verified: heat weighting that fails on a real non-manifold mesh (every mesh tried got weights, so the failed
path was exercised with `envelope`), meshes with shape keys (the export of triangulated copies drops them), rigs
with several armatures in one asset, quaternion or other rotation modes in the pose file (rotations are Euler XYZ),
meshes with millions of triangles, and other Rigify metarigs than `human`. Animated exports and the Unity import of
a skinned GLB are covered in `docs/export.md`.
