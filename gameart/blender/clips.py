"""Measure and show animation clips: the actions of an armature, played on its skinned meshes.

An action is one clip of the engine. `clip-check` plays it frame by frame and measures what can be measured: how
long it is, whether its last frame meets its first (a loop), how far the skin sinks below or lifts off the ground,
how fast the parts on the ground move, and how the skin deforms in its worst frame. `clip-look` renders it shaded:
a strip of frames per view for an agent to read, and a video for a person.

Nothing is judged here. Whether a clip must loop, how far a foot may sink and what a frame may do to the volume are
rules of the game's art profile (docs/animation.md). The ground is the horizontal plane through the origin of the
armature. The armature's pose, action and the scene frame are restored afterwards.
"""
import tempfile
from pathlib import Path

import bpy
import numpy as np

from gameart import profile as profiles
from gameart.blender import capture, cli, look, rig
from gameart.blender.asset import unseen_parts
from gameart.blender.measure import DECIMALS

DEFAULT_SIZE = 384  # Edge length in pixels of one frame of a strip or a video.
VIDEO_FORMAT, VIDEO_CODEC = "MPEG4", "H264"
# pose_* measurement of every frame -> (clip_* id, how the frames are combined).
DEFORMATION = {
    "pose_volume_ratio": (("clip_volume_ratio_min", min), ("clip_volume_ratio_max", max)),
    "pose_stretch_max": (("clip_stretch_max", max),),
    "pose_compress_max": (("clip_compress_max", max),),
    "pose_self_intersections": (("clip_self_intersections_max", max),),
    "pose_face_flips": (("clip_face_flips_max", max),),
}


def clip_range(action):
    """(first frame, last frame) of an action as whole frames."""
    start, end = (int(round(value)) for value in action.frame_range)
    if end <= start:
        raise ValueError(f"Action '{action.name}' has no length: its keys are all on frame {start}")
    return start, end


def frames_per_second():
    render = bpy.context.scene.render
    return render.fps / render.fps_base


def _armature_and_meshes(obj):
    armature, meshes = rig.rig_parts(obj)
    if armature is None:
        raise ValueError(f"'{obj.name}' has no armature; a clip is played on an armature")
    if not meshes:
        raise ValueError(f"Armature '{armature.name}' has no skinned mesh")
    return armature, meshes


def _action(name):
    if name not in bpy.data.actions:
        raise ValueError(f"No action named '{name}' in the file; there are {sorted(bpy.data.actions.keys())}")
    return bpy.data.actions[name]


def measure_clip(obj, action_name, contact_height=None):
    """The measurements of one action played on an armature (or on the armature of a mesh).

    contact_height: Blender units above the ground up to which a vertex counts as standing on it. With it the
    speed of the parts on the ground is measured; without it those ids are left out.

    Ids (docs/measurements.md): clip_first_frame, clip_frames, clip_frames_per_second, clip_seconds, clip_loop_gap,
    clip_lowest_point_min, clip_lowest_point_max, the clip_* deformation ids, and with a contact height
    clip_contact_speed_mean, clip_contact_speed_max and clip_frames_without_contact.
    """
    armature, meshes = _armature_and_meshes(obj)
    action = _action(action_name)
    start, end = clip_range(action)
    fps = frames_per_second()
    if contact_height is not None and not contact_height >= 0:
        raise ValueError(f"The contact height must not be negative, not {contact_height!r}")

    with cli.restored_selection(), rig.restored_pose(armature):
        rig.reset_pose(armature)
        rests = [rig.Evaluated(mesh) for mesh in meshes]
        rest_normals = [rig.face_normals(rest, rest.points) for rest in rests]
        welds = [rig.weld_ids(rest.points) for rest in rests]
        ground = armature.matrix_world.translation.z
        frames, deformation = [], {key: [] for key in DEFORMATION}
        for frame in range(start, end + 1):
            rig.apply_pose(armature, {"action": action_name, "frame": frame})
            posed = [rig.Evaluated(mesh) for mesh in meshes]
            frames.append(np.concatenate([part.points for part in posed]))
            for rest, normals, part, weld in zip(rests, rest_normals, posed, welds):
                for key, value in rig.pose_measurements(armature, rest, normals, part, weld).items():
                    deformation[key].append(value)

    heights = np.array([points[:, 2].min() - ground for points in frames])
    measurements = {
        "clip_first_frame": start,
        "clip_frames": end - start,
        "clip_frames_per_second": round(fps, DECIMALS),
        "clip_seconds": round((end - start) / fps, DECIMALS),
        "clip_loop_gap": round(float(np.linalg.norm(frames[-1] - frames[0], axis=1).max()), DECIMALS),
        "clip_lowest_point_min": round(float(heights.min()), DECIMALS) + 0.0,  # no negative zero
        "clip_lowest_point_max": round(float(heights.max()), DECIMALS) + 0.0,
    }
    for key, combined in DEFORMATION.items():
        for clip_id, combine in combined:
            if deformation[key]:
                measurements[clip_id] = combine(deformation[key])
    if contact_height is not None:
        measurements.update(_contact_speed(frames, ground, contact_height, fps))
    return measurements


