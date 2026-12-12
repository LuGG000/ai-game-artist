# Texture checks

`texture-check` measures texture images so that the game's art profile can hold PBR value ranges: how dark the
darkest base colour may be, how bright the brightest, how much of a metallic map may be mid-grey, whether the normals
have unit length. The tool only measures. What counts as too dark, not metallic enough or mid-grey is never built in:
it is a rule on a measurement id in the profile (`profiles.md`), or, where an id needs a bound, an argument or a
setting (`settings.md`); an id whose bound is missing is left out.

```
blender --background --factory-startup --python gameart/blender/run.py -- texture-check --image textures/SM_Crate_01_BaseColor.png --role base_color --image textures/SM_Crate_01_Normal.png --role normal --image textures/SM_Crate_01_ORM.png --role orm --packed orm --asset SM_Crate_01 --profile art-profile.json
```

| Argument | Meaning |
|---|---|
| `--image PATH` `--role ROLE` | An image and its role; both are repeated, one role per image in the same order. Roles: `base_color`, `normal`, `roughness`, `metallic`, `ao`, `emission`, `orm`, `mask` |
| `--channels ao,roughness,metallic` | The roles of the channels of every `orm` image, red first; an empty entry skips a channel |
| `--packed NAME` | The same from the setting `bake.packing.NAME` (`bake.md`): the map ids of the entries, red first; a number entry is a constant and skipped. One of `--channels` and `--packed` is needed for `orm` |
| `--asset NAME` | The asset the images belong to. Default: the file name of each image |
| `--mask-image PATH` | Image of the used texels: those where its red channel is above 0. Same size as the images |
| `--mask-alpha` | The used texels of an image are those with an alpha above 0 (not together with `--mask-image`) |
| `--metallic-mid-low`, `--metallic-mid-high` | Bounds of the mid range of a metallic map [`textures.metallic.mid_low`, `.mid_high`] |
| `--ao-dark-below` | Occlusion below this is dark [`textures.ao.dark_below`] |
| `--emission-lit-above` | Emission above this is lit [`textures.emission.lit_above`] |
| `--profile`, `--class`, `--target`, `--set KEY=VALUE`, `--output` | As in the other commands; `--set` wins over the profile |

Exit code 0: measured, passed or not judged; 1: a rule failed; 2: usage or profile error (missing image, unknown
role, a role without its channels, one metallic bound without the other, a role given twice for one asset).

## Documents

- One document per image, with `image` and `role` added. The asset name is `--asset`, else the file name without
  extension. A packed image has the ids of the image (`width`, `colorspace`, ...) and the ids of each channel under
  its role: `ao_mean`, `roughness_p50`.
- When `--asset` names several images, one more document comes last: the **combined document** of the asset. Every
  id in it is prefixed with the role of its map (`base_color_luminance_srgb_p05`, `normal_green_mean`; a packed
  image gives `orm_width` for the file and `ao_mean` for its channels) and `sizes_equal` and `size_ratio_max` say
  how the sizes of the maps agree. The reason: one profile class can hold the rules of all maps of an asset,
  `base_color_luminance_srgb_p05` next to `metallic_mid_fraction`, and one verdict judges the asset. The
  documents of the single images carry the same asset name, so they resolve to the same class; the prefixed rules
  are `not_measured` there, which does not fail them. Rules without prefix can also be written, for a class that
  matches one kind of map. Several images without `--asset` give one document each and no combined document.
- `--brief` writes only the rules that did not pass and no measurements, as in `evaluate`; the exit code is the same.
- Without `--profile` a document only measures. One document is written as an object, several as an array.

## How images are read

Images are read with Blender as **stored**: Blender converts the values of an sRGB image to linear when it
loads it, and the reader sets the colour space to Non-Color before it takes the pixels, so every value is the one in
the file, divided by 255 (8 bit) or 65535 (16 bit). This was verified for 8-bit and 16-bit PNG, grey, RGB and RGBA.
Where a definition needs linear light, the conversion is stated below. `colorspace` is the colour space Blender
assigns to the file when it loads it (for a PNG `sRGB`, also for a normal map: it is the default, not a statement of
how the map is meant to be read). `channels` is what the file stores (1 grey, 2 grey and alpha, 3, 4), read from the
pixel depth; for an image without alpha, alpha is 1.

All values are in 0..1 unless stated.

## Used texels and the value of a map

The statistics are computed over the used texels: all of them, or with `--mask-image` / `--mask-alpha` only those the
mask marks. An empty selection is an error. `width`, `height`, `power_of_two`, `channels`, `has_alpha` and
`colorspace` describe the whole file; `alpha_min` is the smallest alpha of the used texels.

Each map has one **value** per texel, from which the statistics below are computed:

| Role | Value |
|---|---|
| `roughness`, `metallic`, `ao`, `mask` | The red channel; a grey map is stored in all colour channels |
| `base_color`, `emission` | The largest of the three colour channels (the HSV value) |
| `normal` | The stored blue channel |
| a channel of `orm` | That channel |

## Ids of every role

