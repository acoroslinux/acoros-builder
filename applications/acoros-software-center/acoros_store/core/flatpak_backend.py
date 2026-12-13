# SPDX-FileCopyrightText: 2026 Manuel Rosa
# SPDX-License-Identifier: GPL-3.0-or-later
"""Flatpak catalog and package operations using the system Flatpak CLI."""

from __future__ import annotations

import builtins
import re
import shutil
import subprocess
from typing import Callable

from .backend import Package, PackageSource, PackageState
from .privilege import run_privileged
from .process import run_process


FLATHUB_ADD = ("--if-not-exists", "flathub", "https://dl.flathub.org/repo/flathub.flatpakrepo")


def _(text):
    return getattr(builtins, "_", str)(text)


class FlatpakBackend:
    """Expose configured Flatpak application remotes to the software catalog."""

    def __init__(self):
        self.last_operation_output = ""

    @classmethod
    def is_available(cls) -> bool:
        return shutil.which("flatpak") is not None

    @staticmethod
    def _query(arguments: list[str], *, timeout: float = 120, strict: bool = False) -> list[str]:
        try:
            result = subprocess.run(
                ["flatpak", *arguments], capture_output=True, text=True, timeout=timeout, check=False
            )
        except (OSError, subprocess.TimeoutExpired) as error:
            if strict:
                raise RuntimeError(str(error)) from error
            return []
        if strict and result.returncode:
            raise RuntimeError(result.stderr.strip() or _('Flatpak exited with status {status}.').format(status=result.returncode))
        return result.stdout.splitlines() if result.returncode == 0 else []

    def _remotes(self, scope: str, *, strict: bool = False) -> list[str]:
        return [remote["name"] for remote in self.list_remotes((scope,), strict=strict) if remote["enabled"]]

    def list_remotes(self, scopes=("system", "user"), *, strict: bool = True) -> list[dict[str, str | bool]]:
        """Return configured remotes with scope, URL and enabled state."""
        remotes = []
        for scope in scopes:
            for line in self._query(
                ["remotes", f"--{scope}", "--show-disabled", "--columns=name,title,url,options"], strict=strict,
            ):
                fields = line.split("\t", 3)
                if len(fields) < 3 or not fields[0].strip():
                    continue
                name, title, url = (field.strip() for field in fields[:3])
                options = fields[3] if len(fields) == 4 else ""
                remotes.append({
                    "name": name,
                    "title": title,
                    "url": url,
                    "scope": scope,
                    "enabled": "disabled" not in options.casefold().replace(",", " ").split(),
                })
        return remotes

    def _manage_remote(self, scope: str, arguments: list[str], *, progress_callback=None) -> bool:
        command = ["flatpak", arguments[0], *self._scope_args(scope), *arguments[1:]]
        callback = (lambda line: progress_callback(0.0, line)) if progress_callback else None
        if scope == "system":
            success, self.last_operation_output = run_privileged(
                command, timeout=600, output_callback=callback
            )
        else:
            success, self.last_operation_output = run_process(
                command, timeout=600, output_callback=callback
            )
        return success

    def add_flathub(self, *, scope: str = "system", progress_callback=None) -> bool:
        """Add the official Flathub remote while keeping signature verification enabled."""
        return self._manage_remote(
            scope,
            ["remote-add", *FLATHUB_ADD],
            progress_callback=progress_callback,
        )

    def set_remote_enabled(
        self, name: str, scope: str, enabled: bool, *, progress_callback=None
    ) -> bool:
        option = "--enable" if enabled else "--disable"
        return self._manage_remote(
            scope, ["remote-modify", option, name], progress_callback=progress_callback
        )

    def remove_remote(self, name: str, scope: str, *, progress_callback=None) -> bool:
        # Deliberately omit --force: Flatpak refuses removal while installed apps use this remote.
        return self._manage_remote(
            scope, ["remote-delete", name], progress_callback=progress_callback
        )

    @staticmethod
    def _scope_args(scope: str) -> list[str]:
        return ["--user" if scope == "user" else "--system"]

    @staticmethod
    def _category(app_id: str, display_name: str, description: str) -> str:
        text = f"{app_id} {display_name} {description}".casefold()
        if any(word in text for word in ("browser", "web", "mail", "internet", "chat", "messaging")):
            return "internet"
        if any(word in text for word in ("office", "writer", "spreadsheet", "presentation", "document")):
            return "office"
        if any(word in text for word in ("image", "photo", "drawing", "design", "graphics")):
            return "graphics"
        if any(word in text for word in ("video", "audio", "music", "media", "player")):
            return "multimedia"
        if any(word in text for word in ("game", "gaming")):
            return "games"
        if any(word in text for word in ("developer", "development", "code", "ide")):
            return "development"
        return "utilities"

    def _installed(self, scopes=("system", "user"), *, strict=False) -> dict[tuple[str, str], dict[str, str]]:
        installed = {}
        for scope in scopes:
            lines = self._query(
                ["list", "--app", *self._scope_args(scope), "--columns=application,name,version,origin,installation"],
                strict=strict,
            )
            for line in lines:
                fields = line.split("\t")
                if len(fields) < 4:
                    continue
                app_id, name, version, remote = fields[:4]
                installation = fields[4] if len(fields) > 4 else scope
                installed[(scope, app_id)] = {
                    "name": name,
                    "version": version,
                    "remote": remote,
                    "installation": installation or scope,
                }
        return installed

    def installed_app_ids(self, scope: str) -> set[str]:
        return {app_id for installation, app_id in self._installed((scope,))}

    def installed_applications(self):
        return self._installed(strict=True)

    def installed_app_refs(self, scope: str) -> set[str]:
        lines = self._query(["list", "--app", *self._scope_args(scope), "--columns=ref"], strict=True)
        refs = {line.strip().removeprefix("app/") for line in lines}
        return {
            f"app/{ref}" for ref in refs if re.fullmatch(r"[A-Za-z0-9._-]+/[A-Za-z0-9_-]+/[A-Za-z0-9._-]+", ref)
        }

    def get_all_packages(self, *, cached: bool = False, strict: bool = False) -> list[Package]:
        installed = self._installed()
        packages: dict[tuple[str, str], Package] = {}
        for scope in ("system", "user"):
            scope_args = self._scope_args(scope)
            for remote in self._remotes(scope, strict=strict):
                lines = self._query(
                    [
                        "remote-ls",
                        "--app",
                        *scope_args,
                        *(["--cached"] if cached else []),
                        "--columns=application,name,version,description,origin",
                        remote,
                    ],
                    timeout=300, strict=strict,
                )
                for line in lines:
                    fields = line.split("\t", 4)
                    if len(fields) < 2:
                        continue
                    app_id = fields[0].strip()
                    if not app_id or not "." in app_id:
                        continue
                    display_name = fields[1].strip() or app_id
                    version = fields[2].strip() if len(fields) > 2 else ""
                    description = fields[3].strip() if len(fields) > 3 else ""
                    origin = fields[4].strip() if len(fields) > 4 else remote
                    installed_info = installed.get((scope, app_id))
                    package = Package(
                        name=app_id,
                        version=version,
                        description=description,
                        short_description=display_name,
                        state=PackageState.INSTALLED if installed_info else PackageState.NOT_INSTALLED,
                        installed_version=installed_info["version"] if installed_info else "",
                        available_version=version,
                        source=PackageSource.FLATPAK,
                        repository=origin or remote,
                        category=self._category(app_id, display_name, description),
                        backend_id="flatpak",
                        backend_name="Flatpak",
                        custom_data={"remote": remote, "installation": scope},
                    )
                    key = (scope, app_id)
                    existing = packages.get(key)
                    if existing is None or installed_info:
                        packages[key] = package

        for (scope, app_id), installed_info in installed.items():
            key = (scope, app_id)
            if key not in packages:
                packages[key] = Package(
                    name=app_id,
                    version=installed_info["version"],
                    short_description=installed_info["name"] or app_id,
                    state=PackageState.INSTALLED,
                    installed_version=installed_info["version"],
                    source=PackageSource.FLATPAK,
                    repository=installed_info["remote"],
                    category=self._category(app_id, installed_info["name"], ""),
                    backend_id="flatpak",
                    backend_name="Flatpak",
                    custom_data={"remote": installed_info["remote"], "installation": scope},
                )
        merged: dict[str, Package] = {}
        for package in packages.values():
            previous = merged.get(package.name)
            if previous is None or (package.is_installed and not previous.is_installed):
                merged[package.name] = package
        return list(merged.values())

    def get_updates(self, scope: str) -> list[Package]:
        if scope not in ("system", "user"):
            raise ValueError(scope)
        installed = self._installed((scope,), strict=True)
        if not installed:
            return []
        updates = []
        seen = set()
        lines = self._query(
            [
                "remote-ls",
                "--app",
                "--updates",
                *self._scope_args(scope),
                "--columns=application,name,version,description,origin",
            ],
            timeout=300, strict=True,
        )
        for line in lines:
            fields = line.split("\t", 4)
            if len(fields) < 2:
                continue
            app_id = fields[0].strip()
            if app_id in seen:
                continue
            info = installed.get((scope, app_id))
            if not info:
                continue
            seen.add(app_id)
            display_name = fields[1].strip() or info["name"] or app_id
            version = fields[2].strip() if len(fields) > 2 else ""
            description = fields[3].strip() if len(fields) > 3 else ""
            remote = fields[4].strip() if len(fields) > 4 else info["remote"]
            updates.append(
                Package(
                    name=app_id,
                    version=version,
                    installed_version=info["version"],
                    available_version=version,
                    short_description=display_name,
                    description=description,
                    state=PackageState.UPDATE_AVAILABLE,
                    source=PackageSource.FLATPAK,
                    repository=remote,
                    category=self._category(app_id, display_name, description),
                    backend_id="flatpak",
                    custom_data={"remote": remote, "installation": scope},
                )
            )
        return updates

    def _operate(self, arguments: list[str], *, progress_callback=None, timeout: float = 1800) -> bool:
        callback = (lambda line: progress_callback(0.0, line)) if progress_callback else None
        success, self.last_operation_output = run_process(
            ["flatpak", *arguments], timeout=timeout, output_callback=callback
        )
        return success

    def install_package(self, package: Package, progress_callback=None) -> bool:
        data = package.custom_data or {}
        return self.install_packages(
            [package.name], scope=data.get("installation", "system"),
            remote=data.get("remote", ""), progress_callback=progress_callback,
        )

    def install_packages(self, names: list[str], *, scope: str, remote: str, progress_callback=None) -> bool:
        if not remote:
            self.last_operation_output = _('No Flatpak remote is configured for this application.')
            return False
        return self._operate(
            ["install", "--noninteractive", "--assumeyes", *self._scope_args(scope), remote, *names],
            progress_callback=progress_callback,
        )

    def remove_package(self, package: Package, progress_callback=None) -> bool:
        data = package.custom_data or {}
        scope = data.get("installation", "system")
        return self._operate(
            ["uninstall", "--noninteractive", "--assumeyes", *self._scope_args(scope), package.name],
            progress_callback=progress_callback,
        )

    def remove_app_refs(self, refs: list[str], *, scope: str, progress_callback=None) -> bool:
        return self._operate(
            ["uninstall", "--noninteractive", "--assumeyes", "--app", "--no-related", *self._scope_args(scope), "--", *refs],
            progress_callback=progress_callback,
        )

    def update_package(self, package: Package, progress_callback=None) -> bool:
        data = package.custom_data or {}
        scope = data.get("installation", "system")
        return self._operate(
            ["update", "--noninteractive", "--assumeyes", *self._scope_args(scope), package.name],
            progress_callback=progress_callback,
        )

    def update_scopes(self) -> tuple[str, ...]:
        return tuple(scope for scope in ("system", "user") if self._remotes(scope))

    def update_all(self, progress_callback=None, *, scopes=None) -> bool:
        results = []
        for scope in self.update_scopes() if scopes is None else scopes:
            results.append(
                self._operate(
                    ["update", "--noninteractive", "--assumeyes", *self._scope_args(scope)],
                    progress_callback=progress_callback,
                )
            )
        return all(results) if results else True

    def refresh_sources(self, progress_callback=None) -> bool:
        results = []
        for scope in ("system", "user"):
            for remote in self._remotes(scope):
                results.append(
                    self._operate(
                        ["update", "--appstream", "--noninteractive", "--assumeyes", *self._scope_args(scope), remote],
                        progress_callback=progress_callback,
                        timeout=900,
                    )
                )
        return all(results) if results else True
