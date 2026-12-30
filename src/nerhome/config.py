"""Local configuration; environment variables override the local .env file."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from ipaddress import IPv4Address, IPv6Address, ip_address
import os
from pathlib import Path

from dotenv import dotenv_values


class ConfigurationError(ValueError):
    """Invalid settings, without echoing private values."""


def _local_host(value: str) -> str:
    try:
        address = ip_address(value)
    except ValueError:
        raise ConfigurationError("Device host must be a private IP address.") from None
    if isinstance(address, IPv4Address):
        first, second, *_ = address.packed
        allowed = first == 10 or (first == 172 and 16 <= second <= 31) or (
            first == 192 and second == 168
        )
    elif isinstance(address, IPv6Address):
        allowed = address.packed[0] & 0xFE == 0xFC and address.scope_id is None
    else:
        allowed = False
    if not allowed:
        raise ConfigurationError("Device host must be a private IP address.")
    return str(address)


@dataclass(frozen=True)
class Settings:
    device_name: str | None = field(default=None, repr=False)
    device_host: str | None = field(default=None, repr=False)
    discovery_timeout: int = 5
    api_token: str | None = field(default=None, repr=False)
    allow_device_control: bool = False

    @classmethod
    def from_env(
        cls,
        environ: Mapping[str, str] | None = None,
        env_file: Path = Path(".env"),
    ) -> "Settings":
        values = dotenv_values(env_file, interpolate=False) if env_file.is_file() else {}
        values.update(os.environ if environ is None else environ)
        name = (values.get("NERHOME_DEVICE_NAME") or "").strip()
        host = (values.get("NERHOME_DEVICE_HOST") or "").strip()
        raw_timeout = values.get("NERHOME_DISCOVERY_TIMEOUT", "5")
        try:
            timeout = int(raw_timeout or "")
        except ValueError:
            raise ConfigurationError("Discovery timeout must be an integer from 1 to 30.") from None
        if not 1 <= timeout <= 30:
            raise ConfigurationError("Discovery timeout must be between 1 and 30 seconds.")
        token = (values.get("NERHOME_API_TOKEN") or "").strip()
        raw_control = (values.get("NERHOME_ALLOW_DEVICE_CONTROL", "false") or "").strip().lower()
        if raw_control not in {"true", "false"}:
            raise ConfigurationError("NERHOME_ALLOW_DEVICE_CONTROL must be true or false.")
        return cls(name or None, _local_host(host) if host else None, timeout, token or None,
                   raw_control == "true")
