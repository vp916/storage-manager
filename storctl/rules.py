"""Find everything cleanable and how much it would free.

Every item says how it gets cleaned. Rules of the house:
- Anything outside $HOME is only touched through its own tool
  (paccache, journalctl, pacman), never by deleting files directly.
- Caches use their tool's own clean command when there is one.
- Your own files are only ever moved to the Trash.
"""
import json
import re
import os
import stat
import time
from pathlib import Path

from .items import Item
from .util import CACHE, HOME, first_match, have, human, nice, parse_size, run, running, short, tree_usage

MB = 1024**2
BIG_FILE = 500 * MB        # "Your files" lists files at least this big
OTHER_CACHE_MIN = 100 * MB  # unknown ~/.cache folders listed from this size
JOURNAL_KEEP = "500M"

# Known ~/.cache folders: (folder, title, why, apps that must be closed, clean command)
KNOWN_CACHES = [
    ("uv", "uv package cache", "Python packages uv downloaded. Existing venvs keep working; "
     "uv downloads again when a project needs them.", (), ["uv", "cache", "clean"]),
    ("pip", "pip download cache", "Python packages pip downloaded. Re-downloaded when needed.", (), None),
    ("yarn", "Yarn cache", "JavaScript packages Yarn downloaded.", (), None),
    ("go-build", "Go build cache", "Compiled Go objects. Rebuilt on the next build.", (), None),
    ("paru", "paru build files", "AUR packages paru downloaded and built. Already installed.", (), None),
    ("yay", "yay build files", "AUR packages yay downloaded and built. Already installed.", (), None),
    ("thumbnails", "Thumbnails", "Image previews. Your file manager recreates them.", (), None),
    ("google-chrome", "Google Chrome cache", "Cached web pages and images. Logins are not here.", ("chrome",), None),
    ("google-chrome-headless", "Headless Chrome cache", "Cache of automated Chrome runs.", ("chrome", "chrome-headless-shell"), None),
    ("BraveSoftware", "Brave cache", "Cached web pages and images. Logins are not here.", ("brave",), None),
    ("microsoft-edge", "Edge cache", "Cached web pages and images. Logins are not here.", ("msedge",), None),
    ("chromium", "Chromium cache", "Cached web pages and images. Logins are not here.", ("chromium",), None),
    ("mozilla", "Firefox cache", "Cached web pages and images. Logins are not here.", ("firefox",), None),
    ("vscode-cpptools", "VS Code C/C++ index", "IntelliSense database. Rebuilt when you open C/C++ code.", ("code",), None),
    ("kioexec", "KDE temporary copies", "Copies of remote files you opened. Safe once those apps are closed.", (), None),
]
# Handled elsewhere: not reported again under "Other app caches".
CLAIMED = {k[0] for k in KNOWN_CACHES} | {"huggingface", "ms-playwright", "puppeteer"}


def _cache_item(folder, title, why, close_apps, command, tier="safe", group="App & developer caches"):
    path = CACHE / folder
    if not path.is_dir():
        return None
    size, frees = tree_usage(path)
    if size < MB:
        return None
    item = Item(id=f"cache:{folder}", title=title, tier=tier, group=group, size=size, frees=frees,
                why=why, path=path, close_apps=close_apps, default_on=(tier == "safe"))
    if command and have(command[0]):
        item.commands = [command]
    else:
        item.delete = [path]
    open_apps = running(set(close_apps))
    if open_apps:
        item.blocked = f"Close {', '.join(open_apps)} first."
    return item


def safe_items():
    items = [_cache_item(*k) for k in KNOWN_CACHES]

    npm = HOME / ".npm/_cacache"
    if npm.is_dir():
        size, frees = tree_usage(npm)
        items.append(Item(id="cache:npm", title="npm cache", tier="safe", group="App & developer caches",
                          size=size, frees=frees, path=npm, default_on=True,
                          why="JavaScript packages npm downloaded. Re-downloaded on the next npm install.",
                          commands=[["npm", "cache", "clean", "--force"]] if have("npm") else [],
                          delete=[] if have("npm") else [npm]))
    for path, title, why in [
        (HOME / ".npm/_npx", "npx tools", "Command-line tools npx downloaded. Fetched again when you run them."),
        (HOME / ".gradle/caches", "Gradle cache", "Java/Android dependencies. Re-downloaded on the next build."),
        (HOME / ".cargo/registry/cache", "Cargo download cache", "Rust crate archives. Re-downloaded when needed."),
    ]:
        if path.is_dir():
            size, frees = tree_usage(path)
            items.append(Item(id=f"cache:{short(path)}", title=title, tier="safe", group="App & developer caches",
                              size=size, frees=frees, path=path, why=why, delete=[path], default_on=True))

    trash = HOME / ".local/share/Trash"
    if trash.is_dir():
        size, frees = tree_usage(trash)
        if size > MB:
            items.append(Item(id="trash", title="Trash", tier="safe", group="Trash", size=size, frees=frees,
                              path=trash / "files", commands=[["gio", "trash", "--empty"]],
                              why="Files you already deleted. Emptying removes them for good, so check it first. "
                                  "Not selected by default."))

    items += system_items()
    return [i for i in items if i and i.size >= MB]


