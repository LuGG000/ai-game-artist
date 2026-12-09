---
name: critique-asset
description: Runs a critique round on a 3D asset before it is called finished, by rendering pictures, answering the game's review checklist from them point by point, comparing with a reference, fixing what fails and recording it, then checks with the signoff command that reports and critique are complete. Use after modelling and again after the engine import, whenever an asset is about to be reported as done, and when asked to review, critique or sign off an asset.
---

# Critique an asset

Passing every measurement does not make an asset look right. The numbers say it is clean; the critique says it
fits the game. The first version of an asset is a draft: look at it, compare it, correct it, then look again.

The questions are the game's (`settings.review.checklist` in its art profile, with the style guide named under
`documents`). If the profile has none, write them with the `style-guide` skill first.

## A round

1. Make pictures of the current state. Every round needs pictures that show the look: shaded, with the
   materials, from several sides. A wireframe or a UV picture shows topology, not the look, and cannot answer a
   question about colour or surface.
   - Blender: `run.py -- look --object NAME --environment studio --output-dir DIR` renders the asset shaded
     with its materials from every view, headless; in the live Blender the `look` tool of the Blender MCP with
     `shading` rendered does the same. Light the object as the style guide says; a picture under the wrong
     light misleads.
   - Add `--sheet` to `look` and open the one contact sheet (`sheet` in the result) instead of each view. Render
     with `--size 384` between fixes and with the default size only for the round you record.
   - Engine: `unity command art review --asset <prefab> --output-dir DIR --environment studio` (Unity). Colours
     and emission can differ from Blender, so the engine round is not a repeat of the Blender round.
   - `--environment studio` gives metal and glossy paint a bright horizon and a dark ground to reflect; with
     `flat` they look grey. Use `studio` whenever the asset has metal or gloss.
2. Add the round to the asset's critique file:
   ```
   python -m gameart critique --profile P --asset NAME --stage blender --picture a.png --picture b.png --file critique.json
   ```
   It writes one point per question, unanswered.
   When the profile has a palette (`style.palette`), also run
   `run.py -- palette --object NAME --profile P`: it gives the colour shares of the visible surface as numbers,
   which answers a question about colour amounts better than the eye.
3. Look at the pictures and answer every point in the file: `"verdict": "pass"` or `"fail"`, and in `"note"` what
   you saw and in which picture. Put a reference picture next to yours for the question of whether it fits.
   Be strict: a point passes when a stranger would agree from the picture alone.
4. Fix every failed point in the step that caused it (shape in the model, colour in the material, a seam in the
   UVs) and run the later steps again. List what you changed under `"changes"` of that round.
5. Run a new round on the new pictures. Repeat until the last round of the stage has no failed point. A point
   you cannot fix with the tools stays `"fail"`; report it. Only when the user accepts a deviation, set
   `"accepted"` and write in the note who accepted it and why.

Do a round for every stage the profile lists in `review.stages`.

## Independent review

Whoever built an asset judges it kindly. When the profile sets `review.independent` to true, the round that
counts must come from a reviewer who did not build the asset:

1. Finish the asset and your own round first, so the reviewer does not get a draft.
2. Start the `asset-reviewer` agent (`game-art:asset-reviewer`) with the asset name, the profile, the critique
   file and the files of the stage: the .blend file, or the prefab path and the Unity project. Give it nothing
   else: no summary of what you did and no opinion of the result.
3. It makes its own pictures, adds a round with `critique --independent` and reports the failed points.
4. Fix them in the step that caused them, run the loop again, and start the reviewer again on the new state.
   The reviewer decides when a point passes, not you.

If you cannot start another agent (you are a subagent yourself, or the tool is missing), say so in your report:
the asset is then not signed off, and the session that started you has to run the reviewer.

## Sign-off

```
python -m gameart signoff --profile P --asset NAME --critique critique.json --report r1.json --report r2.json ...
```

Give it the final report of every source (`review.sources`): the Blender measure, the texture check, the export,
the glTF report, the engine report. Exit code 0 means every source has a passed report, every rule was measured
by at least one of them, and the last round of every stage answers every question; 1 lists what is missing under
`problems`. A rule that no report measured is not checked: run the command that measures it, do not drop it.
For a rigged asset add `--part <mesh object>`: the mesh below the armature has its reports under its own name. Report an asset as finished only
with exit code 0, and name the accepted points.

## Rules

- The check proves that the critique took place and can be read, not that it was right. The final judgement of
  how an asset looks belongs to a person: hand over the pictures (`review-sheet`) with the critique file.
- Do not answer a point from memory of what you built. Answer it from the picture.
- Record the round before you fix anything, also when points fail. A file that only holds passing rounds hides
  what was wrong.
- You built the asset, so you judge it kindly. Where the style guide gives a measure ("no thin parts",
  "accent about a tenth"), compare with numbers (`measure`, `palette`) instead of with your impression, and
  when in doubt mark the point as failed.
- Metal needs something to reflect. With `--environment flat` chrome looks grey; render it with `studio`
  before you judge it. The studio is a grey room, not the game's scene: how metal looks under the game's own
  sky is still for a person to see in the game.
- Do not edit an earlier round to make it pass; add a new one. The file is the history of the asset.
- `docs/review.md` describes the file and the settings.
