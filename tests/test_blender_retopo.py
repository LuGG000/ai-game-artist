"""Tests of the retopology recipes and the edge-flow measurements on meshes with known answers."""
import json
import math

import pytest

from blender_run import BLENDER, SCRIPTS, run_blender, run_tool

pytestmark = pytest.mark.skipif(not BLENDER, reason="GAMEART_BLENDER is not set")

DENSE_TRIANGLES = 20480  # icosphere of 6 subdivisions
TRIANGLE_TOLERANCE = 0.01  # The collapse decimation ends within a share of the request; it was exact when observed.
FACE_TOLERANCE = 0.1  # QuadriFlow aims at the face count and ends within some percent; 4.8 percent at 1000 faces.
QUADRIFLOW = (
    "--set", 'retopo.quadriflow={"use_symmetry": false, "preserve_sharp": false, "preserve_boundary": false, '
    '"preserve_attributes": false, "smooth_normals": false, "seed": 0}',
)
VOXEL = ("--set", 'retopo.voxel={"adaptivity": 0, "fix_poles": false, "preserve_volume": true, '
         '"preserve_attributes": false}')
DECIMATE = ("--set", 'retopo.decimate={"use_symmetry": false}')
JOINT_WEIGHTS = ("--joint-weight-min", 0.1, "--joint-weight-max", 0.9)
FLOW_OBJECTS = (
    "Grid", "Grid_Stretched", "Grid_Sheared", "Quad_Bent", "Cube", "Sphere_UV", "Cylinder_Open", "Fan_5", "Ngon_6",
)


@pytest.fixture(scope="session")
def cases(tmp_path_factory):
    blend = tmp_path_factory.mktemp("retopo_cases") / "retopo_cases.blend"
    run_blender(SCRIPTS / "build_retopo_cases.py", "--output", blend)
    return blend


@pytest.fixture(scope="session")
def flow(cases):
    documents, _ = run_tool(cases, "edge-flow", *[arg for name in FLOW_OBJECTS for arg in ("--object", name)])
    return {document["asset"]: document["measurements"] for document in documents}


@pytest.fixture(scope="session")
def state(cases):
    completed = run_blender(SCRIPTS / "retopo_state.py", blend=cases)
    line = next(line for line in completed.stdout.splitlines() if line.startswith("shots "))
    return json.loads(line.split(" ", 1)[1])


def test_a_grid_is_all_quads_without_poles_and_has_one_closed_loop_around_its_border(flow):
    grid = flow["Grid"]

    assert (grid["quad_ratio"], grid["triangle_ratio"], grid["ngon_ratio"]) == (1.0, 0.0, 0.0)
    assert (grid["poles_3"], grid["poles_5"], grid["poles_over_5"], grid["pole_ratio"]) == (0, 0, 0, 0.0)
    assert (grid["edge_length_min"], grid["edge_length_max"], grid["edge_length_mean"]) == (1.0, 1.0, 1.0)
    assert (grid["quad_aspect_max"], grid["quad_aspect_mean"]) == (1.0, 1.0)
    assert grid["quad_skew_max_degrees"] == pytest.approx(0.0, abs=1e-3)
    assert grid["face_planarity_max_degrees"] == pytest.approx(0.0, abs=1e-3)
    # Every interior loop ends on the border; the border is the one closed loop, 4 sides of 4 edges.
    assert (grid["edge_loops_closed"], grid["edge_loop_length_min"], grid["edge_loop_length_max"]) == (1, 16.0, 16.0)


def test_the_edge_flow_is_measured_in_world_space(flow):
    stretched = flow["Grid_Stretched"]  # the object is scaled by 2 along x

    assert stretched["quad_aspect_max"] == pytest.approx(2.0)
    assert stretched["quad_aspect_mean"] == pytest.approx(2.0)
    assert (stretched["edge_length_min"], stretched["edge_length_max"]) == (1.0, 2.0)
    assert stretched["edge_length_mean"] == pytest.approx(1.5)
    assert stretched["edge_loop_length_min"] == pytest.approx(24.0)  # 2 * (8 + 4)


