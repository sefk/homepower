"""Mac Studio collector — a Mac's own wall-adjacent power draw.

macmon (`brew install macmon`) reads the SMC's system power sensor
without sudo; its `sys_power` is the whole machine's DC draw, so the
power supply's conversion loss (a few watts) isn't in it. One sample per
minute, held for the minute like the Envoy's watts_now.

There are two Mac Studios and one collector class, read two ways:

- the host this process runs on (daphne) by running `macmon pipe` for a
  short averaged sample;
- another Mac on the LAN (studio) by fetching `/json` from the
  `macmon serve` daemon running there, which is its latest sample.

When a machine sleeps, is off the network, or this process is down there
are no polls and the gap reads as unknown — which is the truth.
"""

import asyncio
import json

import aiohttp
from django.utils import timezone

from core.models import Source

from .base import Collector, Reading

# macmon averages its power readings over this window (ms).
SAMPLE_MS = 2000
TIMEOUT_S = 15


class MacmonCollector(Collector):
    kind = Source.Kind.DEVICE
    poll_interval_s = 60
    native_resolution_s = 60

    def __init__(self, slug: str, name: str, *, macmon_path: str = "", url: str = ""):
        """Give `macmon_path` to sample this host, or `url` (a macmon
        serve `/json` endpoint) to read another one."""
        if bool(macmon_path) == bool(url):
            raise ValueError("MacmonCollector needs exactly one of macmon_path or url")
        super().__init__()
        self.slug = slug
        self.name = name
        self.macmon_path = macmon_path
        self.url = url

    async def poll(self) -> list[Reading]:
        ts = timezone.now().replace(microsecond=0)
        raw = await (self._fetch() if self.url else self._sample())
        return [
            Reading(
                metric="power_w",
                unit="W",
                ts=ts,
                duration_s=self.native_resolution_s,
                value=float(json.loads(raw)["sys_power"]),
            )
        ]

    async def _fetch(self) -> str:
        timeout = aiohttp.ClientTimeout(total=TIMEOUT_S)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.get(self.url) as resp:
                resp.raise_for_status()
                return await resp.text()

    async def _sample(self) -> str:
        proc = await asyncio.create_subprocess_exec(
            self.macmon_path, "pipe", "-s", "1", "-i", str(SAMPLE_MS),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            out, err = await asyncio.wait_for(proc.communicate(), TIMEOUT_S)
        except TimeoutError:
            proc.kill()
            await proc.wait()
            raise RuntimeError(f"macmon timed out after {TIMEOUT_S}s")
        if proc.returncode != 0:
            raise RuntimeError(f"macmon exited {proc.returncode}: {err.decode().strip()}")
        return out.decode()
