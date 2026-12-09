# Animation clips

An action of Blender is one clip of the engine. The toolkit does not make clips: an agent or a person sets the
keys, by hand or by script. `gameart/blender/clips.py` measures a clip and shows it, so that whoever made it, and a
reviewer, can judge it. Nothing is built in: what a clip must be is a rule of the game's art profile.

Both commands run as
`blender --background --factory-startup asset.blend --python gameart/blender/run.py -- <command> ...`, take the
armature (or one of its meshes) with `--object` and the clips with `--action NAME` (repeatable) or `--all-actions`,
and leave the pose, the action and the frame of the scene as they found them.

## clip-check

```
clip-check --object SK_Dino_01 --all-actions --contact-height 0.01 --profile art-profile.json
```

Plays every frame of the action and gives one measurement document per clip, asset `<armature>|<action>`, so a
rule or an override can judge one clip (`"match": "*|Walk"`). The ids (`docs/measurements.md`):

| Id | What it tells |
|---|---|
| `clip_first_frame` | The frame of the first key. Blender's glTF exporter writes a key at frame / frames per second, so an action that starts on frame 1 starts 1 frame late in the file (`animation_start_seconds` of `gltf-measure`); an engine that plays from time 0 then holds the first pose for that long, which shows as a hitch in a loop |
| `clip_frames`, `clip_frames_per_second`, `clip_seconds` | Length. The frame rate is the scene's; the exporter writes times with it |
| `clip_loop_gap` | 0 when the last frame meets the first. A clip meant to loop needs 0; a one-shot clip does not |
| `clip_lowest_point_min`, `_max` | Negative minimum: the skin sinks into the ground. Positive maximum: the figure leaves the ground, which a jump wants and a walk does not |
| `clip_volume_ratio_min`, `_max`, `clip_stretch_max`, `clip_compress_max`, `clip_self_intersections_max`, `clip_face_flips_max` | The worst frame of the clip, measured as `rig-pose-test` measures a pose (`docs/rigging.md`) |
| `clip_contact_speed_mean`, `_max`, `clip_frames_without_contact` | With a contact height: how fast the parts on the ground move. 0 for an idle whose feet stand. For a walk on the spot it is the speed the engine must move the figure at so that the feet do not slide |

The ground is the horizontal plane through the origin of the armature. The contact height is the game's
(`animation.contact_height`); without it the contact ids are left out.

## clip-look

```
clip-look --object SK_Dino_01 --action Walk --frames 6 --views left,three_quarter --environment studio --video --output-dir pictures/clips
```

Renders the clip shaded in the photo rig of `look`. Per view it writes

- a strip `<armature>_<action>_<view>.png`: `--frames` frames side by side, spread evenly from the first to the
  last frame. This is the picture for an agent: one file shows the movement.
- with `--video`, `<armature>_<action>_<view>.mp4` with every frame at the frame rate of the scene, for a person.

The camera of a view is fixed for the whole clip and holds every frame, so movement shows as movement. `--size` is
the edge of one frame in pixels.

## In the file and in the engine

`export` writes the actions when `export.animations` is true (`docs/export.md`); `gltf-measure` then reports
`animations`, `animation_names`, `animation_seconds` and `animation_start_seconds`. The Unity import brings them in as clips of the model. A prefab plays them only through an Animator
Controller: `art import --animator-controller Assets/.../AC_Name.controller --animator-default Idle` writes one
with a state per clip and no transitions (when to change state is the game's logic). `art measure` then reports
`animation_clips`, `animation_clip_names`, `animation_clip_seconds` and `animation_default_clip`, and
`art review --clip Walk --clip-frames 6` writes a strip of frames per view, as `clip-look` does in Blender.
Skinned meshes are baked in the pose of each frame for these strips. Seen on the figure with 19 bones: the
strip of its walk in Unity shows the same poses as the strip from Blender.

## Verified and not verified

Verified by tests on the two-bone test arm with two actions: lengths (24 frames, 1 s; 12 frames, 0.5 s), a first
frame of 1 that arrives in the exported file as a start of 1/24 s, a loop
gap of 0 and one of sqrt(2) m against a hand computation, a base that stays on the ground, the worst frame against
the same pose of the pose test (volume 0.9375), the contact speed of hand-made frames (2.4 per second), a rule
that passes one clip and fails the other, strips of the right size whose first and last frame differ, a video
file, the scene left as found, and the usage errors. Seen on a figure with 19 bones and two clips: an idle with a
contact speed of 0, a walk on the spot with 0.22 m per second.

Verified by Unity tests: a controller with one state per clip and the default asked for, replaced on a second
run; the clip ids of `art measure`; a strip whose first and last frame differ, for a moved object and for a
skinned mesh; the errors for an unknown clip or default.

Not verified: that the video plays in every player (the test checks that a file with content is written), clips
with root motion, actions that animate something other than the bones of one armature, shape key animation.