def test_a_sheared_grid_has_the_skew_and_the_aspect_of_its_parallelograms(flow):
    sheared = flow["Grid_Sheared"]  # every row is shifted by its height: sides 1 and sqrt(2), corners 45 and 135

    assert sheared["quad_skew_max_degrees"] == pytest.approx(45.0, abs=1e-3)
    assert sheared["quad_aspect_max"] == pytest.approx(math.sqrt(2))
    assert sheared["face_planarity_max_degrees"] == pytest.approx(0.0, abs=1e-3)


def test_a_bent_quad_has_the_angle_between_its_triangle_normals(flow):
    # Corners (0,0,0) (1,0,0) (1,1,0) (0,1,1): the normals are (0,0,1) and (1,-1,1), cos = 1 / sqrt(3).
    bent = flow["Quad_Bent"]

    assert bent["face_planarity_max_degrees"] == pytest.approx(math.degrees(math.acos(1 / math.sqrt(3))), abs=1e-3)
    assert bent["quad_skew_max_degrees"] == pytest.approx(30.0, abs=1e-3)  # the corner at (0,1,1) is 60 degrees


def test_the_corners_of_a_cube_are_poles_and_a_cube_has_no_loop_that_runs_on(flow):
    cube = flow["Cube"]

    assert (cube["poles_3"], cube["poles_5"], cube["poles_over_5"], cube["pole_ratio"]) == (8, 0, 0, 1.0)
    assert cube["edge_loops_closed"] == 0
    assert "edge_loop_length_min" not in cube and "edge_loop_length_max" not in cube


def test_a_uv_sphere_has_two_high_valence_poles_two_triangle_fans_and_a_loop_per_ring(flow):
    sphere = flow["Sphere_UV"]  # 8 segments, 6 rings: 16 triangles and 32 quads on 42 vertices

    assert (sphere["poles_over_5"], sphere["poles_3"], sphere["poles_5"]) == (2, 0, 0)
    assert sphere["pole_ratio"] == pytest.approx(2 / 42, abs=1e-6)
    assert sphere["triangle_ratio"] == pytest.approx(16 / 48, abs=1e-6)
    assert sphere["quad_ratio"] == pytest.approx(32 / 48, abs=1e-6)
    ring = 16 * math.sin(math.pi / 8)  # 8 chords of 2 r sin(pi / 8) at r = 1; the ring next to a pole has r = 0.5
    assert sphere["edge_loops_closed"] == 5  # the meridians end at the poles
    assert sphere["edge_loop_length_max"] == pytest.approx(ring, abs=1e-5)
    assert sphere["edge_loop_length_min"] == pytest.approx(ring * 0.5, abs=1e-5)


def test_an_open_cylinder_has_one_closed_loop_per_ring(flow):
    cylinder = flow["Cylinder_Open"]  # 4 rings of 8 vertices, the two end rings are open borders

    assert cylinder["edge_loops_closed"] == 4
    assert cylinder["edge_loop_length_min"] == pytest.approx(16 * math.sin(math.pi / 8), abs=1e-5)
    assert cylinder["edge_loop_length_max"] == pytest.approx(cylinder["edge_loop_length_min"])
    assert (cylinder["poles_3"], cylinder["poles_over_5"]) == (0, 0)  # the border vertices have three edges


def test_a_vertex_with_five_edges_is_a_pole_and_faces_are_counted_by_their_size(flow):
    fan, ngon = flow["Fan_5"], flow["Ngon_6"]

    assert (fan["poles_5"], fan["poles_3"], fan["triangle_ratio"], fan["quad_ratio"]) == (1, 0, 1.0, 0.0)
    assert (ngon["ngon_ratio"], ngon["quad_ratio"]) == (1.0, 0.0)
    for measurements in (fan, ngon):
        prefixes = ("quad_aspect", "quad_skew", "face_planarity", "edge_loop")
        assert not any(key.startswith(prefixes) for key in measurements)


