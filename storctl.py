#!/usr/bin/python3
# Entry point. Uses the system Python on purpose (PySide6 comes from pacman).
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
from storctl.cli import main

main()
