"""Mac Studio collector: macmon's JSON becomes one power_w reading, from
the local binary or another Mac's `macmon serve`, and a macmon failure
becomes a failed poll rather than a bogus zero."""

import asyncio
import json
import stat

import pytest
from aiohttp import web

from collectors.macmon import MacmonCollector


def fake_macmon(tmp_path, body):
    script = tmp_path / "macmon"
    script.write_text(f"#!/bin/sh\n{body}\n")
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    return str(script)


def local(path):
    return MacmonCollector("daphne", "Daphne", macmon_path=path)


def poll_remote(handler):
    """Poll a one-shot fake `macmon serve` whose /json is `handler`."""

    async def run():
        app = web.Application()
        app.router.add_get("/json", handler)
        runner = web.AppRunner(app)
        await runner.setup()
        site = web.TCPSite(runner, "127.0.0.1", 0)
        await site.start()
        port = site._server.sockets[0].getsockname()[1]
        try:
            collector = MacmonCollector(
                "studio", "Studio", url=f"http://127.0.0.1:{port}/json"
            )
            return collector, await collector.poll()
        finally:
            await runner.cleanup()

    return asyncio.run(run())


def test_reads_sys_power(tmp_path):
    payload = json.dumps({"sys_power": 17.96, "cpu_power": 3.1})
    collector = local(fake_macmon(tmp_path, f"echo '{payload}'"))
    [reading] = asyncio.run(collector.poll())
    assert reading.metric == "power_w"
    assert reading.unit == "W"
    assert reading.value == pytest.approx(17.96)
    assert reading.duration_s == 60


def test_macmon_failure_raises(tmp_path):
    collector = local(fake_macmon(tmp_path, "echo boom >&2; exit 3"))
    with pytest.raises(RuntimeError, match="exited 3: boom"):
        asyncio.run(collector.poll())


def test_missing_sys_power_raises(tmp_path):
    collector = local(fake_macmon(tmp_path, "echo '{}'"))
    with pytest.raises(KeyError):
        asyncio.run(collector.poll())


def test_remote_reads_sys_power_under_its_own_slug():
    async def handler(request):
        return web.json_response({"sys_power": 8.67, "all_power": 4.6})

    collector, [reading] = poll_remote(handler)
    assert (collector.slug, collector.name) == ("studio", "Studio")
    assert reading.metric == "power_w"
    assert reading.value == pytest.approx(8.67)
    assert reading.duration_s == 60


def test_remote_error_status_raises():
    async def handler(request):
        return web.Response(status=503)

    with pytest.raises(Exception, match="503"):
        poll_remote(handler)


def test_remote_unreachable_raises():
    collector = MacmonCollector("studio", "Studio", url="http://127.0.0.1:1/json")
    with pytest.raises(Exception):
        asyncio.run(collector.poll())


def test_needs_exactly_one_transport():
    with pytest.raises(ValueError):
        MacmonCollector("studio", "Studio")
    with pytest.raises(ValueError):
        MacmonCollector("studio", "Studio", macmon_path="/x", url="http://x")
