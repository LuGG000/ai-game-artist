# Reference images

`gameart/blender/reference.py` brings reference images into the scene and measures how well an object's silhouette
matches them. It works in a live Blender and headless.

## Placing references

```
blender --background --factory-startup asset.blend --python gameart/blender/run.py -- reference-setup --object SM_Crate_01 --image front=refs/front.png --image left=refs/side.png --save-as asset_with_references.blend
```

In a live Blender:

```
import bpy, sys
sys.path.insert(0, r"<repo>")
from gameart.blender import reference
reference.setup_references({"front": r"<front.png>", "left": r"<side.png>"}, height=1.8)
```

| Option | Meaning |
|---|---|
| `--image VIEW=PATH` | Reference image of a view: `front`, `back`, `left`, `right` or `top`; repeatable |
| `--height` | Height of the images in metres |
| `--object` | Object whose bounds give the size and the place of the images |
| `--save-as` | Save the file with the references to this path; headless, nothing else keeps them |
| `--output` | JSON file for the result; default one line starting with `gameart ` on stdout |

Either `--height` or `--object` is needed; nothing is assumed. With both, `--height` sizes the images and the
object's bounds only place them.

- Every image becomes an image empty named `Reference_<view>` in the collection `Reference`, which is created when
  missing, linked to the scene and hidden in renders (`hide_render`). Image empties show in the viewport only, and
  only when looking along their axis (`show_empty_image_only_axis_aligned`), at half opacity.
- The image faces the camera of its view, with the same directions as the pictures of `diagnose` (see
  `docs/diagnostics.md`): `front` is seen from -Y with +X to the right, `back` from +Y, `left` from -X, `right`
  from +X, `top` from +Z with +Y up. Its normal points to that camera.
- The image lies behind the work area as seen from its camera, a quarter of the work area's largest side away from
  its bounds. The work area is the bounds of `--object`, or without one a box of `--height` metres on the ground
  around the origin. Centre and base of the image sit on the work area's centre and lowest point (top view: its
  centre).
- The image height is `--height` metres, or the extent of the object's bounds along the vertical axis of the image
  (Z; Y for `top`). The width follows the image's aspect ratio. **Crop the images to the object**: the edges of the
  image are taken as the bounds.
- Calling it again replaces every empty in the collection `Reference` and the images it loaded, so the collection
  belongs to this tool. It is atomic for input errors (unknown view, missing file, no size): nothing is changed
  when the call stops with one.

The selection, the active object and everything outside the collection stay as they are.

### Exporters ignore the collection

Reference images are working aids and never part of an asset. By convention every object in a collection called
`Reference` is excluded from export. An exporter that works on the whole scene must skip it, either by name
(`reference.COLLECTION_NAME`) or by exporting only renderable objects, which the collection's `hide_render` makes
true: the glTF exporter's `use_renderable=True` leaves the empties out (checked with Blender 5.3). Exporters that
work on the selection, like `examples/crate/export_glb.py`, never include them unless they were selected.

## Comparing silhouettes

```
blender --background --factory-startup asset.blend --python gameart/blender/run.py -- reference-compare --object SM_Crate_01 --image front=refs/front.png --image left=refs/side.png --output-dir overlays --profile art-profile.json
```

| Option | Meaning |
|---|---|
| `--object` | The object; its child meshes are included |
| `--image VIEW=PATH` | Reference image of a view; repeatable, one set of measurements per view |
| `--background-tolerance` | Largest difference of a channel (0..1) from the corner colour that still counts as background; default 0.1 |
| `--output-dir` | Writes `<object>_silhouette_<view>.png`, an overlay of both silhouettes, per view |
| `--profile`, `--class`, `--target` | Judge the measurements like `measure` does |
| `--output` | JSON file for the result; default one line starting with `gameart ` on stdout |

The result is a measurement document, or with `--profile` the report of `gameart.profile`. The ids carry the view
as a suffix, so that a rule can judge one view:

```json
{ "asset": "SM_Crate_01", "source": "blender", "measurements": { "silhouette_iou_front": 0.97, "silhouette_aspect_object_front": 1.0 } }
```

```json
"rules": { "silhouette_iou_front": { "min": 0.9 }, "silhouette_iou_left": { "min": 0.9 } }
```

The ids are listed in `docs/measurements.md`. Python: `reference.compare_silhouette(obj, image_path, view,
output=None, background_tolerance=0.1)` returns the five ids without the suffix.

### How it is measured

1. The object is rendered orthographically from the view with its silhouette as alpha (alpha of at least 0.5 is
   inside), on the longer side 1024 pixels. The view directions are those of `docs/diagnostics.md`.
2. The reference silhouette is the alpha channel of the image when the image has pixels that are not fully opaque.
   Otherwise it is every pixel that differs by more than the tolerance in any colour channel from the background
   colour, the median of the four corner pixels. The image is read as stored, without colour management.
3. Both silhouettes are cropped to their bounding box and stretched to the same 512 x 512 grid; reference images
   have arbitrary margins. Because of the stretch the IoU does not see a difference in proportions; the aspect
   ratio of each bounding box (width over height) is measured separately, so a rule can judge both.
4. `silhouette_iou` is intersection over union. `silhouette_coverage_object_only` and
   `silhouette_coverage_reference_only` are the parts of the union that only the object or only the reference
   covers; the three add up to 1.

The overlay is written on the grid, so it shows the stretched silhouettes: both grey, the object alone orange, the
reference alone blue, on a dark background.

An image without a silhouette (all background) or an object that is not visible in the view is an error (exit
code 2). Reference images with a gradient or noisy background need a larger tolerance or an alpha channel.