def system_items():
    """pacman cache and system logs: root-owned, cleaned only through their own tools."""
    items = []
    if have("paccache"):
        saved = 0
        lines = []
        for flags, what in (("-dk2", "old versions (keeps newest 2 of each)"),
                            ("-duk0", "packages you uninstalled")):
            code, out = run(["paccache", flags])
            m = first_match(r"disk space saved: ([\d.]+) (\w+)", out)
            if m:
                saved += parse_size(*m)
                lines.append(f"{what}: {human(parse_size(*m))}")
        if saved:
            items.append(Item(id="pacman-cache", title="pacman package cache", tier="safe", group="System",
                              size=saved, frees=saved, path=Path("/var/cache/pacman/pkg"), default_on=True,
                              root_commands=[["paccache", "-rk2"], ["paccache", "-ruk0"]],
                              why="Installer files of packages, kept after updates. Keeps the newest 2 "
                                  "versions so you can still downgrade. " + "; ".join(lines) + "."))
    code, out = run(["journalctl", "--disk-usage"])
    m = first_match(r"take up ([\d.]+)([KMGT]?)", out)
    if m:
        used = parse_size(m[0], m[1] or "B")
        extra = used - parse_size(JOURNAL_KEEP[:-1], JOURNAL_KEEP[-1])
        if extra > MB:
            items.append(Item(id="journal", title="System logs (journal)", tier="safe", group="System",
                              size=extra, frees=extra, default_on=True,
                              root_commands=[["journalctl", f"--vacuum-size={JOURNAL_KEEP}"]],
                              why=f"Old system logs. Keeps the newest {JOURNAL_KEEP}."))
    return items


def rebuild_items(found):
    items = []

    hub = CACHE / "huggingface/hub"
    if hub.is_dir():
        for d in sorted(hub.iterdir()):
            if not d.is_dir() or "--" not in d.name:
                continue
            kind, _, name = d.name.partition("--")
            size, frees = tree_usage(d)
            items.append(Item(id=f"hf:{d.name}", title=name.replace("--", "/"), tier="rebuild",
                              group="AI models (Hugging Face)", size=size, frees=frees, path=d,
                              info=kind[:-1], delete=[d],
                              why="Downloaded model weights. Your code downloads them again the next time it loads them."))
    for sub in ("datasets", "xet"):
        d = CACHE / "huggingface" / sub
        if d.is_dir():
            size, frees = tree_usage(d)
            items.append(Item(id=f"hf:{sub}", title=f"Hugging Face {sub} cache", tier="rebuild",
                              group="AI models (Hugging Face)", size=size, frees=frees, path=d, delete=[d],
                              why="Downloaded data. Fetched again when needed."))

    items += ollama_items()

    for folder, title, again in (("ms-playwright", "Playwright browsers", "playwright install"),
                                 ("puppeteer", "Puppeteer browsers", "npx puppeteer browsers install")):
        it = _cache_item(folder, title, f"Browsers downloaded for test automation. Get them back with `{again}`.",
                         (), None, tier="rebuild", group="Downloaded tools")
        if it:
            items.append(it)

    if CACHE.is_dir():
        for d in sorted(CACHE.iterdir()):
            if d.name in CLAIMED or not d.is_dir() or d.is_symlink():
                continue
            size, frees = tree_usage(d)
            if size >= OTHER_CACHE_MIN:
                items.append(Item(id=f"cache:{d.name}", title=d.name, tier="rebuild", group="Other app caches",
                                  size=size, frees=frees, path=d, delete=[d],
                                  why="Cache folder of some app. Apps rebuild their caches, but close the app "
                                      "first. Not a known folder: check what it is before deleting."))

    for v in found["venvs"]:
        items.append(venv_item(v))
    for nm in found["node_modules"]:
        items.append(node_modules_item(nm))
    items += orphan_items()
    return [i for i in items if i.size >= MB]


