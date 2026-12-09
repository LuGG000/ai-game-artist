import json
from pathlib import Path

import jsonschema
import pytest

from gameart import __main__ as cli
from gameart import profile as profiles

ROOT = Path(__file__).resolve().parent.parent
MEASUREMENTS = {"name": "SM_Crate_01", "triangles": 780, "materials": 1, "material_names": ["M_Wood", "M_Iron"]}


def profile_with(rules, **extra):
    return {"name": "game", "classes": {"prop": {"match": "SM_*", "rules": rules}}, **extra}


def status_by_id(report):
    return {rule["id"]: rule["status"] for rule in report["rules"]}


def test_without_a_profile_nothing_is_judged():
    report = profiles.build_report("SM_Crate_01", "blender", MEASUREMENTS)

    assert report["measurements"] == MEASUREMENTS
    assert report["rules"] == []
    assert report["passed"] is None


def test_the_same_asset_gets_different_verdicts_from_different_games():
    strict = profile_with({"triangles": {"max": 500}})
    generous = profile_with({"triangles": {"max": 20000}})

    assert profiles.build_report("SM_Crate_01", "blender", MEASUREMENTS, strict)["passed"] is False
    assert profiles.build_report("SM_Crate_01", "blender", MEASUREMENTS, generous)["passed"] is True


@pytest.mark.parametrize(
    "rule, expected",
    [
        ({"min": 780}, "pass"),
        ({"min": 781}, "fail"),
        ({"max": 779}, "fail"),
        ({"equals": 780}, "pass"),
        ({"allowed": [500, 1000]}, "fail"),
    ],
)
def test_number_constraints(rule, expected):
    report = profiles.build_report("SM_Crate_01", "blender", MEASUREMENTS, profile_with({"triangles": rule}))

    assert status_by_id(report) == {"triangles": expected}


def test_pattern_must_match_the_whole_value():
    report = profiles.build_report(
        "SM_Crate_01", "blender", MEASUREMENTS, profile_with({"name": {"pattern": "SM_[A-Za-z]+"}})
    )

    assert status_by_id(report) == {"name": "fail"}


def test_a_list_passes_only_when_every_element_passes():
    all_match = profile_with({"material_names": {"pattern": "M_.*"}})
    one_misses = profile_with({"material_names": {"allowed": ["M_Wood"]}})

    assert profiles.build_report("SM_Crate_01", "blender", MEASUREMENTS, all_match)["passed"] is True
    assert profiles.build_report("SM_Crate_01", "blender", MEASUREMENTS, one_misses)["passed"] is False


def test_warnings_do_not_fail_and_off_rules_are_skipped():
    profile = profile_with(
        {"triangles": {"max": 100, "severity": "warn"}, "materials": {"max": 0, "severity": "off"}}
    )

    report = profiles.build_report("SM_Crate_01", "blender", MEASUREMENTS, profile)

    assert report["passed"] is True
    assert (report["errors"], report["warnings"]) == (0, 1)
    assert status_by_id(report) == {"triangles": "fail"}


def test_a_rule_without_a_measurement_is_reported_not_failed():
    report = profiles.build_report("SM_Crate_01", "unity", MEASUREMENTS, profile_with({"ngons": {"max": 0}}))

    assert status_by_id(report) == {"ngons": "not_measured"}
    assert (report["passed"], report["not_measured"]) == (True, 1)


def test_class_inheritance_target_and_override_are_applied_in_that_order():
    profile = {
        "name": "game",
        "classes": {
            "base": {"rules": {"triangles": {"max": 1000}, "materials": {"max": 1}}},
            "prop": {"extends": "base", "match": "SM_*", "rules": {"triangles": {"max": 2000}}},
        },
        "targets": {"mobile": {"classes": {"prop": {"rules": {"triangles": {"max": 800}}}}}},
        "overrides": [{"match": "SM_Crate_*", "rules": {"triangles": {"max": 600}}}],
    }

    assert profiles.resolve_rules(profile, "SM_Barrel_01")[1] == {"triangles": {"max": 2000}, "materials": {"max": 1}}
    assert profiles.resolve_rules(profile, "SM_Barrel_01", target="mobile")[1]["triangles"] == {"max": 800}
    assert profiles.resolve_rules(profile, "SM_Crate_01", target="mobile")[1]["triangles"] == {"max": 600}


