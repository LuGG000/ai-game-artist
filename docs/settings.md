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
| `export.skinning` | boolean | Assets with an armature or an Armature modifier, glTF only (needed for them): write the skin and the joint weights | export |
| `export.deform_bones_only` | boolean | Skinned assets: only the deform bones become joints (the exporter's option to export deformation bones only), needed for Rigify rigs | export |
| `export.animations` | boolean | Skinned assets: export the actions of the armature as glTF animations | export |
| `export.rest_position` | boolean | Skinned assets: write the skeleton in rest pose instead of the current pose; the verification measures the rest pose too | export |
| `animation.contact_height` | number | Blender units above the ground up to which a vertex counts as standing on it; with it `clip-check` measures the speed of the parts on the ground. Optional: without it those ids are left out | clip-check (`--contact-height`) |
| `lod.name` | string | Name pattern of the levels; `{name}` is the name of the asset root, `{index}` the level (0 for the original mesh); it must contain `{index}`. The pattern is the convention of the engine or its importer, e.g. `{name}_LOD{index}`, which Unity's `art import --lod-screen-heights` expects | lod (`--name-pattern`) |
| `lod.method` | `collapse`, `planar`, `unsubdivide`, `meshopt` | How the levels are made: edge collapse, dissolving flat faces, undoing subdivision, or gltfpack's simplifier, which keeps UV seams in place (for textures with a pattern) | lod |
| `lod.levels` | list of objects | One entry per level after LOD0: `{"ratio": 0.5}` or `{"triangles": 400}` for `collapse` and `meshopt`, `{"angle": 5}` degrees for `planar`, `{"iterations": 1}` for `unsubdivide` | lod |
| `lod.preserve_uv_seams` | boolean | `planar` (needed): do not dissolve across UV seams and UV borders. `meshopt` (needed, equal to `lod.preserve_sharp`): collapse seams and hard edges only along themselves; false also collapses across them. Not available for `collapse` and `unsubdivide`; a true value is an error | lod |
| `lod.preserve_sharp` | boolean | `planar` (needed): do not dissolve across sharp edges. `meshopt` (needed): the same switch as `lod.preserve_uv_seams`. A true value is an error for `collapse` and `unsubdivide` | lod |
| `lod.preserve_boundaries` | boolean | `planar` (needed): keep the open borders of the mesh. `meshopt` (needed): every vertex of an open border stays. A true value is an error for `collapse` and `unsubdivide` | lod |
| `lod.error_limit` | number above 0, at most 1 | `meshopt` only (needed there): the largest error a level may have, as a share of the size of the mesh. The simplifier stops there, so a level can keep more triangles than requested | lod (`--error-limit`) |
| `collision.kind` | `box`, `convex_hull`, `decimated_hull` | Kind of collision mesh | collision |
| `collision.name` | string | Name pattern of the collision object; `{name}` is the name of the asset root, e.g. `{name}_COL` or `UCX_{name}_00` | collision |
| `collision.max_triangles` | integer | Triangle limit of a `decimated_hull`, at least 4; needed for that kind only | collision |
| `pivot.origin` | `base_center`, `center`, `bounds_min` or `[x, y, z]` | Where the origin goes; `[x, y, z]` is a world position | pivot |
| `sockets.pattern` | string | Glob on the names of the empties that count as sockets, e.g. `SOCKET_*` | sockets |
| `kit.grid` | number or `[x, y, z]` | Cell size of the modular kit in metres | `kit-check`, `kit-snap` (`--grid`) |
| `kit.pivot` | `base_center`, `bounds_min`, `center` | Where the origin of a kit piece must sit relative to its bounds | `kit-check` (`--pivot`) |
| `kit.tolerance` | number, metres | How far a coordinate may be off a grid line and still count as on it; how far two border vertices may be apart and still meet | `kit-check`, `kit-snap` with `--vertices` (`--tolerance`) |
| `engine.unity_project` | string | Path of the game's own Unity project: where `art import` and `art review` work and which project `unity open` starts. Needed for the Unity steps; the toolkit's test project is never a default | skills `asset-loop`, `import-3d-asset`, `review-rig` |
| `kit.border_band` | number, metres | A vertex nearer than this to a bounding plane but not on it is a lip | `kit-check` (`--border-band`) |
| `rig.bones` | list of objects | The bones of `rig-build` in the object space of the mesh: `{"name", "head": [x, y, z], "tail": [x, y, z], "parent": name or null, "connected": bool, "deform": bool}`, all keys required | `rig-build` (`--bones`, a JSON file) |
| `rig.roll` | `none` or a Calculate Roll type | Bones list only: `none` keeps every roll at 0; a type (`GLOBAL_POS_Z`, `POS_X`, ...) recalculates the roll of all bones. The types that need a viewport, the active bone or the cursor are refused | `rig-build` (`--roll`) |
| `rig.armature_name` | string | Name pattern of the armature, `{name}` is the mesh, e.g. `{name}_Armature`; `rig-bind` finds the armature by it | `rig-build`, `rig-bind` (`--armature-name`, `--armature`) |
| `rig.rigify.metarig` | string | Type of the Rigify metarig to add instead of a bones list: `human`, `basic_human`, `cat`, ... as the Add menu names it | `rig-build` (`--rigify-metarig`) |
| `rig.rigify.fit` | `none`, `height` | `none` leaves the metarig where Blender adds it; `height` scales it uniformly to the height of the mesh, puts its feet at the lowest point of the mesh and its centre under the centre of the mesh | `rig-build` (`--rigify-fit`) |
| `rig.rigify.generate` | boolean | Also generate the control rig from the metarig | `rig-build` (`--rigify-generate`) |
| `rig.rigify.metarig_name` | string | Name pattern of the metarig when the rig is generated, `{name}` is the mesh; needed with `rig.rigify.generate` | `rig-build` |
| `rig.bind.method` | `automatic_weights`, `envelope`, `empty_groups` | How `rig-bind` weights the mesh: bone heat, bone envelopes, or empty vertex groups for the deform bones | `rig-bind` (`--method`) |
| `rig.bind.limit_influences` | integer | Optional: most bones per vertex, an engine constraint. `rig-bind` keeps the strongest N, `rig-check` counts the vertices above it | `rig-bind`, `rig-check` (`--limit-influences`, `--influence-limit`) |
| `rig.bind.normalize` | boolean | Optional: make the deform weights of every vertex sum to 1 after binding | `rig-bind` (`--normalize`) |
| `rig.bind.clean_threshold` | number, 0 to 1 | Optional: remove deform weights below this after binding | `rig-bind` (`--clean-threshold`) |
| `rig.symmetry.axis`, `rig.symmetry.left`, `rig.symmetry.right` | `X`, `Y` or `Z`, and two strings | Optional, all three together: the mirror axis of the mesh and the suffixes of the left and right bones (`.L`, `.R`); without them `rig-check` leaves the symmetry ids out | `rig-check` (`--symmetry-axis`, `--symmetry-left`, `--symmetry-right`) |
| `rig.test_poses` | list of objects | The poses of `rig-pose-test`: `{"name", "bones": {"BoneName": {"rotation_euler_degrees": [x, y, z]}}}` | `rig-pose-test` (`--poses`, a JSON file) |
| `uv.seams.from_sharp` | boolean | Mark edges that are marked sharp as UV seams | `uv` (`--seams-from-sharp`) |
| `uv.seams.from_material_borders` | boolean | Mark edges between faces of different materials as UV seams | `uv` (`--seams-from-material-borders`) |
| `uv.seams.angle` | number | Degrees; also mark edges whose faces enclose a greater angle. Optional: without it no edge is marked for its angle | `uv` (`--seams-angle`) |
| `uv.seams.clear` | boolean | Remove the existing seams before marking. Optional: without it they stay | `uv` (`--seams-clear`) |
| `uv.unwrap.method` | string | `angle_based`, `conformal`, `minimum_stretch` or `smart_project` | `uv` (`--unwrap-method`) |
| `uv.unwrap.angle` | number | Degrees; the angle limit of `smart_project`, required for that method | `uv` (`--unwrap-angle`) |
| `uv.texel_density` | number | Pixels per metre every UV island is scaled to; the texel density picture of `diagnose` is coloured relative to it | `uv`, `diagnose` (`--texel-density`) |
| `uv.texture_size` | number | Side of the square texture in pixels that texel density and padding refer to | `uv`, `diagnose`, `measure` (`--texture-size`) |
| `uv.padding_pixels` | number | Pixels between packed islands and between islands and the border, at `uv.texture_size` | `uv` (`--padding-pixels`) |
| `uv.pack.rotate` | boolean | Islands may turn by multiples of 90 degrees while packing | `uv` (`--pack-rotate`) |
| `uv.pack.keep_scale` | boolean | Pack without changing island sizes. Optional: without it the scale is kept exactly when a density step ran earlier in the same command | `uv` (`--pack-keep-scale`) |
| `uv.lightmap.layer` | string | Name of the second UV layer for lightmaps | `uv` (`--lightmap-layer`), `measure` |
| `uv.lightmap.padding_pixels` | number | Pixels between lightmap islands and to the border, at `uv.lightmap.texture_size` | `uv` (`--lightmap-padding-pixels`) |
| `uv.lightmap.texture_size` | number | Side of the lightmap in pixels | `uv` (`--lightmap-texture-size`) |
| `uv.trims` | list | Trim sheet entries `{"material": "M_Trim_Wood", "rect": [u_min, v_min, u_max, v_max], "fit": "height"}`; `fit` is `height`, `width` or `stretch` | `uv` (`--trims`, a JSON list) |
| `bake.size` | integer | Edge length of the square textures in pixels | `bake` |
| `bake.samples` | integer | Cycles samples per texel | `bake` |
| `bake.margin_pixels` | integer | Pixels the islands are extended into the texels around them | `bake` |
| `bake.maps` | list of strings | Maps to bake: `base_color`, `normal`, `roughness`, `metallic`, `ao`, `emission`, `curvature`, `thickness`, `material_id`, `coverage` | `bake` |
| `bake.image_format` | string | Blender image format id, e.g. `PNG` | `bake` |
| `bake.device` | string | `GPU` (OptiX, then CUDA, else CPU) or `CPU` | `bake` |
| `bake.cage_extrusion` | number, metres | High-to-low: how far the rays start above the low-poly surface | `bake`, high-to-low only |
| `bake.max_ray_distance` | number, metres | High-to-low: how far the rays reach, 0 for unlimited | `bake`, high-to-low only |
| `bake.thickness_distance` | number, metres | Solid depth at which the `thickness` map is 1 | `bake`, only with the `thickness` map |
| `bake.pair_suffixes` | list of two strings | High-to-low: high suffix and low suffix that pair `--low` with its high-poly object by name | `bake`, `--low` without `--high` |
| `bake.packing` | object | Channel-packed images: name to three or four entries, each a map id (`ao`, `metallic.r`) or a number | `bake`, optional |
| `bake.fill` | object | Map id to the value (number, or 3 or 4 numbers) of texels no island covers | `bake`, optional |
| `bake.uv_layer` | string | UV layer to bake onto; default the active one | `bake`, optional |
| `tile.size_metres` | number, metres | World size one repeat of a tiling texture covers; the tile plane of `tile-bake` is this big. `tile-bake` also reads `bake.size`, `bake.samples`, `bake.maps`, `bake.image_format`, `bake.device`, `bake.packing`, `bake.fill` | `tile-bake` (`--tile-size-metres`) |
| `style.palette` | object | Name (lower snake case) to colour, `"#rrggbb"` or 3 sRGB values of 0..255: the colours of the game's style guide. `docs/palette.md` | `palette` (`--palette`) |
| `style.palette_tolerance` | number | Largest sRGB distance at which a base colour counts as a palette colour | `palette` (`--tolerance`) |
| `style.palette_views` | list of strings | The views the surface is judged from: `front`, `back`, `left`, `right`, `top`, `three_quarter` | `palette` (`--views`) |
| `review.checklist` | object | Short id to one question a picture answers with yes or no; the questions of the game's style guide. `docs/review.md` | `critique`, `signoff` |
| `review.stages` | list of strings | Where pictures are looked at, e.g. `blender`, `engine`; every stage needs a critique round | `critique`, `signoff` |
| `review.sources` | list of strings | The `source` of the reports that must have passed, e.g. `blender`, `gltf`, `unity` | `signoff` |
| `review.independent` | boolean | Whether the last critique round of every stage must come from a reviewer who did not build the asset | `signoff` |
| `textures.metallic.mid_low`, `textures.metallic.mid_high` | number, 0 to 1 | Metallic values strictly between them are mid values; both are needed for `mid_fraction` and `binary_fraction` | texture-check (`--metallic-mid-low`, `--metallic-mid-high`) |
| `textures.ao.dark_below` | number, 0 to 1 | Occlusion below this is dark; needed for `dark_fraction` | texture-check (`--ao-dark-below`) |
| `textures.emission.lit_above` | number, 0 to 1 | Emission above this is lit; needed for `lit_fraction` | texture-check (`--emission-lit-above`) |
| `retopo.recipe` | `quadriflow`, `voxel`, `decimate` | Recipe that turns the source into a low-poly | retopo (`--recipe`) |
| `retopo.name` | string | Name pattern of the result object; `{name}` is the source's name, e.g. `{name}_low` | retopo (`--name`) |
| `retopo.target_faces` | integer | `quadriflow`: face count the remesh aims at | retopo (`--target-faces`) |
| `retopo.target_triangles` | integer | `decimate`: triangle count to collapse to; `voxel`: optional, collapse the voxel mesh to it. Not together with `retopo.ratio` | retopo (`--target-triangles`) |
| `retopo.ratio` | number, above 0 up to 1 | `decimate`: share of the source's triangles to keep | retopo (`--ratio`) |
| `retopo.voxel_size` | number, metres | `voxel`: edge length of a voxel; the object needs a uniform scale | retopo (`--voxel-size`) |
| `retopo.quadriflow.use_symmetry`, `.preserve_sharp`, `.preserve_boundary`, `.preserve_attributes`, `.smooth_normals` | boolean | `quadriflow`: the options of Blender's QuadriFlow operator, all needed | retopo |
| `retopo.quadriflow.seed` | integer, 0 or more | `quadriflow`: seed of the remesh | retopo |
| `retopo.voxel.adaptivity` | number, 0 or more | `voxel`: how much flat areas are simplified | retopo |
| `retopo.voxel.fix_poles`, `.preserve_volume`, `.preserve_attributes` | boolean | `voxel`: the options of Blender's voxel remesh, all needed | retopo |
| `retopo.decimate.use_symmetry` | boolean | `decimate` and `voxel` with a triangle target: collapse symmetrically | retopo |
| `retopo.decimate.symmetry_axis` | `X`, `Y`, `Z` | Needed when `retopo.decimate.use_symmetry` is true | retopo |
| `retopo.merge_distance` | number, metres | Optional post step: merge vertices closer than this. Without it no merge | retopo (`--merge-distance`) |
| `retopo.shrinkwrap` | boolean | Optional post step: project the result onto the source. Without it, or false, no shrinkwrap | retopo (`--shrinkwrap`) |
| `retopo.shrinkwrap_method` | `NEAREST_SURFACEPOINT`, `NEAREST_VERTEX` | Needed with `retopo.shrinkwrap` | retopo |
| `retopo.shrinkwrap_mode` | enum of the Shrinkwrap modifier's `wrap_mode`, e.g. `ON_SURFACE` | Needed with `retopo.shrinkwrap` | retopo |
| `retopo.shrinkwrap_offset` | number, metres | Needed with `retopo.shrinkwrap`; distance kept from the source surface | retopo |
| `retopo.triangulate` | boolean | Optional post step: triangulate the result. Without it, or false, none | retopo (`--triangulate`) |
| `retopo.triangulate_quad_method`, `retopo.triangulate_ngon_method` | enums of the Triangulate modifier | Needed with `retopo.triangulate` | retopo |
| `retopo.transfer_normals` | boolean | Optional post step: transfer the source's custom normals. Without it, or false, none | retopo (`--transfer-normals`) |
| `retopo.transfer_normals_mapping` | enum of the Data Transfer modifier's `loop_mapping`, e.g. `POLYINTERP_LNORPROJ` | Needed with `retopo.transfer_normals` | retopo |
| `edge_flow.joint_weight_min`, `edge_flow.joint_weight_max` | number, 0 to 1 | Weights strictly between them are the transition zone of a joint; needed when joints are measured | edge-flow (`--joint-weight-min`, `--joint-weight-max`) |
| `rig.joint_groups` | list of strings | Vertex groups (or bone names) of the joints whose loops `edge-flow` counts; optional, `--joints` replaces it | edge-flow (`--joints`) |
