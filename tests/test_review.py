import base64
import json

import pytest

from gameart import __main__ as cli
from gameart import profile as profiles
from gameart import review

PNG_BYTES = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR4nGP4z8DwHwAFAAH/iZk9HQAAAABJRU5ErkJggg=="
)


@pytest.fixture
def images(tmp_path):
    paths = {}
    for name in ("blender_front.png", "blender_side.png", "unity_front.png"):
        paths[name] = tmp_path / name
        paths[name].write_bytes(PNG_BYTES)
    return paths


@pytest.fixture
def report():
    profile = {
        "name": "game",
        "classes": {
            "prop": {
                "match": "SM_*",
                "rules": {
                    "triangles": {"max": 500},
                    "materials": {"max": 1, "severity": "warn"},
                    "vertices": {"max": 1000},
                    "bounds_max": {"max": 2},
                },
            }
        },
    }
    measurements = {"triangles": 780, "materials": 2, "vertices": 652}
    return profiles.build_report("SM_Crate_01", "gltf", measurements, profile)


def test_sheet_embeds_every_image_with_its_caption(tmp_path, images):
    output = tmp_path / "sheet.html"
    groups = {
        "Blender": [images["blender_front.png"], images["blender_side.png"]],
        "Unity": [images["unity_front.png"]],
    }

    review.build_review_sheet("Crate <01> & friends", groups, output)

    page = output.read_text(encoding="utf-8")
    assert "<title>Crate &lt;01&gt; &amp; friends</title>" in page
    assert "<h1>Crate &lt;01&gt; &amp; friends</h1>" in page
    for label in groups:
        assert f"<h2>{label}</h2>" in page
    for name in images:
        assert f"<figcaption>{name}</figcaption>" in page
    assert page.count("data:image/png;base64,") == 3
    assert base64.b64encode(PNG_BYTES).decode() in page


def test_sheet_is_self_contained_and_plain(tmp_path, images):
    output = tmp_path / "sheet.html"

    review.build_review_sheet("Crate", {"Blender": [images["blender_front.png"]]}, output)

    page = output.read_text(encoding="utf-8")
    assert "http://" not in page and "https://" not in page
    assert "<script" not in page and "<link" not in page
    assert "prefers-color-scheme: dark" in page
    assert 'name="viewport"' in page


def test_report_rows_and_summary(tmp_path, images, report):
    output = tmp_path / "sheet.html"

    review.build_review_sheet("Crate", {"Blender": [images["blender_front.png"]]}, output, report)

    page = output.read_text(encoding="utf-8")
    assert "<tr class=\"fail-error\"><td>triangles</td><td>780</td><td>max 500</td><td>error</td><td>FAIL</td></tr>" in page
    assert "<tr class=\"fail-warn\"><td>materials</td><td>2</td><td>max 1</td><td>warn</td><td>FAIL</td></tr>" in page
    assert "<tr><td>vertices</td><td>652</td><td>max 1000</td><td>error</td><td>pass</td></tr>" in page
    assert "<tr><td>bounds_max</td><td>-</td><td>max 2</td><td>error</td><td>not_measured</td></tr>" in page
    assert "<dt>Profile</dt><dd>game</dd>" in page
    assert "<dt>Class</dt><dd>prop</dd>" in page
    assert "<dt>Errors</dt><dd>1</dd>" in page
    assert "<dt>Warnings</dt><dd>1</dd>" in page


def test_report_text_is_escaped(tmp_path, images, report):
    report["profile"] = "<b>game</b>"
    output = tmp_path / "sheet.html"

    review.build_review_sheet("Crate", {"Blender": [images["blender_front.png"]]}, output, report)

    page = output.read_text(encoding="utf-8")
    assert "<b>game</b>" not in page
    assert "&lt;b&gt;game&lt;/b&gt;" in page


def test_non_image_files_are_rejected(tmp_path):
    notes = tmp_path / "notes.txt"
    notes.write_text("not an image")

    with pytest.raises(review.ReviewError, match="not an image"):
        review.build_review_sheet("Crate", {"Notes": [notes]}, tmp_path / "sheet.html")


def test_cli_builds_the_sheet_from_groups_and_a_report(tmp_path, images, report):
    report_file = tmp_path / "report.json"
    report_file.write_text(json.dumps(report), encoding="utf-8")
    output = tmp_path / "sheet.html"

    exit_code = cli.main(
        [
            "review-sheet", "--title", "SM_Crate_01", "--output", str(output),
            "--group", f"Blender={images['blender_front.png']},{images['blender_side.png']}",
            "--group", f"Unity={images['unity_front.png']}",
            "--report", str(report_file),
        ]
    )

    page = output.read_text(encoding="utf-8")
    assert exit_code == 0
    assert page.count("data:image/png;base64,") == 3
    assert "<td>triangles</td>" in page


def test_cli_rejects_a_malformed_group(tmp_path, capsys):
    exit_code = cli.main(["review-sheet", "--title", "Crate", "--output", str(tmp_path / "sheet.html"), "--group", "Blender"])

    assert exit_code == 2
    assert "Group 'Blender' must look like" in capsys.readouterr().err
