# ai-game-artist

Tooling that lets an AI agent run a 3D game-asset loop on its own:
build in Blender, check with numbers, bake, export glTF, import into Unity, review, fix.

No limit is built in. Triangle budgets, texture sizes, naming and every other rule come from a per-game
profile; without a profile the validators only measure.

## Layout

| Path | Content |
|---|---|
| `gameart/` | Python package (standard library only, apart from `gameart/blender/`): profile loading and evaluation, `python -m gameart` |
| `gameart/blender/` | Blender-side measuring (runs inside Blender): `measure.py` and the headless entry `run.py` |
| `schema/` | JSON Schema of the art profile |
| `profiles/examples/` | Example profiles; no game inherits from them |
| `docs/` | Profile format and measurement ids |
| `skills/` | Agent skills |
| `examples/crate/` | End-to-end test asset: model, bake, export, reference render, Unity import |
| `tests/` | pytest tests |

## Profiles

Tools write measurement documents; `python -m gameart evaluate` judges one against a game's profile.
See `docs/profiles.md`.

## Measuring in Blender

```
blender --background --factory-startup asset.blend --python gameart/blender/run.py -- measure --object SM_Crate_01 --profile art-profile.json
```

Without `--profile` the result is a measurement document, with it the report of `gameart.profile`. It goes to
`--output` or, as one line starting with `gameart `, to stdout. The exit code is 0 for passed or not judged, 1 for
failed, 2 for a usage or profile error. `--object` can be repeated and `--all-meshes` measures every mesh object
without parent; both give a JSON array. `--texture-size <px>` sets the texture size for the texel density. See
the docstring of `gameart/blender/run.py`.

In a live Blender, for example through the Blender MCP:

```
import bpy, sys
sys.path.insert(0, r"<repo>")
from gameart.blender import measure
measure.measure_object(bpy.data.objects["SM_Crate_01"])
```

## Crate example

```
blender --background --factory-startup --python examples/crate/model_crate.py -- --output crate.blend
blender --background --factory-startup crate.blend --python examples/crate/bake.py -- --output crate_baked.blend --textures-dir textures --size 1024 --samples 32
blender --background --factory-startup crate_baked.blend --python examples/crate/export_glb.py -- --output SM_Crate_01.glb
gltf_validator -o SM_Crate_01.glb
unity command script run --file examples/crate/unity/CrateImport.cs --entry CrateImport.Import --args '["<absolute path>/SM_Crate_01.glb","Assets/Art/Crate/SM_Crate_01.glb",1.0]'
```

The bake runs headless because long jobs time out on the Blender MCP socket. `model_crate.build_crate()` can
also be called in a live Blender.

## Requirements

Blender 5.3, Unity 6 with the Pipeline package and glTFast, glTF-Validator. Paths are passed in, nothing is
expected on `PATH`.

## Tests

```
set GAMEART_BLENDER=<path to blender.exe>
set GAMEART_GLTF_VALIDATOR=<path to gltf_validator.exe>
uv run pytest
```

Tests that need Blender or the validator are skipped when the variables are not set.

## License

GPL-3.0-or-later, see `LICENSE`.