def test_the_loops_in_the_transition_zone_of_each_joint_are_counted(cases):
    result, _ = run_tool(cases, "edge-flow", "--object", "Tube_Joints", "--joints", "Hip,Knee", *JOINT_WEIGHTS)

    # Hip weights 0, 0, 0.25, 0.5, 0.75, 1, 1, 1 on the 8 rings: rings 2, 3, 4 are between 0.1 and 0.9.
    # Knee weights 0, 0, 0, 0, 0, 0.5, 1, 1: only ring 5.
    measurements = result["measurements"]
    assert measurements["edge_loops_closed"] == 8
    assert measurements["joint_names"] == ["Hip", "Knee"]
    assert measurements["joint_loops"] == [3, 1]
    assert measurements["joint_loops_min"] == 1

    narrow, _ = run_tool(
        cases, "edge-flow", "--object", "Tube_Joints", "--joints", "Hip",
        "--joint-weight-min", 0.3, "--joint-weight-max", 0.6,
    )
    assert narrow["measurements"]["joint_loops"] == [1]  # only the ring with weight 0.5


def test_the_joints_and_their_weights_can_come_from_the_profile_and_are_required_to_be_complete(cases, tmp_path):
    profile = tmp_path / "profile.json"
    settings = {"rig": {"joint_groups": ["Hip", "Knee"]}}
    profile.write_text(json.dumps({
        "name": "flow-test",
        "classes": {"any": {
            "match": "*", "settings": settings, "rules": {"joint_loops_min": {"min": 2}, "quad_ratio": {"min": 0.9}},
        }},
    }), encoding="utf-8")

    _, completed = run_tool(cases, "edge-flow", "--object", "Tube_Joints", "--profile", profile, expected_exit=2)
    assert "edge_flow.joint_weight_min" in completed.stderr

    result, _ = run_tool(
        cases, "edge-flow", "--object", "Tube_Joints", "--profile", profile,
        "--set", "edge_flow.joint_weight_min=0.1", "--set", "edge_flow.joint_weight_max=0.9", expected_exit=1,
    )
    assert [(rule["id"], rule["status"]) for rule in result["rules"]] == [
        ("joint_loops_min", "fail"), ("quad_ratio", "pass"),
    ]

    _, completed = run_tool(
        cases, "edge-flow", "--object", "Tube_Joints", "--joints", "Elbow", *JOINT_WEIGHTS, expected_exit=2
    )
    assert "Elbow" in completed.stderr


def test_edge_flow_measurements_are_judged_by_the_profile_without_joints(cases, tmp_path):
    profile = tmp_path / "profile.json"
    profile.write_text(json.dumps({
        "name": "flow-test",
        "classes": {"any": {"match": "*", "rules": {"triangle_ratio": {"max": 0.0}, "poles_over_5": {"max": 0}}}},
    }), encoding="utf-8")

    result, _ = run_tool(
        cases, "edge-flow", "--object", "Grid", "--object", "Sphere_UV", "--profile", profile, expected_exit=1
    )

    assert [document["passed"] for document in result] == [True, False]
    assert "joint_loops" not in result[0]["measurements"]


def test_decimate_reaches_the_requested_triangles_and_stays_close_to_the_source(cases, tmp_path):
    saved = tmp_path / "saved.blend"
    result, _ = run_tool(
        cases, "retopo", "--object", "Dense", "--recipe", "decimate", "--name", "{name}_low",
        "--target-triangles", 2000,
        *DECIMATE, "--save", saved,
    )

    assert result["name"] == "Dense_low"
    assert result["requested"] == {"target_triangles": 2000}
    assert result["reached"]["triangles"] == pytest.approx(2000, abs=2000 * TRIANGLE_TOLERANCE)
    assert result["reached"]["triangle_ratio"] == pytest.approx(2000 / DENSE_TRIANGLES, abs=1e-3)
    assert result["settings"]["decimate.use_symmetry"] is False
    measurements = result["measurements"]
    assert measurements["triangles"] == result["reached"]["triangles"]
    assert measurements["non_manifold_edges"] == 0
    assert 0 < measurements["retopo_mean_distance"] < measurements["retopo_max_distance"] < 0.01
    assert measurements["retopo_volume_ratio"] == pytest.approx(1.0, abs=0.01)

    measured, _ = run_tool(saved, "measure", "--object", "Dense_low")
    assert measured["measurements"]["triangles"] == result["reached"]["triangles"]


