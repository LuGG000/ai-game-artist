"""Measure texture images so that the art profile can hold PBR value ranges.

Nothing here decides what a base colour, a roughness or a normal map has to look like. The module measures: the
distribution of the values (percentiles, fractions, luminance, the length and tilt of normals) and the facts of the
file (size, channels, colour space). A game writes rules on these ids in its art profile, for example "the 5th
percentile of the sRGB luminance of the base colour is at least 30". A value that says what counts as dark, lit or
mid-grey is never built in: it is an argument or a setting (`textures.*`, see docs/settings.md); without it the id
that needs it is not measured. The ids and their definitions are in docs/texture-checks.md and
docs/measurements.md.

Images are read as stored, without colour management (`capture.read_image_file`). Percentiles are computed over
the used texels: all of them, or those a mask image or the image's own alpha channel marks.

Live Blender, also through the Blender MCP:

    import sys
    sys.path.insert(0, r"<repo>")
    from gameart.blender import capture, textures
    measured = textures.measure_texture(capture.read_image_file("crate_BaseColor.png"), "base_color")
    measured.parts["base_color"]["luminance_srgb_p05"]

Headless: `run.py -- texture-check`, see run.py and add_command below.
"""
from pathlib import Path
from typing import NamedTuple

import numpy as np

from gameart import profile as profiles
from gameart.blender import bake, capture, cli
from gameart.blender.measure import DECIMALS

# The constants below are measuring precision and definitions, not asset rules.
FLAT_PRECISION = 1e-6  # An image whose largest and smallest value differ by less is flat.
NORMAL_FLAT_TOLERANCE = 1 / 255  # A normal is flat when its stored values are this close (one 8-bit step).
LEVELS = 255  # Stored values are counted in 8-bit steps.
PERCENTILES = {"p01": 1, "p05": 5, "p50": 50, "p95": 95, "p99": 99}
LUMINANCE_WEIGHTS = (0.2126, 0.7152, 0.0722)  # Linear Rec. 709 / sRGB primaries.

PACKED = "orm"
CHANNEL_ROLES = ("ao", "emission", "mask", "metallic", "roughness")  # Roles of one channel, also inside a packed image.
ROLES = ("base_color", "normal", *CHANNEL_ROLES, PACKED)
COLOUR_ROLES = ("base_color", "emission")
# Values that say what counts as dark, lit or mid; each is `--<group>-<name>` or setting `textures.<group>.<name>`.
LIMITS = ("metallic.mid_low", "metallic.mid_high", "ao.dark_below", "emission.lit_above")


class Measured(NamedTuple):
    role: str
    image: dict  # What the file is: size, channels, colour space
    parts: dict  # Role -> measurements of its values; one role, or the channel roles of a packed image


def _number(value):
    return round(float(value), DECIMALS) + 0.0  # + 0.0 turns -0.0 into 0.0


# --- Measuring an image ------------------------------------------------------------------------------------------


def measure_texture(file, role, channel_roles=(), limits=None, used=None):
    """Measure an image read with `capture.read_image_file` as a map of this role; return a `Measured`.

    channel_roles: for the packed role, the role of each channel, red first; None for a channel that holds a
    constant. limits: the values of LIMITS that are known, by their key. used: (H, W) bool array of the texels that
    count; default all. The file facts (`image`) are those of the whole image except `alpha_min`, which is taken
    over the used texels.
    """
    pixels = file.pixels
    height, width = pixels.shape[:2]
    texels = pixels[np.ones((height, width), bool) if used is None else used].astype(np.float64)
    if not len(texels):
        raise ValueError("No texel of the image is used")
    image = {
        "width": width,
        "height": height,
        "power_of_two": _power_of_two(width) and _power_of_two(height),
        "channels": file.channels,
        "has_alpha": file.channels in (2, 4),
        "alpha_min": _number(texels[:, 3].min()),
        "colorspace": file.colorspace,
    }
    limits = limits or {}
    if role != PACKED:
        return Measured(role, image, {role: _measure_role(role, texels, limits)})
    if len(channel_roles) > file.channels:
        raise ValueError(f"The image has {file.channels} channels, {len(channel_roles)} channel roles were given")
    return Measured(role, image, {
        channel_role: _measure_role(channel_role, texels, limits, channel)
        for channel, channel_role in enumerate(channel_roles) if channel_role
    })


