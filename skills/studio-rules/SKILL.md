---
name: studio-rules
description: Loads the art rules of the game being worked on, that is its budgets, topology rules, naming scheme, PBR reference values and style guide, from the game's art profile and the documents it names. Use at the start of any work on a 3D asset for a game, before modelling, texturing, exporting or judging an asset.
---

# Studio rules

The toolkit carries no rules of its own. What an asset of this game must look like and how big it may be is
written down by the game, in two places:

- the **art profile** (`art-profile.json` in the game's repository, or the path its docs name): rules that the
  tools check with numbers, and settings that the tools work with;
- the **documents** the profile names under `"documents"`: what numbers cannot express, such as the style
  guide, the naming scheme with examples, PBR reference values, do's and don'ts.

## Steps

1. Find the profile. If the game has none, stop and use the `create-art-profile` skill; do not work from an
   example profile or from habits. If the profile names no style guide, write one with the `style-guide` skill
   before modelling.
2. Print what applies to the asset at hand:

   ```
   python -m gameart settings --profile <art-profile.json> --asset <asset name> [--class <class>] [--target <target>]
   ```

   It shows the class the asset falls into, its settings and the absolute paths of the documents.
3. Read every document it lists, completely, before the first modelling step. Read the class's rules in the
   profile (`classes.<class>.rules`, with the class it `extends` and any `overrides` that match the name).
4. Work to those rules. Where a document and the profile disagree, or a document is vague where a decision is
   needed, ask the user and offer to record the answer in the profile or the document.

## What goes where

- A rule that can be measured belongs in the profile as a rule on a measurement id (`docs/measurements.md`), so
  the tools check it: triangle and material counts, texture sizes, texel density, naming patterns, pivot, UV
  overlap, LOD and collision tightness, export consistency, and for a look of flat colours the share of each
  palette colour on the visible surface (`docs/palette.md`).
- A value a tool needs in order to act belongs in the profile's settings (`docs/settings.md`): texel density,
  padding, bake maps and sizes, export options, LOD levels, collision naming.
- Everything else belongs in a document: silhouette and shape language, colour palette, material look, wear and
  dirt, what to avoid.
- The final judgement of how an asset looks belongs to a person. Prepare it with pictures (`asset-loop` skill,
  review sheet), do not replace it.
