# NerHome

Privacy-first smart home platform, starting with Google Nest Mini discovery.
Designed for future ChatGPT GPT Actions / REST and Codex MCP adapters.

## Phases 1–3 — local discovery, status and opt-in control

NerHome uses [PyChromecast](https://github.com/home-assistant-libs/pychromecast)
to observe Cast metadata by mDNS or an explicitly configured private host.
Discovery itself does not connect to the receiver. The status command opens
a temporary Cast session only to read receiver and supported media metadata.
Volume, mute, pause, resume and stop of existing media sessions are available
only after explicit local opt-in. No new media playback, firmware modification,
remote API, MCP server or telemetry is implemented. A separately started,
authenticated loopback API exposes read and opt-in control operations.

### Quick start (Windows PowerShell)

Use Python 3.11+ on a trusted computer connected to the same local network
as your speaker. Run commands from the repository root.

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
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

### Read-only status

Update to the latest project files and reinstall the package, then run:

```powershell
.\.venv\Scripts\python.exe -m nerhome.cli status
```

A unique Nest Mini must match. If several match, configure the exact device
label or known host in your ignored .env. Output includes connection status,
volume percentage, mute, whether an application is active and a known playback
state if the media channel reports it. Otherwise playback is UNKNOWN. No app
names, titles, IPs, MACs or identifiers are returned.

### Reversible physical volume test (PowerShell)

Update the existing branch, reinstall the package, and check the current
status first. A unique Nest Mini must match. If the current volume is at
least 30%, run the following command with temporary process-level opt-in.
Keep other controllers idle during the test.

```powershell
$env:NERHOME_ALLOW_DEVICE_CONTROL = "true"
try {
    .\.venv\Scripts\python.exe -m nerhome.cli test-volume 30
} finally {
    $env:NERHOME_ALLOW_DEVICE_CONTROL = "false"
}
```

The test refuses to increase volume, reads the original level, lowers it,
reads it back and attempts to restore the original level and mute state in
a finally block. A result with restored=true means a read-back confirmed
restoration within one percentage point. A power failure, forced termination,
lost connection or another controller may prevent restoration. If warned,
check the physical speaker or Google Home and restore it manually.

With control explicitly enabled, normal CLI commands are set-volume 30,
mute, unmute, pause, resume and stop. Media commands only operate on an
existing Cast media session and do not launch an app. Resume requires a
paused session. A command acknowledgement is distinct from verification;
check verified in the result. A media-state verification failure yields
exit code 5.

### Optional authenticated local API (PowerShell)

With the virtual environment installed, generate a fresh token in memory,
start the server as a child of the same PowerShell session and query it:

```powershell
$env:NERHOME_API_TOKEN = & .\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(32))"
$server = Start-Process -FilePath ".\.venv\Scripts\python.exe" -ArgumentList "-m", "nerhome.cli", "serve" -PassThru -NoNewWindow
try {
    Start-Sleep -Seconds 2
    $headers = @{ Authorization = "Bearer $env:NERHOME_API_TOKEN" }
    Invoke-RestMethod -Uri "http://127.0.0.1:8765/health" -Headers $headers
    Invoke-RestMethod -Uri "http://127.0.0.1:8765/v1/status" -Headers $headers
} finally {
    if (-not $server.HasExited) { Stop-Process -Id $server.Id }
    Remove-Item Env:NERHOME_API_TOKEN -ErrorAction SilentlyContinue
}
```

All routes require Bearer authentication, including /health,
/v1/discover, /v1/status and /openapi.json (the authenticated OpenAPI contract).
The listener binds exclusively to IPv4 loopback on port 8765. Mutations
require both authentication and the explicit control flag, and are serialized
with other API device queries:

- POST /v1/volume — strict integer percent in JSON (0–100).
- POST /v1/mute — strict boolean muted in JSON.
- POST /v1/media/pause, /v1/media/resume and /v1/media/stop — existing session only.

There is no CORS configuration, proxy support or remote access. Do not expose
it via a public tunnel or router. The future ChatGPT Actions endpoint will
require a separate, authenticated HTTPS design and approval.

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

1. Local read-only discovery (phase 1, physically validated).
2. Read-only status and authenticated loopback REST API (phase 2, physically validated).
3. Explicitly enabled control (phase 3; physical writes pending validation).
4. Text-to-speech and authenticated ChatGPT GPT Actions, subject to account support.
5. MCP adapter for Codex and compatible ChatGPT accounts.
6. Optional secure remote access, disabled by default; no router port
   forwarding or public Cast endpoint.

See [SECURITY.md](SECURITY.md) for security boundaries.
License: MIT.
