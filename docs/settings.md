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
| `uv.texel_density` | number | Target texel density in pixels per metre; the texel density map is coloured relative to it | `diagnose` |
| `uv.texture_size` | number | Texture side in pixels that the texel density refers to | `diagnose` |
