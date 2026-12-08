# Export

`gameart/blender/export.py` writes assets from Blender to glTF or FBX and checks every file against its source.
Nothing about the export is built in: each value is an `export.*` setting of the game's art profile
(`docs/settings.md`) or a `--set` argument, which wins. A value that is neither is an error (exit code 2) that
names the key.

## Command

```
blender --background --factory-startup asset.blend --python gameart/blender/run.py -- export --object SM_Crate_01 --profile art-profile.json --output-dir out [--set export.tangents=false] [--no-verify] [--output result.json]
```

- An **asset** is an object together with its children. LOD levels, collision meshes and sockets
  (`docs/lod-collision.md`) are children of the asset root, so they travel in the same file.
- `--object` (several times), `--all-meshes` and `--collection NAME` select assets. Every object without a parent
  in the collection, nested collections included, is one asset. One file is written per asset, named by
  `export.directory` and `export.file_name` below `--output-dir`; `{name}` is the asset name and `{class}` the
  class of the profile (or `--class`).
- Assets that are themselves in a collection of `export.exclude_collections` are skipped with a note on stderr.
  Children in such a collection are left out of the file, and out of the comparison.
- `--set KEY=VALUE` sets any setting for this run; the value is JSON (`true`, `["Reference"]`) or a plain string.
- With `--profile` the result is a report of `gameart.profile`, so the rules of the profile can judge the
  `export_*` measurements (`docs/measurements.md`). Without it the result holds the measurements only.
- The result is a JSON object for one `--object`, otherwise an array. Exit code 0: exported and verified or not
  verified; 1: a verification or a profile rule failed; 2: usage or profile error.

Each result adds to the report: `path`, `format`, `verified` (true, false, or null when not checked),
`export_checks` and `vertices`.

```json
{
  "asset": "SM_Crate_01", "path": "out/SM_Crate_01.glb", "format": "GLB", "verified": true,
  "measurements": { "export_checks_failed": 0, "export_triangles_delta": 0, "export_bounds_max_delta": 0.0 },
  "export_checks": [
    { "id": "triangles", "reader": "gltf", "source": 780, "exported": 780, "equal": true },
    { "id": "bounds_x", "reader": "blender", "source": 1.0, "exported": 1.0, "equal": true }
  ],
  "vertices": { "source": 392, "gltf": 652, "reimported": 652 }
}
```

## What is exported

- Only the selection, only from the active scene (`use_active_scene`), never the whole file.
- `export.apply_modifiers`: modifiers are evaluated. With `export.triangulate` the exporter receives temporary
  triangulated copies of the meshes (Blender's default triangulation), so the engine sees the triangles that
  `measure` counts; the copies are removed again. Shape keys are not carried into such a copy.
- `export.vertex_colors`: true exports the active colour attribute, false none. For FBX the colour space comes
  from `export.fbx.colors_type`.
- FBX: `export.tangents` is the exporter's tangent space; everything else of the FBX exporter keeps Blender's
  defaults apart from the `export.fbx.*` keys. `export.y_up` and `export.image_format` are glTF only.
- Skinned assets (`docs/rigging.md`): an asset that holds an armature or a mesh with an Armature modifier is one
  asset with the armature as its root (pass the armature to `--object`; its skinned meshes are children). The
  glTF exporter's skin options come from settings, all four required for such an asset: `export.skinning`
  (`export_skins`), `export.deform_bones_only` (`export_def_bones`: only the deform bones become joints, which a
  Rigify rig needs because its control bones are not for the engine), `export.animations` (`export_animations`) and
  `export.rest_position` (`export_rest_position_armature`). Assets without an armature need none of them. FBX is
  refused for skinned assets. The armature modifiers are left out of a triangulated copy, as the exporter leaves
  them out of the modifiers it applies, so a bent armature is not deformed twice.
- The selection, the active object and the mode of the session are restored, and no temporary data stays in it.
  The glTF mesh of a triangulated copy carries Blender's `.001` suffix; node names are those of the objects.

## Verification

`verify_export(root, path, settings)` measures the exported file in two independent ways and compares both with
`measure_object` of the source (the objects that are exported, modifiers evaluated):

1. **`gltf`**: `gameart.gltf.measure` reads the file with no help of Blender (GLB and glTF only).
2. **`blender`**: the file is imported into a temporary scene and measured like the source with `measure_object`.
   The scene and everything it imported are removed afterwards. Imported materials that Blender renamed
   (`M_Crate.001`) are compared by their original name.

Compared: triangles, material count, material names, the bounding box size per axis (tolerance
`BOUNDS_TOLERANCE`, 0.1 mm, because files store float32), `pivot_to_lowest_point`, and the UV layers. Vertex
counts are reported and not judged, since seams split vertices.

For a skinned asset the source is measured in rest pose when `export.rest_position` is true, and so is the file
that is read back, which matters when it holds animations (Blender poses an imported armature by one of them).
A glTF gets two
more checks from `gameart.gltf.read_gltf`: `skins` (one per armature) and `joints` (the deform bones of the
armatures, or all bones without `export.deform_bones_only`). Without `export.animations` the file must hold no
animation (`animations` equal to 0). A mesh with no weights is not skinned by the exporter, so `skins` fails for it.

The axes are converted explicitly. A glTF with Y up is compared with the Blender sizes `(x, z, y)`. A glTF with
`export.y_up` false keeps Blender's axes in the file but is imported as if it had Y up, so the re-imported object
is compared with `(x, z, y)` and the file with `(x, y, z)`. For such a file the pivot is not compared, because
`gameart.gltf` measures the height along glTF Y. The bounds of `gameart.gltf` are the box of the local boxes of
rotated nodes, so a rotated node can make a correct file look larger; apply rotations before exporting.

`--verify` is on by default for glTF. For FBX it is off by default and only the Blender re-import runs.
A failed check makes `verified` false and the command exit with 1.

## Engine presets

A preset is a profile fragment, not code. `profiles/examples/unity-export.json` is a complete valid profile with
one class whose `export` settings work with Unity and glTFast (GLB, Y up, tangents, modifiers applied,
triangulated). Copy what fits into the game's own profile, or `extends` it.

## Verified and not verified

Verified by tests: GLB and GLTF_SEPARATE export with the Unity example, evaluated modifiers, the exclusion of
collections, batch export, the axis conversion in both directions, the failure of a wrong export, and FBX with
axes `-Z`/`Y`, scale 1 and unit scale applied, re-imported with the same axes; skinned assets: a two-bone arm, a rig
with a non-deforming root with and without `export.deform_bones_only`, a bent armature (exported in rest pose) and a
generated Rigify rig (160 joints, glTF-Validator without errors). An arm with two actions exported with
`export.animations` true: both animations in the file, every check equal. Seen once by hand and not covered by a
test: a figure with 19 bones and two clips imported into Unity with both clips at their lengths.

Not verified: FBX in Unity itself (only the Blender round trip), FBX with another scale, `WEBP` and `NONE` image
formats, vertex colours with real colour data, skinned FBX (refused), objects with shape keys, and a scene unit scale other than 1 (it shows up as a failed
comparison).
