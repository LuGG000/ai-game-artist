"""Write the review sheet: one self-contained HTML page for the human aesthetic sign-off."""
import base64
import json
import mimetypes
from html import escape
from pathlib import Path

from gameart import profile as profiles

# What a reader sees instead of the words of a report, which read like something went wrong.
IF_BROKEN = {"error": "fails the asset", "warn": "warning only"}
NOT_MEASURED_HERE = "not measured by this source"
NOT_MEASURED_ANYWHERE = "NOT MEASURED by any source"

STYLE = """
:root { color-scheme: light dark; --bg: #ffffff; --fg: #1b1b1b; --muted: #5c5c5c; --line: #c9c9c9;
  --fail-bg: #fde4e4; --fail-fg: #8a1111; --warn-bg: #fff1d6; --warn-fg: #6b4300; }
@media (prefers-color-scheme: dark) {
  :root { --bg: #16181c; --fg: #e8e8e8; --muted: #a3a3a3; --line: #3c4047;
    --fail-bg: #4a1d1d; --fail-fg: #ffb4b4; --warn-bg: #4a3a14; --warn-fg: #ffd98a; }
}
body { margin: 0 auto; max-width: 80rem; padding: 1rem; background: var(--bg); color: var(--fg);
  font: 1rem/1.5 system-ui, sans-serif; }
h1 { font-size: 1.5rem; margin: 0 0 1rem; }
h2 { font-size: 1.15rem; margin: 1.5rem 0 0.5rem; }
.groups { display: grid; grid-template-columns: repeat(auto-fit, minmax(15rem, 1fr)); gap: 1rem; }
figure { margin: 0 0 1rem; }
img { display: block; width: 100%; height: auto; border: 1px solid var(--line); }
figcaption { color: var(--muted); font-size: 0.85rem; overflow-wrap: anywhere; }
.table-wrap { overflow-x: auto; }
table { border-collapse: collapse; width: 100%; }
th, td { border: 1px solid var(--line); padding: 0.3rem 0.6rem; text-align: left; vertical-align: top; }
tr.fail-error { background: var(--fail-bg); color: var(--fail-fg); font-weight: 600; }
tr.fail-warn { background: var(--warn-bg); color: var(--warn-fg); font-weight: 600; }
p.note { color: var(--muted); font-size: 0.9rem; margin: 0.3rem 0; }
dl { display: grid; grid-template-columns: max-content 1fr; gap: 0.2rem 1rem; margin: 0; }
dt { color: var(--muted); }
dd { margin: 0; }
"""


class ReviewError(ValueError):
    """An image or report for the review sheet cannot be used."""