def _contact_speed(frames, ground, contact_height, fps):
    """How fast the vertices that stay on the ground from one frame to the next move along it."""
    speeds, without_contact = [], 0
    for before, after in zip(frames[:-1], frames[1:]):
        standing = (before[:, 2] - ground <= contact_height) & (after[:, 2] - ground <= contact_height)
        if not standing.any():
            without_contact += 1
            continue
        speeds.append(float(np.linalg.norm((after[standing, :2] - before[standing, :2]).mean(axis=0)) * fps))
    measurements = {"clip_frames_without_contact": without_contact}
    if speeds:
        measurements["clip_contact_speed_mean"] = round(float(np.mean(speeds)), DECIMALS)
        measurements["clip_contact_speed_max"] = round(max(speeds), DECIMALS)
    return measurements


def render_clip(obj, action_name, frames, views, output_dir, environment, size=DEFAULT_SIZE, video=False):
    """Render an action shaded: a strip `<asset>_<action>_<view>.png` per view, and with video an .mp4 beside it.

    frames: how many frames the strip shows, spread evenly from the first to the last frame of the action.
    The camera of a view is fixed for the whole clip and holds every frame, so movement shows as movement.
    Returns {"object", "action", "frames": [frame numbers of the strip], "strips": [...], "videos": [...]}.
    """
    look.check_arguments(views, environment, size)
    if frames < 2:
        raise ValueError("A strip needs at least 2 frames")
    armature, _ = _armature_and_meshes(obj)
    start, end = clip_range(_action(action_name))
    shown = sorted({int(round(value)) for value in np.linspace(start, end, frames)})
    rendered = range(start, end + 1) if video else shown
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    stem = f"{armature.name}_{action_name}"

    with cli.restored_selection(), rig.restored_pose(armature), tempfile.TemporaryDirectory() as folder:
        everywhere = []
        for frame in rendered:
            rig.apply_pose(armature, {"action": action_name, "frame": frame})
            with capture.temporary_scene(armature, exclude=unseen_parts(armature)) as stage:
                everywhere.append(stage.points)
        everywhere = np.concatenate(everywhere)
        files = {view: {} for view in views}
        for frame in rendered:
            rig.apply_pose(armature, {"action": action_name, "frame": frame})
            with look.photo_rig(armature, environment) as (stage, aim):
                stage.points = everywhere  # the camera frames the whole clip, not this frame
                for view in views:
                    aim(view, size)
                    files[view][frame] = Path(folder) / f"{view}_{frame:05d}.png"
                    stage.render(files[view][frame])
        strips, videos = [], []
        for view in views:
            strip = output_dir / f"{stem}_{view}.png"
            tiles = [capture.read_image(files[view][frame]) for frame in shown]
            capture.write_png(strip, (np.concatenate(tiles, axis=1) * 255.0).round().astype(np.uint8))
            strips.append(str(strip))
            if video:
                videos.append(_encode([files[view][frame] for frame in rendered], output_dir / f"{stem}_{view}.mp4"))
    return {"object": armature.name, "action": action_name, "frames": shown, "strips": strips, "videos": videos}


