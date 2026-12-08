# Baking

`bake` writes texture maps of mesh objects with Cycles in headless Blender. It has no values of its own:
size, samples, margin, maps, ray distances, packing and fill come from arguments or from the game's art profile
(`bake` settings, listed in `settings.md`), the argument winning. A value that is neither given nor in the
profile is an error (exit code 2) that names the key. A bake takes minutes, so run it as a job (`jobs.md`).

```
blender --background --factory-startup asset.blend --python gameart/blender/run.py -- bake --object SM_Crate_01 --profile art-profile.json --textures-dir textures
```

Blender is started with `--python-exit-code 1`, as for the other commands. The result, one JSON document per
baked object (an array for several), goes to `--output` or to stdout as one line starting with `gameart `.
Exit code: 0 success, 2 usage, profile or setting error (also a bake Cycles refuses, with its message).

## Modes

- **Self bake**: `--object NAME` (repeatable) or `--all-meshes`. The object's own materials are baked onto its
  UV layer. Procedural materials work.
- **High-to-low**: `--low NAME --high NAME[,NAME...]` projects the high-poly objects onto the UVs of the low-poly
  object. `--cage-extrusion` and `--max-ray-distance` (metres; `bake.cage_extrusion`, `bake.max_ray_distance`)
  are required; Blender casts the rays from the low-poly surface pushed out by the extrusion, inwards, up to
  the ray distance (0 means unlimited). `--cage NAME` names a cage object whose surface is the ray origin
  instead of the extrusion. The materials that count are those of the high-poly objects; the low-poly object
  needs no material.
- **Pairing by name**: `--low NAME` (repeatable) without `--high` finds the high-poly object by naming.
  `--pair-suffixes _high,_low` (`bake.pair_suffixes`, high suffix first) takes the low object's name, removes the low
  suffix and adds the high suffix: `Rock_low` pairs with `Rock_high`. Nothing is paired without the suffixes
  being given.

`--high` and `--cage` need exactly one `--low`. Several objects write several image sets; `--material-name`
needs exactly one object. Objects are selected for the bake and everything is put back afterwards: materials
(temporary ones are removed again), selection, active object, render engine, samples, device and denoising of
the scene, the Cycles device preferences and the images of the file. Only `--material-name` and `--save` leave
something behind.

## Values

All are arguments (`--size` ...) and settings (`bake.size` ...); see `settings.md` for the types.

