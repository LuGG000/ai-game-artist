"""Load a game's art profile and judge measurements against it.

The tools only measure. Every limit comes from the profile; without a profile nothing is judged.
Standard library only, so it also runs inside Blender's Python.
"""
import fnmatch
import json
import re
from pathlib import Path

from gameart import measurement_ids

SEVERITIES = ("error", "warn", "off")
CONSTRAINTS = ("min", "max", "equals", "allowed", "pattern")
RULE_KEYS = CONSTRAINTS + ("severity", "note")


class ProfileError(ValueError):
    """The profile is malformed or cannot be applied to the asset."""


def merge(base, override):
    """Deep-merge two dicts; lists and scalars of the override replace those of the base."""
    merged = dict(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = merge(merged[key], value)
        else:
            merged[key] = value
    return merged


def load_profile(path):
    """Read a profile file and merge it over the profile it extends.

    The paths under "documents" are made absolute, each relative to the file that names it.
    """
    return _load_profile(Path(path).resolve(), ())


def _load_profile(path, seen):
    if path in seen:
        raise ProfileError(f"Profile '{path}' extends itself")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise ProfileError(f"Cannot read profile '{path}': {error}") from error
    if "documents" in data:
        data["documents"] = {name: str((path.parent / file).resolve()) for name, file in data["documents"].items()}
    parent = data.pop("extends", None)
    if parent is None:
        return data
    return merge(_load_profile((path.parent / parent).resolve(), seen + (path,)), data)


def resolve_rules(profile, asset, class_name=None, target=None):
    """Return (class name, rules) for an asset: class chain, then target, then matching overrides."""
    class_name, entry = _resolve(profile, asset, class_name, target)
    for rule_id, rule in entry["rules"].items():
        _check_rule(rule_id, rule)
    return class_name, entry["rules"]


def resolve_settings(profile, asset, class_name=None, target=None):
    """Return (class name, settings) for an asset, resolved in the same order as the rules.

    Settings are what the tools that change an asset work with (UV, bake, export, LOD, ...). Each tool
    documents its keys in docs/settings.md.
    """
    class_name, entry = _resolve(profile, asset, class_name, target)
    return class_name, entry["settings"]


def require_setting(settings, *path):
    """Return settings[path[0]][path[1]]...; a missing value is an error, never a built-in default."""
    value = settings
    for key in path:
        if not isinstance(value, dict) or key not in value:
            raise ProfileError(
                f"Setting '{'.'.join(path)}' is not set; pass it as an argument or add it to the profile"
            )
        value = value[key]
    return value


def _resolve(profile, asset, class_name, target):
    classes = profile.get("classes", {})
    overrides = list(profile.get("overrides", []))
    if target is not None:
        targets = profile.get("targets", {})
        if target not in targets:
            raise ProfileError(f"Unknown target '{target}'; the profile defines {sorted(targets)}")
        classes = merge(classes, targets[target].get("classes", {}))
        overrides += targets[target].get("overrides", [])

    if class_name is None:
        class_name = next(
            (name for name, entry in classes.items() if fnmatch.fnmatchcase(asset, entry.get("match", ""))), None
        )
        if class_name is None:
            raise ProfileError(f"No class matches asset '{asset}'; name one of {sorted(classes)}")
    entry = _class_entry(classes, class_name, ())
    for override in overrides:
        if fnmatch.fnmatchcase(asset, override["match"]):
            entry = merge(entry, _rules_and_settings(override))
    return class_name, entry


def _rules_and_settings(entry):
    return {"rules": entry.get("rules", {}), "settings": entry.get("settings", {})}


def _class_entry(classes, name, seen):
    if name not in classes:
        raise ProfileError(f"Unknown class '{name}'; the profile defines {sorted(classes)}")
    if name in seen:
        raise ProfileError(f"Class '{name}' extends itself")
    entry = _rules_and_settings(classes[name])
    if "extends" in classes[name]:
        entry = merge(_class_entry(classes, classes[name]["extends"], seen + (name,)), entry)
    return entry


def _check_rule(rule_id, rule):
    unknown = sorted(set(rule) - set(RULE_KEYS))
    if unknown:
        raise ProfileError(f"Rule '{rule_id}' has unknown keys {unknown}; allowed are {list(RULE_KEYS)}")
    if rule.get("severity", "error") not in SEVERITIES:
        raise ProfileError(f"Rule '{rule_id}' has severity '{rule['severity']}'; allowed are {list(SEVERITIES)}")
    if not any(key in rule for key in CONSTRAINTS) and rule.get("severity") != "off":
        raise ProfileError(f"Rule '{rule_id}' has no constraint; use one of {list(CONSTRAINTS)}")


def _satisfies(value, rule):
    if "min" in rule and not value >= rule["min"]:
        return False
    if "max" in rule and not value <= rule["max"]:
        return False
    if "equals" in rule and value != rule["equals"]:
        return False
    if "allowed" in rule and value not in rule["allowed"]:
        return False
    if "pattern" in rule and re.fullmatch(rule["pattern"], value) is None:
        return False
    return True


def evaluate(measurements, rules):
    """Judge measurements against resolved rules. A list value passes when every element passes."""
    results = []
    for rule_id, rule in rules.items():
        severity = rule.get("severity", "error")
        if severity == "off":
            continue
        result = {
            "id": rule_id,
            "constraint": {key: rule[key] for key in CONSTRAINTS if key in rule},
            "severity": severity,
        }
        if rule_id in measurements:
            value = measurements[rule_id]
            elements = value if isinstance(value, list) else [value]
            result["value"] = value
            try:
                passed = all(_satisfies(element, rule) for element in elements)
            except TypeError as error:
                raise ProfileError(f"Rule '{rule_id}' does not fit the measured value {value!r}: {error}") from error
            result["status"] = "pass" if passed else "fail"
        else:
            result["status"] = "not_measured"
        if "note" in rule:
            result["note"] = rule["note"]
        results.append(result)
    return results


def _reject_unknown_ids(rules, measurements):
    """A rule whose id no tool produces can never be judged; most often the id is misspelt.

    An id that the judged document contains is accepted, so a tool outside the toolkit may bring its own.
    """
    for rule_id, rule in rules.items():
        if rule.get("severity") == "off" or rule_id in measurements or measurement_ids.is_known(rule_id):
            continue
        similar = measurement_ids.suggestions(rule_id)
        hint = f" Similar ids: {similar}." if similar else ""
        raise ProfileError(
            f"Rule '{rule_id}' names a measurement that no tool produces and that the measured document does not "
            f"contain.{hint} The ids are listed in docs/measurements.md"
        )


def build_report(asset, source, measurements, profile=None, class_name=None, target=None):
    """Combine measurements with the profile's verdict. Without a profile the report only measures."""
    report = {
        "asset": asset,
        "source": source,
        "profile": None,
        "class": None,
        "target": target,
        "measurements": measurements,
        "rules": [],
        "errors": 0,
        "warnings": 0,
        "not_measured": 0,
        "passed": None,
    }
    if profile is None:
        return report

    class_name, rules = resolve_rules(profile, asset, class_name, target)
    _reject_unknown_ids(rules, measurements)
    results = evaluate(measurements, rules)
    failed = [result for result in results if result["status"] == "fail"]
    report.update(
        {
            "profile": profile.get("name"),
            "class": class_name,
            "rules": results,
            "errors": sum(result["severity"] == "error" for result in failed),
            "warnings": sum(result["severity"] == "warn" for result in failed),
            "not_measured": sum(result["status"] == "not_measured" for result in results),
        }
    )
    report["passed"] = report["errors"] == 0
    return report


def brief_report(report):
    """The report an agent reads: no measurements, and of the rules only those that did not pass.

    The full report stays the document of record; this one costs a fraction of its tokens. `passed_rules` counts the
    rules that passed.
    """
    open_rules = [rule for rule in report["rules"] if rule["status"] != "pass"]
    brief = {key: value for key, value in report.items() if key not in ("measurements", "rules")}
    brief["rules"] = open_rules
    brief["passed_rules"] = len(report["rules"]) - len(open_rules)
    return brief


def combine_reports(reports):
    """One verdict per rule over the reports of one asset, in the order the rules first appear.

    Every report lists every rule of its class, but each source measures only part of them: Blender sees n-gons,
    the engine sees colliders. A rule is judged by the reports that measured it. `status` is "fail" when one of
    them failed, "pass" when at least one measured it and none failed, and "not_measured" when none did.
    """
    combined = {}
    for report in reports:
        for rule in report["rules"]:
            entry = combined.setdefault(
                rule["id"], {"id": rule["id"], "severity": rule["severity"], "measured": []}
            )
            if rule["severity"] == "error":
                entry["severity"] = "error"
            if rule["status"] != "not_measured":
                entry["measured"].append(
                    {
                        "source": report.get("source"),
                        "class": report.get("class"),
                        "value": rule.get("value"),
                        "constraint": rule["constraint"],
                        "status": rule["status"],
                    }
                )
    for entry in combined.values():
        failed = any(result["status"] == "fail" for result in entry["measured"])
        entry["status"] = "fail" if failed else "pass" if entry["measured"] else "not_measured"
    return list(combined.values())
