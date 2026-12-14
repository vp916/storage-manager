# Storage Manager

See what's filling your Linux disk and get the space back without breaking anything.
For Arch-based systems: CachyOS, EndeavourOS, Manjaro, Arch. Built on KDE Plasma, works on any desktop.

The usual advice is "clear the pacman cache", but on a developer machine the space
usually goes to things that pile up quietly: uv/pip/npm caches, Hugging Face models,
a full PyTorch + CUDA install in every Python venv, `node_modules`, browser caches and
old downloads. Storage Manager finds all of it, says what each thing is and how to get
it back, and cleans only what you tick.

## Install

### Option 1: as a package (recommended)

Installs it system-wide through pacman, with everything it needs (including PySide6).
Open a terminal and run:

```sh
sudo pacman -S --needed git base-devel
git clone https://github.com/vp916/storage-manager.git
cd storage-manager/packaging/arch
makepkg -si
```

`makepkg -si` builds the package, asks for your password, and installs it together
with its dependencies: `python`, `pyside6`, `pacman-contrib`, `polkit`.

Then open **Storage Manager** from your app menu, or run `storctl` in a terminal.

- **Update:** go back to `storage-manager/packaging/arch` and run `makepkg -si` again
  (it always pulls the latest version).
- **Uninstall:** `sudo pacman -R storage-manager-git`

### Option 2: just for your user, no package

1. Install the two things it needs:

   ```sh
   sudo pacman -S --needed pyside6 pacman-contrib
   ```

   Check that PySide6 works (it should print nothing):

   ```sh
   python3 -c "import PySide6"
   ```

2. Get it and install it:

   ```sh
   git clone https://github.com/vp916/storage-manager.git
   cd storage-manager
   ./install.sh
   ```

   This adds Storage Manager to your app menu and the `storctl` command to
   `~/.local/bin`. Keep the `storage-manager` folder: the app runs from it.

- **Update:** `git pull` inside the `storage-manager` folder.
- **Uninstall:** `./install.sh --remove`, then delete the folder.

### After installing: turn on Protection

Open the app, click **Protection** in the sidebar, and press **Turn on**. It adds a
small pacman hook so the package cache never grows big again: after every update,
pacman keeps the newest 2 versions of each package and drops cached copies of
removed ones. **Turn off** on the same page removes it.

## Using it

A bar across the top shows what your disk is made of. Everything cleanable is
sorted into three groups:

- **Safe caches**: rebuild themselves (pip, npm, browser caches, thumbnails, old
  pacman packages, logs over 500 MB). Ticked by default.
- **Rebuildable**: can come back but cost time: Python venvs, `node_modules`,
  AI models, orphan packages. Shows when each project last changed. Nothing ticked.
- **Your files**: big downloads and folders full of large files. Moved to the Trash,
  never deleted. Nothing ticked.

Click a row to see what it is, how to get it back, and every step cleaning it takes.
Tick what you want gone, press **Clean**, check the list, confirm.

## Safety

- Deletes only inside your home folder, and never `~/.config`, `~/Desktop` and the like as a whole.
- System cleanup only goes through the system's own tools (`paccache`,
  `journalctl --vacuum-size`, `pacman -Rns` for orphans), from a fixed allowlist,
  with one password prompt.
- Before deleting a Python venv, saves its exact package list as
  `requirements-freeze.txt` next to the project, so `pip install -r` brings it back.
- Refuses venv folders that also hold your code, and venvs a running program is using.
- Skips browser caches while the browser is open.
- Never deletes anything on its own. Every action is logged to `~/.local/state/storctl/actions.log`.

## Command line

```sh
storctl                  # open the app
storctl scan             # list everything, with ids
storctl clean ID...      # show what cleaning would do, without doing it
storctl clean ID... --yes
```

## Troubleshooting

**`ModuleNotFoundError: No module named 'PySide6'`**
Install it with pacman: `sudo pacman -S pyside6`. Don't use `pip install` inside a
venv: the app runs with the system Python (`/usr/bin/python3`), not your venv.

**The app doesn't show up in the menu**
Log out and back in, or run `kbuildsycoca6` (KDE). It can always be started with `storctl`.

**Protection says paccache is missing**
`sudo pacman -S pacman-contrib`

**A row is greyed out**
Hover it or click it: it says why, for example "Close chrome first".

## Project layout

| Path | What it is |
|---|---|
| `storctl/rules.py` | finds everything cleanable and measures it (hardlink-aware) |
| `storctl/clean.py` | carries out a clean; all the safety checks live here |
| `storctl/gui.py`, `theme.py` | the Qt app |
| `storctl/cli.py` | `storctl` command |
| `system/storctl-paccache.hook` | the pacman hook Protection installs |
| `packaging/arch/PKGBUILD` | the Arch package |
| `assets/` | icon and UI images |

## License

MIT
