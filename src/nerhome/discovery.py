"""Read-only Google Cast discovery, with a privacy-safe result."""

from dataclasses import dataclass
from time import sleep
from typing import Protocol

from .config import Settings


class CastMetadata(Protocol):
    model_name: str | None
    friendly_name: str | None


@dataclass(frozen=True)
class DiscoveryReport:
    cast_devices_seen: int
    nest_minis_found: int


def summarize(devices: list[CastMetadata], name: str | None) -> DiscoveryReport:
    """Return counts only; do not return device identities or network information."""
    accepted_models = {"nest mini", "google nest mini"}
    matches = [
        device
        for device in devices
        if (device.model_name or "").strip().casefold() in accepted_models
        and (
            name is None
            or (device.friendly_name or "").strip().casefold() == name.casefold()
        )
    ]
    return DiscoveryReport(len(devices), len(matches))


def discover(settings: Settings) -> DiscoveryReport:
    """Observe Cast metadata; never create a Cast control session or change a device."""
    from pychromecast.discovery import CastBrowser, SimpleCastListener, create_zeroconf

    # A known host avoids broad mDNS discovery, useful when multicast is unavailable.
    # No known host means mDNS on the local network.
    zeroconf = None if settings.device_host else create_zeroconf()
    browser = CastBrowser(
        SimpleCastListener(),
        zeroconf,
        known_hosts=[settings.device_host] if settings.device_host else None,
    )
    started = False
    try:
        browser.start_discovery()
        started = True
        sleep(settings.discovery_timeout)
    finally:
        if started:
            browser.stop_discovery()
        else:
            # On partial startup, the host thread might not have started.
            try:
                browser.stop_discovery()
            except RuntimeError:
                if zeroconf is not None:
                    zeroconf.close()
    return summarize(list(browser.devices.values()), settings.device_name)