def test_decimate_by_ratio_and_the_volume_ratio_of_an_open_mesh(cases):
    result, _ = run_tool(
        cases, "retopo", "--object", "Cylinder_Open", "--recipe", "decimate", "--name", "Low", "--ratio", 0.5, *DECIMATE
    )

    assert result["requested"] == {"ratio": 0.5}
    assert result["reached"]["triangle_ratio"] == pytest.approx(0.5, abs=0.1)
    assert "retopo_volume_ratio" not in result["measurements"]
    assert result["measurements"]["retopo_max_distance"] >= 0.0


def test_voxel_remesh_is_manifold_and_within_a_voxel_of_the_source(cases):
    size = 0.05
    result, _ = run_tool(
        cases, "retopo", "--object", "Dense", "--recipe", "voxel", "--name", "Low", "--voxel-size", size, *VOXEL
    )

    measurements = result["measurements"]
    assert result["requested"] == {"voxel_size": size}
    assert measurements["non_manifold_edges"] == 0
    assert measurements["retopo_max_distance"] <= size * math.sqrt(3) / 2  # half the diagonal of a voxel
    assert measurements["retopo_volume_ratio"] == pytest.approx(1.0, abs=0.01)


def test_the_voxel_size_is_metres_whatever_the_scale_of_the_object(cases):
    # Ball is a sphere of 1 m radius made of a mesh of 0.5 m radius under the scale 2: the voxel size of 0.05 m must
    # give about as many faces as on the 1 m sphere Dense (7958); applied to the local units it would give a quarter.
    result, _ = run_tool(
        cases, "retopo", "--object", "Ball", "--recipe", "voxel", "--name", "Low", "--voxel-size", 0.05, *VOXEL
    )
    assert result["reached"]["faces"] == pytest.approx(7958, rel=0.1)
    assert result["measurements"]["retopo_max_distance"] < 0.05

    _, completed = run_tool(
        cases, "retopo", "--object", "Ball_Stretched", "--recipe", "voxel", "--name", "Low", "--voxel-size", 0.05,
        *VOXEL,
        expected_exit=2,
    )
    assert "scaled" in completed.stderr


def test_quadriflow_makes_a_quad_mesh_near_the_requested_face_count(cases):
    result, _ = run_tool(
        cases, "retopo", "--object", "Dense", "--recipe", "quadriflow", "--name", "Low", "--target-faces", 1000,
        *QUADRIFLOW,
    )

    measurements = result["measurements"]
    assert result["requested"] == {"target_faces": 1000}
    assert measurements["quads"] == measurements["faces"]  # quad ratio 1.0
    assert measurements["faces"] == pytest.approx(1000, rel=FACE_TOLERANCE)
    assert measurements["triangles"] == 2 * measurements["faces"]
    assert measurements["non_manifold_edges"] == 0
    assert measurements["retopo_max_distance"] < 0.02
    assert result["settings"]["quadriflow.seed"] == 0


def test_quadriflow_reports_why_it_could_not_remesh(cases):
    _, completed = run_tool(
        cases, "retopo", "--object", "Scraps", "--recipe", "quadriflow", "--name", "Low", "--target-faces", 2,
        *QUADRIFLOW,
        expected_exit=2,
    )

    assert "quadriflow" in completed.stderr and "Remeshing failed" in completed.stderr
    assert "Traceback" not in completed.stderr


def test_shrinkwrap_brings_vertices_that_a_merge_pulled_off_the_surface_back(state):
    merged, shrinkwrapped = state["results"]["merged"], state["results"]["merged_shrinkwrapped"]

    assert shrinkwrapped["reached"] == merged["reached"]
    for key in ("retopo_max_distance", "retopo_mean_distance"):
        assert shrinkwrapped["measurements"][key] < merged["measurements"][key]


def test_transferred_normals_make_the_low_poly_shade_like_the_source(state):
    assert state["results"]["normals"]["measurements"]["custom_normals"] is True
    assert state["results"]["decimate"]["measurements"]["custom_normals"] is False


