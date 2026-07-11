"""Minimal WLED JSON-API client (HTTP), with a reused keep-alive connection.

This is the whole point of the "Option A" approach: rather than streaming a
full pixel buffer every frame (bandwidth grows with LED count), we let the
board render its own built-in effects and only send tiny control messages
here — pick an effect/palette once, then nudge brightness/intensity/speed as
the audio changes. Bandwidth is O(1) in the number of LEDs.

WLED API reference: https://kno.wled.ge/interfaces/json-api/
  GET  /json           -> {"state":..., "info":..., "effects":[...], "palettes":[...]}
  POST /json/state     -> apply a partial state patch
"""

import http.client
import json
import threading


class WledError(RuntimeError):
    pass


class WledClient:
    """Talks to a single WLED device over HTTP.

    A single HTTPConnection is reused across requests (keep-alive) so that a
    ~20 Hz update stream doesn't pay TCP setup cost every tick. The connection
    is guarded by a lock and transparently re-established if the board drops
    it (common after idle periods).
    """

    def __init__(self, host, timeout=2.0):
        # host may be "192.168.0.194" or "wled-0bec08.local", optional :port
        self.host = host
        self.timeout = timeout
        self._lock = threading.Lock()
        self._conn = None

    # -- connection plumbing -------------------------------------------------

    def _close(self):
        if self._conn is not None:
            try:
                self._conn.close()
            finally:
                self._conn = None

    def _request(self, method, path, body=None):
        data = None
        headers = {"Accept": "application/json"}
        if body is not None:
            data = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"

        with self._lock:
            # One retry: a pooled keep-alive socket may have gone stale, which
            # surfaces as an exception only on the next use.
            last_err = None
            for attempt in (1, 2):
                try:
                    if self._conn is None:
                        self._conn = http.client.HTTPConnection(self.host, timeout=self.timeout)
                    self._conn.request(method, path, body=data, headers=headers)
                    resp = self._conn.getresponse()
                    payload = resp.read()
                    if resp.status >= 400:
                        raise WledError(f"{method} {path} -> HTTP {resp.status}")
                    return payload
                except (http.client.HTTPException, OSError) as e:
                    last_err = e
                    self._close()  # force reconnect on next attempt
            raise WledError(f"{method} {path} failed: {last_err}")

    # -- reads ---------------------------------------------------------------

    def get_full(self):
        """GET /json -> dict with state, info, effects, palettes."""
        return json.loads(self._request("GET", "/json"))

    def get_state(self):
        return json.loads(self._request("GET", "/json/state"))

    # -- writes --------------------------------------------------------------

    def set_state(self, patch, verbose=False):
        """POST a partial state patch to /json/state.

        `patch` is any subset of WLED's state object, e.g.
            {"on": true, "bri": 200, "seg": [{"fx": 66, "pal": 11}]}

        With verbose=False we add {"v": false} so the board replies with a
        short ack instead of serialising its whole state back on every tick —
        cheaper for a high-rate update loop.
        """
        body = dict(patch)
        body.setdefault("v", bool(verbose))
        payload = self._request("POST", "/json/state", body)
        return json.loads(payload) if verbose else None

    # convenience for the common single-segment case
    def set_segment(self, seg_id=0, **fields):
        """Patch fields on one segment, e.g. set_segment(0, fx=66, pal=11, sx=200)."""
        return self.set_state({"seg": [{"id": seg_id, **fields}]})


class Catalog:
    """Effect- and palette-name <-> index lookups, read once from the device.

    WLED addresses effects and palettes by their index in these lists (the
    `fx` and `pal` fields), so we need the board's actual lists to translate
    human-readable names into ids.
    """

    def __init__(self, effects, palettes):
        self.effects = list(effects)
        self.palettes = list(palettes)

    @classmethod
    def from_device(cls, client):
        full = client.get_full()
        return cls(full.get("effects", []), full.get("palettes", []))

    def _resolve(self, kind, items, value):
        if isinstance(value, int):
            if 0 <= value < len(items):
                return value
            raise WledError(f"{kind} index {value} out of range (0..{len(items) - 1})")
        # name: exact case-insensitive first, then unique prefix match
        low = value.strip().lower()
        exact = [i for i, name in enumerate(items) if name.lower() == low]
        if exact:
            return exact[0]
        partial = [i for i, name in enumerate(items) if name.lower().startswith(low)]
        if len(partial) == 1:
            return partial[0]
        if not partial:
            raise WledError(f"no {kind} matches {value!r}")
        names = ", ".join(items[i] for i in partial)
        raise WledError(f"{kind} {value!r} is ambiguous: {names}")

    def effect_id(self, value):
        return self._resolve("effect", self.effects, value)

    def palette_id(self, value):
        return self._resolve("palette", self.palettes, value)