def ollama_items():
    root = HOME / ".ollama/models/manifests"
    items = []
    if not root.is_dir():
        return items
    for f in root.rglob("*"):
        if not f.is_file():
            continue
        try:
            m = json.loads(f.read_text())
            size = sum(l.get("size", 0) for l in m.get("layers", [])) + m.get("config", {}).get("size", 0)
        except (OSError, ValueError):
            continue
        host, ns, name, tag = (f.relative_to(root).parts + ("", "", "", ""))[:4]
        model = f"{name}:{tag}" if (host, ns) == ("registry.ollama.ai", "library") else f"{host}/{ns}/{name}:{tag}"
        item = Item(id=f"ollama:{model}", title=model, tier="rebuild", group="AI models (Ollama)",
                    size=size, frees=size, path=HOME / ".ollama/models", commands=[["ollama", "rm", model]],
                    why=f"Local Ollama model. Get it back with `ollama pull {model}`. "
                        "Needs the Ollama service running to remove.")
        if not have("ollama"):
            item.blocked = "ollama is not installed."
        items.append(item)
    return items


def _last_touched(project, skip):
    """Newest change among the project's top-level entries (not its venv)."""
    newest = 0
    for p in [project / ".git/index", project / ".git/HEAD"] + list(project.iterdir()):
        if p == skip or p.name in ("node_modules", "__pycache__"):
            continue
        try:
            newest = max(newest, p.stat().st_mtime)
        except OSError:
            pass
    return newest