def _power_of_two(size):
    return size & (size - 1) == 0


def _values(role, texels, channel):
    """The one value per texel the statistics of a role are computed from."""
    if channel is not None:
        return texels[:, channel]
    if role == "normal":
        return texels[:, 2]  # the stored blue channel
    if role in COLOUR_ROLES:
        return texels[:, :3].max(axis=1)
    return texels[:, 0]


def _measure_role(role, texels, limits, channel=None):
    values = _values(role, texels, channel)
    general = _statistics(values)
    return {**general, **_ROLE_MEASUREMENTS.get(role, lambda *_: {})(values, texels, limits, general)}


def _statistics(values):
    low, high = values.min(), values.max()
    levels = np.percentile(values, list(PERCENTILES.values()))
    return {
        "mean": _number(values.mean()),
        "min": _number(low),
        "max": _number(high),
        **{name: _number(level) for name, level in zip(PERCENTILES, levels)},
        "contrast": _number(values.std()),
        "flat": bool(high - low <= FLAT_PRECISION),
        "unique_values": int(np.unique(np.clip(np.round(values * LEVELS), 0, LEVELS)).size),
        "clipped_low_fraction": _number(np.mean(values == 0.0)),
        "clipped_high_fraction": _number(np.mean(values == 1.0)),
    }


def _base_color(values, texels, limits, general):
    rgb = texels[:, :3]
    luminance = capture.srgb_to_linear(rgb * LEVELS) @ LUMINANCE_WEIGHTS
    levels = dict(zip(PERCENTILES, np.percentile(luminance, list(PERCENTILES.values()))))
    highest, lowest = rgb.max(axis=1), rgb.min(axis=1)
    saturation = np.divide(highest - lowest, highest, out=np.zeros_like(highest), where=highest > 0)
    return {
        **{f"luminance_{name}": _number(level) for name, level in levels.items()},
        "luminance_srgb_p05": _number(capture.linear_to_srgb(levels["p05"])),
        "luminance_srgb_p95": _number(capture.linear_to_srgb(levels["p95"])),
        "saturation_p95": _number(np.percentile(saturation, PERCENTILES["p95"])),
        "saturation_max": _number(saturation.max()),
    }


def _normal(values, texels, limits, general):
    stored = texels[:, :3]
    vector = stored * 2.0 - 1.0
    length = np.linalg.norm(vector, axis=1)
    tilt = np.degrees(np.arctan2(np.hypot(vector[:, 0], vector[:, 1]), vector[:, 2]))
    flat = (np.abs(stored[:, :2] - 0.5) <= NORMAL_FLAT_TOLERANCE).all(axis=1)
    flat &= stored[:, 2] >= 1 - NORMAL_FLAT_TOLERANCE
    return {
        "z_min": _number(vector[:, 2].min()),
        "z_mean": _number(vector[:, 2].mean()),
        "length_error_max": _number(np.abs(length - 1).max()),
        "length_error_mean": _number(np.abs(length - 1).mean()),
        "negative_z_fraction": _number(np.mean(vector[:, 2] < 0)),
        "flat_fraction": _number(flat.mean()),
        "red_mean": _number(stored[:, 0].mean()),
        "green_mean": _number(stored[:, 1].mean()),
        "strength_p95": _number(np.percentile(tilt, PERCENTILES["p95"])),
    }


def _metallic(values, texels, limits, general):
    if "metallic.mid_low" not in limits:
        return {}
    mid = (values > limits["metallic.mid_low"]) & (values < limits["metallic.mid_high"])
    return {"mid_fraction": _number(mid.mean()), "binary_fraction": _number(np.mean(~mid))}


def _roughness(values, texels, limits, general):
    return {"range": _number(general["p99"] - general["p01"])}


