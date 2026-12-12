"""Critique rounds and the sign-off check."""
import json

import pytest

from gameart import __main__ as cli
from gameart import signoff

CHECKLIST = {"silhouette": "Is the silhouette one clear shape?", "colours": "Is the accent colour small?"}
REVIEW = {
    "checklist": CHECKLIST, "stages": ["blender", "engine"], "sources": ["blender", "gltf"], "independent": False,
}
ASSET = "SM_Crate_01"


def profile(review=REVIEW):
    return {"name": "game", "classes": {"prop": {"match": "SM_*", "settings": {"review": review}}}}


def report(source, passed=True, asset=ASSET):
    return {"asset": asset, "source": source, "rules": [], "errors": 0 if passed else 1, "passed": passed}


def answered(tmp_path, stage, verdicts=("pass", "pass"), note="looked at it", independent=False):
    picture = tmp_path / f"{stage}.png"
    picture.write_bytes(b"png")
    return {
        "stage": stage, "independent": independent, "pictures": [str(picture)], "changes": [],
        "points": {
            point: {"question": question, "verdict": verdict, "note": note}
            for (point, question), verdict in zip(CHECKLIST.items(), verdicts)
        },
    }


def critique(*rounds):
    return {"asset": ASSET, "rounds": list(rounds)}


def test_an_asset_with_passed_reports_and_an_answered_critique_per_stage_is_signed_off(tmp_path):
    document = signoff.check(
        ASSET, profile(), critique(answered(tmp_path, "blender"), answered(tmp_path, "engine")),
        [report("blender"), report("gltf")],
    )

    assert document["signed_off"] is True
    assert document["problems"] == []
    assert document["class"] == "prop"


def test_a_brief_sign_off_keeps_only_the_sources_and_stages_with_a_problem(tmp_path):
    document = signoff.check(
        ASSET, profile(), critique(answered(tmp_path, "blender", verdicts=("pass", "fail"))), [report("blender")],
    )

    brief = signoff.brief_signoff(document)

    assert [result["source"] for result in brief["sources"]] == ["gltf"]
    assert [result["stage"] for result in brief["stages"]] == ["blender", "engine"]
    assert brief["clean_sources"] == 1 and brief["clean_stages"] == 0
    assert brief["problems"] == document["problems"] and brief["signed_off"] is False


@pytest.mark.parametrize(
    "reports, expected",
    [
        ([report("blender")], "No report from source 'gltf'"),
        ([report("blender"), report("gltf", passed=False)], "A report from 'gltf' failed"),
        ([report("blender"), report("gltf", passed=None)], "was not judged"),
        ([report("blender"), report("gltf", asset="SM_Other_01")], "No report from source 'gltf'"),
    ],
)
def test_a_missing_failed_or_unjudged_report_blocks_the_sign_off(tmp_path, reports, expected):
    rounds = critique(answered(tmp_path, "blender"), answered(tmp_path, "engine"))

    document = signoff.check(ASSET, profile(), rounds, reports)

    assert document["signed_off"] is False
    assert any(expected in problem for problem in document["problems"])


def test_a_rule_that_no_report_measured_blocks_the_sign_off(tmp_path):
    def with_rules(source, **status):
        rules = [
            {"id": rule, "constraint": {"max": 0}, "severity": "error", "status": state}
            for rule, state in status.items()
        ]
        return {**report(source), "rules": rules}

    rounds = critique(answered(tmp_path, "blender"), answered(tmp_path, "engine"))
    blender = with_rules("blender", ngons="pass", colliders="not_measured", validator_errors="not_measured")
    gltf = with_rules("gltf", ngons="not_measured", colliders="not_measured", validator_errors="pass")

    document = signoff.check(ASSET, profile(), rounds, [blender, gltf])

    assert document["signed_off"] is False
    assert document["unmeasured_rules"] == ["colliders"]
    assert document["problems"] == ["Rule 'colliders' was measured by none of the reports"]


def test_a_game_that_asks_for_an_independent_review_needs_it_in_the_last_round_of_every_stage(tmp_path):
    strict = profile({**REVIEW, "independent": True})
    reports = [report("blender"), report("gltf")]
    by_builder = critique(answered(tmp_path, "blender", independent=True), answered(tmp_path, "engine"))
    by_reviewer = critique(
        answered(tmp_path, "blender"), answered(tmp_path, "blender", independent=True),
        answered(tmp_path, "engine", independent=True),
    )

    blocked = signoff.check(ASSET, strict, by_builder, reports)

    assert blocked["signed_off"] is False
    assert "stage 'engine' was answered by the builder" in blocked["problems"][0]
    assert signoff.check(ASSET, strict, by_reviewer, reports)["signed_off"] is True
    assert signoff.check(ASSET, profile(), by_builder, reports)["signed_off"] is True


def test_reports_of_a_named_part_and_of_its_test_poses_count_for_the_asset(tmp_path):
    rounds = critique(answered(tmp_path, "blender"), answered(tmp_path, "engine"))
    reports = [
        report("blender", asset="SM_Crate_01_Mesh"), report("blender", asset="SM_Crate_01_Mesh|arm_raise"),
        report("gltf"), report("blender", passed=False, asset="SM_Other_01"),
    ]

    without = signoff.check(ASSET, profile(), rounds, reports)
    with_part = signoff.check(ASSET, profile(), rounds, reports, parts=["SM_Crate_01_Mesh"])

    assert "No report from source 'blender' for this asset" in without["problems"]
    assert with_part["signed_off"] is True
    assert with_part["reports"] == 3
    failed_pose = [*reports, report("blender", passed=False, asset="SM_Crate_01_Mesh|leg_raise")]
    assert signoff.check(ASSET, profile(), rounds, failed_pose, parts=["SM_Crate_01_Mesh"])["signed_off"] is False


