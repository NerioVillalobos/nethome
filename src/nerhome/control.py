"""Explicitly enabled receiver mutations, with read-back where possible."""

from dataclasses import dataclass
from math import isfinite
from threading import Event

from .config import Settings
from .controller import DeviceUnavailable, MEDIA_NAMESPACE, PLAYBACK_STATES, receiver_session

COMMAND_TIMEOUT = 8


class ControlDisabled(RuntimeError):
    """No mutations allowed by local configuration."""


class ControlUnconfirmed(RuntimeError):
    """A command or its outcome could not be confirmed."""


@dataclass(frozen=True)
class ControlResult:
    action: str
    command_acknowledged: bool
    verified: bool
    volume_percent: int | None = None
    muted: bool | None = None
    playback_state: str | None = None


@dataclass(frozen=True)
class VolumeTestResult:
    original_volume_percent: int
    test_volume_percent: int
    restored_volume_percent: int
    restored: bool


def require_control(settings: Settings) -> None:
    if not settings.allow_device_control:
        raise ControlDisabled("Device control is disabled. Enable it explicitly for this local session.")


def _volume_level(value):
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if isfinite(value) and 0 <= value <= 1:
            return float(value)
    return None


def _validate_percent(percent: int) -> None:
    if type(percent) is not int or not 0 <= percent <= 100:
        raise ValueError("Volume must be an integer from 0 to 100.")


def _request_status(update) -> dict | None:
    completed = Event()
    result = None

    def receive(success: bool, data: dict | None) -> None:
        nonlocal result
        if success and isinstance(data, dict):
            result = data
        completed.set()

    try:
        update(callback_function=receive)
        if completed.wait(COMMAND_TIMEOUT):
            return result
    except Exception:
        pass
    return None


def _read_volume(cast) -> tuple[float, bool]:
    reply = _request_status(cast.socket_client.receiver_controller.update_status)
    status = reply.get("status") if isinstance(reply, dict) else None
    volume = status.get("volume") if isinstance(status, dict) else None
    if not isinstance(volume, dict):
        raise ControlUnconfirmed("Receiver volume could not be read back.")
    level = _volume_level(volume.get("level"))
    muted = volume.get("muted")
    if level is None or not isinstance(muted, bool):
        raise ControlUnconfirmed("Receiver volume could not be read back.")
    return level, muted


def _set_level(cast, level: float) -> tuple[float, bool]:
    try:
        cast.set_volume(level, timeout=COMMAND_TIMEOUT)
        actual, muted = _read_volume(cast)
    except Exception:
        raise ControlUnconfirmed("Volume command outcome is unconfirmed; check the device status.") from None
    # Cast receivers may quantize volume. Allow one percentage point.
    if abs(actual - level) > 0.010001:
        raise ControlUnconfirmed("Receiver volume did not match the requested level.")
    return actual, muted


def set_volume(settings: Settings, percent: int) -> ControlResult:
    require_control(settings)
    _validate_percent(percent)
    with receiver_session(settings) as cast:
        actual, muted = _set_level(cast, percent / 100)
        return ControlResult("set-volume", True, True, round(actual * 100), muted)


def set_muted(settings: Settings, muted: bool) -> ControlResult:
    require_control(settings)
    if type(muted) is not bool:
        raise ValueError("Muted must be true or false.")
    with receiver_session(settings) as cast:
        try:
            cast.set_volume_muted(muted, timeout=COMMAND_TIMEOUT)
            level, actual = _read_volume(cast)
        except Exception:
            raise ControlUnconfirmed("Mute command outcome is unconfirmed; check the device status.") from None
        if actual != muted:
            raise ControlUnconfirmed("Receiver mute state did not match the requested state.")
        return ControlResult("mute" if muted else "unmute", True, True, round(level * 100), actual)


def test_volume(settings: Settings, percent: int) -> VolumeTestResult:
    """Temporarily lower volume, verify it, then attempt exact restoration."""
    require_control(settings)
    _validate_percent(percent)
    with receiver_session(settings) as cast:
        original, original_muted = _read_volume(cast)
        if percent / 100 > original:
            raise DeviceUnavailable("Reversible volume test must not increase the current volume.")
        try:
            actual, _ = _set_level(cast, percent / 100)
        finally:
            # A failure can occur after a device acted. Always attempt restoration
            # once the test command was attempted, including on KeyboardInterrupt.
            try:
                restored, restored_muted = _set_level(cast, original)
                if restored_muted != original_muted:
                    cast.set_volume_muted(original_muted, timeout=COMMAND_TIMEOUT)
                    restored, restored_muted = _read_volume(cast)
                    if restored_muted != original_muted or abs(restored - original) > 0.010001:
                        raise ControlUnconfirmed("Original volume or mute state was not restored.")
            except Exception:
                raise ControlUnconfirmed(
                    "Volume restoration could not be confirmed. Check the speaker and restore its volume manually."
                ) from None
        return VolumeTestResult(round(original * 100), round(actual * 100),
                                round(restored * 100), True)


def _media_entry(cast) -> tuple[bool, dict | None]:
    receiver = cast.status
    if receiver is None:
        return False, None
    if MEDIA_NAMESPACE not in receiver.namespaces:
        return True, None
    response = _request_status(cast.media_controller.update_status)
    entries = response.get("status") if isinstance(response, dict) else None
    if not isinstance(entries, list):
        return False, None
    if not entries:
        return True, None
    return (True, entries[0]) if isinstance(entries[0], dict) else (False, None)


def media_command(settings: Settings, action: str) -> ControlResult:
    require_control(settings)
    if action not in {"pause", "resume", "stop"}:
        raise ValueError("Unsupported media action.")
    with receiver_session(settings) as cast:
        available, entry = _media_entry(cast)
        if not available or not entry or type(entry.get("mediaSessionId")) is not int:
            raise DeviceUnavailable("No active Cast media session is available.")
        session_id = entry["mediaSessionId"]
        if cast.media_controller.status.media_session_id != session_id:
            raise DeviceUnavailable("Media session changed; retry the query.")
        if action == "resume" and entry.get("playerState") != "PAUSED":
            raise DeviceUnavailable("Resume requires an existing paused media session.")
        command = {"pause": cast.media_controller.pause, "resume": cast.media_controller.play,
                   "stop": cast.media_controller.stop}[action]
        try:
            command(timeout=COMMAND_TIMEOUT)
        except Exception:
            raise ControlUnconfirmed("Media command outcome is unconfirmed; check device status.") from None
        observed, after = _media_entry(cast)
        candidate = after.get("playerState") if after else None
        state = candidate if isinstance(candidate, str) and candidate in PLAYBACK_STATES else "UNKNOWN"
        same_session = after is not None and after.get("mediaSessionId") == session_id
        verified = observed and (
            (action == "stop" and (after is None or (same_session and state == "IDLE")))
            or (action == "pause" and same_session and state == "PAUSED")
            or (action == "resume" and same_session and state == "PLAYING")
        )
        return ControlResult(action, True, verified, playback_state=state)
