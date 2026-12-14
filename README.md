# Storage Manager

See what's filling your Linux disk and get the space back without breaking anything.
Made for Arch-based systems (built on CachyOS + KDE Plasma).

The usual advice is "clear the pacman cache", but on a developer machine the space
usually goes to things that build up quietly: uv/pip/npm caches, Hugging Face models,
one PyTorch + CUDA stack per virtual environment, `node_modules`, browser caches and
old downloads. Storage Manager finds all of it, says what each thing is and how to get
it back, and cleans only what you tick.

## What it shows

A bar across the top shows what your disk is made of. Below it, everything is sorted
into three groups:

- **Safe caches**: rebuild themselves (pip, npm, browser caches, thumbnails, old
  pacman packages, logs over 500 MB). Ticked by default.
- **Rebuildable**: can come back but cost time: Python venvs, `node_modules`,
  AI models, orphan packages. Shows when each project last changed.
- **Your files**: big downloads and folders full of large files. Moved to the Trash,
  never deleted.

Every row says exactly what cleaning it will do before anything runs.

**Protection** installs a small pacman hook so the package cache stays small on its own:
after every update, pacman keeps the newest 2 versions of each package and drops cached
copies of removed ones.

## Safety

- Deletes only inside your home folder, never `~/.config`, `~/Desktop` and the like as a whole.
- System cleanup only goes through the system's own tools (`paccache`, `journalctl
  --vacuum-size`, `pacman -Rns` for orphans), from a fixed allowlist, with one password prompt.
- Before deleting a venv, saves its exact package list as `requirements-freeze.txt`
  next to the project, so `pip install -r` brings it back.
- Refuses venv folders that also hold your code, and venvs a running program is using.
- Skips browser caches while the browser is open.
- Never deletes anything on its own. Every action goes to `~/.local/state/storctl/actions.log`.

## Install

Needs Python 3 and PySide6 (`sudo pacman -S pyside6`). Optional: `pacman-contrib` for
the package-cache cleanup.

```sh
git clone git@github.com:vp916/storage-manager.git
cd storage-manager
./install.sh            # app menu entry, icon, and `storctl` command
./install.sh --remove   # undo
```

## Command line

```sh
storctl                 # open the app
storctl scan            # list everything, with ids
storctl clean ID...     # show what cleaning would do
storctl clean ID... --yes
```

## Layout

| Path | What it is |
|---|---|
| `storctl/rules.py` | finds everything cleanable and measures it (hardlink-aware) |
| `storctl/clean.py` | carries out a clean; all the safety checks live here |
| `storctl/gui.py`, `theme.py` | the Qt app |
| `storctl/cli.py` | `storctl` command |
| `system/storctl-paccache.hook` | the pacman hook Protection installs |
| `assets/` | icon and UI images |

## License

MIT
