"""Fixed-port relaunch race guards (spike-patch #5).

Because spike-patch #2 pins the ws server to a fixed port (9222), a relaunch that
starts a new browser before the previous one has released the port fails with
``listen EADDRINUSE``. Two guards prevent that: restarts of a given instance are
serialized (the watchdog and the external /restart path can't double-start), and a
restart waits for the port to be free before starting the new browser.
"""

from __future__ import annotations

import asyncio
import socket

from conftest import make_pool


async def test_restart_instance_serialized_no_double_start():
    pool = make_pool(n=1)

    entered = 0
    concurrent = 0
    max_concurrent = 0
    gate = asyncio.Event()

    async def gated_start(instance):
        nonlocal entered, concurrent, max_concurrent
        entered += 1
        concurrent += 1
        max_concurrent = max(max_concurrent, concurrent)
        await gate.wait()
        instance.is_healthy = True
        instance.ws_endpoint = f"ws://127.0.0.1:{instance.port}/x"
        concurrent -= 1

    async def instant_free(*args, **kwargs):
        return True

    pool._start_instance = gated_start
    pool._wait_port_free = instant_free

    first = asyncio.create_task(pool.restart_instance(0))
    await asyncio.sleep(0.05)  # let the first restart enter _start and hold the gate

    # Must bail immediately: a restart is already in flight. Without the guard this
    # call would block in _start on the gate, so bound it to fail fast on red.
    second = await asyncio.wait_for(pool.restart_instance(0), timeout=1.0)

    gate.set()
    await first

    assert second is False
    assert entered == 1
    assert max_concurrent == 1


async def test_wait_port_free_detects_busy_then_free():
    pool = make_pool(n=1)

    holder = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    holder.bind(("127.0.0.1", 0))
    port = holder.getsockname()[1]
    holder.listen(1)

    busy = await pool._wait_port_free(port, timeout=0.5, host="127.0.0.1")
    assert busy is False

    holder.close()

    freed = await pool._wait_port_free(port, timeout=2.0, host="127.0.0.1")
    assert freed is True
