#!/bin/sh
# Adds Storage Manager to the app menu, its icon, and `storctl` to ~/.local/bin.
# Undo with: ./install.sh --remove
here=$(cd "$(dirname "$0")" && pwd)
apps=~/.local/share/applications
icons=~/.local/share/icons/hicolor/scalable/apps
if [ "$1" = "--remove" ]; then
  rm -f "$apps/storage-manager.desktop" "$icons/storage-manager.svg" ~/.local/bin/storctl
  echo "Removed."; exit
fi
python3 -c 'import PySide6' 2>/dev/null || { echo "Needs PySide6: sudo pacman -S pyside6"; exit 1; }
mkdir -p "$apps" "$icons" ~/.local/bin
cp "$here/assets/storage-manager.svg" "$icons/storage-manager.svg"
sed "s#^Exec=.*#Exec=/usr/bin/python3 $here/storctl.py gui#" "$here/storage-manager.desktop" > "$apps/storage-manager.desktop"
ln -sf "$here/storctl.py" ~/.local/bin/storctl
command -v update-desktop-database >/dev/null && update-desktop-database "$apps" 2>/dev/null
command -v kbuildsycoca6 >/dev/null && kbuildsycoca6 >/dev/null 2>&1
echo "Installed: 'Storage Manager' in the app menu, 'storctl' in the terminal."