def _ao(values, texels, limits, general):
    if "ao.dark_below" not in limits:
        return {}
    return {"dark_fraction": _number(np.mean(values < limits["ao.dark_below"]))}


def _emission(values, texels, limits, general):
    if "emission.lit_above" not in limits:
        return {}
    return {"lit_fraction": _number(np.mean(values > limits["emission.lit_above"]))}


_ROLE_MEASUREMENTS = {
    "base_color": _base_color, "normal": _normal, "metallic": _metallic, "roughness": _roughness, "ao": _ao,
    "emission": _emission,
}


# --- Documents ---------------------------------------------------------------------------------------------------


def _prefixed(prefix, measurements):
    return {f"{prefix}_{name}": value for name, value in measurements.items()}


def _parts(measured):
    return {name: value for role, part in measured.parts.items() for name, value in _prefixed(role, part).items()}


def image_measurements(measured):
    """The measurements of one image; a packed image has its channels under their role names, `ao_mean`."""
    if measured.role == PACKED:
        return {**measured.image, **_parts(measured)}
    return {**measured.image, **measured.parts[measured.role]}


def asset_measurements(images):
    """The measurements of the images of one asset in one document, every id prefixed with its role.

    A packed image gives `orm_width` and so on for the file and `ao_mean` and so on for each channel. The
    consistency of the maps is added: `sizes_equal` and `size_ratio_max`. A role may be given only once.
    """
    taken = set()
    measurements = {}
    for measured in images:
        roles = {measured.role, *measured.parts}
        if taken & roles:
            raise ValueError(f"The role '{sorted(taken & roles)[0]}' is given twice for one asset")
        taken |= roles
        measurements.update(_prefixed(measured.role, measured.image))
        measurements.update(_parts(measured))
    sizes = [(measured.image["width"], measured.image["height"]) for measured in images]
    widths, heights = zip(*sizes)
    measurements["sizes_equal"] = len(set(sizes)) == 1
    measurements["size_ratio_max"] = _number(max(max(widths) / min(widths), max(heights) / min(heights)))
    return measurements


# --- Command -----------------------------------------------------------------------------------------------------


def add_command(commands):
    """Register `texture-check`."""
    check = commands.add_parser(
        "texture-check", help="Measure texture images (value ranges, luminance, normals) and judge them by a profile"
    )
    check.add_argument(
        "--image", action="append", required=True, type=cli.path_argument,
        help="Image file; may be given several times",
    )
    check.add_argument(
        "--role", action="append", help=f"Role of the --image before it, in the same order: {', '.join(ROLES)}"
    )
    check.add_argument("--asset", help="Name of the asset the images belong to; default: the file name of the image")
    check.add_argument(
        "--channels", help="Roles of the channels of every orm image, red first, e.g. ao,roughness,metallic"
    )
    check.add_argument("--packed", metavar="NAME", help="Take the channels of every orm image from bake.packing.NAME")
    mask = check.add_mutually_exclusive_group()
    mask.add_argument(
        "--mask-image", type=cli.path_argument,
        help="Image of the used texels: those where its red channel is above 0",
    )
    mask.add_argument(
        "--mask-alpha", action="store_true", help="The used texels of an image are those with an alpha above 0"
    )
    check.add_argument(
        "--metallic-mid-low", type=float, help="Lower bound of mid metallic values [textures.metallic.mid_low]"
    )
    check.add_argument(
        "--metallic-mid-high", type=float, help="Upper bound of mid metallic values [textures.metallic.mid_high]"
    )
    check.add_argument("--ao-dark-below", type=float, help="Occlusion below this is dark [textures.ao.dark_below]")
    check.add_argument(
        "--emission-lit-above", type=float, help="Emission above this is lit [textures.emission.lit_above]"
    )
    cli.add_profile_arguments(check)
    cli.add_setting_arguments(check)
    check.add_argument(
        "--brief", action="store_true",
        help="Write only the rules that did not pass, without the measurements; the exit code is the same",
    )
    check.add_argument("--output", type=cli.output_path, help="JSON file to write; default: one line on stdout")
    check.set_defaults(run=_check_command)


