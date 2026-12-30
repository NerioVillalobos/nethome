"""Explicit local CLI; importing this module performs no discovery."""

import argparse
from dataclasses import asdict
import json
import logging
import sys

from .config import ConfigurationError, Settings
from .discovery import discover
from .controller import DeviceUnavailable, get_status
from .control import ControlDisabled, ControlUnconfirmed, media_command, set_muted, set_volume, test_volume


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="nerhome")
    sub = parser.add_subparsers(dest="command", required=True)
    for command in ("discover", "status", "serve", "mute", "unmute", "pause", "resume", "stop"):
        sub.add_parser(command)
    for command in ("set-volume", "test-volume"):
        sub.add_parser(command).add_argument("percent", type=int, choices=range(101), metavar="0-100")
    args = parser.parse_args(argv)

    # Third-party discovery diagnostics may contain local network identifiers.
    # Suppress them in this CLI; never print raw exceptions or metadata.
    previous_log_level = logging.root.manager.disable
    logging.disable(logging.CRITICAL)
    try:
        settings = Settings.from_env()
        if args.command == "serve":
            from .api import serve
            print("Starting local authenticated API on loopback port 8765.", flush=True)
            serve(settings)
            return 0
        if args.command == "discover":
            report = discover(settings)
        elif args.command == "status":
            report = get_status(settings)
        elif args.command == "set-volume":
            report = set_volume(settings, args.percent)
        elif args.command == "test-volume":
            report = test_volume(settings, args.percent)
        elif args.command in {"mute", "unmute"}:
            report = set_muted(settings, args.command == "mute")
        else:
            report = media_command(settings, args.command)
    except ConfigurationError as error:
        print(str(error), file=sys.stderr)
        return 2
    except ControlDisabled as error:
        print(str(error), file=sys.stderr)
        return 4
    except ControlUnconfirmed as error:
        print(str(error), file=sys.stderr)
        return 5
    except DeviceUnavailable as error:
        print(str(error), file=sys.stderr)
        return 3
    except KeyboardInterrupt:
        print("Local operation cancelled. If a device command was attempted, verify its state.", file=sys.stderr)
        return 130
    except Exception:
        print("Local operation failed. Check dependency installation, selection and connectivity.", file=sys.stderr)
        return 1
    finally:
        logging.disable(previous_log_level)
    print(json.dumps(asdict(report)))
    return 5 if getattr(report, "verified", True) is False else 0


if __name__ == "__main__":
    raise SystemExit(main())
