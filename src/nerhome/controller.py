"""Cast receiver status and single-device session lifecycle."""

from contextlib import contextmanager
from dataclasses import dataclass
from math import isfinite
from threading import Event

from .config import Settings
from .discovery import browsing, matching_devices

CONNECTION_TIMEOUT = 8
MEDIA_TIMEOUT = 3
MEDIA_NAMESPACE = "urn:x-cast:com.google.cast.media"
PLAYBACK_STATES = {"PLAYING", "PAUSED", "BUFFERING", "IDLE", "LOADING"}


class DeviceUnavailable(RuntimeError):
    """No uniquely selected device, or a receiver that could not be queried."""


@dataclass(frozen=True)
class DeviceStatus:
    connected: bool
    volume_percent: int | None
    muted: bool | None
    application_active: bool
    playback_state: str


def _media_state(cast, receiver) -> str:
    """Request media state only when a media channel already exists."""
    if MEDIA_NAMESPACE not in receiver.namespaces:
        return "UNKNOWN"

    completed = Event()
    state = "UNKNOWN"

    def received(success: bool, response: dict | None) -> None:
        nonlocal state
        try:
            if success and isinstance(response, dict):
                entries = response.get("status")
                if isinstance(entries, list) and entries and isinstance(entries[0], dict):
                    candidate = entries[0].get("playerState")
                    if isinstance(candidate, str) and candidate in PLAYBACK_STATES:
                        state = candidate
        finally:
            completed.set()

    try:
        cast.media_controller.update_status(callback_function=received)
        if completed.wait(MEDIA_TIMEOUT):
            return state
    except Exception:
        # Some active applications do not expose media status.
        pass
    return "UNKNOWN"


def _snapshot(cast) -> DeviceStatus:
    receiver = cast.status
    if receiver is None:
        raise DeviceUnavailable("Receiver did not return status.")
    level = receiver.volume_level
    volume = None
    if isinstance(level, (int, float)) and not isinstance(level, bool):
        if isfinite(level) and 0 <= level <= 1:
            volume = round(level * 100)
    return DeviceStatus(
        connected=True,
        volume_percent=volume,
        muted=receiver.volume_muted if isinstance(receiver.volume_muted, bool) else None,
        application_active=bool(receiver.app_id),
        playback_state=_media_state(cast, receiver),
    )


@contextmanager
def receiver_session(settings: Settings):
    """Connect to exactly one matching receiver and always disconnect."""
    from pychromecast import get_chromecast_from_cast_info

    with browsing(settings) as browser:
        matches = matching_devices(list(browser.devices.copy().values()), settings.device_name)
        if not matches:
            raise DeviceUnavailable("No matching Nest Mini found.")
        if len(matches) != 1:
            raise DeviceUnavailable("Multiple Nest Minis found; configure an exact device name locally.")
        cast = get_chromecast_from_cast_info(
            matches[0], browser.zc, tries=1, retry_wait=1, timeout=CONNECTION_TIMEOUT,
        )
        try:
            cast.wait(timeout=CONNECTION_TIMEOUT)
            yield cast
        finally:
            # If thread startup itself failed, disconnect may raise RuntimeError.
            # Do not expose or log third-party diagnostics containing local identifiers.
            try:
                cast.disconnect(timeout=CONNECTION_TIMEOUT)
            except RuntimeError:
                pass


def get_status(settings: Settings) -> DeviceStatus:
    """Read the receiver without issuing a mutation."""
    with receiver_session(settings) as cast:
        return _snapshot(cast)