def test_the_class_can_be_named_explicitly():
    profile = {"name": "game", "classes": {"hero": {"rules": {"triangles": {"max": 100}}}}}

    assert profiles.resolve_rules(profile, "anything", class_name="hero")[0] == "hero"


def test_a_profile_file_extends_its_parent(tmp_path):
    (tmp_path / "studio.json").write_text(json.dumps(profile_with({"triangles": {"max": 1000}, "materials": {"max": 1}})))
    (tmp_path / "game.json").write_text(
        json.dumps({"name": "game", "extends": "studio.json", "classes": {"prop": {"rules": {"triangles": {"max": 5000}}}}})
    )

    profile = profiles.load_profile(tmp_path / "game.json")

    assert profiles.resolve_rules(profile, "SM_Crate_01")[1] == {"triangles": {"max": 5000}, "materials": {"max": 1}}


@pytest.mark.parametrize(
    "profile, kwargs",
    [
        (profile_with({"triangles": {"maximum": 5}}), {}),
        (profile_with({"triangles": {"max": 5, "severity": "fatal"}}), {}),
        (profile_with({"triangles": {"note": "no constraint"}}), {}),
        (profile_with({"name": {"max": 5}}), {}),
        (profile_with({"triangles": {"max": 5}}), {"class_name": "character"}),
        (profile_with({"triangles": {"max": 5}}), {"target": "mobile"}),
        ({"name": "game", "classes": {"a": {"extends": "a", "match": "SM_*"}}}, {}),
        ({"name": "game", "classes": {"character": {"match": "SK_*"}}}, {}),
    ],
)
def test_a_profile_that_cannot_be_applied_is_an_error(profile, kwargs):
    with pytest.raises(profiles.ProfileError):
        profiles.build_report("SM_Crate_01", "blender", MEASUREMENTS, profile, **kwargs)


def test_example_profiles_follow_the_schema():
    schema = json.loads((ROOT / "schema" / "art-profile.schema.json").read_text(encoding="utf-8"))
    examples = sorted((ROOT / "profiles" / "examples").glob("*.json"))
    examples += sorted(ROOT.glob("examples/*/art-profile.json"))

    assert examples
    for example in examples:
        jsonschema.validate(json.loads(example.read_text(encoding="utf-8")), schema)


def test_cli_exit_code_reports_the_verdict(tmp_path, capsys):
    measurements = tmp_path / "measurements.json"
    measurements.write_text(json.dumps({"asset": "SM_Crate_01", "source": "blender", "measurements": MEASUREMENTS}))
    strict = tmp_path / "strict.json"
    strict.write_text(json.dumps(profile_with({"triangles": {"max": 500}})))

    assert cli.main(["evaluate", "--measurements", str(measurements)]) == 0
    assert json.loads(capsys.readouterr().out)["passed"] is None
    assert cli.main(["evaluate", "--measurements", str(measurements), "--profile", str(strict)]) == cli.EXIT_FAILED
    assert json.loads(capsys.readouterr().out)["errors"] == 1
    assert cli.main(["evaluate", "--measurements", str(measurements), "--profile", str(tmp_path / "missing.json")]) == cli.EXIT_USAGE


def test_evaluate_writes_the_report_to_the_output_file(tmp_path, capsys):
    measurements = tmp_path / "measurements.json"
    measurements.write_text(json.dumps({"asset": "SM_Crate_01", "source": "blender", "measurements": MEASUREMENTS}))
    strict = tmp_path / "strict.json"
    strict.write_text(json.dumps(profile_with({"triangles": {"max": 500}})))
    output = tmp_path / "report.json"

    exit_code = cli.main(
        ["evaluate", "--measurements", str(measurements), "--profile", str(strict), "--output", str(output)]
    )

    assert exit_code == cli.EXIT_FAILED
    assert capsys.readouterr().out == ""
    assert json.loads(output.read_text(encoding="utf-8"))["errors"] == 1


