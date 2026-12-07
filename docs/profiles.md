# Art profiles

A profile holds the rules of one game. The tools measure every asset the same way; a profile decides what the
numbers mean. There are no built-in limits: without a profile a report contains measurements and no verdict.

The profile lives in the game's repository, for example as `art-profile.json`. Its format is described by
`schema/art-profile.schema.json`; `profiles/examples/` contains examples that no game inherits from.

## Structure

```json
{
  "name": "my-game",
  "extends": "../studio/art-profile.json",
  "classes": {
    "prop": {
      "match": "SM_*",
      "rules": {
        "triangles": { "max": 4000 },
        "materials": { "max": 2, "severity": "warn" },
        "name": { "pattern": "SM_[A-Z][A-Za-z0-9]*_[0-9]{2}" }
      }
    },
    "hero_prop": { "extends": "prop", "rules": { "triangles": { "max": 15000 } } }
  },
  "overrides": [
    { "match": "SM_Gate_*", "rules": { "triangles": { "max": 9000 } } }
  ],
  "targets": {
    "handheld": { "classes": { "prop": { "rules": { "triangles": { "max": 1500 } } } } }
  }
}
```

- **Classes** are named by the game. `match` is a glob on the asset name that picks the class when none is
  given; `extends` inherits the rules of another class.
- **Rules** are keyed by measurement id (see `measurements.md`). A rule has one or more constraints and an
  optional `severity` and `note`.
- **Settings** sit next to `rules` in a class, an override or a target. They are the values the tools that
  change an asset work with; see `settings.md`.
- **Documents** (`"documents": {"style_guide": "docs/art/style-guide.md"}`, at the top level) name the files of
  the game that an agent reads before it works on assets: style guide, naming scheme, PBR reference values. Paths
  are relative to the profile file; `python -m gameart settings` prints them as absolute paths.
- **Overrides** change rules for assets whose name matches a glob.
- **Targets** are variants such as platforms or quality tiers. A target changes classes and can add overrides.
- **`extends`** at the top merges this file over a parent profile, so a studio can keep shared rules in one place.

Rules are resolved in this order: parent profile, class chain, target, overrides. A later step replaces single
keys of a rule, so an override can raise `max` and keep the rest.

## Constraints

| Key | Meaning |
|---|---|
| `min`, `max` | Inclusive bounds for numbers |
| `equals` | The value must equal this |
| `allowed` | The value must be one of the list |
| `pattern` | Regular expression that must match the whole string |

A measurement that is a list passes when every element passes.

`severity` is `error` (default), `warn` or `off`. Only failed `error` rules make a report fail. A rule whose
measurement the tool did not produce is reported as `not_measured` and does not fail the report.

## Evaluating

Every measuring tool writes a measurement document:

```json
{ "asset": "SM_Crate_01", "source": "blender", "measurements": { "triangles": 780, "materials": 1 } }
```

```
python -m gameart evaluate --measurements crate.json --profile art-profile.json [--class prop] [--target handheld] [--output report.json]
```

The report repeats the measurements and adds one entry per rule with `value`, `constraint`, `severity` and
`status` (`pass`, `fail`, `not_measured`). Exit code 0 means passed or not judged, 1 means at least one error,
2 means the profile could not be applied.
