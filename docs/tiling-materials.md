# Tiling materials

A tiling texture (floor, wall, trim sheet) repeats over a surface; it has a seam where its last pixel column or row
meets its first. `tile-bake` bakes a material to a texture set that repeats, `tile-check` measures whether a texture
does and writes a 3 x 3 preview. Nothing is built in: the world size of a tile, the maps, the resolution and the
rest come from arguments or from the game's art profile (`tile` and `bake` settings, `settings.md`); a missing value
is an error (exit code 2) that names the key. Rules on the numbers belong to the profile (`profiles.md`).

```
blender --background --factory-startup materials.blend --python gameart/blender/run.py -- tile-bake --material M_Rock --make-periodic --require-seamless --profile art-profile.json --textures-dir textures
blender --background --factory-startup --python gameart/blender/run.py -- tile-check --image textures/M_Rock_tile_base_color.png --preview preview.png --profile art-profile.json
```

## tile-check

`--image PATH` (repeatable) reads each image with Blender, as stored and without colour management, and writes one
measurement document per image (an array for several); the asset name is the file name without extension, so a
profile class can `match` it. `--preview OUT.png` writes the image repeated 3 x 3 (one `--image` only). With
`--profile` the documents are reports; exit code 1 when a rule fails. Alpha is ignored; the three colour channels
count, values are 0..1.

| Id | Definition |
|---|---|
| `tile_seam_error_x`, `tile_seam_error_y` | The mean over all rows and channels of the absolute difference between the first and the last column (rows for y), divided by the mean over all rows, channels and neighbouring column pairs (row pairs) of the absolute difference. About 1 means the wrap-around step looks like any other step; several times 1 means a visible seam. 1 for an image that does not change along the axis |
| `tile_seam_max_step_x`, `tile_seam_max_step_y` | The largest absolute difference between a pixel of the first and the opposite pixel of the last column (row), over rows and channels, in 0..1 units |
| `tile_low_frequency_ratio` | The share of the variance of the grey image (mean of the channels) at up to 2 cycles per tile in the 2D Fourier transform, mean removed. High means large blotches or a gradient that make the repetition visible when tiled. 0 for a flat image |
| `tile_mean`, `tile_contrast` | Mean and standard deviation of the grey image |
| `tile_flat` | The standard deviation of the grey image is below 1e-6 |

Reading the numbers:

- A smooth periodic signal has a seam error between 0 and pi / 2, depending on where in the signal the wrap falls
  (a sine whose wrap is at a zero crossing reads pi / 2, at a peak 0); a periodic noise texture reads 0.8 to 1.2.
  A texture that is cut out of a non-periodic pattern reads several times that: 2.6 to 4.1 in the 64 pixel tests,
  9 to 15 at 256 pixels, a linear gradient reads the number of pixels minus one.
- **Hard edges read high even when the texture tiles.** A checker or brick texture is flat between its edges, so
  the mean step is small and a wrap step that falls on a cell border is large: a checker of four squares reads 21
  at 64 pixels. Judge those by the preview, not by the seam error; `tile-bake` tells you with `periodic` that the
  scale makes them repeat.
- The seam error sees a jump of value, not a break of pattern: a texture that repeats a feature half cut off at
  the border but is continuous there is not seen. Look at the preview.

## tile-bake

`--material NAME` is a material of the open file; Blender does not save a material that nothing uses, so give a
material that is not on an object a fake user before you save the file. It is copied (the original is never changed), the copy is baked onto
a flat plane that covers exactly one tile and the images are written to `--textures-dir`:

- The plane runs from 0 to `tile.size_metres` (metres, scene unit scale applied) in X and Y, with UVs from 0 to 1.
  The texture is therefore `bake.size` pixels over one tile, a texel density of `bake.size / tile.size_metres`
  (`tile.texel_density` in the result).
- The bake is the one of `bake.md`, run by `gameart.blender.bake.bake_target`: `bake.size`, `bake.samples`,
  `bake.maps`, `bake.packing`, `bake.fill`, `bake.image_format`, `bake.device` and `bake.thickness_distance` with the
  arguments `--size --samples --maps --packing --fill --image-format --device --thickness-distance`; the maps and
  the channel packing are those of `bake.md`, the files are `<material>_tile_<map>.<ext>`. The plane fills the
  whole UV square, so there is no margin to extend: `bake.margin_pixels` is not asked for and is 0.
- `--tile-size-metres` (`tile.size_metres`) is the world size one repeat covers. It sets the length of Object
  coordinates over the tile (see below); for UV and Generated coordinates it only sets the texel density.
- `--make-periodic` runs `make_periodic` on the copy first. `--require-seamless` refuses, before anything is
  baked and with exit code 2, when a node of the material is not known to repeat (after `--make-periodic`, when
  given). Without it a material that does not repeat is baked anyway and the result says so (`tile.seamless` is
  false, the nodes are listed) and `measurements` shows the seam.
