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

    review.build_review_sheet("Crate", {"Blender": [images["blender_front.png"]]}, output, [report])

    page = output.read_text(encoding="utf-8")
    rows = [
        '<tr class="fail-error"><td>triangles</td><td>780</td><td>max 500</td><td>fails the asset</td><td>FAIL</td></tr>',
        '<tr class="fail-warn"><td>materials</td><td>2</td><td>max 1</td><td>warning only</td><td>FAIL</td></tr>',
        "<tr><td>vertices</td><td>652</td><td>max 1000</td><td>fails the asset</td><td>pass</td></tr>",
        "<tr><td>bounds_max</td><td>-</td><td>max 2</td><td>fails the asset</td>"
        "<td>not measured by this source</td></tr>",
    ]
    for row in rows:
        assert row in page
    assert "every rule, all sources" not in page  # one report needs no overview
    assert "<dt>Profile</dt><dd>game</dd>" in page
    assert "<dt>Class</dt><dd>prop</dd>" in page
    assert "<dt>Errors</dt><dd>1</dd>" in page
    assert "<dt>Warnings</dt><dd>1</dd>" in page


def test_several_reports_of_an_asset_get_one_table_with_every_rule_once(tmp_path, images, report):
    engine = profiles.build_report(
        "SM_Crate_01", "unity", {"bounds_max": 1.5, "triangles": 400},
        {"name": "game", "classes": {"prop": {"match": "SM_*", "rules": {
            "triangles": {"max": 500}, "bounds_max": {"max": 2}, "colliders": {"min": 1},
        }}}},
    )
    output = tmp_path / "sheet.html"

    review.build_review_sheet("Crate", {"Blender": [images["blender_front.png"]]}, output, [report, engine])

    overview = output.read_text(encoding="utf-8").split("every rule, all sources")[1].split("</section>")[0]
    assert (
        '<tr class="fail-error"><td>triangles</td><td>FAIL</td>'
        "<td>gltf: 780 (max 500); unity: 400 (max 500)</td><td>fails the asset</td></tr>"
    ) in overview
    assert "<tr><td>bounds_max</td><td>pass</td><td>unity: 1.5 (max 2)</td><td>fails the asset</td></tr>" in overview
    assert (
        '<tr class="fail-error"><td>colliders</td><td>NOT MEASURED by any source</td><td>-</td>'
        "<td>fails the asset</td></tr>"
    ) in overview
    assert overview.count("<td>triangles</td>") == 1


def test_report_text_is_escaped(tmp_path, images, report):
    report["profile"] = "<b>game</b>"
    output = tmp_path / "sheet.html"

    review.build_review_sheet("Crate", {"Blender": [images["blender_front.png"]]}, output, [report])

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


def test_cli_takes_several_reports_and_files_that_hold_a_list(tmp_path, images, report):
    pose = {**report, "asset": "SK_Lamp_01|pose_a", "source": "blender", "class": "rigged_prop"}
    other = {**report, "asset": "SK_Lamp_01|pose_b", "source": "blender", "class": "rigged_prop"}
    list_file, single_file = tmp_path / "poses.json", tmp_path / "report.json"
    list_file.write_text(json.dumps([pose, other]), encoding="utf-8")
    single_file.write_text(json.dumps(report), encoding="utf-8")
    output = tmp_path / "sheet.html"

    exit_code = cli.main(
        [
            "review-sheet", "--title", "SK_Lamp_01", "--output", str(output),
            "--group", f"Blender={images['blender_front.png']}", "--report", str(list_file), "--report", str(single_file),
        ]
    )

    page = output.read_text(encoding="utf-8")
    assert exit_code == 0
    assert page.count("<td>triangles</td>") == 3
    for heading in ("SK_Lamp_01|pose_a | blender | rigged_prop", "SK_Lamp_01|pose_b | blender | rigged_prop",
                    "SM_Crate_01 | gltf | prop"):
        assert f"<h2>{heading}</h2>" in page


def test_cli_names_a_file_that_is_not_a_report(tmp_path, images, capsys):
    measurements = tmp_path / "measurements.json"
    measurements.write_text(json.dumps({"asset": "SM_Crate_01", "measurements": {"triangles": 780}}), encoding="utf-8")

    exit_code = cli.main(
        [
            "review-sheet", "--title", "Crate", "--output", str(tmp_path / "sheet.html"),
            "--group", f"Blender={images['blender_front.png']}", "--report", str(measurements),
        ]
    )

    assert exit_code == 2
    error = capsys.readouterr().err
    assert str(measurements) in error and "not a report" in error


def test_cli_rejects_a_malformed_group(tmp_path, capsys):
    exit_code = cli.main(["review-sheet", "--title", "Crate", "--output", str(tmp_path / "sheet.html"), "--group", "Blender"])

    assert exit_code == 2
    assert "Group 'Blender' must look like" in capsys.readouterr().err
