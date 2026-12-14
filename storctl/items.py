"""One cleanable thing, and how to describe what cleaning it will do."""
import shlex
from dataclasses import dataclass, field
from pathlib import Path

from .util import short

TIERS = ("safe", "rebuild", "personal")


@dataclass
class Item:
    id: str
    title: str
    tier: str                  # safe | rebuild | personal
    group: str                 # heading in the list
    size: int = 0              # bytes on disk
    frees: int = 0             # bytes actually freed (less when files are shared)
    why: str = ""              # plain-language explanation
    info: str = ""             # short extra column (last used, age, ...)
    path: Path | None = None   # folder to open / show
    commands: list = field(default_factory=list)       # argv lists, run as you
    root_commands: list = field(default_factory=list)  # argv lists, run via pkexec
    delete: list = field(default_factory=list)         # paths removed permanently
    trash: list = field(default_factory=list)          # paths moved to Trash
    venv_backup: Path | None = None  # save package list of this venv first
    close_apps: tuple = ()     # process names that must not be running
    default_on: bool = False
    blocked: str = ""          # why it can't be cleaned right now

    def plan(self):
        """Exact steps, in order, as shown to the user before anything runs."""
        steps = []
        if self.venv_backup:
            steps.append(f"save package list of {short(self.venv_backup)} (requirements-freeze file)")
        steps += ["$ " + shlex.join(c) for c in self.commands]
        steps += [f"delete permanently: {short(p)}" for p in self.delete]
        steps += [f"move to Trash: {short(p)}" for p in self.trash]
        steps += ["# as root: " + shlex.join(c) for c in self.root_commands]
        return steps