def _encode(files, path):
    """Write picture files as the frames of a video, at the frame rate of the scene."""
    source = bpy.context.scene.render
    known_images = set(bpy.data.images.keys())
    scene = bpy.data.scenes.new("GameArtVideo")
    try:
        editor = scene.sequence_editor_create()
        strips = editor.strips if hasattr(editor, "strips") else editor.sequences
        strip = strips.new_image("frames", str(files[0]), 1, 1)
        for file in files[1:]:
            strip.elements.append(file.name)
        image = capture.read_image(files[0])
        render = scene.render
        render.resolution_y, render.resolution_x = image.shape[:2]
        render.resolution_percentage = 100
        render.fps, render.fps_base = source.fps, source.fps_base
        scene.frame_start, scene.frame_end = 1, len(files)
        scene.view_settings.view_transform = "Standard"
        scene.view_settings.look = "None"
        if hasattr(render.image_settings, "media_type"):
            render.image_settings.media_type = "VIDEO"
        else:
            render.image_settings.file_format = "FFMPEG"
        render.ffmpeg.format, render.ffmpeg.codec = VIDEO_FORMAT, VIDEO_CODEC
        render.filepath = str(path)
        bpy.ops.render.render(animation=True, scene=scene.name)
    finally:
        bpy.data.scenes.remove(scene)
        for name in set(bpy.data.images.keys()) - known_images:  # the frames and the render result
            bpy.data.images.remove(bpy.data.images[name])
    return str(path)


def _add_clip_arguments(parser):
    cli.add_object_arguments(parser)
    parser.add_argument("--action", action="append", default=[], help="Name of an action; may be given several times")
    parser.add_argument("--all-actions", action="store_true", help="Every action of the file")


def _action_names(args):
    if args.all_actions:
        return sorted(bpy.data.actions.keys())
    if not args.action:
        raise ValueError("Name a clip with --action or use --all-actions")
    return args.action


def add_command(commands):
    """Register `clip-check` and `clip-look`."""
    check = commands.add_parser("clip-check", help="Play animation clips and measure length, loop, ground and skin")
    _add_clip_arguments(check)
    check.add_argument(
        "--contact-height", type=float,
        help="Height above the ground up to which a vertex stands on it; measures the speed of those parts "
        "[animation.contact_height]",
    )
    cli.add_profile_arguments(check)
    check.add_argument("--output", type=cli.path_argument, help="JSON file to write; default: one line on stdout")
    check.set_defaults(run=_run_check)

    show = commands.add_parser("clip-look", help="Render animation clips shaded: a strip of frames and a video")
    _add_clip_arguments(show)
    show.add_argument("--frames", type=int, required=True, help="Frames a strip shows, spread over the clip")
    show.add_argument("--views", required=True, help=f"Comma list of {','.join(capture.VIEWS)}")
    show.add_argument("--environment", required=True, choices=look.ENVIRONMENTS, help="As for `look`")
    show.add_argument("--video", action="store_true", help="Also write every frame of the clip to an .mp4 per view")
    show.add_argument("--output-dir", required=True, type=cli.path_argument, help="Directory for the files")
    show.add_argument("--size", type=int, default=DEFAULT_SIZE, help="Edge length of one frame in pixels")
    show.add_argument("--output", type=cli.path_argument, help="JSON file to write; default: one line on stdout")
    show.set_defaults(run=_run_look)


def _run_check(args):
    profile = profiles.load_profile(args.profile) if args.profile else None
    documents = []
    for obj in cli.select_objects(args):
        armature, _ = _armature_and_meshes(obj)
        contact_height = args.contact_height
        if contact_height is None:
            contact_height = cli.load_settings(args, armature.name).get("animation", {}).get("contact_height")
        for name in _action_names(args):
            asset = f"{armature.name}|{name}"
            measurements = measure_clip(obj, name, contact_height)
            document = (
                {"asset": asset, "source": cli.SOURCE, "measurements": measurements} if profile is None
                else profiles.build_report(asset, cli.SOURCE, measurements, profile, args.asset_class, args.target)
            )
            documents.append({**document, "armature": armature.name, "action": name})
    cli.write_result(documents, args.output)
    return cli.EXIT_FAILED if any(document.get("passed") is False for document in documents) else 0


def _run_look(args):
    views = [view for view in args.views.split(",") if view]
    results = [
        render_clip(obj, name, args.frames, views, args.output_dir, args.environment, args.size, args.video)
        for obj in cli.select_objects(args) for name in _action_names(args)
    ]
    cli.write_result(results, args.output)
    return 0
