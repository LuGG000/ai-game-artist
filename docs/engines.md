# Game engines

The toolkit is not tied to one game engine. Everything up to the exported file works for any engine; what happens
inside an engine exists for Unity only. This page says what belongs to which side, what an adapter for another
engine would have to provide, and what the conventions of three engines are. For Godot and Unreal there is no
engine adapter and nothing was tested inside an engine: their example profiles are written from the engines'
documentation.

## What is engine-neutral

No value that judges or shapes an asset is built in, for any engine: it comes from the game's art profile
(`docs/profiles.md`, `docs/settings.md`) or from an argument.

- The profile, the rules and the evaluator (`python -m gameart evaluate`), and the settings.
- Measuring in Blender (`measure`, `diagnose`, `reference-*`), UV (`uv`), bake (`bake`), retopology and edge flow,
  rigging checks, modular kits, tiling materials and the texture checks.
- `lod`, `collision`, `pivot`, `apply-transforms` and `sockets` (`docs/lod-collision.md`). The names of the LOD
  levels (`lod.name`) and of the collision mesh (`collision.name`) are settings, because engines read different
  names.
- `export` to GLB, glTF or FBX with the verification of the file against the Blender source (`docs/export.md`).
- Measuring and validating a glTF file without Blender or an engine (`python -m gameart gltf-measure`).
- The review sheet (`python -m gameart review-sheet`) that puts pictures and reports side by side.

## What exists only for Unity

The Unity package `unity/com.lugg.gameart` adds the `art` group to the Unity CLI:

- `art measure` measures a model asset, prefab or scene object in Unity and writes a measurement document.
- `art import` imports a GLB, glTF or FBX and saves a prefab with the settings given as arguments. Its conventions:
  LOD levels are the child objects whose name ends in `_LOD<n>` (`--lod-screen-heights`), so use
  `lod.name` = `{name}_LOD{index}`; collision meshes are the child objects that match the glob of
  `--collision-objects`, which has to fit `collision.name` (for `{name}_COL`, `*_COL`).
- `art review` renders the object alone, with its own lights, for the review sheet.

The package changes nothing on its own: every value is an argument.

## What an adapter for another engine would have to provide

To close the loop inside another engine, as Unity does, an adapter needs three things:

1. **Import** the exported file with the settings taken from arguments (scale, collider kind, LOD setup, static
   flags), never from values built into the adapter, and report what it did.
2. **Measure** the imported asset in the engine and write a measurement document in the format of
   `docs/measurements.md` (`"source"` names the engine, the ids are the ones the profile's rules use). The
   evaluator then judges it like any other source.
3. **Render isolated review pictures** (the asset alone, own lights, fixed views) that `review-sheet` can show next
   to the Blender pictures.

Without an adapter the loop for an engine ends with the file that `export` verified against Blender and the report of
`gltf-measure`; the import into the engine is then done and looked at by a person.

## Conventions of three engines

The Unity row is the only one the toolkit has a package for. The Godot and Unreal rows are from the documentation of
the engines as the author knows it; they were not tested inside Godot or Unreal and may differ in a given engine
version. The example profiles `profiles/examples/godot-export.json` and `profiles/examples/unreal-export.json` use
them.

| | Unity | Godot 4 | Unreal Engine 5 |
|---|---|---|---|
| File format | GLB or glTF (glTFast), FBX | glTF 2.0, GLB (the recommended format) | FBX |
| Up axis, units | Y up, metre; glTF is Y up and metres | Y up, metre; glTF is Y up and metres | Z up, centimetre; the FBX file states its axes and unit and the importer converts |
| LOD naming | child objects `<name>_LOD<n>` | none: Godot generates mesh LODs on import | meshes `<mesh>_LOD<n>` in the FBX become LODs |
| Collision naming | the objects that match the glob of `art import --collision-objects` | suffix hints on the node name: `-col`, `-convcol`, `-colonly`, `-convcolonly` | prefix `UBX_`, `UCX_`, `USP_`, `UCP_` followed by the name of the mesh and a number, e.g. `UCX_SM_Crate_01_00` |
| Convex collider size | a convex Mesh Collider takes at most 255 triangles; with more, Unity builds a partial hull and logs it (from Unity's documentation, not run here). Set a rule on `collision_triangles`, or use `collision.kind` `decimated_hull` with `collision.max_triangles` | not looked up | not looked up |
| Verified here | Yes, as far as the repository's tests go: the Blender export is verified against its source and the glTF is validated; the package has Editor tests and the crate import (`examples/crate`) is its end-to-end case. Not re-run for this page. | No. From documentation only; the GLB export and the node name of the collision mesh are tested in Blender and with the glTF reader, not in Godot. | No. From documentation only; the FBX is only written and imported again in Blender, never in Unreal. |

## What the example profiles settle and what you must decide

Both examples are complete and schema-valid, hold one class, and say in their `description` that they were not
tested inside the engine.

`godot-export.json`: GLB with Y up, modifiers applied and triangulated, like the Unity example; the collision mesh is
a convex hull named `{name}-convcolonly`, so that Godot's importer makes a convex collision shape from the node
without a visible mesh. Godot does not read `lod.name`; the pattern is only there for the `lod` command. Decide
yourself whether you want manual LOD levels at all and whether the node with the hint belongs to the asset root or
below it.

`unreal-export.json`: FBX with Blender's default axes (`-Z` forward, `Y` up), `global_scale` 1 with the unit scale
applied, smoothing written per face (`FACE`) and no tangents. Not set, because the toolkit has no key for it or the
value depends on your project: the FBX options of the exporter beyond the `export.fbx.*` keys (they stay at Blender's
defaults), the LOD method and levels, the collision kind beyond a convex hull and the import options in the Unreal
editor. Decide yourself:

- whether `SMOOTH_GROUP` or `EDGE` suits your meshes better than `FACE` for smoothing,
- whether tangents should be exported (`export.tangents`) instead of letting Unreal compute them,
- how a collision name must read when the mesh has LOD levels: Unreal matches `UCX_<mesh>_<nn>` to a mesh name and
  the examples use the name of the asset root (`UCX_{name}_00`).

Check an FBX export in the engine before relying on it; the toolkit's verification only proves that Blender reads
back what it wrote.