| Id | Definition |
|---|---|
| `width`, `height` | Size in pixels |
| `power_of_two` | Width and height are both powers of two |
| `channels`, `has_alpha`, `alpha_min` | Channels stored in the file; 2 or 4 channels; smallest alpha of the used texels, 1 without alpha |
| `colorspace` | See above |
| `mean`, `min`, `max`, `contrast` | Mean, smallest, largest and standard deviation (population) of the value |
| `p01`, `p05`, `p50`, `p95`, `p99` | Percentiles of the value with linear interpolation between neighbouring texels (numpy's default). An image with 12.5 % of texels at 40 and the rest at 200 has `p05` 40 and `p95` 200 |
| `flat` | `max - min` is at most 1e-6, a measuring tolerance |
| `unique_values` | Distinct values after rounding to 8 bit; at most 256, which is the cap |
| `clipped_low_fraction`, `clipped_high_fraction` | Fraction of texels whose value is exactly 0, or exactly 1 |

## `base_color`

The stored sRGB colour of a texel is converted to linear light with the sRGB transfer function (the piecewise
function with the 2.4 power), and its **luminance** is `0.2126 R + 0.7152 G + 0.0722 B` of the linear channels
(Rec. 709 primaries, those of sRGB and of Blender's default).

| Id | Definition |
|---|---|
| `luminance_p01`, `luminance_p05`, `luminance_p50`, `luminance_p95`, `luminance_p99` | Percentiles of the linear luminance, 0..1 |
| `luminance_srgb_p05`, `luminance_srgb_p95` | The same percentiles converted back with the sRGB transfer function, in **0..255**, the scale of PBR reference charts. A grey of stored value 128 has 128 |
| `saturation_p95`, `saturation_max` | HSV saturation `(max - min) / max` of the stored colour (0 for black); 95th percentile and maximum. Pure red has 1 |

Rules a game can write: "`base_color_luminance_srgb_p05` at least 30", "`base_color_luminance_srgb_p95` at most 240".

## `metallic`

| Id | Definition |
|---|---|
| `mid_fraction` | Fraction of texels with a value strictly between `mid_low` and `mid_high` |
| `binary_fraction` | Fraction of the other texels: at or below `mid_low`, or at or above `mid_high` |

The bounds are `--metallic-mid-low` and `--metallic-mid-high` or `textures.metallic.mid_low` and `mid_high`. Both
are needed; without them neither id is measured, one alone is an error. `p50` and the other general ids are there as
for every map.

## `roughness`

The general ids, and `range`: `p99 - p01`.

## `normal`

For tangent-space maps in the convention of the bake (`bake.md`: +X, +Y, +Z; a flat surface is 128, 128, 255). The
stored channels `s` decode to the vector `2 s - 1`, so the decoded Z is in -1..1.

| Id | Definition |
|---|---|
| `z_min`, `z_mean` | Smallest and mean decoded Z (-1..1) |
| `length_error_max`, `length_error_mean` | Largest and mean of `abs(length of the decoded vector - 1)`. A valid 8-bit map is within about 0.007 because of rounding |
| `negative_z_fraction` | Fraction of texels with a decoded Z below 0 |
| `flat_fraction` | Fraction of texels whose stored red and green are within 1/255 of 0.5 and whose stored blue is within 1/255 of 1: the flat normal within one 8-bit step |
| `red_mean`, `green_mean` | Means of the **stored** channels, 0..1. A flat map has 0.5; a map with inverted green (DirectX instead of OpenGL) has `green_mean` mirrored around 0.5 |
| `strength_p95` | The 95th percentile of the angle in degrees between the decoded vector and the flat normal, `atan2(sqrt(x^2 + y^2), z)`; independent of the length of the vector |

## `ao`, `emission`

`ao` has the general ids and `dark_fraction`, the fraction of texels with a value below `--ao-dark-below` or
`textures.ao.dark_below`. `emission` has the general ids (`max` is the brightest channel of the brightest texel)
and `lit_fraction`, the fraction of texels above `--emission-lit-above` or `textures.emission.lit_above`. Without the
bound the id is not measured.

## `orm` and packed images

`--channels` or `--packed` give the role of each channel (`ao`, `emission`, `mask`, `metallic`, `roughness`). Each
channel is measured as that role with its own ids under the role prefix: `ao_mean`, `roughness_range`,
`metallic_mid_fraction`. The ids of the file (`width`, `channels`, ...) are in the document once. A channel that
the image does not have is an error.

## Consistency of the maps

In the combined document: `sizes_equal` is true when all images have the same width and height. `size_ratio_max` is
the larger of the ratio of the largest to the smallest width and the same for the heights; 1 when equal.

## Checked

`tests/test_blender_textures.py` writes images with known values (8-bit and 16-bit, grey, RGB and RGBA) and checks the
ids against values computed by hand; it needs `GAMEART_BLENDER`. Not covered: EXR and other float images, grey images
with alpha, images with more than 4 channels, and large textures (all used texels are held as 64-bit floats with four
channels, an estimated 0.5 GB for 4096 x 4096 pixels; not measured).