def load_reports(paths):
    """The reports of JSON files; a file holds one report or a list of them, as the run.py commands write them."""
    reports = []
    for path in paths:
        try:
            document = json.loads(Path(path).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as error:
            raise ReviewError(f"Cannot read report '{path}': {error}") from error
        for report in document if isinstance(document, list) else [document]:
            if not isinstance(report, dict) or "rules" not in report:
                raise ReviewError(f"'{path}' is not a report: it has no 'rules'; judge the measurements with a profile")
            reports.append(report)
    return reports


def build_review_sheet(title, groups, output, reports=()):
    """Write the sheet. groups maps a label to image paths; reports are reports from gameart.profile."""
    columns = "".join(_group(label, images) for label, images in groups.items())
    by_asset = {}
    for report in reports:
        by_asset.setdefault(report["asset"], []).append(report)
    overviews = [_overview(asset, own) for asset, own in by_asset.items() if len(own) > 1]
    sections = [f'<div class="groups">{columns}</div>', *overviews, *(_report(report) for report in reports)]
    page = (
        '<!DOCTYPE html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"<title>{escape(title)}</title>\n<style>{STYLE}</style>\n</head>\n"
        f"<body>\n<h1>{escape(title)}</h1>\n" + "\n".join(sections) + "\n</body>\n</html>\n"
    )
    Path(output).write_text(page, encoding="utf-8")


def _group(label, images):
    figures = "".join(_figure(Path(image)) for image in images)
    return f"<section>\n<h2>{escape(label)}</h2>\n{figures}</section>\n"


def _figure(image):
    mime_type = mimetypes.guess_type(image.name)[0]
    if mime_type is None or not mime_type.startswith("image/"):
        raise ReviewError(f"'{image}' is not an image file")
    try:
        data = base64.b64encode(image.read_bytes()).decode("ascii")
    except OSError as error:
        raise ReviewError(f"Cannot read image '{image}': {error}") from error
    return (
        f'<figure><img src="data:{mime_type};base64,{data}" alt="{escape(image.name)}">'
        f"<figcaption>{escape(image.name)}</figcaption></figure>\n"
    )


def _constraint(constraint):
    return ", ".join(f"{key} {json.dumps(bound)}" for key, bound in constraint.items())


def _overview(asset, reports):
    """Every rule of an asset once, judged by the sources that measured it."""
    rows = []
    for rule in profiles.combine_reports(reports):
        measured = list(dict.fromkeys(
            f'{result["source"]}: {json.dumps(result["value"])} ({_constraint(result["constraint"])})'
            for result in rule["measured"]
        ))
        failed = rule["status"] != "pass"
        css_class = f' class="fail-{rule["severity"]}"' if failed else ""
        result = {"pass": "pass", "fail": "FAIL", "not_measured": NOT_MEASURED_ANYWHERE}[rule["status"]]
        cells = (rule["id"], result, "; ".join(measured) or "-", IF_BROKEN[rule["severity"]])
        rows.append(f"<tr{css_class}>" + "".join(f"<td>{escape(cell)}</td>" for cell in cells) + "</tr>\n")
    sources = ", ".join(dict.fromkeys(str(report["source"] or "no source") for report in reports))
    return (
        f"<section>\n<h2>{escape(asset)} | every rule, all sources</h2>\n"
        f'<p class="note">Each rule once, judged by the sources that measured it ({escape(sources)}). '
        "The tables below show the same rules per source.</p>\n"
        '<div class="table-wrap"><table>\n<thead><tr><th>Rule</th><th>Result</th><th>Measured by</th>'
        f"<th>If broken</th></tr></thead>\n<tbody>\n{''.join(rows)}</tbody>\n</table></div>\n</section>\n"
    )


def _report(report):
    summary = [
        ("Asset", report["asset"]),
        ("Source", report["source"] or "none"),
        ("Profile", report["profile"] or "none"),
        ("Class", report["class"] or "none"),
        ("Target", report["target"] or "none"),
        ("Errors", report["errors"]),
        ("Warnings", report["warnings"]),
        ("Not measured by this source", report["not_measured"]),
    ]
    items = "".join(f"<dt>{escape(name)}</dt><dd>{escape(str(value))}</dd>" for name, value in summary)
    rows = "".join(_rule_row(rule) for rule in report["rules"])
    heading = f'{report["asset"]} | {report["source"] or "no source"} | {report["class"] or "no class"}'
    return (
        f"<section>\n<h2>{escape(heading)}</h2>\n<dl>{items}</dl>\n"
        '<p class="note">A source measures only part of the rules; a rule it cannot measure is judged by '
        "another source.</p>\n"
        '<div class="table-wrap"><table>\n<thead><tr><th>Rule</th><th>Value</th><th>Constraint</th>'
        f"<th>If broken</th><th>Status</th></tr></thead>\n<tbody>\n{rows}</tbody>\n</table></div>\n</section>\n"
    )


def _rule_row(rule):
    failed = rule["status"] == "fail"
    css_class = f' class="fail-{"error" if rule["severity"] == "error" else "warn"}"' if failed else ""
    value = json.dumps(rule["value"]) if "value" in rule else "-"
    status = {"pass": "pass", "fail": "FAIL", "not_measured": NOT_MEASURED_HERE}[rule["status"]]
    cells = (rule["id"], value, _constraint(rule["constraint"]), IF_BROKEN[rule["severity"]], status)
    return f"<tr{css_class}>" + "".join(f"<td>{escape(cell)}</td>" for cell in cells) + "</tr>\n"
