"""Command line entry point: python -m gameart <command>."""
import argparse
import json
import sys

from gameart import profile as profiles

EXIT_FAILED = 1
EXIT_USAGE = 2


def evaluate(args):
    with open(args.measurements, encoding="utf-8") as file:
        document = json.load(file)
    profile = profiles.load_profile(args.profile) if args.profile else None
    report = profiles.build_report(
        asset=args.asset or document["asset"],
        source=document.get("source"),
        measurements=document["measurements"],
        profile=profile,
        class_name=args.asset_class,
        target=args.target,
    )
    json.dump(report, sys.stdout, indent=2)
    sys.stdout.write("\n")
    return EXIT_FAILED if report["passed"] is False else 0


def main(argv=None):
    parser = argparse.ArgumentParser(prog="gameart", description="AI game artist toolkit")
    commands = parser.add_subparsers(dest="command", required=True)

    evaluate_parser = commands.add_parser(
        "evaluate", help="Judge a measurement document against a game's art profile"
    )
    evaluate_parser.add_argument("--measurements", required=True, help="JSON file with asset, source, measurements")
    evaluate_parser.add_argument("--profile", help="Art profile of the game; without it nothing is judged")
    evaluate_parser.add_argument("--class", dest="asset_class", help="Asset class; default: the class whose match fits")
    evaluate_parser.add_argument("--target", help="Target defined in the profile, e.g. a platform")
    evaluate_parser.add_argument("--asset", help="Asset name; default: the name in the measurement document")
    evaluate_parser.set_defaults(run=evaluate)

    args = parser.parse_args(argv)
    try:
        return args.run(args)
    except profiles.ProfileError as error:
        print(f"error: {error}", file=sys.stderr)
        return EXIT_USAGE


if __name__ == "__main__":
    sys.exit(main())
