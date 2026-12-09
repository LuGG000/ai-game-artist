---
name: validate-asset
description: Checks a 3D asset in Unity against the game's art profile by measuring it with `art measure` and judging the numbers with `python -m gameart evaluate`. Use after importing or changing a model, before accepting an asset, or when asked whether an asset meets the game's rules.
---

# Validate an asset

Unity measures; the art profile of the game decides. There are no built-in budgets in the tools, so a profile must
exist first (see the `create-art-profile` skill). One evaluator judges every measurement document, whichever tool
wrote it.

## Steps

1. Find the game's art profile (`art-profile.json` or the path the project's docs name). Without one there is no
   verdict; say so and offer to create it.
2. Measure the asset in Unity. `--asset` is an asset path under `Assets/`, or the name or hierarchy path of an
   object in the open scene; `--output` writes the document as JSON:
   ```
   export UNITY_PROJECT_PATH=<project path>
   unity status --until-ready
   unity command art measure --asset Assets/<folder>/<name>.prefab --output <dir>/<name>.unity.json
   ```
   Measuring does not change the project or the open scene.
3. Judge it from the toolkit's root:
   ```
   python -m gameart evaluate --measurements <dir>/<name>.unity.json --profile <path to art-profile.json> [--class <class>] [--target <target>]
   ```
   Add `--brief` to read only the rules that did not pass, without the measurements (the exit code stays the same);
   leave it out when you need a number that passed.
   Exit code 0 means passed (or not judged), 1 means at least one error rule failed, 2 means the profile could not
   be applied.
4. Report each rule with `status` `fail` and its `value` against its `constraint`. A rule with status
   `not_measured` was not checked by this tool; the same ids may be measured by the other measuring tools of the
   toolkit (Blender, glTF), which write the same document format. Merge nothing by hand: evaluate each document and
   report which rules each source covered.
5. For a failing asset, say which source value to change (model, import settings or prefab settings), fix it
   there, import again and repeat from step 2.

## Rules

- All budgets, sizes, names and tolerances come from the game's art profile. Never judge with numbers from memory,
  from `profiles/examples/` or from another game.
- Do not edit a measurement document or a profile to turn a failure into a pass unless the user asked for the rule
  to change.
- Measurement ids and their meaning are in `docs/measurements.md`; lengths are metres.
- An asset with LOD levels: `run.py -- measure --object <root>` measures level 0 under the root's name, without the
  other levels and the collision objects; `--all-levels` gives the sum of everything, which is what Unity counts and
  what the exported file holds (`docs/lod-collision.md`). Compare numbers only between the same kind.
