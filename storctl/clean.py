"""Carry out a cleaning plan, with guards that refuse anything risky.

Order per item: package-list backup, its own commands, permanent deletes,
moves to Trash. All root commands run at the end in one pkexec call, so the
password is asked once. Everything is logged to ~/.local/state/storctl/actions.log.
"""
import os
import shlex
import shutil
import time
from pathlib import Path

from .util import DATA_DIR, HOME, STATE_DIR, disk_free, have, procs_using, run, running, short

# Never deleted as a whole, even if a rule points at them.
PROTECTED = {HOME / p for p in (
    "", ".cache", ".config", ".local", ".local/share", ".local/state", ".ssh", ".gnupg", ".mozilla",
    "Desktop", "Documents", "Downloads", "Pictures", "Music", "Videos", "Templates", "Public",
    ".npm", ".ollama", ".gradle", ".cargo")}

# Root commands we are willing to run. Anything else is refused.
ROOT_ALLOWED = {("paccache", "-rk2"), ("paccache", "-ruk0")}


def log(line):
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    with open(STATE_DIR / "actions.log", "a") as f:
        f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')}  {line}\n")


def refuse_delete(path):
    """Reason not to delete `path` permanently, or None if it's fine."""
    p = Path(path)
    if p.is_symlink():
        return "is a link"
    if not p.exists():
        return "already gone"
    real = Path(os.path.realpath(p))
    if HOME not in real.parents:
        return "is outside your home folder"
    if real in PROTECTED:
        return "is a protected folder"
    return None


def root_command_ok(argv):
    if tuple(argv) in ROOT_ALLOWED:
        return True
    if argv[:1] == ["journalctl"] and len(argv) == 2 and argv[1].startswith("--vacuum-size="):
        return True
    if argv[:3] == ["pacman", "-Rns", "--noconfirm"] and len(argv) > 3:
        return all(not a.startswith("-") for a in argv[3:])
    return False


def save_venv_packages(venv):
    """Write the venv's exact package list next to its project and into storctl's backups.

    Reads the installed packages' metadata folders directly, so it works even
    when the venv's Python no longer runs.
    """
    venv = Path(venv)
    pins = []
    for sp in venv.glob("lib/python*/site-packages"):
        for d in sorted(sp.glob("*.dist-info")):
            name, _, version = d.name[:-len(".dist-info")].rpartition("-")
            if not name:
                continue
            direct = d / "direct_url.json"
            pins.append(f"# {name}=={version}  (installed from {direct.read_text().strip()})"
                        if direct.exists() else f"{name}=={version}")
    if not pins:
        raise RuntimeError("found no installed packages to back up")
    cfg = (venv / "pyvenv.cfg").read_text() if (venv / "pyvenv.cfg").exists() else ""
    version = next((l.split("=", 1)[1].strip() for l in cfg.splitlines()
                    if l.split("=")[0].strip() in ("version", "version_info")), "?")
    fname = "requirements-freeze.txt" if venv.name in (".venv", "venv", "env") else f"{venv.name}-requirements-freeze.txt"
    text = (f"# Packages of {short(venv)} (Python {version}), saved by storctl {time.strftime('%Y-%m-%d')}\n"
            f"# Rebuild: cd {short(venv.parent)} && python3 -m venv {venv.name} && "
            f"{venv.name}/bin/pip install -r {fname}\n" + "\n".join(pins) + "\n")
    targets = [venv.parent / fname,
               DATA_DIR / "backups" / (str(venv).strip("/").replace("/", "__") + ".txt")]
    for t in targets:
        t.parent.mkdir(parents=True, exist_ok=True)
        t.write_text(text)
    return targets[0]


