# UtopleMan spike patches

Fork of [`pim97/camoufox-connector`](https://github.com/pim97/camoufox-connector) `v1.1.0` with five fixes
found while spiking Camoufox against Akamai (MarketScreener US-listing crawl). Upstream v1.1.0 could not
launch a browser on macOS/OrbStack, nor with a proxy, without the first three; the fourth makes a failed
launch diagnosable instead of silent; the fifth stops the fixed port from cascading the pool under load.

All five live in `src/camoufox_connector/`:

1. **Missing Playwright driver arg (fatal).** `pool.py` `_generate_launcher_script` spawns camoufox's
   `launchServer.js` but never passes the Playwright driver package path, which newer `launchServer.js`
   reads from `argv[2]` → `Error loading the Playwright driver from undefined`, browser never starts.
   Fix: pass `str(Path(nodejs).parent / "package")` as the third `subprocess.Popen` argv element.

2. **Random ws port (macOS-fatal).** camoufox's `launchServer` otherwise binds a random localhost port, so
   a published `-p 9222:9222` cannot reach it (why upstream requires Linux `--network host` for pool mode).
   Fix: inject `config["port"] = <instance.port>` and `config["host"] = "0.0.0.0"` so the ws server binds
   the fixed, published port. Single mode works on macOS after this.

3. **Proxy passed as a string (fatal with any proxy).** `config.py` `to_camoufox_kwargs` set
   `kwargs["proxy"]` to the URL string, but camoufox's `launch_options` runs `Proxy(**proxy)` and needs a
   **dict** → `TypeError: argument after ** must be a mapping, not str`. Fix: parse the URL into
   `{server, username, password}` (url-decoding creds).

4. **Swallowed launch-failure diagnostics (blind spot, not fatal).** `pool.py` `_wait_for_endpoint`
   drains the child's stdout/stderr line by line hunting for the `ws://` endpoint and, with `debug` off,
   **discarded every non-matching line**. When the browser dies at launch the launcher raises
   `RuntimeError("Server process terminated unexpectedly")`, so the only text left for the post-mortem
   read was that wrapper traceback (`<string>:55`) — the real cause (proxy `ECONNREFUSED`, camoufox
   import/boot error) had already been read and thrown away. This is why the 2026-08-26 17:14 all-pods
   restart could only be traced to "browser exited 1", never to *why*. Fix: retain the drained output in
   a bounded `deque(maxlen=200)`, and on process-death **or** timeout expose it on
   `BrowserInstance.last_error_output` and log it (`_report_launch_failure`). Regression-guarded by
   `tests/test_launch_diagnostics.py`.

5. **Fixed-port relaunch race → `EADDRINUSE` pool cascade (found by patch #4).** Under crawl load the
   connector recycles browsers (proactive `/restart` every N crawls + reactive). On relaunch,
   `listen 0.0.0.0:9222` failed `EADDRINUSE` because the previous browser still held the port → 3 failed
   relaunches → `Watchdog gave up` → liveness 503 → pod restart → 503 storm (one real crawl:
   `persisted=63 failed=2619` of 2759). Two root causes, both from the patch #2 fixed port:
   (a) **orphaned port holder** — `_stop_instance` terminated only the *launcher* python, orphaning the
   Node `launchServer.js` child that actually holds `9222`; (b) **concurrent double-start** — the
   watchdog and the external `/restart` path both called `restart_instance`, racing two binds on the
   same port. Fix: launch the launcher with `start_new_session=True` and, on stop, kill the whole
   **process group** (`os.killpg` SIGTERM→SIGKILL) so the Node listener dies; wait for the port to be
   free (`_wait_port_free`) before the new browser binds; and serialize per-instance restarts (the
   `self._restarting` in-flight guard now lives in `restart_instance`, covering both callers).
   Regression-guarded by `tests/test_restart_race.py`. NB: this — not the Bright Data proxy — was the
   real cause of the earlier all-pods restarts; the proxy only appeared because patch #4 was not yet
   surfacing the true `EADDRINUSE` stderr.

Client-side (not in this repo): the connecting Playwright client version must match the container's
Playwright driver **exactly** (this image ships `1.60.0`).
