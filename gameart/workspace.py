"""Keep the toolkit's own folders free of game work.

The toolkit folder, its Unity test project and the test assets are tools and test data, not a place to work in. A
command that writes a file refuses a path inside them, unless the task is work on the toolkit itself and
$GAMEART_DEV is set to 1. This is a guard against mistakes of an agent, not a security measure.
Standard library only.
"""
import os
from pathlib import Path

from gameart import tools

DEV_ENV = "GAMEART_DEV"
# Keys of the machine file that name a folder to keep free of game work; `protected_dirs` is a list of folders.
PROTECTED_KEYS = ("unity_project",)


class WorkspaceError(ValueError):
    """A path lies inside a folder that is reserved for the toolkit."""


def protected_folders():
    """The toolkit folder and every folder the machine file reserves for it."""
    folders = [tools.ROOT]
    try:
        machine = tools.load_machine()
    except tools.ToolsError:
        machine = {}
    folders += [Path(machine[key]) for key in PROTECTED_KEYS if machine.get(key)]
    folders += [Path(folder) for folder in machine.get("protected_dirs", [])]
    return [folder.resolve() for folder in folders]


def check_output_path(path):
    """The path itself when a command may write there; a WorkspaceError when it lies inside a protected folder."""
    if os.environ.get(DEV_ENV) == "1":
        return path
    resolved = Path(path).resolve()
    for folder in protected_folders():
        if resolved == folder or folder in resolved.parents:
            raise WorkspaceError(
                f"'{path}' lies inside '{folder}', which belongs to the toolkit and is no place for game work. "
                f"Write into the game's own folder. Only when the task is work on the toolkit itself, "
                f"set {DEV_ENV}=1."
            )
    return path
