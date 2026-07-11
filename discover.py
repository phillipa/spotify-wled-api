"""Print the effects and palettes a WLED device supports.

    python3 discover.py 192.168.0.194
    python3 discover.py 192.168.0.194 --grep fire

Use the printed names (or indices) as EFFECT / PALETTE in spotify_wled.py.
"""

import sys

from wledapi import WledClient, Catalog


def main(argv):
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    host = argv[0]
    grep = None
    if "--grep" in argv:
        grep = argv[argv.index("--grep") + 1].lower()

    cat = Catalog.from_device(WledClient(host))

    def dump(title, items):
        print(f"\n== {title} ({len(items)}) ==")
        for i, name in enumerate(items):
            if grep and grep not in name.lower():
                continue
            print(f"  {i:3d}  {name}")

    dump("Effects", cat.effects)
    dump("Palettes", cat.palettes)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
