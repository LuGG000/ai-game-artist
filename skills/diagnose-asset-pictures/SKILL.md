---
name: diagnose-asset-pictures
description: Renders diagnostic pictures of a Blender mesh (face orientation, UV checker, texel density, wireframe, seams and sharp edges, UV layout) and compares its silhouette with reference images. Use while modelling or reviewing a 3D asset in Blender to see flipped faces, UV stretching or overlap, uneven texel density or a shape that does not match its concept art, which numbers alone do not show.
---

# Diagnose an asset with pictures

Numbers say that something is wrong; these pictures show where. The tools render and measure only. Target values
such as the texel density come from an argument or from the game's art profile (see the `create-art-profile`
skill); none is assumed. The modes, colours and options are in `docs/diagnostics.md` and `docs/reference.md`.

## Steps

1. Render the pictures for the defect in question. Run from the toolkit's root; `--output-dir` receives one PNG per
   mode and view, and the JSON result lists the files and what each colour means (`legend`):
   ```
   blender --background --factory-startup <asset>.blend --python gameart/blender/run.py -- diagnose --object <name> --mode <modes> --views three_quarter,front --output-dir <dir>
   ```
   Every picture you open costs tokens. Add `--sheet` to get one contact sheet per mode (`sheets` in the result)
   and open that instead of each view; use `--size 384` while you iterate and the default size for the last look.

   | Question | Mode |
   |---|---|
   | Are faces flipped? Red is a back face | `face_orientation` |
   | Is the UV mapping stretched, mirrored or rotated? | `uv_checker` |
   | Is the texel density even and on target? Needs `--texel-density` and `--texture-size`, or `uv.texel_density` and `uv.texture_size` in the profile (`--profile`) | `texel_density` |
   | What does the mesh topology look like? | `wireframe` |
   | Where are the UV seams and sharp edges? | `seams_sharp` |
   | Do UV islands overlap or leave 0..1? | `uv_layout` |
2. Look at each PNG with the image tool and say what it shows. Do not skip a mode that was asked for.
3. Fix the model and render again; compare with the earlier picture.
4. To check proportions against a reference, compare silhouettes. Crop the reference images to the object first:
   ```
   blender --background --factory-startup <asset>.blend --python gameart/blender/run.py -- reference-compare --object <name> --image front=<front.png> --image left=<side.png> --output-dir <dir> [--profile <art-profile.json>]
   ```
   `silhouette_iou_<view>` is the overlap from 0 to 1; the overlay PNG shows the object alone in orange and the
   reference alone in blue. A rule such as `"silhouette_iou_front": { "min": ... }` in the profile judges it.
5. To model against the references in the viewport, place them with `reference-setup --object <name> --image
   front=<front.png> --save-as <file>.blend`. They sit in the collection `Reference`, which is not rendered and
   never exported.

In a live Blender, call `gameart.blender.diagnostics.render_diagnostics(obj, modes, views, output_dir)` and
`gameart.blender.reference.setup_references` / `compare_silhouette` instead, with the repository on `sys.path`.

## Rules

- A missing texel density, texture size or reference height is an error, not something to guess; ask the user or
  take it from the profile.
- The pictures do not change the scene. Do not treat a picture as a verdict: judging belongs to the art profile
  and the measurements (`python -m gameart evaluate`).