def clean(items, say=print):
    """Clean the given items. Returns a report: list of (item, ok, message)."""
    total0, used0, free0 = disk_free()
    report = []
    root_cmds = []
    log(f"--- cleaning {len(items)} items")

    for it in items:
        try:
            open_apps = running(set(it.close_apps))
            if open_apps:
                raise RuntimeError(f"close {', '.join(open_apps)} first")
            if it.blocked:
                raise RuntimeError(it.blocked)
            for p in it.delete:
                if (why := refuse_delete(p)):
                    raise RuntimeError(f"won't delete {short(p)}: {why}")
            if it.venv_backup:
                from .rules import venv_extras
                whole = Path(it.venv_backup) in map(Path, it.delete)
                if whole and (extras := venv_extras(it.venv_backup)):
                    raise RuntimeError(f"folder also holds your own files ({', '.join(extras[:4])})")
                if (users := procs_using(it.venv_backup)):
                    raise RuntimeError("in use by " + ", ".join(users[:3]))
                saved = save_venv_packages(it.venv_backup)
                say(f"  saved package list: {short(saved)}")
                log(f"backup {it.venv_backup} -> {saved}")
            for argv in it.commands:
                say(f"  $ {shlex.join(argv)}")
                code, out = run(argv)
                log(f"run {shlex.join(argv)} -> {code}")
                if code != 0:
                    raise RuntimeError(f"{argv[0]} failed: {out[-300:]}")
            for p in it.delete:
                say(f"  deleting {short(p)}")
                if Path(p).is_dir():
                    shutil.rmtree(p)
                else:
                    os.unlink(p)
                log(f"deleted {p}")
            for p in it.trash:
                say(f"  moving to Trash: {short(p)}")
                code, out = run(["gio", "trash", "--", str(p)])
                if code != 0:
                    raise RuntimeError(f"couldn't move to Trash: {out[-300:]}")
                log(f"trashed {p}")
            for argv in it.root_commands:
                if not root_command_ok(argv):
                    raise RuntimeError(f"refusing root command: {shlex.join(argv)}")
            root_cmds += [(it, argv) for argv in it.root_commands]
            if not it.root_commands:
                report.append((it, True, "done"))
        except Exception as e:  # one failure never stops the rest
            say(f"  ✗ {it.title}: {e}")
            log(f"FAILED {it.id}: {e}")
            report.append((it, False, str(e)))

    if root_cmds:
        if not have("pkexec"):
            report += [(it, False, "pkexec not installed") for it, _ in root_cmds]
        else:
            script = " && ".join(shlex.join(a) for _, a in root_cmds)
            say("  asking for your password (system cleanup)…")
            say(f"  # as root: {script}")
            code, out = run(["pkexec", "/bin/sh", "-c", script], timeout=1800)
            log(f"root {script} -> {code}")
            ok = code == 0
            msg = "done" if ok else ("cancelled" if code in (126, 127) else f"failed: {out[-300:]}")
            done = set()
            for it, _ in root_cmds:
                if it.id not in done:
                    done.add(it.id)
                    report.append((it, ok, msg))

    freed = disk_free()[2] - free0
    log(f"--- freed {freed} bytes")
    return report, freed


# --- Protection: pacman hook that keeps the package cache small -------------
HOOK_SRC = Path(__file__).resolve().parent.parent / "system/storctl-paccache.hook"
HOOK_DST = Path("/etc/pacman.d/hooks/storctl-paccache.hook")


def hook_state():
    """'on', 'off', or 'outdated' (installed but differs from ours)."""
    if not HOOK_DST.exists():
        return "off"
    try:
        return "on" if HOOK_DST.read_text() == HOOK_SRC.read_text() else "outdated"
    except OSError:
        return "on"


def set_hook(on):
    """Install or remove the hook as root (one password prompt). Returns (ok, message)."""
    if on and not have("paccache"):
        return False, "paccache is missing: install pacman-contrib first (sudo pacman -S pacman-contrib)."
    argv = ["install", "-Dm644", str(HOOK_SRC), str(HOOK_DST)] if on else ["rm", "-f", str(HOOK_DST)]
    code, out = run(["pkexec", *argv], timeout=300)
    log(f"root {shlex.join(argv)} -> {code}")
    if code == 0:
        return True, "on" if on else "off"
    return False, "Cancelled." if code in (126, 127) else f"Failed: {out[-300:]}"
