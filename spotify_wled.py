"""Audio-reactive WLED control via the JSON API (the "Option A" approach).

The board renders one of its own built-in effects; this script only pushes
small control updates (brightness / speed / intensity) derived from the audio.
Bandwidth is constant regardless of LED count — the whole reason to prefer this
over per-pixel UDP streaming once you scale to thousands of LEDs.

    Spotify -> BlackHole -> RMS envelope -> JSON /json/state -> WLED renders

Run:
    python3 spotify_wled.py                 # drive the board
    python3 spotify_wled.py --dry-run       # print patches, don't POST (no device needed)
"""

import sys
import time

from wledapi import WledClient, Catalog, AudioLevel, Target, build_patch

# ----------------------------------------------------------------- config

WLED_HOST = "192.168.0.194"     # IP or mDNS name (e.g. "wled-0bec08.local")

EFFECT = "Fireworks"            # effect name (prefix ok) or integer index
PALETTE = "Fire"               # palette name (prefix ok) or integer index

SEND_HZ = 20                    # max control updates per second

# How the 0..1 audio level maps onto WLED fields. Add/remove Targets freely.
#   Target(field, lo, hi, gamma, min_delta, segment)
TARGETS = [
    Target("bri", lo=20, hi=255, gamma=1.6, min_delta=3, segment=False),
    # Uncomment to also react speed / intensity (per-segment fields):
    # Target("sx", lo=40, hi=255, gamma=1.0, min_delta=4, segment=True),
    # Target("ix", lo=60, hi=255, gamma=1.2, min_delta=4, segment=True),
]

# ------------------------------------------------------------------- main


def main(argv):
    dry_run = "--dry-run" in argv

    client = None if dry_run else WledClient(WLED_HOST)

    # Resolve effect/palette names to indices and set them once up front.
    if dry_run:
        print("[dry-run] skipping device catalog; not resolving/setting effect")
        fx = pal = None
    else:
        cat = Catalog.from_device(client)
        fx = cat.effect_id(EFFECT)
        pal = cat.palette_id(PALETTE)
        print(f"Effect  : {cat.effects[fx]} (#{fx})")
        print(f"Palette : {cat.palettes[pal]} (#{pal})")
        client.set_state({"on": True, "seg": [{"id": 0, "fx": fx, "pal": pal}]})

    audio = AudioLevel()
    idx = audio.start()
    print(f"Audio   : BlackHole (device #{idx})")
    print(f"Target  : {'DRY RUN' if dry_run else WLED_HOST} @ {SEND_HZ} Hz")

    period = 1.0 / SEND_HZ
    last_values = {}
    try:
        while True:
            level = audio.level
            patch, last_values = build_patch(level, TARGETS, last_values)
            if patch is not None:
                if dry_run:
                    print(f"level={level:0.2f}  ->  {patch}")
                else:
                    client.set_state(patch)
            time.sleep(period)
    except KeyboardInterrupt:
        print("\nStopping...")
        audio.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