def test_settings_resolve_like_rules():
    profile = {
        "name": "game",
        "classes": {
            "base": {"settings": {"bake": {"size": 1024, "maps": ["base_color", "normal"]}}},
            "prop": {"extends": "base", "match": "SM_*", "settings": {"uv": {"texel_density": 512}}},
        },
        "targets": {"handheld": {"classes": {"prop": {"settings": {"bake": {"size": 512}}}}}},
        "overrides": [{"match": "SM_Gate_*", "settings": {"uv": {"texel_density": 1024}}}],
    }

    assert profiles.resolve_settings(profile, "SM_Crate_01") == (
        "prop",
        {"bake": {"size": 1024, "maps": ["base_color", "normal"]}, "uv": {"texel_density": 512}},
    )
    assert profiles.resolve_settings(profile, "SM_Gate_01", target="handheld")[1] == {
        "bake": {"size": 512, "maps": ["base_color", "normal"]},
        "uv": {"texel_density": 1024},
    }


def test_a_missing_setting_is_an_error_not_a_default():
    settings = {"bake": {"size": 1024}}

    assert profiles.require_setting(settings, "bake", "size") == 1024
    with pytest.raises(profiles.ProfileError, match="bake.samples"):
        profiles.require_setting(settings, "bake", "samples")


def test_cli_prints_resolved_settings(tmp_path, capsys):
    profile = tmp_path / "game.json"
    profile.write_text(
        json.dumps({"name": "game", "classes": {"prop": {"match": "SM_*", "settings": {"export": {"format": "GLB"}}}}})
    )

    assert cli.main(["settings", "--profile", str(profile), "--asset", "SM_Crate_01"]) == 0
    assert json.loads(capsys.readouterr().out) == {
        "asset": "SM_Crate_01", "profile": "game", "class": "prop", "settings": {"export": {"format": "GLB"}},
        "documents": {},
    }


def test_documents_are_resolved_next_to_the_file_that_names_them(tmp_path):
    studio = tmp_path / "studio"
    studio.mkdir()
    (studio / "studio.json").write_text(
        json.dumps({"name": "studio", "documents": {"naming": "naming.md", "style_guide": "style.md"}})
    )
    (tmp_path / "game.json").write_text(
        json.dumps({"name": "game", "extends": "studio/studio.json", "documents": {"style_guide": "art/style.md"}})
    )

    documents = profiles.load_profile(tmp_path / "game.json")["documents"]

    assert documents == {
        "naming": str(studio / "naming.md"),
        "style_guide": str(tmp_path / "art" / "style.md"),
    }


def test_reports_of_several_sources_combine_to_one_verdict_per_rule():
    rules = {"triangles": {"max": 500}, "ngons": {"max": 0}, "colliders": {"min": 1}, "materials": {"max": 1}}
    profile = profile_with(rules)
    blender = profiles.build_report("SM_Crate_01", "blender", {"triangles": 400, "ngons": 0}, profile)
    engine = profiles.build_report("SM_Crate_01", "unity", {"triangles": 780, "colliders": 1}, profile)

    combined = {rule["id"]: rule for rule in profiles.combine_reports([blender, engine])}

    assert [rule["id"] for rule in profiles.combine_reports([blender, engine])] == list(rules)
    assert combined["triangles"]["status"] == "fail"  # one source that fails is enough
    assert [result["source"] for result in combined["triangles"]["measured"]] == ["blender", "unity"]
    assert combined["ngons"]["status"] == "pass"
    assert combined["ngons"]["measured"][0] == {
        "source": "blender", "class": "prop", "value": 0, "constraint": {"max": 0}, "status": "pass",
    }
    assert combined["colliders"]["status"] == "pass"
    assert combined["materials"] == {"id": "materials", "severity": "error", "measured": [], "status": "not_measured"}


def test_a_brief_report_keeps_only_the_rules_that_did_not_pass():
    rules = {"triangles": {"max": 500}, "materials": {"max": 2}}
    report = profiles.build_report("SM_Crate_01", "blender", MEASUREMENTS, profile_with(rules))

    brief = profiles.brief_report(report)

    assert "measurements" not in brief
    assert [rule["id"] for rule in brief["rules"]] == ["triangles"]
    assert brief["passed_rules"] == 1
    assert brief["passed"] is False and brief["errors"] == report["errors"]
