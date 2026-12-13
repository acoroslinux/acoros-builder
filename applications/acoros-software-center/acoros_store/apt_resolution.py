# SPDX-License-Identifier: GPL-3.0-or-later
"""Use unprivileged Aptitude suggestions as inputs to independent APT simulations."""

import builtins
from dataclasses import dataclass
import hashlib
import os
import re
import subprocess


def _(text):
    return getattr(builtins, "_", str)(text)


PACKAGE = re.compile(r"[a-z0-9][a-z0-9+.-]+(?::[a-z0-9][a-z0-9-]*)?")
CONFLICT = re.compile(r"unmet dependencies|held broken packages|conflicts:|breaks:|"
                      r"unable to satisfy dependencies|packages were to be removed|packages need to be removed", re.I)


@dataclass(frozen=True)
class Plan:
    targets: tuple
    deferred: tuple
    changes: tuple
    minimal: bool

    @property
    def action(self):
        reviewed = "\n".join((*self.targets, "", *self.changes))
        digest = hashlib.sha256(reviewed.encode()).hexdigest()
        return ("minimal:" if self.minimal else "resolve:") + digest


class Conflict(RuntimeError):
    def __init__(self, details, plans):
        super().__init__(details)
        self.plans = plans


def simulate(names, minimal=False):
    options = ["--no-install-recommends"] if minimal else []
    return subprocess.run(
        ["/usr/bin/apt-get", "--simulate", "-y", "--no-remove", *options, "install", "--", *names],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace",
        timeout=60, env={**os.environ, "LC_ALL": "C"},
    )


def changes(result):
    if result.returncode or re.search(r"^(Remv |Purg )|DOWNGRADED|held packages will be changed", result.stdout, re.M):
        return ()
    return tuple(line for line in result.stdout.splitlines() if line.startswith(("Inst ", "Conf ")))


def suggestions(names, output):
    # Solver output is a delta against its initial proposal. Never execute it.
    for block in output.split("The following actions will resolve these dependencies:")[1:]:
        block, prompt, _rest = block.partition("Accept this solution?")
        if not prompt:
            continue
        keep, extra = set(), []
        group = None
        for line in block.splitlines():
            line = line.strip()
            if line.endswith(":"):
                group = line.split()[0]
            match = re.match(r"^\d+\)\s+(\S+)\s+\[", line)
            if not match:
                continue
            name = match[1]
            if not PACKAGE.fullmatch(name) or name.endswith(("+", "-")):
                break
            if group == "Keep":
                keep.add(name)
            elif group in ("Install", "Upgrade"):
                extra.append(name)
            else:
                break
        else:
            retained = tuple(name for name in names if name not in keep)
            if retained:
                yield tuple(dict.fromkeys((*retained, *extra)))


def alternatives(names):
    names = tuple(names)
    candidates = [(names, True)]
    try:
        # Reject each proposal and quit. No confirmation is ever sent to Aptitude.
        result = subprocess.run(
            ["/usr/bin/aptitude", "-s", "-w", "512", "install", "--", *names],
            input="n\nn\nn\nn\nn\nq\n", stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, errors="replace", timeout=30, env={**os.environ, "LC_ALL": "C"},
        )
        candidates.extend((targets, False) for targets in suggestions(names, result.stdout)
                          if targets != names)
    except (OSError, subprocess.TimeoutExpired):
        pass
    plans = []
    for targets, minimal in dict.fromkeys(candidates):
        try:
            actions = changes(simulate(targets, minimal))
        except (OSError, subprocess.TimeoutExpired):
            continue
        installed = {line.split()[1] for line in actions if line.startswith("Inst ")}
        deferred = tuple(name for name in names if name not in targets)
        if not installed or installed.intersection(deferred) or any(p.changes == actions for p in plans):
            continue
        plans.append(Plan(targets, deferred, actions, minimal))
        if len(plans) == 3:
            break
    return plans


def describe(plan, *, mixed=True):
    sections = []
    if mixed:
        sections.append(_("Only the APT changes below will be applied. Flatpak selections stay pending."))
    sections.append(_("Explicit install targets") + "\n" + ", ".join(plan.targets))
    if plan.deferred:
        sections.append(_("Left out of this plan") + "\n" + ", ".join(plan.deferred))
    if plan.minimal:
        sections.append(_("Skip recommended packages."))
    installs, upgrades, configure = [], [], []
    installing = {line.split()[1] for line in plan.changes if line.startswith("Inst ")}
    for line in plan.changes:
        match = re.match(r"Inst (\S+) (?:\[([^]]+)\] )?\((\S+)", line)
        if match:
            name, old, new = match.groups()
            if old:
                upgrades.append(f"{name}   {old} → {new}")
            else:
                installs.append(f"{name}   {new}")
        elif not line.startswith("Conf ") or line.split()[1] not in installing:
            configure.append(line)
    for title, rows in ((_("Install"), installs), (_("Update"), upgrades), (_("Configure"), configure)):
        if rows:
            sections.append(title + "\n" + "\n".join(rows))
    return "\n\n".join(sections)
