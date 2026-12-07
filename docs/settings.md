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
| `uv.seams.from_sharp` | boolean | Mark edges that are marked sharp as UV seams | `uv` (`--seams-from-sharp`) |
| `uv.seams.from_material_borders` | boolean | Mark edges between faces of different materials as UV seams | `uv` (`--seams-from-material-borders`) |
| `uv.seams.angle` | number | Degrees; also mark edges whose faces enclose a greater angle. Optional: without it no edge is marked for its angle | `uv` (`--seams-angle`) |
| `uv.seams.clear` | boolean | Remove the existing seams before marking. Optional: without it they stay | `uv` (`--seams-clear`) |
| `uv.unwrap.method` | string | `angle_based`, `conformal`, `minimum_stretch` or `smart_project` | `uv` (`--unwrap-method`) |
| `uv.unwrap.angle` | number | Degrees; the angle limit of `smart_project`, required for that method | `uv` (`--unwrap-angle`) |
| `uv.texel_density` | number | Pixels per metre every UV island is scaled to | `uv` (`--texel-density`) |
| `uv.texture_size` | number | Side of the square texture in pixels that texel density and padding refer to | `uv` (`--texture-size`) |
| `uv.padding_pixels` | number | Pixels between packed islands and between islands and the border, at `uv.texture_size` | `uv` (`--padding-pixels`) |
| `uv.pack.rotate` | boolean | Islands may turn by multiples of 90 degrees while packing | `uv` (`--pack-rotate`) |
| `uv.pack.keep_scale` | boolean | Pack without changing island sizes. Optional: without it the scale is kept exactly when a density step ran earlier in the same command | `uv` (`--pack-keep-scale`) |
| `uv.lightmap.layer` | string | Name of the second UV layer for lightmaps | `uv` (`--lightmap-layer`), `measure` |
| `uv.lightmap.padding_pixels` | number | Pixels between lightmap islands and to the border, at `uv.lightmap.texture_size` | `uv` (`--lightmap-padding-pixels`) |
| `uv.lightmap.texture_size` | number | Side of the lightmap in pixels | `uv` (`--lightmap-texture-size`) |
| `uv.trims` | list | Trim sheet entries `{"material": "M_Trim_Wood", "rect": [u_min, v_min, u_max, v_max], "fit": "height"}`; `fit` is `height`, `width` or `stretch` | `uv` (`--trims`, a JSON list) |
