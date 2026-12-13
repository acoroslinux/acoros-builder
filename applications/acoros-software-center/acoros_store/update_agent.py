# SPDX-License-Identifier: GPL-3.0-or-later
"""AçorOS session update checks and machine-readable status."""

import argparse
import json

from .core import AptBackend, FlatpakBackend
from .core.update_history import check_interval, due, history, record
from .core.updates import UpdateResult, check_updates
from .i18n import setup_gettext


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--personal", action="store_true", help=argparse.SUPPRESS)
    mode.add_argument("--scheduled", action="store_true", help=argparse.SUPPRESS)
    mode.add_argument("--automatic", action="store_true", help="Show daily installation settings and last attempts.")
    mode.add_argument("--check", action="store_true", help="Check local APT lists and Flatpak applications.")
    mode.add_argument("--refresh", action="store_true", help="Request an authorized APT refresh before checking.")
    mode.add_argument("--history", action="store_true", help="Show the last 30 checks.")
    mode.add_argument("--status", action="store_true", help="Read saved status without contacting repositories.")
    mode.add_argument("--indicator", action="store_true", help="Start the desktop indicator.")
    args = parser.parse_args()
    if args.personal or args.automatic:
        from . import automatic
        if args.personal:
            automatic.personal_session()
        else:
            print(json.dumps({scope: {"enabled": automatic.flag(scope).is_file(),
                                      "latest": automatic.last_attempt(scope)}
                              for scope in (*automatic.SYSTEM, automatic.USER)}))
        return 0
    setup_gettext()
    if args.indicator:
        from .update_indicator import run
        return run()
    if args.history:
        print(json.dumps(history()))
        return 0
    minutes = check_interval()
    if args.scheduled and not minutes:
        print(json.dumps({"check_due": False, "interval_minutes": 0}))
        return 0
    if args.refresh or args.scheduled:
        from .core.refresh_client import request_refresh
        state = request_refresh(scheduled=True) if args.scheduled else request_refresh()
        if state != "succeeded":
            if args.scheduled:
                errors = [UpdateResult("apt", error=state)]
                if FlatpakBackend.is_available():
                    errors.extend(UpdateResult(source, error="skipped") for source in ("flatpak:system", "flatpak:user"))
                report = record(tuple(errors), refresh_error=state)
                print(json.dumps({"latest": report, "check_due": False, "interval_minutes": minutes}))
                return 1
            print(json.dumps({"refresh": state}))
            return 2
    if args.check or args.refresh or args.scheduled:
        flatpak = FlatpakBackend() if FlatpakBackend.is_available() else None
        report = record(check_updates(AptBackend(), flatpak))
    else:
        report = next(iter(history()), None)
    print(json.dumps({"latest": report, "check_due": due(report, minutes), "interval_minutes": minutes}))
    return 1 if (args.check or args.refresh or args.scheduled) and not report["complete"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
