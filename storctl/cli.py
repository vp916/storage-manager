"""storctl scan | storctl clean ID... [--yes] | storctl gui"""
import argparse
import sys

from . import clean, history, rules
from .items import TIERS
from .util import disk_free, human

NAMES = {"safe": "SAFE CACHES", "rebuild": "REBUILDABLE", "personal": "YOUR FILES"}


def cmd_scan(args):
    items = rules.scan(progress=lambda m: print(m, file=sys.stderr))
    history.record(items)
    total, used, free = disk_free()
    print(f"\n/  {human(used)} used of {human(total)}, {human(free)} free\n")
    for tier in TIERS:
        sel = sorted((i for i in items if i.tier == tier), key=lambda i: -i.frees)
        if args.tier and tier != args.tier or not sel:
            continue
        print(f"== {NAMES[tier]}  (frees up to {human(sum(i.frees for i in sel))})")
        for i in sel:
            flag = "!" if i.blocked else ("*" if i.default_on else " ")
            print(f" {flag} {human(i.frees):>9}  {i.title[:60]:<60}  {i.id}")
        print()
    print("* = selected by default in the app   ! = blocked right now (e.g. browser open)")


def cmd_clean(args):
    items = {i.id: i for i in rules.scan(progress=lambda m: None)}
    chosen = []
    for id_ in args.ids:
        if id_ not in items:
            sys.exit(f"unknown id: {id_}  (run `storctl scan` to list ids)")
        chosen.append(items[id_])
    print("Plan:")
    for it in chosen:
        print(f"  {it.title}  ({human(it.frees)})")
        for step in it.plan():
            print(f"      {step}")
    if not args.yes:
        print("\nNothing done. Add --yes to run it.")
        return
    report, freed = clean.clean(chosen)
    for it, ok, msg in report:
        print(f"  {'✓' if ok else '✗'} {it.title}: {msg}")
    print(f"Freed {human(max(freed, 0))}.")


def main():
    ap = argparse.ArgumentParser(prog="storctl", description="See what's filling your disk and clean it safely.")
    sub = ap.add_subparsers(dest="cmd")
    s = sub.add_parser("scan", help="list everything cleanable")
    s.add_argument("--tier", choices=TIERS)
    c = sub.add_parser("clean", help="clean items by id (shows the plan unless --yes)")
    c.add_argument("ids", nargs="+")
    c.add_argument("--yes", action="store_true")
    sub.add_parser("gui", help="open the app (default)")
    args = ap.parse_args()
    if args.cmd == "scan":
        cmd_scan(args)
    elif args.cmd == "clean":
        cmd_clean(args)
    else:
        from .gui import main as gui_main
        gui_main()
