"""Explicit local CLI; importing this module performs no discovery."""

import argparse
from dataclasses import asdict
import json
import logging
import sys

from .config import ConfigurationError, Settings
from .discovery import discover
from .controller import DeviceUnavailable, get_status


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="nerhome")
    parser.add_argument("command", choices=["discover", "status", "serve"], help="Local read-only operations")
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
        report = discover(settings) if args.command == "discover" else get_status(settings)
    except ConfigurationError as error:
        print(str(error), file=sys.stderr)
        return 2
    except DeviceUnavailable as error:
        print(str(error), file=sys.stderr)
        return 3
    except KeyboardInterrupt:
        print("Discovery cancelled.", file=sys.stderr)
        return 130
    except Exception:
        print("Local operation failed. Check dependency installation, selection and connectivity.", file=sys.stderr)
        return 1
    finally:
        logging.disable(previous_log_level)
    print(json.dumps(asdict(report)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