def _limits(args, settings):
    limits = {}
    for key in LIMITS:
        group, name = key.split(".")
        value = getattr(args, f"{group}_{name}")
        if value is None:
            value = settings.get("textures", {}).get(group, {}).get(name)
        if value is None:
            continue
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError(f"Setting 'textures.{key}' must be a number, not {value!r}")
        limits[key] = value
    low, high = limits.get("metallic.mid_low"), limits.get("metallic.mid_high")
    if (low is None) != (high is None):
        raise ValueError("The mid range of metallic needs both bounds: mid_low and mid_high")
    if low is not None and low > high:
        raise ValueError(f"textures.metallic.mid_low ({low}) must not be above mid_high ({high})")
    return limits


def _channel_roles(args, settings):
    """The role of each channel of a packed image, from --channels or bake.packing.<--packed>; None for a constant."""
    if bool(args.channels) == bool(args.packed):
        raise ValueError("An image with the role orm needs exactly one of --channels and --packed")
    if args.channels:
        roles = [role.strip() or None for role in args.channels.split(",")]
    else:
        entries = profiles.require_setting(settings, "bake", "packing", args.packed)
        roles = [bake.channel_entry(entry)[0] for entry in entries]
    unknown = [role for role in roles if role and role not in CHANNEL_ROLES]
    if unknown:
        raise ValueError(f"A channel cannot have the role {unknown}; the roles of a channel are {list(CHANNEL_ROLES)}")
    return roles


def _used(file, args, mask):
    if args.mask_alpha:
        if file.channels not in (2, 4):
            raise ValueError("--mask-alpha needs images with an alpha channel")
        return file.pixels[:, :, 3] > 0
    if mask is not None and mask.shape != file.pixels.shape[:2]:
        height, width = file.pixels.shape[:2]
        raise ValueError(f"The mask image is {mask.shape[1]} x {mask.shape[0]} pixels, the image {width} x {height}")
    return mask


def _report(asset, measurements, profile, args):
    if profile is None:
        return {"asset": asset, "source": cli.SOURCE, "measurements": measurements}
    return profiles.build_report(asset, cli.SOURCE, measurements, profile, args.asset_class, args.target)


def _names(document):
    """The keys that say which image or images a report is about; the brief report keeps them."""
    return {key: document[key] for key in ("image", "role", "images") if key in document}


def _check_command(args):
    roles = args.role or []
    if len(roles) != len(args.image):
        raise ValueError(f"Give one --role for each --image: {len(args.image)} images, {len(roles)} roles")
    unknown = [role for role in roles if role not in ROLES]
    if unknown:
        raise ValueError(f"Unknown role {unknown}; the roles are {list(ROLES)}")
    if PACKED not in roles and (args.channels or args.packed):
        raise ValueError("--channels and --packed need an image with the role orm")
    profile = profiles.load_profile(args.profile) if args.profile else None
    mask = capture.read_image(args.mask_image)[:, :, 0] > 0 if args.mask_image else None

    images, documents = [], []
    for path, role in zip(args.image, roles):
        asset = args.asset or Path(path).stem
        settings = cli.apply_setting_arguments(cli.load_settings(args, asset), args)
        file = capture.read_image_file(path)
        measured = measure_texture(
            file, role, _channel_roles(args, settings) if role == PACKED else (), _limits(args, settings),
            _used(file, args, mask),
        )
        images.append(measured)
        report = _report(asset, image_measurements(measured), profile, args)
        documents.append({**report, "image": str(path), "role": role})
    if args.asset and len(images) > 1:
        document = _report(args.asset, asset_measurements(images), profile, args)
        members = [{"role": role, "path": str(path)} for path, role in zip(args.image, roles)]
        documents.append({**document, "images": members})
    failed = any(document.get("passed") is False for document in documents)
    if args.brief and profile is not None:
        documents = [{**profiles.brief_report(document), **_names(document)} for document in documents]
    cli.write_result(documents[0] if len(documents) == 1 else documents, args.output)
    return cli.EXIT_FAILED if failed else 0
