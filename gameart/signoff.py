"""Critique rounds and the sign-off check: an asset is finished when the evidence for it is on file.

`critique` adds a round to an asset's critique file: the pictures that were looked at and one point per question
of the game's checklist, for the artist to answer. `signoff` passes only when every source the game asks for has
a passed report, every rule was measured by at least one of the reports, and the last critique round of every
stage answers every question with "pass" (or "accepted" by a person). It checks that the critique took place and
can be read, not that it was right.

The checklist, the stages and the sources are settings of the game's art profile (`review.*`, docs/review.md).
Standard library only.
"""
import json
from pathlib import Path

from gameart import profile as profiles
from gameart import review, workspace

VERDICTS = ("pass", "fail", "accepted")  # accepted: a person accepted the deviation; the note says who and why
OPEN = None  # verdict of a point nobody answered yet


class SignoffError(Exception):
    """A critique file that cannot be used, or a wrong argument."""


def _review_settings(profile, asset, class_name, target):
    class_name, settings = profiles.resolve_settings(profile, asset, class_name, target)
    checklist = profiles.require_setting(settings, "review", "checklist")
    stages = profiles.require_setting(settings, "review", "stages")
    sources = profiles.require_setting(settings, "review", "sources")
    independent = profiles.require_setting(settings, "review", "independent")
    if not isinstance(independent, bool):
        raise profiles.ProfileError("Setting 'review.independent' must be true or false")
    questions = checklist.values() if isinstance(checklist, dict) else ()
    if not questions or not all(isinstance(question, str) for question in questions):
        raise profiles.ProfileError("Setting 'review.checklist' must be an object of id -> question with an entry")
    for name, value in (("stages", stages), ("sources", sources)):
        if not isinstance(value, list) or not all(isinstance(entry, str) for entry in value):
            raise profiles.ProfileError(f"Setting 'review.{name}' must be a list of names")
    return class_name, checklist, stages, sources, independent


def load_critique(path, asset):
    """The critique document of an asset; a file that does not exist yet is an empty one."""
    path = Path(path)
    if not path.exists():
        return {"asset": asset, "rounds": []}
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise SignoffError(f"Cannot read critique '{path}': {error}") from error
    if not isinstance(document, dict) or not isinstance(document.get("rounds"), list):
        raise SignoffError(f"'{path}' is not a critique file: it has no list 'rounds'")
    if document.get("asset") != asset:
        raise SignoffError(f"'{path}' is the critique of '{document.get('asset')}', not of '{asset}'")
    return document


def add_round(document, stage, pictures, checklist, stages, independent=False):
    """Append a round with one unanswered point per question of the checklist and return it.

    independent: the round is answered by a reviewer who did not build the asset.
    """
    if stage not in stages:
        raise SignoffError(f"Stage '{stage}' is not one of the game's stages {stages} (review.stages)")
    missing = [str(picture) for picture in pictures if not Path(picture).is_file()]
    if missing:
        raise SignoffError(f"Pictures that do not exist: {missing}")
    if not pictures:
        raise SignoffError("A critique round needs at least one picture that was looked at")
    entry = {
        "stage": stage,
        "independent": independent,
        "pictures": [str(Path(picture).resolve()) for picture in pictures],
        "points": {
            point: {"question": question, "verdict": OPEN, "note": ""} for point, question in checklist.items()
        },
        "changes": [],
    }
    document["rounds"].append(entry)
    return entry


def _stage_result(stage, rounds, checklist, independent):
    result = {"stage": stage, "rounds": len(rounds), "open": [], "accepted": [], "problems": []}
    if not rounds:
        result["problems"].append(f"Stage '{stage}' has no critique round")
        return result
    last = rounds[-1]
    if independent and last.get("independent") is not True:
        result["problems"].append(
            f"The last round of stage '{stage}' was answered by the builder; the game asks for a reviewer who "
            "did not build the asset (review.independent)"
        )
    pictures = last.get("pictures") or []
    if not pictures:
        result["problems"].append(f"The last round of stage '{stage}' names no picture")
    gone = [picture for picture in pictures if not Path(picture).is_file()]
    result["problems"] += [f"Picture of stage '{stage}' does not exist: {picture}" for picture in gone]
    points = last.get("points") or {}
    for point in checklist:
        answer = points.get(point) or {}
        verdict = answer.get("verdict", OPEN)
        if verdict is not OPEN and verdict not in VERDICTS:
            raise SignoffError(
                f"Point '{point}' of stage '{stage}' has the verdict '{verdict}'; use one of {list(VERDICTS)}"
            )
        if verdict in ("pass", "accepted") and not str(answer.get("note", "")).strip():
            result["problems"].append(f"Point '{point}' of stage '{stage}' has no note saying what was seen")
        elif verdict == "accepted":
            result["accepted"].append(point)
        elif verdict != "pass":
            result["open"].append(point)
            state = "is not answered" if verdict is OPEN else "failed"
            result["problems"].append(f"Point '{point}' of stage '{stage}' {state} in the last round")
    return result


def _source_result(source, reports):
    result = {"source": source, "reports": len(reports), "passed": bool(reports), "problems": []}
    if not reports:
        result["problems"].append(f"No report from source '{source}' for this asset")
    for report in reports:
        if report.get("passed") is None:
            result["problems"].append(f"A report from '{source}' was not judged against a profile")
        elif report["passed"] is False:
            result["problems"].append(f"A report from '{source}' failed with {report.get('errors')} error(s)")
    result["passed"] = not result["problems"]
    return result


