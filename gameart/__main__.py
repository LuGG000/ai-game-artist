"""Command line entry point: python -m gameart <command>."""
import argparse
import json
import sys
from pathlib import Path

from gameart import gltf, jobs, signoff, tools, workspace
from gameart import profile as profiles
from gameart import review

EXIT_FAILED = 1
EXIT_USAGE = 2


def add_profile_arguments(parser):
    parser.add_argument("--profile", help="Art profile of the game; without it nothing is judged")
    parser.add_argument("--class", dest="asset_class", help="Asset class; default: the class whose match fits")
    parser.add_argument("--target", help="Target defined in the profile, e.g. a platform")


def add_brief_argument(parser):
    parser.add_argument(
        "--brief", action="store_true",
        help="Print only the rules that did not pass, without the measurements; the exit code is the same",
    )


def judge(args, document, asset=None):
    profile = profiles.load_profile(args.profile) if args.profile else None
    return profiles.build_report(
        asset=asset or document["asset"],
        source=document.get("source"),
        measurements=document["measurements"],
        profile=profile,
        class_name=args.asset_class,
        target=args.target,
    )


def write_json(document, output=None):
    text = json.dumps(document, indent=2) + "\n"
    if output:
        Path(workspace.check_output_path(output)).write_text(text, encoding="utf-8")
    else:
        sys.stdout.write(text)


def brief_if_asked(args, report):
    return profiles.brief_report(report) if args.brief else report


def exit_code(report):
    return EXIT_FAILED if report["passed"] is False else 0


def evaluate(args):
    with open(args.measurements, encoding="utf-8") as file:
        document = json.load(file)
    report = judge(args, document, args.asset)
    write_json(brief_if_asked(args, report), args.output)
    return exit_code(report)


def settings(args):
    profile = profiles.load_profile(args.profile)
    class_name, resolved = profiles.resolve_settings(profile, args.asset, args.asset_class, args.target)
    write_json(
        {
            "asset": args.asset,
            "profile": profile.get("name"),
            "class": class_name,
            "settings": resolved,
            "documents": profile.get("documents", {}),
        }
    )
    return 0


def gltf_measure(args):
    document = gltf.measure(args.file, args.validator)
    if not args.profile:
        write_json(document, args.output)
        return 0
    report = judge(args, document)
    write_json(brief_if_asked(args, report), args.output)
    return exit_code(report)


def review_sheet(args):
    groups = {}
    for group in args.group:
        label, separator, images = group.partition("=")
        if not separator or not label or not images:
            raise review.ReviewError(f"Group '{group}' must look like \"<label>=<image1>,<image2>\"")
        groups[label] = images.split(",")
    review.build_review_sheet(args.title, groups, args.output, review.load_reports(args.report))
    return 0


def add_parser(commands, name, summary):
    """A subcommand whose summary is its help line and its description, which `tools` lists."""
    return commands.add_parser(name, help=summary, description=summary)


def main(argv=None):
    parser = argparse.ArgumentParser(prog="gameart", description="AI game artist toolkit")
    commands = parser.add_subparsers(dest="command", required=True)

    evaluate_parser = add_parser(commands, "evaluate", "Judge a measurement document against a game's art profile")
    evaluate_parser.add_argument("--measurements", required=True, help="JSON file with asset, source, measurements")
    add_profile_arguments(evaluate_parser)
    add_brief_argument(evaluate_parser)
    evaluate_parser.add_argument("--asset", help="Asset name; default: the name in the measurement document")
    evaluate_parser.add_argument("--output", help="Write the JSON here instead of to stdout")
    evaluate_parser.set_defaults(run=evaluate)

    settings_parser = add_parser(
        commands, "settings", "Print the settings a game's art profile resolves to for one asset"
    )
    settings_parser.add_argument("--asset", required=True, help="Asset name")
    add_profile_arguments(settings_parser)
    settings_parser.set_defaults(run=settings)

    measure_parser = add_parser(commands, "gltf-measure", "Measure a .glb or .gltf file; with a profile also judge it")
    measure_parser.add_argument("--file", required=True, help="The .glb or .gltf file")
    measure_parser.add_argument("--validator", help="gltf_validator executable; adds the validator_* measurements")
    add_profile_arguments(measure_parser)
    add_brief_argument(measure_parser)
    measure_parser.add_argument("--output", help="Write the JSON here instead of to stdout")
    measure_parser.set_defaults(run=gltf_measure)

    sheet_parser = add_parser(
        commands, "review-sheet", "Write one HTML page with images side by side and, optionally, a rule report"
    )
    sheet_parser.add_argument("--title", required=True, help="Page title, e.g. the asset name")
    sheet_parser.add_argument("--output", required=True, help="HTML file to write")
    sheet_parser.add_argument(
        "--group", action="append", required=True, metavar="LABEL=IMAGE[,IMAGE...]",
        help="A column of images, e.g. \"Blender=front.png,side.png\"; repeat for more columns",
    )
    sheet_parser.add_argument(
        "--report", action="append", default=[], metavar="REPORT",
        help="Report JSON (one report or a list) from evaluate, gltf-measure --profile or run.py; repeat for more",
    )
    sheet_parser.set_defaults(run=review_sheet)

    signoff.add_commands(commands, add_parser, add_profile_arguments)
    jobs.add_command(commands)
    tools.add_commands(commands, lambda: {name: sub.description for name, sub in commands.choices.items()})

    args = parser.parse_args(argv)
    try:
        return args.run(args)
    except (
        profiles.ProfileError, gltf.GltfError, review.ReviewError, jobs.JobError, tools.ToolsError,
        signoff.SignoffError, workspace.WorkspaceError,
    ) as error:
        print(f"error: {error}", file=sys.stderr)
        return EXIT_USAGE


if __name__ == "__main__":
    sys.exit(main())
