# Diagnostic pictures

An agent that models blind needs pictures that show one defect each. `gameart/blender/diagnostics.py` renders them
for an object and its child meshes, isolated from the rest of the scene, so that colours can be read without a
viewport. It works in a live Blender and headless.

```
blender --background --factory-startup asset.blend --python gameart/blender/run.py -- diagnose --object SM_Crate_01 --mode face_orientation,uv_layout --views three_quarter,front --output-dir pictures
```

In a live Blender, for example through the Blender MCP:

```
import bpy, sys
sys.path.insert(0, r"<repo>")
from gameart.blender import diagnostics
diagnostics.render_diagnostics(bpy.data.objects["SM_Crate_01"], ["wireframe"], ["three_quarter"], r"<directory>")
```

## Options

| Option | Meaning |
|---|---|
| `--object`, `--all-meshes` | The objects to render; like `measure`. One object gives one JSON object, several give an array |
| `--mode` | One or more of the modes below, comma separated or repeated. Required |
| `--views` | Comma list of `front,back,left,right,top,three_quarter`; default all |
| `--output-dir` | Directory for the PNG files; created when missing |
| `--size` | Edge length of a picture in pixels; default 768 |
| `--texel-density`, `--texture-size` | Target pixels per metre and texture side in pixels, for `texel_density` |
| `--profile`, `--class`, `--target` | Where `uv.texel_density` and `uv.texture_size` come from when they are not given |
| `--output` | JSON file for the result; default one line starting with `gameart ` on stdout |

An argument given on the command line wins over the profile. A value that is neither given nor in the profile is
an error (exit code 2), never a default. The size of a picture is a capture setting and has a default.

## Modes

| Mode | Shows | Colours |
|---|---|---|
| `face_orientation` | Front faces blue, back faces red, so flipped faces stand out; mesh edges as thin black lines | front `#1E6EFF`, back `#FF3232` |
| `uv_checker` | A procedural checker on the active UV layer: every cell has its own colour, brightness alternates and every cell holds an F, so stretching, mirroring, rotation and scale differences show; lit softly so that form is visible | none |
| `texel_density` | Texel density of every face as a heat map relative to the target; flat colours, mesh edges as thin black lines | legend in the result |
| `wireframe` | Every mesh edge as a thin dark line over a neutral lit surface; edges behind the surface are hidden | wire `#0C0C10` |
| `seams_sharp` | UV seams and sharp edges over a neutral lit surface; an edge that is both shows both colours | seam `#FF3228`, sharp `#00C8FF` |
| `uv_layout` | The active UV layer as a flat image, no view | island `#6EAAE6`, overlap `#FF2814`, outside `#FFBE28` |

The modes that need UVs (`uv_checker`, `texel_density`, `uv_layout`) stop with an error for an object without a UV
layer. `texel_density`, `uv_checker` and `uv_layout` use the active UV layer, as `measure` does.

### Texel density

A face's density is the square root of its UV area over its world area, in pixels per metre with the texture
size (scene unit scale applied, like the measurements). Its ratio to the target is coloured on a log scale; ratios
outside the scale take the colour of the nearest end. The result lists the stops:

| Ratio | Label | Colour |
|---|---|---|
| 0.25 | quarter | `#2846FF` |
| 0.5 | half | `#00C8FF` |
| 1 | target | `#3CC83C` |
| 2 | double | `#FFD700` |
| 4 | quadruple | `#FF3200` |

Between two stops the colour is interpolated on the logarithm of the ratio. Faces without UV or world area count
as ratio 0.

### UV layout

The image shows the UV square with a white border. Islands are filled, every face's edges are drawn, faces that
overlap another face are red, faces with a UV outside 0..1 are amber. The canvas is the UV square with a margin
and grows to include UVs outside it; `uv_range` in the legend gives the UV range of both axes of the canvas. Overlaps
are found per pixel, so smaller overlaps than one pixel at the picture's size are not shown; use `uv_overlapping_faces`
of `measure` for the exact count.

## Views and framing

All pictures are orthographic, so that sizes and lines do not depend on the distance and a line is as wide
everywhere. The camera is centred on the projected bounds of the object, with a free border of 8 % of its larger
side. Directions follow Blender's numpad views: `front` looks along +Y (from -Y) with +X to the right, `back` along
-Y, `left` along +X (from -X), `right` along -X, `top` along -Z with +Y up. `three_quarter` looks from the front,
right and above, along (-0.6, 0.6, -0.45). The background is a dark grey `#303034`.

## Result

```json
{
  "object": "SM_Crate_01",
  "files": { "face_orientation": ["pictures/SM_Crate_01_face_orientation_front.png"], "uv_layout": ["pictures/SM_Crate_01_uv_layout.png"] },
  "legend": { "face_orientation": { "front": [30, 110, 255], "back": [255, 50, 50] } }
}
```

Files are named `<object>_<mode>_<view>.png`, and `<object>_uv_layout.png` for the UV layout. `legend` holds the
colours (sRGB, 0..255) of every mode that has some, so a reader can map a colour to its meaning; for
`texel_density` it also holds `target_px_per_m`, `texture_size` and the `stops` above.

## How it renders

Evaluated copies of the object and its child meshes (modifiers applied) are put into a temporary scene and
rendered with EEVEE (`BLENDER_EEVEE`) using emission materials only: no lights, no shadows, the "Standard" view
transform and no dithering, so a colour in the picture is the colour of the legend up to rounding. Nothing of the
user's scene is touched; the temporary scene and every data-block created for it are removed afterwards. Lines are
flat quads that face the camera, moved a few pixels towards it so that the surface does not hide them.

EEVEE needs a graphics context. It renders headless on a machine with a GPU; on a machine without one the pictures
cannot be made.
