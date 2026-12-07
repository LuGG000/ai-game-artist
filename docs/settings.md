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
| `export.format` | `GLB`, `GLTF_SEPARATE`, `FBX` | File format; `GLTF_SEPARATE` writes a `.gltf` with its `.bin` and textures | export |
| `export.apply_modifiers` | boolean | Export the evaluated mesh, modifiers applied | export |
| `export.tangents` | boolean | Export tangents (FBX: tangent space) | export |
| `export.y_up` | boolean | glTF only: convert Blender's Z up to Y up | export |
| `export.triangulate` | boolean | Triangulate a temporary copy of the meshes before exporting | export |
| `export.vertex_colors` | boolean | Export the active colour attribute; false exports none | export |
| `export.image_format` | `AUTO`, `JPEG`, `WEBP`, `NONE` | glTF only: format of the exported textures, as the exporter offers it | export |
| `export.file_name` | string | File name pattern; `{name}` is the asset name, the suffix must fit the format | export |
| `export.directory` | string | Directory below `--output-dir`; `{name}` and `{class}` are replaced; `.` for `--output-dir` itself | export |
| `export.exclude_collections` | list of strings | Collections whose objects are never exported, nested collections included; `[]` for none | export |
| `export.selection` | `object_and_children` | What belongs to an asset | export |
| `export.fbx.axis_forward`, `export.fbx.axis_up` | `X`, `Y`, `Z`, `-X`, `-Y`, `-Z` | FBX only: the exporter's axes | export |
| `export.fbx.global_scale` | number | FBX only: the exporter's scale | export |
| `export.fbx.apply_unit_scale` | boolean | FBX only: apply the scene's unit scale | export |
| `export.fbx.mesh_smooth_type` | `OFF`, `FACE`, `EDGE`, `SMOOTH_GROUP` | FBX only: how smoothing is written | export |
| `export.fbx.colors_type` | `NONE`, `SRGB`, `LINEAR` | FBX only, needed when `export.vertex_colors` is true | export |
| `lod.method` | `collapse`, `planar`, `unsubdivide` | How the levels are made: edge collapse, dissolving flat faces, undoing subdivision | lod |
| `lod.levels` | list of objects | One entry per level after LOD0: `{"ratio": 0.5}` or `{"triangles": 400}` for `collapse`, `{"angle": 5}` degrees for `planar`, `{"iterations": 1}` for `unsubdivide` | lod |
| `lod.preserve_uv_seams` | boolean | `planar` only (needed there): do not dissolve across UV seams and UV borders. Not available for the other methods; a true value is an error | lod |
| `lod.preserve_sharp` | boolean | `planar` only (needed there): do not dissolve across sharp edges. A true value is an error for the other methods | lod |
| `lod.preserve_boundaries` | boolean | `planar` only (needed there): keep the open borders of the mesh. A true value is an error for the other methods | lod |
| `collision.kind` | `box`, `convex_hull`, `decimated_hull` | Kind of collision mesh | collision |
| `collision.name` | string | Name pattern of the collision object; `{name}` is the name of the asset root, e.g. `{name}_COL` or `UCX_{name}_00` | collision |
| `collision.max_triangles` | integer | Triangle limit of a `decimated_hull`, at least 4; needed for that kind only | collision |
| `pivot.origin` | `base_center`, `center`, `bounds_min` or `[x, y, z]` | Where the origin goes; `[x, y, z]` is a world position | pivot |
| `sockets.pattern` | string | Glob on the names of the empties that count as sockets, e.g. `SOCKET_*` | sockets |
