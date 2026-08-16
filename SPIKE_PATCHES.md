# UtopleMan spike patches

Fork of [`pim97/camoufox-connector`](https://github.com/pim97/camoufox-connector) `v1.1.0` with three fixes
found while spiking Camoufox against Akamai (MarketScreener US-listing crawl). Upstream v1.1.0 could not
launch a browser on macOS/OrbStack, nor with a proxy, without these.

All three live in `src/camoufox_connector/`:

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

Client-side (not in this repo): the connecting Playwright client version must match the container's
Playwright driver **exactly** (this image ships `1.60.0`).
