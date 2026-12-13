#!/usr/bin/python3 -I
"""Open a single local selection through the GVfs administrator backend."""

import os
from pathlib import Path
import sys


def command(action, filename):
    path = Path(filename)
    if not path.is_absolute():
        raise ValueError("Select a local path.")
    program = {"open": "/usr/bin/thunar", "edit": "/usr/bin/mousepad"}[action]
    return [program, "admin:" + path.as_uri()[len("file:"):]]


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] not in ("open", "edit"):
        raise SystemExit(2)
    args = command(*sys.argv[1:])
    os.execv(args[0], args)
