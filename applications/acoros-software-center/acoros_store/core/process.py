# SPDX-FileCopyrightText: 2026 Manuel Rosa
# SPDX-License-Identifier: GPL-3.0-or-later
"""Run package-manager commands while collecting their live output."""

from __future__ import annotations

import builtins
import queue
import subprocess
import threading
import time
from collections.abc import Callable, Sequence


def _(text):
    return getattr(builtins, "_", str)(text)


def run_process(
    arguments: Sequence[str],
    *,
    timeout: float = 600,
    input_text: str | None = None,
    output_callback: Callable[[str], None] | None = None,
    cancel_event=None,
    env=None,
    cwd=None,
) -> tuple[bool, str]:
    """Return command success and combined output, forwarding each output line."""
    try:
        process = subprocess.Popen(
            list(arguments),
            stdin=subprocess.PIPE if input_text is not None else subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
            errors="replace",
            env=env,
            cwd=cwd,
        )
    except OSError as error:
        return False, str(error)

    if input_text is not None and process.stdin is not None:
        try:
            process.stdin.write(input_text)
            process.stdin.close()
        except OSError:
            pass

    lines: queue.Queue[str | None] = queue.Queue()

    def collect_output():
        try:
            assert process.stdout is not None
            for line in process.stdout:
                lines.put(line.rstrip("\r\n"))
        finally:
            lines.put(None)

    reader = threading.Thread(target=collect_output, name="package-output-reader", daemon=True)
    reader.start()
    output: list[str] = []
    output_size = 0
    reader_finished = False
    deadline = time.monotonic() + timeout if timeout else None

    while not reader_finished or process.poll() is None:
        if cancel_event is not None and cancel_event.is_set():
            process.kill()
            output.append(_('Operation cancelled'))
            break
        if deadline is not None and time.monotonic() >= deadline:
            process.kill()
            output.append(_('Command timed out'))
            break
        try:
            line = lines.get(timeout=0.1)
        except queue.Empty:
            continue
        if line is None:
            reader_finished = True
            continue
        if output_size < 1_000_000:
            output.append(line)
            output_size += len(line) + 1
        if output_callback is not None:
            try:
                output_callback(line)
            except Exception:
                pass

    try:
        process.wait(timeout=2)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()
    reader.join(timeout=1)
    result = "\n".join(output)
    return process.returncode == 0, result
