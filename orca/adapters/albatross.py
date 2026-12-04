"""Albatross adapter: pulls identified emitters from an Albatross SDR node.

Albatross (github.com/BajanBob/Albatross) runs GPU signal identification and
publishes its emitter table at GET /api/emitters. This adapter polls that
table and turns it into Orca events:

  albatross.emitter.new        an emitter Orca has not seen from this node before
  albatross.emitter.identified its modulation was identified (or changed)
  albatross.emitter.lost       not heard for `lost_s` seconds

Config (site.yaml):
  albatross: {mode: http, url: "http://127.0.0.1:8074", every_s: 5, lost_s: 300}
  albatross: {mode: off}       # default
"""
from __future__ import annotations

import asyncio
import json
import time
import urllib.request

from ..oef import Event

UNIDENTIFIED = ("not yet identified", "Unknown")


class AlbatrossAdapter:
    def __init__(self, node: str, mode: str = "off", url: str = "http://127.0.0.1:8074",
                 every_s: float = 5.0, lost_s: float = 300.0):
        self.node, self.mode = node, mode
        self.url = url.rstrip("/")
        self.every_s, self.lost_s = every_s, lost_s
        self.health = "off" if mode == "off" else "starting"
        self.known: dict[int, dict] = {}       # key: frequency rounded to 1 kHz

    def _fetch(self) -> list[dict]:
        with urllib.request.urlopen(self.url + "/api/emitters", timeout=5) as r:
            return json.loads(r.read())

    def ingest(self, emitters: list[dict], emit, now: float | None = None):
        """Turn one Albatross emitter snapshot into events. Separate from I/O so it is testable."""
        now = time.time() if now is None else now
        seen = set()
        for e in emitters:
            key = round(e["freq_mhz"] * 1e3)
            seen.add(key)
            data = {"freq_mhz": e["freq_mhz"], "bw_khz": e.get("bw_khz"), "snr_db": e.get("snr_db"),
                    "mod": e.get("mod"), "conf": e.get("conf"), "band": e.get("band"),
                    "params": e.get("params", {}), "source_url": self.url}
            prev = self.known.get(key)
            if prev is None:
                sev = "medium" if e.get("band") == "outside listed allocations" else "info"
                emit(Event("albatross.sdr", "albatross.emitter.new", sev, self.node, data,
                           confidence=float(e.get("conf") or 0.5)))
                self.known[key] = {"mod": e.get("mod"), "last": now, "lost": False}
                continue
            prev["last"] = now
            if prev["lost"]:
                prev["lost"] = False
                emit(Event("albatross.sdr", "albatross.emitter.new", "info", self.node, data))
            if e.get("mod") not in UNIDENTIFIED and e.get("mod") != prev["mod"]:
                prev["mod"] = e.get("mod")
                emit(Event("albatross.sdr", "albatross.emitter.identified", "info", self.node, data,
                           confidence=float(e.get("conf") or 0.5)))
        for key, k in self.known.items():
            if key not in seen and not k["lost"] and now - k["last"] > self.lost_s:
                k["lost"] = True
                emit(Event("albatross.sdr", "albatross.emitter.lost", "info", self.node,
                           {"freq_mhz": key / 1e3, "mod": k["mod"], "silent_s": round(now - k["last"])}))

    async def run(self, emit):
        if self.mode == "off":
            return
        loop = asyncio.get_running_loop()
        while True:
            try:
                emitters = await loop.run_in_executor(None, self._fetch)
                self.ingest(emitters, emit)
                self.health = f"online ({len(emitters)} emitters)"
            except Exception as ex:
                self.health = f"offline: {ex.__class__.__name__}"
            await asyncio.sleep(self.every_s)