def test_the_post_steps_merge_and_triangulate(state):
    merged, plain = state["results"]["merged"]["measurements"], state["results"]["quadriflow"]["measurements"]
    triangulated = state["results"]["triangulated"]["measurements"]

    assert merged["vertices"] < plain["vertices"]
    assert triangulated["quads"] == 0 and triangulated["triangle_faces"] == triangulated["faces"]
    assert state["results"]["voxel_decimated"]["reached"]["triangles"] == pytest.approx(2000, abs=20)


def test_the_source_selection_and_mode_survive_every_recipe(state):
    assert state["after"]["source"] == state["before"]["source"]
    assert state["after"]["scene"] == state["before"]["scene"]
    assert state["before"]["scene"] == {"active": "Cube", "selected": ["Cube", "Grid"], "mode": "OBJECT"}
    assert state["objects"] == ["Dense", "Dense_low"]  # every run replaced the result of the one before
    assert state["again"] == "Dense_low"
    assert "'Cube' exists already" in state["refused"]


def test_a_missing_value_is_a_usage_error_that_names_the_key(cases):
    cases_of = {
        ("--recipe", "decimate", "--name", "Low"): "retopo.target_triangles",
        ("--recipe", "quadriflow", "--name", "Low", *QUADRIFLOW): "retopo.target_faces",
        ("--recipe", "quadriflow", "--name", "Low", "--target-faces", 100): "retopo.quadriflow.use_symmetry",
        ("--recipe", "voxel", "--name", "Low", *VOXEL): "retopo.voxel_size",
        ("--recipe", "decimate", "--target-triangles", 100, *DECIMATE): "retopo.name",
        ("--name", "Low", "--target-triangles", 100, *DECIMATE): "retopo.recipe",
        ("--recipe", "decimate", "--name", "Low", "--target-triangles", 100): "retopo.decimate.use_symmetry",
        ("--recipe", "decimate", "--name", "Low", "--target-triangles", 100, *DECIMATE, "--shrinkwrap"):
            "retopo.shrinkwrap_method",
    }
    for arguments, key in cases_of.items():
        _, completed = run_tool(cases, "retopo", "--object", "Dense", *arguments, expected_exit=2)
        assert key in completed.stderr, (arguments, completed.stderr)

    _, completed = run_tool(
        cases, "retopo", "--object", "Dense", "--recipe", "decimate", "--name", "Low", "--target-triangles", 100,
        "--ratio", 0.5, *DECIMATE, expected_exit=2,
    )
    assert "retopo.ratio" in completed.stderr


def test_settings_come_from_the_profile_arguments_override_them_and_rules_judge_the_deviation(cases, tmp_path):
    profile = tmp_path / "profile.json"
    profile.write_text(json.dumps({
        "name": "retopo-test",
        "classes": {"any": {
            "match": "*",
            "settings": {"retopo": {
                "recipe": "decimate", "name": "{name}_low", "target_triangles": 2000,
                "decimate": {"use_symmetry": False},
            }},
            "rules": {"retopo_max_distance": {"max": 0.01}},
        }},
    }), encoding="utf-8")

    passed, _ = run_tool(cases, "retopo", "--object", "Dense", "--profile", profile)
    assert passed["passed"] is True
    assert passed["name"] == "Dense_low"
    assert passed["reached"]["triangles"] == pytest.approx(2000, abs=20)
    assert passed["settings"]["target_triangles"] == 2000
    assert passed["rules"][0]["status"] == "pass"

    # A ratio on the command line replaces the profile's triangle target; a coarse result is too far from the source.
    failed, _ = run_tool(
        cases, "retopo", "--object", "Dense", "--profile", profile, "--ratio", 0.01, "--name", "Coarse", expected_exit=1
    )
    assert failed["passed"] is False
    assert failed["name"] == "Coarse"
    assert failed["requested"] == {"ratio": 0.01}
    assert failed["rules"][0]["status"] == "fail"
    assert failed["measurements"]["retopo_max_distance"] > 0.01
