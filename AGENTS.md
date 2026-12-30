# NerHome contributor instructions

- This is a public, privacy-first repository. Never commit or post real IPs,
  MAC addresses, SSIDs, device names/UUIDs, screenshots of local configuration,
  token values, credentials, private environment files, inventory or logs.
- Use generic placeholders or generated test values; keep real settings in an
  ignored local .env. Never read or print populated secrets for troubleshooting.
- Keep discovery local and read-only. Do not change volume, playback, network,
  firmware, assistant settings, firewall or router configuration in phases 1–2.
- The API is authenticated and loopback-only. Phase 3 introduces explicit
  opt-in volume, mute and existing Cast media session operations only.
  Require NERHOME_ALLOW_DEVICE_CONTROL=true before opening a control session,
  and reject ambiguous devices. Never execute physical mutations in automated
  tests. Do not add arbitrary playback, remote access, network or firmware
  changes without a separate review and explicit approval.
- Do not perform real hardware or network discovery in automated tests or CI.
  Mock PyChromecast; unit tests must be runnable without a device.
- Prefer small, reviewable changes. Preserve the existing MIT license.
- Before committing, review staged files for private data, run unit tests and
  Gitleaks. Gitleaks and .gitignore are safeguards, not guarantees.
- Never merge without the repository owner's approval.
- Keep device logic independent from future REST and MCP adapters. Do not expose
  any remote service or claim ChatGPT integration is live until implemented,
  authenticated and explicitly approved.
