# Critique and sign-off

Two commands make "finished" something that can be checked: `critique` records what was looked at and what was
found, `signoff` passes only when the evidence for an asset is complete. Neither judges how an asset looks. They
make sure that someone looked, against the game's own questions, and that it can be read afterwards.

## Settings

All three are required by the commands; none has a built-in value. They resolve like every setting (class chain,
target, overrides), so a character class can have other questions than a prop class.

| Key | Type | Meaning |
|---|---|---|
| `review.checklist` | object | Short id -> one question a picture answers with yes or no. The questions of the game's style guide |
| `review.stages` | list of strings | Where pictures are looked at, in free names, e.g. `["blender", "engine"]`. Every stage needs a critique round |
| `review.sources` | list of strings | The `source` of the reports that must have passed, e.g. `["blender", "gltf", "unity"]` |
| `review.independent` | boolean | True: the last round of every stage must come from a reviewer who did not build the asset (`critique --independent`, agent `asset-reviewer`). False: the builder's own round counts |

```json
"settings": {
  "review": {
    "checklist": {
      "silhouette": "Is the silhouette one clear, chunky shape?",
      "accent": "Is the accent colour limited to a stripe and small parts?"
    },
    "stages": ["blender", "engine"],
    "sources": ["blender", "gltf", "unity"],
    "independent": true
  }
}
```

## Review pictures

A critique needs pictures of the look, not of the mesh. Two commands render an asset alone in a fixed photo rig,
with its own materials, two lights that turn with the camera and a grey background:

```
blender --background --factory-startup asset.blend --python gameart/blender/run.py -- look --object SM_Crate_01 --environment studio --output-dir pictures
unity command art review --asset Assets/Art/Crate/SM_Crate_01.prefab --output-dir pictures/unity --environment studio
```

`--environment` says what the asset can reflect: `flat` is even light with nothing to reflect, so metal and
glossy paint look grey; `studio` is a grey sky with a bright band at the horizon and a dark ground, the same in
both commands. The Blender command leaves out the LOD levels above 0 and the collision objects and names its
files `<asset>_look_<view>.png`; with `--object` set to a LOD level it shows that level alone, which is how a
lower level is judged (the Unity command shows the whole prefab). The rig is how the asset is photographed, not how the game lights it.

## The critique file

One JSON file per asset. `critique` appends a round; the artist answers its points.

```
python -m gameart critique --profile art-profile.json --asset SM_Crate_01 --stage blender --picture front.png --picture side.png --file critique.json
```

```json
{
  "asset": "SM_Crate_01",
  "rounds": [
    {
      "stage": "blender",
      "independent": false,
      "pictures": ["C:/work/front.png", "C:/work/side.png"],
      "points": {
        "silhouette": { "question": "Is the silhouette one clear, chunky shape?", "verdict": "fail", "note": "front.png: the feet vanish under the body" },
        "accent": { "question": "...", "verdict": "pass", "note": "side.png: one stripe and the handle" }
      },
      "changes": ["feet wider and further out"]
    }
  ]
}
```

- `verdict`: `null` (not answered), `"pass"`, `"fail"` or `"accepted"` (a person accepted the deviation; the note
  says who and why).
- `note`: what was seen and in which picture. A pass without a note does not count.
- `pictures`: pictures of the look, shaded and with materials. The commands cannot tell a render from a
  wireframe; choosing pictures that can answer the questions is the artist's part.
- `changes`: what was changed because of this round.
- `independent`: true when the round was added with `critique --independent`, by a reviewer who did not build
  the asset. The commands cannot check who answered; the flag is the reviewer's statement.
- Rounds are history: a correction is a new round, not an edit of an old one.

`critique` refuses a stage the profile does not list, a picture that does not exist, and a round without
pictures (exit code 2).

## Sign-off

```
python -m gameart signoff --profile art-profile.json --asset SM_Crate_01 --critique critique.json --report measure.json --report textures.json --report gltf.json --report unity.json
```

`--brief` leaves out the sources and stages that have no problem and only counts them (`clean_sources`,
`clean_stages`); the exit code is the same.

It prints a document and exits with 0 (signed off) or 1 (something is missing, listed under `problems`):

- every source of `review.sources` has at least one report for this asset, and each of them passed; a report
  that was not judged against a profile does not count;
- every rule was measured by at least one of the reports. A report lists every rule of its class, but a source
  measures only part of them (Blender sees n-gons, the engine sees colliders), so a single report shows many
  rules as not measured. Together the reports must leave none; `unmeasured_rules` lists those they do;
- every stage of `review.stages` has a round, and its last round names pictures that exist and answers every
  question of the checklist with `pass` or `accepted`, each with a note; with `review.independent` true that
  round must be an independent one.

`accepted` lists the points a person accepted. Reports of other assets in the given files are ignored. A rigged
asset has reports under two names, the armature root and its mesh: name the mesh with `--part <object>`, and its
reports, including those of `rig-pose-test` (`<mesh>|<pose>`), count for the asset. `reports` says how many were
counted. An unknown
verdict, a critique file of another asset or a missing review setting is exit code 2.
