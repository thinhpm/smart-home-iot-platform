"""Platform command line."""

import argparse
import sys

from . import Problem
from .host import network_checks, preflight


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "command",
        nargs="?",
        default="setup",
        choices=[
            "setup",
            "preflight",
            "start",
            "stop",
            "restart",
            "doctor",
            "status",
            "discover",
            "deploy",
            "backup",
            "rollback",
            "logs",
        ],
    )
    parser.add_argument(
        "--resume", action="store_true", help="Recheck and continue setup"
    )
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--non-interactive", action="store_true")
    parser.add_argument("--archive")
    parser.add_argument("--sha256")
    args = parser.parse_args()
    try:
        if args.dry_run or args.command == "preflight":
            print("Container:", preflight())
            network_checks()
            if args.dry_run:
                print(
                    "Would initialize missing settings, verify pinned integrations, start HA, "
                    "check authentication, confirm a device and deploy changed packages."
                )
            return 0
        from .runner import run

        run(args)
        return 0
    except Problem as exc:
        print(str(exc), file=sys.stderr)
    except (Exception, KeyboardInterrupt) as exc:  # noqa: BLE001 - keep credentials out of CLI errors
        print(
            f"{type(exc).__name__}: check Docker, network, configuration and HA availability.",
            file=sys.stderr,
        )
    return 1


if __name__ == "__main__":
    sys.exit(main())
