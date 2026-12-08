"""The list of known measurement ids, and what the evaluator does with a rule on an id that is not one."""
import re
from pathlib import Path

import pytest

from gameart import measurement_ids
from gameart import profile as profiles

ROOT = Path(__file__).resolve().parent.parent


def documented_ids():
    ids = []
    for line in (ROOT / "docs" / "measurements.md").read_text(encoding="utf-8").splitlines():
        if line.startswith("| `"):
            ids += re.findall(r"`([^`]+)`", line.split("|")[1])
    return {name for name in ids if "<" not in name}


def profile_with(rules):
    return {"name": "game", "classes": {"prop": {"match": "SM_*", "rules": rules}}}


def test_the_list_equals_the_table_of_the_documentation():
    assert measurement_ids.IDS == documented_ids()


@pytest.mark.parametrize(
    "measurement_id", ["triangles", "silhouette_iou_front", "base_color_luminance_srgb_p95", "orm_width", "ao_mean"]
)
def test_documented_ids_and_their_named_forms_are_known(measurement_id):
    assert measurement_ids.is_known(measurement_id)


@pytest.mark.parametrize("measurement_id", ["trianglez", "silhouette_iou_diagonal", "base_color_luminance_srgb_p50"])
def test_other_ids_are_not_known(measurement_id):
    assert not measurement_ids.is_known(measurement_id)


def test_a_rule_on_an_id_nothing_produces_is_an_error_that_names_similar_ids():
    profile = profile_with({"base_color_luminance_srgb_p50": {"min": 170}})

    with pytest.raises(profiles.ProfileError, match="base_color_luminance_srgb_p50.*base_color_luminance_srgb_p05"):
        profiles.build_report("SM_Crate_01", "blender", {"triangles": 12}, profile)


def test_a_known_id_the_document_lacks_is_still_only_not_measured():
    report = profiles.build_report("SM_Crate_01", "blender", {"triangles": 12}, profile_with({"ngons": {"max": 0}}))

    assert report["rules"][0]["status"] == "not_measured"
    assert report["passed"] is True


def test_an_id_of_another_tool_is_judged_when_the_document_contains_it():
    profile = profile_with({"draw_calls": {"max": 2}})

    report = profiles.build_report("SM_Crate_01", "my_engine", {"draw_calls": 3}, profile)

    assert report["rules"][0]["status"] == "fail"


def test_a_rule_that_is_switched_off_may_name_any_id():
    profile = profile_with({"draw_calls": {"max": 2, "severity": "off"}})

    assert profiles.build_report("SM_Crate_01", "blender", {"triangles": 12}, profile)["rules"] == []
