# Security and disclosure

Do not open public issues with home-network information or secrets. Report
security concerns privately through GitHub private vulnerability reporting if
enabled, or contact the maintainer privately without posting sensitive data.

## Boundaries

- No cloud endpoint or remote access is provided in phase 1.
- Read-only local discovery is explicitly initiated by the CLI.
- Output includes counts only; no local inventory or raw exceptions.
- Local configuration is ignored by Git. Keep it on your own computer and
  restrict filesystem access using your operating system.
- No network changes, firmware changes or media control are implemented.
- No credentials are required for the first phase; future credentials must
  remain outside Git and remote access must be authenticated and authorized.
- Gitleaks scans known secret formats and potential private IPv4/MAC strings;
  arbitrary device labels, SSIDs, IPv6 addresses and other identifiers still
  require manual review. Never push a populated environment file.
- If a secret is accidentally committed, revoke/rotate it immediately. Removing
  the file later does not remove it from Git history or existing copies.
