# Palette shares

`palette` measures which colours an asset shows: the share of the visible surface that has each colour of the
game's palette as its base colour. It turns a statement of a style guide such as "the accent colour is about a
tenth of the surface" into a rule.

```
blender --background --factory-startup asset.blend --python gameart/blender/run.py -- palette --object SM_Crate_01 --profile art-profile.json [--output palette.json]
```

## Settings

All three are required; an argument wins over the profile.

| Key | Meaning |
|---|---|
| `style.palette` | Name -> colour: `"#rrggbb"` or `[r, g, b]` in sRGB 0..255. Names are lower snake case |
| `style.palette_tolerance` | Largest distance in sRGB (Euclidean over the three channels of 0..255) at which a colour counts as a palette colour. 0 asks for the exact colour; a baked 8-bit texture needs about 2 |
| `style.palette_views` | Views the surface is judged from, out of `front`, `back`, `left`, `right`, `top`, `three_quarter` (the views of `diagnose`). There is no view from below: the underside of an object that stands on the ground does not count |

```json
"settings": {
  "style": {
    "palette": { "white": "#e8e6e0", "navy": "#1e283e", "orange": "#f07a16" },
    "palette_tolerance": 12,
    "palette_views": ["front", "back", "left", "right", "top"]
  }
},
"rules": {
  "palette_share_white": { "min": 0.5 },
  "palette_share_orange": { "max": 0.15 },
  "palette_unmatched_share": { "max": 0.02 }
}
```

## What is measured

40000 points are spread evenly over the surface of the asset (level 0 of an asset with LOD levels; collision
objects are left out), always the same points for the same mesh. Each point has

- a base colour: the Base Color of the Principled BSDF of its face's material, a constant or, when an image
  texture is connected, the texel at the point's UV. A base colour that comes from other nodes cannot be read;
  bake it first. The image is read from its file;
- for every view, whether the view sees it: the point faces the view and nothing of the asset lies between.

A point counts once for every view that sees it, weighted by how squarely it faces that view, which is its area
in that view's picture. The share of a palette colour is the weight of the points nearest to that colour and
within the tolerance, over the weight of all seen points.

| Id | Meaning |
|---|---|
| `palette_share_<name>` | Share of the seen surface with that palette colour, 0..1 |
| `palette_unmatched_share` | Share with a colour outside the palette |
| `palette_unmatched_colors` | The most common colours outside the palette, at most 5; similar colours form one group, named by its mean |
| `palette_visible_samples` | Points that at least one view sees |

## Limits

- It is the base colour, not what a render shows: light, shadow, ambient occlusion, emission, roughness and the
  engine's tone mapping play no part. A light that is too bright in the engine is not found here.
- Shares are sampled: with the points of this command they are good to about one percent of the surface. A part
  smaller than that can be missed.
- A gradient or a detailed texture has many colours; most of them are outside a palette of flat colours. For
  such a look the measure says little.
- Orthographic views from fixed sides, not the game's camera.