def _age(ts):
    if not ts:
        return "unknown"
    days = int((time.time() - ts) // 86400)
    return "today" if days == 0 else f"{days} days ago"


# What a plain venv folder contains. Anything else means your own files live in it.
VENV_LAYOUT = {"bin", "include", "lib", "lib64", "share", "etc", "pyvenv.cfg", ".gitignore",
               "CACHEDIR.TAG", ".lock", "Lib", "Scripts", "Include"}


def venv_extras(v):
    try:
        return sorted(n for n in os.listdir(v) if n not in VENV_LAYOUT)
    except OSError:
        return []


def venv_item(v):
    project = v.parent
    size, frees = tree_usage(v)
    touched = _last_touched(project, v)
    cfg = {}
    try:
        for line in (v / "pyvenv.cfg").read_text().splitlines():
            k, _, val = line.partition("=")
            cfg[k.strip()] = val.strip()
    except OSError:
        pass
    made_by = "uv" if "uv" in cfg else "pip/venv"
    loose = project in (HOME, HOME / "Desktop", HOME / "Documents", HOME / "Downloads")  # not a real project folder
    candidates = list(v.glob("requirements*.txt")) if loose else \
        list(project.glob("requirements*.txt")) + list(project.glob("*/requirements*.txt"))
    reqs = sorted(short(p) for p in candidates if not p.name.endswith("requirements-freeze.txt"))
    if not loose and ((project / "uv.lock").exists() or (project / "pyproject.toml").exists()):
        rebuild = f"`cd {short(project)} && uv sync`"
    elif reqs:
        rebuild = "`pip install -r` " + ", ".join(reqs)
    else:
        rebuild = "the saved requirements-freeze file"
    shared = f" {human(size - frees)} of it is shared with other venvs or the uv cache, so it frees less." \
        if size - frees > 100 * MB else ""
    extras = venv_extras(v)
    keep_only_notes = extras and all(
        (v / n).is_file() and not (v / n).is_symlink() and (v / n).stat().st_size < MB
        and (n.startswith(("requirements", "README", "readme")) or n.endswith((".txt", ".md")))
        for n in extras)
    if keep_only_notes:  # e.g. a requirements.txt kept inside the venv: delete only the venv parts
        delete = [v / n for n in sorted(os.listdir(v)) if n in VENV_LAYOUT]
        blocked = ""
        kept = f" Keeps your {', '.join(extras)} in place."
    else:
        delete = [v]
        blocked = (f"This folder also holds your own files ({', '.join(extras[:4])}). "
                   "Not deleting it; remove its bin/lib folders by hand if you want.") if extras else ""
        kept = ""
    return Item(id=f"venv:{v}", title=nice(v), tier="rebuild", group="Python venvs",
                size=size, frees=frees, path=v, delete=delete, venv_backup=v, blocked=blocked,
                info=f"project changed {_age(touched)}",
                why=f"Installed Python packages for {short(project)} (Python {cfg.get('version', cfg.get('version_info', '?'))}, "
                    f"made by {made_by}). Your code is not in here. Before deleting, the exact package list "
                    f"is saved next to the project. Rebuild with {rebuild}.{kept}{shared}")


def node_modules_item(nm):
    project = nm.parent
    size, frees = tree_usage(nm)
    tool = "pnpm install" if (project / "pnpm-lock.yaml").exists() else \
        "yarn" if (project / "yarn.lock").exists() else "npm install"
    return Item(id=f"node:{nm}", title=nice(nm), tier="rebuild", group="node_modules folders",
                size=size, frees=frees, path=nm, delete=[nm],
                info=f"project changed {_age(_last_touched(project, nm))}",
                why=f"Installed JavaScript packages for {short(project)}. Rebuild with `{tool}` in that folder.")


def orphan_items():
    code, out = run(["pacman", "-Qdtq"])
    pkgs = out.split() if code == 0 else []
    if not pkgs:
        return []
    code, info = run(["pacman", "-Qi", *pkgs])
    sizes = [parse_size(*m) for m in re.findall(r"Installed Size\s*:\s*([\d.]+) (\w+)", info)]
    total = sum(sizes)
    return [Item(id="orphans", title=f"{len(pkgs)} orphan packages", tier="rebuild", group="System",
                 size=total, frees=total, root_commands=[["pacman", "-Rns", "--noconfirm", *pkgs]],
                 why="Packages installed only as a dependency of something you've since removed: "
                     + ", ".join(pkgs) + ". Check the names: if you use one directly, keep it "
                     "(`sudo pacman -D --asexplicit <name>` stops it showing up here).")]


def walk_home(progress=None):
    """One pass over your visible folders in $HOME (same disk only).

    Finds venvs and node_modules (not entered) and big files. Hidden folders
    are skipped, except hidden venvs like `.venv`.
    """
    found = {"venvs": [], "node_modules": [], "big_files": []}
    dev = os.stat(HOME).st_dev
    stack = [os.fspath(HOME)]
    n = 0
    while stack:
        d = stack.pop()
        try:
            entries = list(os.scandir(d))
        except OSError:
            continue
        if d != os.fspath(HOME) and any(e.name == "pyvenv.cfg" for e in entries):
            found["venvs"].append(Path(d))
            continue
        n += 1
        if progress and n % 2000 == 0:
            progress(f"Looking through your folders… {short(d)}")
        for e in entries:
            try:
                s = e.stat(follow_symlinks=False)
            except OSError:
                continue
            if s.st_dev != dev:
                continue
            if stat.S_ISDIR(s.st_mode):
                if e.name == "node_modules":
                    found["node_modules"].append(Path(e.path))
                elif e.name.startswith("."):
                    if os.path.exists(os.path.join(e.path, "pyvenv.cfg")):
                        found["venvs"].append(Path(e.path))
                else:
                    stack.append(e.path)
            elif stat.S_ISREG(s.st_mode) and s.st_blocks * 512 >= BIG_FILE:
                found["big_files"].append((Path(e.path), s.st_blocks * 512, s.st_mtime, s.st_nlink))
    return found


def personal_items(found):
    items = []
    downloads = HOME / "Downloads"
    if downloads.is_dir():
        for p in downloads.iterdir():
            size, frees = tree_usage(p)
            if size < 20 * MB:
                continue
            items.append(Item(id=f"file:{p}", title=p.name, tier="personal", group="Downloads",
                              size=size, frees=frees, path=p, trash=[p],
                              info=f"added {_age(p.lstat().st_mtime)}",
                              why="Something you downloaded. Goes to the Trash; space comes back when you empty it."))
    by_folder = {}
    for f in found["big_files"]:
        if downloads not in f[0].parents:
            by_folder.setdefault(f[0].parent, []).append(f)
    grouped = {d for d, files in by_folder.items() if len(files) >= 3}
    for folder, files in by_folder.items():
        if grouped & set(folder.parents):
            continue  # already covered by a grouped parent folder
        if len(files) >= 3:  # many big files in one place: show the folder once
            size, frees = tree_usage(folder)
            newest = max(f[2] for f in files)
            items.append(Item(id=f"file:{folder}", title=nice(folder) + "/", tier="personal",
                              group="Folders with many big files", size=size, frees=frees, path=folder,
                              trash=[folder], info=f"{len(files)} big files, changed {_age(newest)}",
                              why="A folder holding several large files (often datasets, model checkpoints or "
                                  "an app's work files). Open it to check. Goes to the Trash; space comes back "
                                  "when you empty it."))
            continue
        for p, size, mtime, nlink in files:
                items.append(Item(id=f"file:{p}", title=nice(p), tier="personal", group=f"Big files (over {human(BIG_FILE)})",
                              size=size, frees=size if nlink == 1 else 0, path=p, trash=[p],
                              info=f"changed {_age(mtime)}",
                              why="A large file of yours. Goes to the Trash; space comes back when you empty it."))
    return items


def scan(progress=print):
    progress("Checking caches…")
    items = safe_items()
    progress("Looking through your folders…")
    found = walk_home(progress)
    progress("Measuring environments and models…")
    items += rebuild_items(found)
    progress("Listing your big files…")
    items += personal_items(found)
    progress(f"Done. Found {len(items)} things.")
    return items
