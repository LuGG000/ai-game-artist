---
name: animation-clips
description: Measures and shows the animation clips of a rigged Blender asset with the toolkit's `clip-check` and `clip-look` commands, one clip per Blender action: length, whether it loops, ground contact, the worst deformation of the skin, a strip of frames to look at and a video. Use after animating a character or any rigged asset, before exporting clips to an engine, and when a clip has to be reviewed.
---

# Animation clips

One Blender action is one clip of the engine. The toolkit does not animate: set the keys yourself, by hand in the
live Blender or by script, on the armature that `rig-and-skin` built. These commands tell you and a reviewer what
you made. They assume nothing: which clips an asset has, how long they are and what they may do to the skin come
from the game's art profile or the user. Details and what is verified are in `docs/animation.md`.

Run every command as
`blender --background --factory-startup asset.blend --python gameart/blender/run.py -- <command> ...`.
Name the armature with `--object` and the clips with `--action NAME` (repeatable) or `--all-actions`.

## Steps

1. Make the clips. Name each action as the engine shall know the clip. Start every action on frame 0: the
   exporter writes a key at frame / frames per second, so a clip that starts on frame 1 starts late in the
   engine. For a clip that loops, give the last frame the pose of the first. Set the frame rate of the scene; the exporter writes times with it. Save the file.
2. Measure:
   ```
   clip-check --object SK_Name_01 --all-actions --contact-height 0.01 --profile art-profile.json
   ```
   One document per clip (`<armature>|<action>`). Read:
   - `clip_first_frame`: 0, see step 1. `clip_seconds`, `clip_frames`: the length that was asked for.
   - `clip_loop_gap`: 0 for a clip that loops.
   - `clip_lowest_point_min`: negative means the skin sinks into the ground (the plane through the origin of the
     armature). `clip_lowest_point_max`: above 0 the figure leaves the ground.
   - `clip_volume_ratio_min`, `clip_stretch_max`, `clip_compress_max`, `clip_self_intersections_max`,
     `clip_face_flips_max`: the worst frame, measured like a test pose. Compare the intersections with those of
     the rest pose (`rig-pose-test` reports them as `rest`).
   - `clip_contact_speed_mean` (only with a contact height, the profile's `animation.contact_height`): 0 for
     feet that stand. For a walk on the spot it is the speed the engine has to move the figure at; report it.
3. Look:
   ```
   clip-look --object SK_Name_01 --all-actions --frames 6 --views left,three_quarter --environment studio --video --output-dir pictures/clips
   ```
   Open every strip `<armature>_<action>_<view>.png`: it shows frames of the clip side by side from a camera that
   does not move. Look for joints that fold or pinch, parts that pass through each other, a figure that slides or
   floats, and a first and last frame that differ in a loop. Give the user the `.mp4` files; a person judges
   timing from the video, a strip cannot show it.
4. Fix what the numbers and the pictures show (keys, weights, topology), and run both again.
5. Export with `export.animations` true (`export-asset` skill). `gltf-measure` reports `animation_names`,
   `animation_seconds` and `animation_start_seconds`; compare them with step 2.
6. In Unity, import with `--animator-controller <path> --animator-default <clip>` (`import-3d-asset` skill), read
   `animation_clip_names` and `animation_clip_seconds` of `art measure`, and render every clip with
   `art review --clip <name> --clip-frames 6` (`review-rig` skill). Compare the strips with those of step 3.

## Rules

- A number is a measurement: do not call a gap, a stretch or a speed acceptable unless a rule or the user says so.
- Do not hide a clip that fails by leaving it out of `--action`; measure every clip that is exported.
- A critique round on an animated asset names the strips among its pictures (`critique-asset` skill).
- Timing, weight and appeal of a movement are judged by a person from the video. Say that they were not judged
  when nobody looked.
