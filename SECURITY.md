# Security and disclosure

Do not open public issues with home-network information or secrets. Report
security concerns privately through GitHub private vulnerability reporting if
enabled, or contact the maintainer privately without posting sensitive data.

## Boundaries

- No cloud endpoint or remote access is provided in phases 1–2.
- Read-only local discovery is explicitly initiated by the CLI.
- Output includes counts only; no local inventory or raw exceptions.
- Local configuration is ignored by Git. Keep it on your own computer and
  restrict filesystem access using your operating system.
- No network changes, firmware changes or media control are implemented.
- The discover/status CLI needs no credentials. The optional API requires a
  strong locally generated Bearer token and binds only to IPv4 loopback.
  The token, if persisted, belongs only in the ignored .env. Never share it.
  The API has no write routes and authenticates every documented route.
  Remote access requires a separate security review and authorization.
- Gitleaks scans known secret formats and potential private IPv4/MAC strings;
  arbitrary device labels, SSIDs, IPv6 addresses and other identifiers still
  require manual review. Never push a populated environment file.
- If a secret is accidentally committed, revoke/rotate it immediately. Removing
  the file later does not remove it from Git history or existing copies.
