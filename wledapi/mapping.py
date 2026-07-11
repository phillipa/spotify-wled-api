"""Map a 0..1 audio level onto WLED control parameters.

Each Target maps the level onto one WLED field over a [lo, hi] range with an
optional gamma curve. `bri` is global brightness; `sx`/`ix` are per-segment
speed/intensity. Mapping brightness to loudness is the safest, most obviously
"reactive" default; speed/intensity change the character of the effect and are
opt-in.

All WLED control values here are 0..255 integers.
"""


class Target:
    def __init__(self, field, lo, hi, gamma=1.0, min_delta=3, segment=False):
        self.field = field          # "bri", "sx", "ix", ...
        self.lo = lo
        self.hi = hi
        self.gamma = gamma
        self.min_delta = min_delta   # suppress sends smaller than this (throttle)
        self.segment = segment       # True -> goes inside seg[0]; False -> top level

    def value(self, level):
        curved = max(0.0, min(1.0, level)) ** self.gamma
        return int(round(self.lo + (self.hi - self.lo) * curved))


def build_patch(level, targets, last_values):
    """Return (patch, new_values) or (None, last_values) if nothing changed enough.

    `last_values` is a dict field->int of the last value we actually sent; a
    target is only included when it moves by at least its min_delta, so a
    steady signal produces no traffic at all.
    """
    top = {}
    seg = {}
    new_values = dict(last_values)
    changed = False

    for t in targets:
        v = t.value(level)
        prev = last_values.get(t.field)
        if prev is None or abs(v - prev) >= t.min_delta:
            (seg if t.segment else top)[t.field] = v
            new_values[t.field] = v
            changed = True

    if not changed:
        return None, last_values

    patch = dict(top)
    if seg:
        patch["seg"] = [{"id": 0, **seg}]
    return patch, new_values
