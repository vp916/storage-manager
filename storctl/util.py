"""Small helpers: sizes, commands, process checks, app data paths."""
import os
import re
import shutil
import stat
import subprocess
from pathlib import Path

HOME = Path.home()
CACHE = HOME / ".cache"
STATE_DIR = HOME / ".local/state/storctl"     # logs, history
DATA_DIR = HOME / ".local/share/storctl"      # backups

UNITS = {"B": 1, "K": 1024, "KB": 1024, "KIB": 1024, "M": 1024**2, "MB": 1024**2,
         "MIB": 1024**2, "G": 1024**3, "GB": 1024**3, "GIB": 1024**3,
         "T": 1024**4, "TB": 1024**4, "TIB": 1024**4}


def human(n):
    n = float(n)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(n) < 1024 or unit == "TB":
            return f"{n:.0f} {unit}" if unit in ("B", "KB") else f"{n:.1f} {unit}"
        n /= 1024


def parse_size(num, unit):
    return int(float(num) * UNITS.get(unit.upper(), 1))


def tree_usage(path):
    """Return (disk bytes, bytes really freed if this path is deleted).

    Does not follow symlinks and stays on one filesystem. Hardlinked files
    count as freed only if every link to them is inside this tree (uv venvs
    share files with ~/.cache/uv this way).
    """
    try:
        st = os.lstat(path)
    except OSError:
        return 0, 0
    blocks = st.st_blocks * 512
    if not stat.S_ISDIR(st.st_mode):
        return blocks, blocks if st.st_nlink <= 1 else 0
    dev = st.st_dev
    total = free = blocks
    shared = {}  # inode -> [bytes, nlink, links seen here]
    stack = [os.fspath(path)]
    while stack:
        try:
            it = os.scandir(stack.pop())
        except OSError:
            continue
        with it:
            for e in it:
                try:
                    s = e.stat(follow_symlinks=False)
                except OSError:
                    continue
                if s.st_dev != dev:
                    continue
                b = s.st_blocks * 512
                if stat.S_ISDIR(s.st_mode):
                    stack.append(e.path)
                    total += b
                    free += b
                elif s.st_nlink > 1:
                    rec = shared.get(s.st_ino)
                    if rec is None:
                        shared[s.st_ino] = [b, s.st_nlink, 1]
                        total += b
                    else:
                        rec[2] += 1
                else:
                    total += b
                    free += b
    free += sum(b for b, n, seen in shared.values() if seen >= n)
    return total, free


def run(argv, timeout=600):
    """Run a command, never raising. Returns (returncode, combined output)."""
    env = dict(os.environ, LC_ALL="C")
    try:
        p = subprocess.run(argv, capture_output=True, text=True, timeout=timeout, env=env)
        return p.returncode, (p.stdout + p.stderr).strip()
    except FileNotFoundError:
        return 127, f"{argv[0]}: not installed"
    except subprocess.TimeoutExpired:
        return 124, f"timed out after {timeout}s"


def have(cmd):
    return shutil.which(cmd) is not None


def running(names):
    """Which of these process names are running right now."""
    found = set()
    for pid in os.listdir("/proc"):
        if not pid.isdigit():
            continue
        try:
            with open(f"/proc/{pid}/comm") as f:
                comm = f.read().strip()
        except OSError:
            continue
        if comm in names:
            found.add(comm)
    return sorted(found)


def procs_using(path):
    """Processes that have a file under `path` loaded (from /proc/*/maps)."""
    prefix = os.fspath(path).rstrip("/") + "/"
    users = []
    for pid in os.listdir("/proc"):
        if not pid.isdigit():
            continue
        try:
            with open(f"/proc/{pid}/maps") as f:
                if prefix not in f.read():
                    continue
            with open(f"/proc/{pid}/comm") as f:
                users.append(f"{f.read().strip()} (pid {pid})")
        except OSError:
            continue
    return users


def disk_free(path="/"):
    u = shutil.disk_usage(path)
    return u.total, u.used, u.free


def short(path):
    p = os.fspath(path)
    h = os.fspath(HOME)
    return "~" + p[len(h):] if p == h or p.startswith(h + "/") else p


def first_match(pattern, text):
    m = re.search(pattern, text)
    return m.groups() if m else None


def nice(path):
    """Short display name: drops the usual project roots, keeps the distinctive end."""
    p = short(path)
    for root in ("~/Desktop/PROJECTS/", "~/Desktop/", "~/Projects/", "~/Documents/"):
        if p.startswith(root):
            return p[len(root):]
    return p
