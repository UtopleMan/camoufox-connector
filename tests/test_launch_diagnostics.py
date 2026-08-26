"""A failed browser launch must surface the child's real stderr.

Regression guard for the swallowed-diagnostics bug: the endpoint-wait loop drains
the child's stdout/stderr line by line hunting for ``ws://`` and, with debug off,
discarded every non-matching line. The launcher then raises
``RuntimeError("Server process terminated unexpectedly")``, so the only text left
for the post-mortem read was that wrapper traceback -- the real cause (e.g. a proxy
``ECONNREFUSED``) was already read and thrown away. The fix must retain the drained
output and expose it when the launch fails.
"""

from __future__ import annotations

from conftest import make_pool
from camoufox_connector.pool import BrowserInstance


class _Stream:
    """Minimal asyncio.StreamReader stand-in: queued lines, then EOF."""

    def __init__(self, chunks: list[bytes], on_eof=None):
        self._chunks = list(chunks)
        self._on_eof = on_eof

    async def readline(self) -> bytes:
        if self._chunks:
            return self._chunks.pop(0)
        if self._on_eof is not None:
            self._on_eof()
        return b""

    async def read(self, n: int = -1) -> bytes:
        rest = b"".join(self._chunks)
        self._chunks.clear()
        return rest


class _DyingProc:
    """Emits real error lines on stderr, then reports a non-zero exit."""

    def __init__(self, stderr_lines: list[bytes]):
        self._alive = True
        self.stdout = _Stream([])
        self.stderr = _Stream(stderr_lines, on_eof=self._die)

    def _die(self) -> None:
        self._alive = False

    @property
    def returncode(self):
        return None if self._alive else 1


async def test_failed_launch_surfaces_real_child_stderr():
    pool = make_pool(n=1)
    inst = BrowserInstance(index=0, port=9222)
    inst.process = _DyingProc(
        [
            b"Error: connect ECONNREFUSED 10.0.0.9:44445\n",
            b"    at TCPConnectWrap.afterConnect\n",
        ]
    )

    endpoint = await pool._wait_for_endpoint(inst, timeout=2.0)

    assert endpoint is None
    assert inst.last_error_output is not None
    assert "ECONNREFUSED" in inst.last_error_output