| Value | Meaning |
|---|---|
| `bake.size` | Edge length of the square textures in pixels |
| `bake.samples` | Cycles samples per texel |
| `bake.margin_pixels` | Pixels the islands are extended into the texels around them (Blender's `EXTEND` margin) |
| `bake.maps` | Which maps to bake, see below |
| `bake.image_format` | Blender image format id of the files, read from Blender (`PNG`, `OPEN_EXR`, `TARGA`, ...); the extension follows |
| `bake.device` | `GPU` or `CPU`. `GPU` tries OptiX, then CUDA and falls back to the CPU; the result names the device used and has a `device_note` when it is not the requested one |
| `bake.uv_layer` | Optional. UV layer to bake onto; without it the active layer |
| `bake.fill` | Optional. Value of the texels no island and no margin covers, per map |
| `bake.packing` | Optional. Channel-packed images |
| `bake.thickness_distance` | Metres; only for the `thickness` map |

`--textures-dir` is always an argument, `--save FILE` writes the `.blend` after all bakes.

## Fill

`bake.fill` maps a map id to the value of uncovered texels: a number (grey) or three or four numbers, as they
should appear in the file. With the default of Blender, black texels, a small margin and mipmaps, thin islands
turn dark in the game; a neutral value such as `{"normal": [0.5, 0.5, 1.0], "ao": [1, 1, 1]}` prevents it. A
map without an entry keeps black texels. The margin is applied after the fill, so it extends the island values
over the fill.

## Packing

`bake.packing` maps the name of an image to its channels, red first, three or four entries:

```json
"packing": { "orm": ["ao", "roughness", "metallic"], "rm": ["roughness", 0.5, "metallic.r", 1.0] }
```

An entry is a map id, optionally with the channel to take (`.r`, `.g`, `.b`, `.a`; red when left out), or a
number that fills the channel. The image is `<object>_<name>.<ext>` (`SM_Crate_01_orm.png`), Non-Color, and has an
alpha channel when it has four entries. Every map a pack uses must be in `bake.maps`; a map that goes into a
pack is not also written on its own. The values are those the maps' files would show, also for the sRGB maps
`base_color` and `emission`.

## Maps

Maps that are written on their own are `<object>_<map id>.<ext>` in `--textures-dir`. Image colour space in
brackets. Temporary materials are copies of the source materials or new ones; the originals are not touched.

| Map | How it is produced in Blender 5.3 Cycles |
|---|---|
| `base_color` (sRGB) | EMIT bake. Each source material is copied and its surface replaced by an Emission shader that emits what feeds the Base Color input of the material's Principled BSDF (a link, or the constant). The DIFFUSE pass is not used: it is black for metals and weakened by the specular layer (a red of 1.0 came out as 251). A material without Principled BSDF is an error |
| `normal` (Non-Color) | NORMAL pass, tangent space, +X +Y +Z (OpenGL: glTF, Unity). A flat surface is 128, 128, 255. A self bake includes the bump and normal map nodes of the material |
| `roughness` (Non-Color) | ROUGHNESS pass |
| `metallic` (Non-Color) | Cycles has no metallic pass. Like `base_color`, but emitting the Metallic input |
| `ao` (Non-Color) | AO pass. Its ray length is the Ambient Occlusion distance of the scene's World (World properties, Ambient Occlusion); a file without a World uses Blender's own |
| `emission` (sRGB) | EMIT pass: what the materials emit, colour times strength |
| `curvature` (Non-Color) | EMIT bake of the Geometry node's Pointiness. 0.5 is flat, more is convex, less is concave. Pointiness is computed per vertex, so a mesh needs vertices where the curvature should show: the faces of a plain cube are all one value (177), a plane is 128. Nothing is scaled, the values stay close to 0.5 |
| `thickness` (Non-Color) | EMIT bake of an Ambient Occlusion shader node with Inside on (the rays go into the object) and Only Local on (only the object itself occludes). 1.0 means there is at least `bake.thickness_distance` of solid behind the point, 0.0 means the rays leave the object at once. A 1 m cube with 0.5 m gives 1.0 in the middle of a face, a 2 cm slab below 0.05 |
| `material_id` (Non-Color) | Every material slot is replaced by a flat emission colour that depends only on the slot index: hue = index times 0.618034 (modulo 1), saturation and value 1. Slot 0 is red (255, 0, 0), slot 1 is (0, 74, 255). The result lists slot, material name and colour. The file holds these exact values; with samples above 1 the texels at the border of two slots can be a blend. In a high-to-low bake the slots are those of the high-poly objects, so two highs with the same slot index share a colour |
| `coverage` (Non-Color) | White where a UV island covers the texel, black elsewhere, baked without the margin. It is the mask of the used texels: pass it to `texture-check --mask-image` so that the statistics of a map leave out the margin and the fill value |

Denoising is off during the bake so that it does not smear normals and ids; Cycles' pixel filter is Blender's.

**`height` is not offered.** Cycles has no distance pass. A height map from the high-to-low ray hits would need
the hit positions (a float bake of the Geometry node's Position of the high-poly objects works), the
low-poly position and normal per texel, a convention for the zero level and the range, and a margin that
treats the three images alike. That is a design of its own, and a map that is not reliable is left out.

## Baked material

`--material-name NAME` builds a material and gives it to the object (the object's material slots are replaced by
this one material and all faces use it; a material of that name that exists already is an error, exit code 2, so pick
another name or remove the old material). Without the option the object's materials are not touched. The material is
wired the way the glTF exporter reads it:

- `base_color` and `emission` (with Emission Strength 1) image to the Principled BSDF,
- `normal` through a Normal Map node,
- `roughness`, `metallic`: the channel they were written to (a Separate Color node on the image), to the Roughness
  and Metallic inputs,
- `ao`: its channel into the `Occlusion` input of the `glTF Material Output` node group.

Other maps (`curvature`, `thickness`, `material_id`, `coverage`) have no place in a glTF material; the result lists them in
`maps_not_in_material`. The images of the material stay in the `.blend` file, as external files. Without
`--material-name` the images are removed from the file; the files on disk stay.

## Result

```json
{
  "object": "SM_Crate_01", "mode": "self", "high": [], "device": "OPTIX", "device_note": null,
  "size": 1024, "samples": 32,
  "images": [
    { "path": "C:/work/textures/SM_Crate_01_base_color.png", "width": 1024, "height": 1024,
      "colorspace": "sRGB", "format": "PNG", "maps": ["base_color"], "channels": null },
    { "path": "C:/work/textures/SM_Crate_01_orm.png", "width": 1024, "height": 1024,
      "colorspace": "Non-Color", "format": "PNG", "maps": ["ao", "roughness", "metallic"],
      "channels": { "r": "ao", "g": "roughness", "b": "metallic" } }
  ],
  "material": "M_Crate_01", "maps_not_in_material": [], "material_ids": null,
  "timings": { "maps": { "base_color": 0.31 }, "write": 0.04, "total": 2.5 }
}
```

`timings` are seconds. `material_ids` is only set when `material_id` was baked.

## Progress

`gameart.jobs.report_progress(done / total, map)` is called before each map, `total` being the maps of all objects of
the call, and with `1.0, "done"` at the end. For several objects the step reads `<object>: <map>`. A `job status`
shows it while Blender works; see `jobs.md`.

## In a live Blender

`gameart.blender.bake.bake_target(obj, sources, options)` does one object; see the module for `Options`. A
bake of more than a few seconds belongs in a headless job: the Blender MCP socket gives up after 180 seconds.
