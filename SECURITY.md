# Security and disclosure

Do not open public issues with home-network information or secrets. Report
security concerns privately through GitHub private vulnerability reporting if
enabled, or contact the maintainer privately without posting sensitive data.

## Boundaries

- No cloud endpoint or remote access is provided in phases 1–3.
- Read-only local discovery is explicitly initiated by the CLI.
- Output includes counts, sanitized status and command results only; no local inventory or raw exceptions.
- Local configuration is ignored by Git. Keep it on your own computer and
  restrict filesystem access using your operating system.
- No network or firmware changes are implemented. Volume, mute and control of
  existing Cast sessions are disabled by default. To enable them explicitly
  set NERHOME_ALLOW_DEVICE_CONTROL=true in the local process configuration.
  The reversible test never raises the original volume, attempts restoration
  in a finally block and only reports restoration after read-back. If the
  process is killed, power/connectivity fails or another client changes the
  speaker, restoration may fail; verify the device manually.
- The discover/status CLI needs no credentials. The optional API requires a
  strong locally generated Bearer token and binds only to IPv4 loopback.
  The token, if persisted, belongs only in the ignored .env. Never share it.
  All API routes authenticate; mutation routes additionally require opt-in.
  Remote access requires a separate security review and authorization.
- Gitleaks scans known secret formats and potential private IPv4/MAC strings;
  arbitrary device labels, SSIDs, IPv6 addresses and other identifiers still
  require manual review. Never push a populated environment file.
- If a secret is accidentally committed, revoke/rotate it immediately. Removing
  the file later does not remove it from Git history or existing copies.
