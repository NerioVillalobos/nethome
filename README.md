# NerHome

Privacy-first smart home platform, starting with Google Nest Mini discovery.
Designed for future ChatGPT GPT Actions / REST and Codex MCP adapters.

## Phase 1 — local, read-only discovery

NerHome uses [PyChromecast](https://github.com/home-assistant-libs/pychromecast)
to observe Cast metadata by mDNS or an explicitly configured private host.
There is no control session, playback, volume change, firmware modification,
remote API, MCP server or telemetry in this initial phase.

### Quick start (Windows PowerShell)

Use Python 3.11+ on a trusted computer connected to the same local network
as your speaker. Run commands from the repository root.

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
Copy-Item .env.example .env
.\.venv\Scripts\python.exe -m nerhome.cli discover
```

On Linux/macOS, use `python3 -m venv .venv`, then
`.venv/bin/python -m pip install -e ".[dev]"`, `cp .env.example .env`
and `.venv/bin/python -m nerhome.cli discover`.

Optionally edit your ignored .env file locally: set the exact device label
for filtering, provide your speaker's private address if mDNS fails, or
adjust the observation window (1–30 seconds). Process environment variables
take precedence. A known host uses local host discovery instead of mDNS.
Never paste populated settings into GitHub, PRs, issues or chat logs.

The command returns only a JSON count of Cast devices observed and Nest Mini
matches. A model match uses the reported model metadata, not a hardware
attestation. Zero matches may indicate multicast isolation, a different
reported model, an incorrect filter or an unavailable speaker. WSL networking
can prevent mDNS discovery; try native Windows on the same trusted network
before changing any network configuration. The discovery window is not a
strict total runtime deadline because library startup/cleanup can take time.

### Development

In the activated virtual environment:

```sh
python -m unittest discover -s tests
pre-commit install
```

The first Gitleaks hook setup downloads/builds the pinned tool and may take
time. CI runs offline unit tests (no speaker/network discovery) and scans
Git history for secrets. Dependency installation itself requires internet.
Review staged changes manually before pushing; hooks can be bypassed and
cannot reliably detect arbitrary SSIDs, device labels or all secrets.

### Roadmap

1. Local read-only discovery (this phase).
2. Explicitly authorized read-only status and later device control.
3. Authenticated REST API and ChatGPT GPT Actions, subject to account support.
4. MCP adapter for Codex and compatible ChatGPT accounts.
5. Optional secure remote access, disabled by default; no router port
   forwarding or public Cast endpoint.

See [SECURITY.md](SECURITY.md) for security boundaries.
License: MIT.
