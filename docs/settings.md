# Settings

Rules judge an asset; settings tell the tools that change an asset what to do: which texel density to
unwrap to, which maps to bake at which size, how to export, which LOD levels to build. Like rules they belong to
the game and live in its art profile. No tool has a built-in value for something that shapes the asset: a value
comes from an argument or from the profile, and a tool that finds neither stops with an error.

## In the profile

```json
{
  "name": "my-game",
  "classes": {
    "prop": {
      "match": "SM_*",
      "settings": {
        "uv": { "texel_density": 512, "padding_pixels": 8 },
        "bake": { "size": 1024, "maps": ["base_color", "normal", "orm"] }
      }
    },
    "hero_prop": { "extends": "prop", "settings": { "bake": { "size": 2048 } } }
  },
  "overrides": [
    { "match": "SM_Gate_*", "settings": { "uv": { "texel_density": 1024 } } }
  ],
  "targets": {
    "handheld": { "classes": { "prop": { "settings": { "bake": { "size": 512 } } } } }
  }
}
```

Settings are resolved exactly like rules: parent profile, class chain, target, overrides. A later step replaces
single keys, so `hero_prop` above keeps the maps of `prop` and only changes the size.

```
python -m gameart settings --profile art-profile.json --asset SM_Crate_01 [--class prop] [--target handheld]
```

prints the settings an asset resolves to. Tools read them through `gameart.profile.resolve_settings` and
`gameart.profile.require_setting`. An argument given on the command line always wins over the profile.

## Keys

The first level is the name of the tool area. Each tool lists its keys here when it is added.

| Key | Type | Meaning | Used by |
|---|---|---|---|
| `bake.size` | integer | Edge length of the square textures in pixels | `bake` |
| `bake.samples` | integer | Cycles samples per texel | `bake` |
| `bake.margin_pixels` | integer | Pixels the islands are extended into the texels around them | `bake` |
| `bake.maps` | list of strings | Maps to bake: `base_color`, `normal`, `roughness`, `metallic`, `ao`, `emission`, `curvature`, `thickness`, `material_id` | `bake` |
| `bake.image_format` | string | Blender image format id, e.g. `PNG` | `bake` |
| `bake.device` | string | `GPU` (OptiX, then CUDA, else CPU) or `CPU` | `bake` |
| `bake.cage_extrusion` | number, metres | High-to-low: how far the rays start above the low-poly surface | `bake`, high-to-low only |
| `bake.max_ray_distance` | number, metres | High-to-low: how far the rays reach, 0 for unlimited | `bake`, high-to-low only |
| `bake.thickness_distance` | number, metres | Solid depth at which the `thickness` map is 1 | `bake`, only with the `thickness` map |
| `bake.pair_suffixes` | list of two strings | High-to-low: high suffix and low suffix that pair `--low` with its high-poly object by name | `bake`, `--low` without `--high` |
| `bake.packing` | object | Channel-packed images: name to three or four entries, each a map id (`ao`, `metallic.r`) or a number | `bake`, optional |
| `bake.fill` | object | Map id to the value (number, or 3 or 4 numbers) of texels no island covers | `bake`, optional |
| `bake.uv_layer` | string | UV layer to bake onto; default the active one | `bake`, optional |
