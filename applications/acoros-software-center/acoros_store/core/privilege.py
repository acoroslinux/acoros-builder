# SPDX-FileCopyrightText: 2026 Manuel Rosa
# SPDX-License-Identifier: GPL-3.0-or-later
"""Run system-changing commands through the desktop's privilege agent."""

from __future__ import annotations

import builtins
import os
import shutil
from collections.abc import Callable, Sequence

from .process import run_process


def _(text):
    return getattr(builtins, "_", str)(text)


def run_privileged(
    arguments: Sequence[str],
    *,
    timeout: float = 600,
    output_callback: Callable[[str], None] | None = None,
    input_text: str | None = None,
    cancel_event=None,
) -> tuple[bool, str]:
    """Run a command as root without collecting or forwarding passwords.

    PolicyKit is preferred. Sudo is used only when pkexec is not installed;
    sudo's configured askpass program handles authentication in that case.
    """
    pkexec = shutil.which("pkexec")
    if os.geteuid() == 0:
        # Helpers already running as root must not start another authorization.
        command = list(arguments)
    elif pkexec:
        command = [pkexec, *arguments]
    else:
        sudo = shutil.which("sudo")
        if not sudo:
            return False, _('Neither pkexec nor sudo is available.')
        command = [sudo, "-A", *arguments]
    return run_process(
        command,
        timeout=timeout,
        output_callback=output_callback,
        input_text=input_text,
        cancel_event=cancel_event,
    )
