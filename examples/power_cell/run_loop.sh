#!/usr/bin/env bash
# The whole loop for one asset, from the model script to the checked file and, with Unity, the review pictures.
# Run it in the folder that holds the model script and the art profile; it writes every file into WORK.
# Keeping the loop in one script makes a correction cheap: change the model, run it again.
#
# The paths below are those of one machine. Take yours from `python -m gameart tools` (fields `programs`,
# `invoke`); leave UNITY_DIR empty to stop after the checked file.
set -u
BLENDER=${BLENDER:?path of the Blender executable}
TOOLKIT=${TOOLKIT:?folder of the toolkit}
VALIDATOR=${VALIDATOR:?path of gltf_validator}
UNITY_DIR=${UNITY_DIR:-}            # e.g. Assets/Art/Examples
WORK=${WORK:-work}

NAME=SM_PowerCell_01
MODEL=model_power_cell.py
PROFILE=art-profile.json
RUN="$TOOLKIT/gameart/blender/run.py"
GAMEART="uv run --project $TOOLKIT python -m gameart"

blender() {  # blender <label> <blend file or -> <arguments...>
  local label=$1 file=$2; shift 2
  if [ "$file" = "-" ]; then set -- --background --factory-startup "$@"
  else set -- --background --factory-startup "$file" "$@"; fi
  "$BLENDER" "$@" > "$WORK/reports/_$label.log" 2>&1
  echo "$label: exit $?"
}
tool() {  # tool <label> <blend file or -> <command and options...>
  local label=$1 file=$2; shift 2
  blender "$label" "$file" --python-exit-code 1 --python "$RUN" -- "$@"
}

mkdir -p "$WORK/reports" "$WORK/textures" "$WORK/export" "$WORK/pictures"
T="$WORK/textures/$NAME"
blender model - --python-exit-code 1 --python "$MODEL" -- --output "$WORK/1_model.blend"
tool uv "$WORK/1_model.blend" uv --object $NAME --steps seams,unwrap,density,pack --profile $PROFILE --save "$WORK/2_uv.blend" --output "$WORK/reports/2_uv.json"
tool bake "$WORK/2_uv.blend" bake --object $NAME --profile $PROFILE --textures-dir "$WORK/textures" --material-name M_PowerCell_01 --save "$WORK/3_baked.blend" --output "$WORK/reports/3_bake.json"
tool textures - texture-check --image "${T}_base_color.png" --role base_color --image "${T}_ORM.png" --role orm --image "${T}_normal.png" --role normal --image "${T}_emission.png" --role emission --asset $NAME --packed ORM --mask-image "${T}_coverage.png" --profile $PROFILE --output "$WORK/reports/4_textures.json"
tool lod "$WORK/3_baked.blend" lod --object $NAME --profile $PROFILE --save "$WORK/4_lod.blend" --output "$WORK/reports/5_lod.json"
tool collision "$WORK/4_lod.blend" collision --object $NAME --profile $PROFILE --save "$WORK/5_asset.blend" --output "$WORK/reports/6_collision.json"
tool measure "$WORK/5_asset.blend" measure --object $NAME --profile $PROFILE --output "$WORK/reports/7_measure.json"
tool palette "$WORK/5_asset.blend" palette --object $NAME --profile $PROFILE --output "$WORK/reports/7_palette.json"
tool pictures "$WORK/5_asset.blend" diagnose --object $NAME --profile $PROFILE --mode wireframe --views three_quarter --size 1024 --output-dir "$WORK/pictures" --output "$WORK/reports/8_pictures.json"
tool export "$WORK/5_asset.blend" export --object $NAME --profile $PROFILE --class prop_file --output-dir "$WORK/export" --output "$WORK/reports/9_export.json"
$GAMEART gltf-measure --file "$WORK/export/$NAME.glb" --validator "$VALIDATOR" --profile $PROFILE --class prop_file --output "$WORK/reports/10_gltf.json" > "$WORK/reports/_gltf.log" 2>&1
echo "gltf-measure: exit $?"

[ -z "$UNITY_DIR" ] && exit 0
HERE=$(cd "$WORK" && { pwd -W 2>/dev/null || pwd; })  # an absolute path Unity can read; -W on Git Bash
unity command art import --source "$HERE/export/$NAME.glb" --destination "$UNITY_DIR/$NAME.glb" --prefab "$UNITY_DIR/$NAME.prefab" --lod-screen-heights 0.6,0.3,0.1 --collision-objects '*_COL' --collision-convex true --json > "$WORK/reports/11_unity_import.json" 2>&1
echo "unity import: exit $?"
unity command art measure --asset "$UNITY_DIR/$NAME.prefab" --output "$HERE/reports/12_unity_measure.json" > /dev/null 2>&1
$GAMEART evaluate --profile $PROFILE --class prop_engine --measurements "$WORK/reports/12_unity_measure.json" --output "$WORK/reports/13_unity_report.json" > "$WORK/reports/_evaluate.log" 2>&1
echo "unity evaluate: exit $?"
unity command art review --asset "$UNITY_DIR/$NAME.prefab" --output-dir "$HERE/pictures/unity" --width 1024 --height 768 > "$WORK/reports/14_unity_review.json" 2>&1
echo "unity review: exit $?"
unity command console status 2>&1 | grep counts