def _belongs(report, names):
    """A report is the asset's when it is about the asset or one of its named parts, also in a test pose."""
    subject = str(report.get("asset", "")).split("|")[0]  # rig-pose-test reports are named "<mesh>|<pose>"
    return subject in names


def check(asset, profile, critique, reports, class_name=None, target=None, parts=()):
    """The sign-off document of an asset; `signed_off` is true when nothing is missing.

    parts: objects of the asset that have reports under their own name, such as the mesh below an armature.
    """
    class_name, checklist, stages, sources, independent = _review_settings(profile, asset, class_name, target)
    own = [report for report in reports if _belongs(report, {asset, *parts})]
    source_results = [
        _source_result(source, [report for report in own if report.get("source") == source]) for source in sources
    ]
    stage_results = [
        _stage_result(
            stage, [entry for entry in critique["rounds"] if entry.get("stage") == stage], checklist, independent
        )
        for stage in stages
    ]
    unmeasured = [rule["id"] for rule in profiles.combine_reports(own) if rule["status"] == "not_measured"]
    problems = [problem for result in source_results + stage_results for problem in result["problems"]]
    problems += [f"Rule '{rule}' was measured by none of the reports" for rule in unmeasured]
    return {
        "asset": asset,
        "parts": list(parts),
        "reports": len(own),
        "profile": profile.get("name"),
        "class": class_name,
        "sources": source_results,
        "stages": stage_results,
        "unmeasured_rules": unmeasured,
        "accepted": sorted({point for result in stage_results for point in result["accepted"]}),
        "problems": problems,
        "signed_off": not problems,
    }


def brief_signoff(document):
    """The sign-off an agent reads: sources and stages that have no problem become counts, the rest stay in full."""
    brief = {key: value for key, value in document.items() if key not in ("sources", "stages")}
    brief["sources"] = [result for result in document["sources"] if result["problems"]]
    brief["stages"] = [result for result in document["stages"] if result["problems"]]
    brief["clean_sources"] = len(document["sources"]) - len(brief["sources"])
    brief["clean_stages"] = len(document["stages"]) - len(brief["stages"])
    return brief


def _load_profile(args):
    if not args.profile:
        raise SignoffError("--profile is needed: the checklist, the stages and the sources are the game's")
    return profiles.load_profile(args.profile)


def _write(document, path):
    Path(path).write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")


def _run_critique(args):
    profile = _load_profile(args)
    _, checklist, stages, _, _ = _review_settings(profile, args.asset, args.asset_class, args.target)
    document = load_critique(args.file, args.asset)
    add_round(document, args.stage, args.picture, checklist, stages, args.independent)
    _write(document, args.file)
    print(f"Round {len(document['rounds'])} added to {args.file}: answer its {len(checklist)} point(s)")
    return 0


def _run_signoff(args):
    profile = _load_profile(args)
    if not Path(args.critique).exists():
        raise SignoffError(f"Critique file '{args.critique}' does not exist; add a round with `critique`")
    document = check(
        args.asset, profile, load_critique(args.critique, args.asset), review.load_reports(args.report),
        args.asset_class, args.target, args.part,
    )
    text = json.dumps(brief_signoff(document) if args.brief else document, indent=2) + "\n"
    if args.output:
        Path(workspace.check_output_path(args.output)).write_text(text, encoding="utf-8")
    else:
        print(text, end="")
    return 0 if document["signed_off"] else 1


def add_commands(commands, add_parser, add_profile_arguments):
    critique = add_parser(
        commands, "critique",
        "Add a critique round to an asset's critique file: the pictures looked at and the checklist to answer",
    )
    critique.add_argument("--asset", required=True, help="Asset name")
    critique.add_argument("--stage", required=True, help="Where the pictures come from; one of review.stages")
    critique.add_argument(
        "--picture", action="append", default=[], help="A picture that was looked at; repeat for more"
    )
    critique.add_argument("--file", required=True, help="Critique file of the asset (JSON); created when missing")
    critique.add_argument(
        "--independent", action="store_true",
        help="The round is answered by a reviewer who did not build the asset",
    )
    add_profile_arguments(critique)
    critique.set_defaults(run=_run_critique)

    signoff = add_parser(
        commands, "signoff",
        "Check that an asset has a passed report from every source and an answered critique for every stage",
    )
    signoff.add_argument("--asset", required=True, help="Asset name")
    signoff.add_argument("--critique", required=True, help="Critique file of the asset")
    signoff.add_argument(
        "--report", action="append", default=[], help="Report JSON (one report or a list); repeat for more"
    )
    signoff.add_argument(
        "--part", action="append", default=[],
        help="An object of the asset whose reports carry its own name, e.g. the mesh below an armature; repeat",
    )
    signoff.add_argument("--output", help="Write the JSON here instead of to stdout")
    signoff.add_argument(
        "--brief", action="store_true",
        help="Leave out the sources and stages without a problem, only counting them; the exit code is the same",
    )
    add_profile_arguments(signoff)
    signoff.set_defaults(run=_run_signoff)
