"""Read-only Google Cast discovery, with a privacy-safe result."""

from contextlib import contextmanager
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


def matching_devices(devices: list[CastMetadata], name: str | None) -> list[CastMetadata]:
    """Select only Nest Mini metadata; never expose it as a public result."""
    accepted_models = {"nest mini", "google nest mini"}
    return [
        device
        for device in devices
        if (device.model_name or "").strip().casefold() in accepted_models
        and (
            name is None
            or (device.friendly_name or "").strip().casefold() == name.casefold()
        )
    ]


def summarize(devices: list[CastMetadata], name: str | None) -> DiscoveryReport:
    """Return counts only; do not return device identities or network information."""
    return DiscoveryReport(len(devices), len(matching_devices(devices, name)))


@contextmanager
def browsing(settings: Settings):
    """Keep local discovery alive while a caller inspects or connects to metadata."""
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
        yield browser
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


def discover(settings: Settings) -> DiscoveryReport:
    """Observe Cast metadata without opening a control session."""
    with browsing(settings) as browser:
        return summarize(list(browser.devices.copy().values()), settings.device_name)