def test_a_stage_without_a_round_blocks_the_sign_off(tmp_path):
    rounds = critique(answered(tmp_path, "blender"))

    document = signoff.check(ASSET, profile(), rounds, [report("blender"), report("gltf")])

    assert document["problems"] == ["Stage 'engine' has no critique round"]


def test_only_the_last_round_of_a_stage_counts(tmp_path):
    failed_first = critique(
        answered(tmp_path, "blender", ("fail", "pass")), answered(tmp_path, "blender"), answered(tmp_path, "engine")
    )
    failed_last = critique(
        answered(tmp_path, "blender"), answered(tmp_path, "blender", ("fail", "pass")), answered(tmp_path, "engine")
    )
    reports = [report("blender"), report("gltf")]

    assert signoff.check(ASSET, profile(), failed_first, reports)["signed_off"] is True
    blocked = signoff.check(ASSET, profile(), failed_last, reports)
    assert blocked["signed_off"] is False
    assert blocked["stages"][0]["open"] == ["silhouette"]


def test_an_unanswered_point_a_missing_note_and_a_missing_picture_block_the_sign_off(tmp_path):
    reports = [report("blender"), report("gltf")]
    unanswered = critique(answered(tmp_path, "blender", (None, "pass")), answered(tmp_path, "engine"))
    no_note = critique(answered(tmp_path, "blender", note=" "), answered(tmp_path, "engine"))
    gone = answered(tmp_path, "blender")
    gone["pictures"] = [str(tmp_path / "gone.png")]

    assert "is not answered" in signoff.check(ASSET, profile(), unanswered, reports)["problems"][0]
    assert "has no note" in signoff.check(ASSET, profile(), no_note, reports)["problems"][0]
    assert "does not exist" in signoff.check(
        ASSET, profile(), critique(gone, answered(tmp_path, "engine")), reports
    )["problems"][0]


def test_a_point_a_person_accepted_passes_and_is_listed(tmp_path):
    rounds = critique(answered(tmp_path, "blender", ("accepted", "pass")), answered(tmp_path, "engine"))

    document = signoff.check(ASSET, profile(), rounds, [report("blender"), report("gltf")])

    assert document["signed_off"] is True
    assert document["accepted"] == ["silhouette"]


def test_an_unknown_verdict_is_an_error(tmp_path):
    rounds = critique(answered(tmp_path, "blender", ("fine", "pass")), answered(tmp_path, "engine"))

    with pytest.raises(signoff.SignoffError, match="fine"):
        signoff.check(ASSET, profile(), rounds, [report("blender"), report("gltf")])


def test_the_commands_add_a_round_and_judge_the_file(tmp_path, capsys):
    profile_path = tmp_path / "art-profile.json"
    profile_path.write_text(json.dumps(profile({**REVIEW, "stages": ["blender"]})), encoding="utf-8")
    picture = tmp_path / "front.png"
    picture.write_bytes(b"png")
    reports = tmp_path / "reports.json"
    reports.write_text(json.dumps([report("blender"), report("gltf")]), encoding="utf-8")
    file = tmp_path / "critique.json"
    common = ["--profile", str(profile_path), "--asset", ASSET]

    added = cli.main(["critique", *common, "--stage", "blender", "--picture", str(picture), "--file", str(file)])
    assert added == 0
    document = json.loads(file.read_text(encoding="utf-8"))
    assert document["rounds"][0]["independent"] is False
    cli.main(["critique", *common, "--stage", "blender", "--picture", str(picture), "--file", str(file),
              "--independent"])
    assert json.loads(file.read_text(encoding="utf-8"))["rounds"][1]["independent"] is True
    points = document["rounds"][0]["points"]
    assert list(points) == list(CHECKLIST)
    assert points["colours"] == {"question": CHECKLIST["colours"], "verdict": None, "note": ""}

    signoff_arguments = ["signoff", *common, "--critique", str(file), "--report", str(reports)]
    assert cli.main(signoff_arguments) == 1  # the points are not answered yet
    for point in document["rounds"][0]["points"].values():
        point.update(verdict="pass", note="checked in front.png")
    file.write_text(json.dumps(document), encoding="utf-8")
    capsys.readouterr()
    assert cli.main(signoff_arguments) == 0
    assert json.loads(capsys.readouterr().out)["signed_off"] is True


@pytest.mark.parametrize(
    "arguments, expected",
    [
        (["--stage", "print", "--picture", "front.png"], "not one of the game's stages"),
        (["--stage", "blender", "--picture", "missing.png"], "do not exist"),
        (["--stage", "blender"], "at least one picture"),
    ],
)
def test_critique_refuses_an_unknown_stage_and_missing_pictures(tmp_path, capsys, monkeypatch, arguments, expected):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "art-profile.json").write_text(json.dumps(profile()), encoding="utf-8")
    (tmp_path / "front.png").write_bytes(b"png")

    code = cli.main(["critique", "--profile", "art-profile.json", "--asset", ASSET, "--file", "c.json", *arguments])

    assert code == 2
    assert expected in capsys.readouterr().err
    assert not (tmp_path / "c.json").exists()


def test_a_profile_without_review_settings_is_a_usage_error(tmp_path, capsys):
    profile_path = tmp_path / "art-profile.json"
    profile_path.write_text(json.dumps({"name": "game", "classes": {"prop": {"match": "SM_*"}}}), encoding="utf-8")
    file = tmp_path / "critique.json"
    file.write_text(json.dumps(critique()), encoding="utf-8")

    code = cli.main(["signoff", "--profile", str(profile_path), "--asset", ASSET, "--critique", str(file)])

    assert code == 2
    assert "review.checklist" in capsys.readouterr().err