- `--save FILE` keeps the plane and the copy of the material, named `<material>_tile`, in the saved file, so that the
  periodic material can be used or looked at. Without it the scene is left exactly as it was: the plane, the copy
  and the images are removed, selection, active object and render settings are restored (the files on disk stay).

The result is that of `bake` (`bake.md`) plus, for every image, `measurements` (the `tile_*` ids of the written file)
and a `tile` object:

```json
{ "tile": { "size_metres": 2.0, "texel_density": 32.0, "seamless": true,
            "rewired": ["Noise Texture"], "periodic": [], "needs_rewiring": [], "refused": [] } }
```

`seamless` is true when no node is `refused` and none `needs_rewiring`. `refused` entries are
`{"node", "type", "reason"}`.

## Which nodes make a material tile

A texture repeats over the tile when what it is computed from repeats. The tile plane has UV coordinates from 0 to 1,
which are also the Generated coordinates, so the periodic variable of every texture is the UV position. The tool
looks at every node of the material by its `type` and handles it as follows. Nothing is left to chance: a node that is
not on a list is refused.

| Node | Handling |
|---|---|
| Noise Texture, Voronoi Texture | `make_periodic` rewires them (below). They are not periodic as they are |
| Checker Texture | Not changed. Periodic when its Scale, times the length of the tile in its coordinates, is an even whole number: the squares alternate, so a tile of 4 squares ends on a border. Otherwise refused |
| Brick Texture | Not changed. Periodic when the number of bricks across (Scale over Brick Width) and of rows (Scale over Row Height) are whole numbers and the squash is 1. With a row offset the halves of a brick at the border would also be coloured by different hashes, so it additionally needs both colours equal and a whole multiple of the offset frequency in rows; otherwise refused |
| Math, Mix, Color Ramp, Invert, Hue/Saturation, Brightness/Contrast, Gamma, curves, RGB, Value, Separate/Combine Color and XYZ, Clamp, Map Range, Vector Math, Bump, Normal Map, Principled/Diffuse/Emission BSDF, Mix Shader, Displacement, Material Output, Reroute, Frame | Allowed: they depend on their inputs at the point (Bump on its neighbourhood), so they repeat when their inputs do |
| Texture Coordinate, UV Map | Allowed only as the source of the Vector input of a texture of the first three rows: the Generated, UV and Object outputs of Texture Coordinate, and a UV Map node of the layer `UVMap` (or none). Anything else that uses the coordinates (Mapping, Geometry, Position into a ramp, ...) is refused |
| Everything else: Wave, Magic, Gradient, White Noise, Image Texture, Environment, Sky, node groups, Geometry, ... | Refused. An image texture only repeats if the image does; a wave or gradient runs through the tile once |

A texture whose Vector is linked from anything else, or whose Scale (and W for noise) is linked, is refused.

### make_periodic

`make_periodic(material, tile_size)` (`tile_size` in Blender units, for Object coordinates) rewires every Noise and
Voronoi texture: it switches the node to its 4D mode and feeds it the point of a torus,

```
Vector = (cos 2 pi u, sin 2 pi u, cos 2 pi v),  W = sin 2 pi v,   Scale = s * L / (2 pi)
```

where u and v are the UV coordinates (one set of shared nodes labelled `gameart_tile_*` is added to the material), `s`
is the old Scale and `L` the length of the tile in the node's old coordinates (1 for Generated and UV, `tile_size` for
Object). The point comes back to where it started when u or v grows by 1, so everything computed from it repeats
over the tile, including the octaves (Detail), the Distortion and any Voronoi feature; the radius `s * L / 2 pi` gives
a circle of circumference `s * L`, so as many features run over the tile as the original had. The result looks
like the original with the same character and size but is a different pattern. Both 4D modes exist in Blender 5.3
(checked); the other noise sockets and the node's outputs are untouched.

## In a live Blender

```
from gameart.blender import capture, tiling
tiling.check_periodic(material, 2.0)          # what repeats, without changing anything
tiling.make_periodic(material, 2.0)           # rewire in place
tiling.measure_tile(capture.read_image(path)) # the tile_* ids
tiling.bake_tile(material, 2.0, lambda plane: options, periodic=True)  # options: a bake.Options
```

## Verified

`tests/test_blender_tiling.py` checks `tile-check` against synthetic images (a sine with two periods and with 2.5 in
128 pixels, a gradient, white noise, a flat image) and bakes a noise, a Voronoi and an Object-coordinate noise
material at 64 pixels with and without the helper: 0.8 and 0.9 against 4.0 and 2.6 (noise), 1.1 and 0.9 against 3.9
and 4.1 (Voronoi); the bound for the helper is 1.5, for the plain bake 2.0 and twice the periodic value. A checker
with an even scale ends on a cell border in the baked image, and a refusal is tested for an odd checker, an offset
brick with two colours, a Wave texture and a noise texture that was not made periodic. The brick case that is
accepted was only checked by looking at the 3 x 3 preview. Not covered: node groups and Mapping nodes (refused),
other image formats than PNG, rewiring a material that has several users of the same texture node outputs.
