# SPDX-FileCopyrightText: 2026 Manuel Rosa
# SPDX-License-Identifier: GPL-3.0-or-later
"""SQLite-backed package catalog shared by supported package backends."""

from __future__ import annotations

import builtins
import json
import os
import re
import sqlite3
from pathlib import Path

from .core import AptBackend, FlatpakBackend, Package, PackageState
from .core import updates as update_service
from .core.update_history import remember


def _(text: str) -> str:
    return builtins._(text) if hasattr(builtins, "_") else text


def _cache_path() -> Path:
    root = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache"))
    return root / "acoros" / "software-center" / "packages.sqlite3"


class PackageCatalog:
    """Persist package metadata and read only the requested result page."""

    def __init__(self, path: Path | None = None):
        self.path = path or _cache_path()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.backends = {"apt": AptBackend()}
        if FlatpakBackend.is_available():
            self.backends["flatpak"] = FlatpakBackend()
        self.backend = self.backends["apt"]
        self._initialize_database()

    def sync_backends(self) -> None:
        """Refresh optional backend availability after a package installation."""
        if FlatpakBackend.is_available():
            self.backends.setdefault("flatpak", FlatpakBackend())
        else:
            self.backends.pop("flatpak", None)

    def _connect(self):
        connection = sqlite3.connect(self.path, timeout=15)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA synchronous=NORMAL")
        return connection

    def _initialize_database(self):
        with self._connect() as connection:
            connection.execute("PRAGMA journal_mode=WAL")
            columns = {row[1] for row in connection.execute("PRAGMA table_info(packages)")}
            migrated = bool(columns and "package_id" not in columns)
            if columns and "package_id" not in columns:
                connection.execute("DROP TABLE IF EXISTS package_search")
                connection.execute("DROP INDEX IF EXISTS packages_category_name")
                connection.execute("DROP INDEX IF EXISTS packages_installed_name")
                connection.execute("ALTER TABLE packages RENAME TO packages_legacy")
            connection.execute(
                """CREATE TABLE IF NOT EXISTS packages (
                    package_id TEXT PRIMARY KEY,
                    backend_id TEXT NOT NULL DEFAULT 'apt',
                    name TEXT NOT NULL,
                    version TEXT NOT NULL DEFAULT '',
                    description TEXT NOT NULL DEFAULT '',
                    summary TEXT NOT NULL DEFAULT '',
                    category TEXT NOT NULL DEFAULT 'utilities',
                    installed INTEGER NOT NULL DEFAULT 0,
                    update_available INTEGER NOT NULL DEFAULT 0,
                    update_only INTEGER NOT NULL DEFAULT 0,
                    installed_version TEXT NOT NULL DEFAULT '',
                    available_version TEXT NOT NULL DEFAULT '',
                    backend_data TEXT NOT NULL DEFAULT '{}'
                )"""
            )
            if "package_id" in columns and "update_only" not in columns:
                connection.execute("ALTER TABLE packages ADD COLUMN update_only INTEGER NOT NULL DEFAULT 0")
            connection.execute("CREATE INDEX IF NOT EXISTS packages_category_name ON packages(category, name)")
            connection.execute("CREATE INDEX IF NOT EXISTS packages_backend_id ON packages(backend_id, name)")
            connection.execute("CREATE INDEX IF NOT EXISTS packages_updates ON packages(update_available, name)")
            connection.execute("CREATE INDEX IF NOT EXISTS packages_name ON packages(name, package_id)")
            connection.execute("CREATE INDEX IF NOT EXISTS packages_installed ON packages(name) WHERE installed = 1")
            if "packages_legacy" in {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}:
                old_rows = connection.execute("SELECT * FROM packages_legacy").fetchall()
                connection.executemany(
                    """INSERT OR REPLACE INTO packages
                    (package_id, backend_id, name, version, description, summary, category, installed,
                     installed_version, available_version)
                    VALUES (?, 'apt', ?, ?, ?, ?, ?, ?, ?, ?)""",
                    [(f"apt:{row['name']}", row["name"], row["version"], row["description"], row["summary"],
                      row["category"], row["installed"], row["installed_version"], row["available_version"])
                     for row in old_rows],
                )
                connection.execute("DROP TABLE packages_legacy")
            search_exists = connection.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='package_search'"
            ).fetchone()
            if not search_exists or migrated:
                connection.execute("DROP TABLE IF EXISTS package_search")
                connection.execute("CREATE VIRTUAL TABLE package_search USING fts5(package_id UNINDEXED, name, summary, description)")
                connection.execute(
                    "INSERT INTO package_search(package_id, name, summary, description) "
                    "SELECT package_id, name, summary, description FROM packages"
                )

    @staticmethod
    def _package_id(package: Package) -> str:
        return f"{package.backend_id}:{package.name}"

    def is_empty(self) -> bool:
        with self._connect() as connection:
            return connection.execute("SELECT 1 FROM packages LIMIT 1").fetchone() is None

    def available_update_count(self) -> int:
        with self._connect() as connection:
            return connection.execute("SELECT COUNT(*) FROM packages WHERE update_available = 1").fetchone()[0]

    def _store_packages(self, packages: list[Package], *, backend_id: str | None = None, upsert_only: bool = False) -> int:
        rows = []
        for package in packages:
            summary = package.short_description or (package.description.splitlines()[0] if package.description else "")
            rows.append((self._package_id(package), package.backend_id, package.name, package.version,
                         package.description, summary, package.category, int(package.is_installed),
                         int(package.state is PackageState.UPDATE_AVAILABLE), package.installed_version,
                         package.available_version, json.dumps(package.custom_data or {})))
        with self._connect() as connection:
            if upsert_only:
                connection.executemany("DELETE FROM package_search WHERE package_id = ?", [(row[0],) for row in rows])
            elif backend_id is None:
                connection.execute("DELETE FROM packages")
                connection.execute("DELETE FROM package_search")
            else:
                connection.execute(
                    "DELETE FROM package_search WHERE package_id IN (SELECT package_id FROM packages WHERE backend_id = ?)",
                    (backend_id,),
                )
                connection.execute("DELETE FROM packages WHERE backend_id = ?", (backend_id,))
            connection.executemany(
                """INSERT OR REPLACE INTO packages
                (package_id, backend_id, name, version, description, summary, category, installed,
                 update_available, installed_version, available_version, backend_data)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""", rows,
            )
            connection.executemany(
                "INSERT INTO package_search(package_id, name, summary, description) VALUES (?, ?, ?, ?)",
                [(row[0], row[2], row[5], row[4]) for row in rows],
            )
        return len(rows)

    def ensure_apt_package(self, name: str) -> bool:
        if self.package(name) is not None:
            return True
        package = self.backends["apt"].get_package_info(name)
        if package is None or package.name != name:
            return False
        self._store_packages([package], upsert_only=True)
        return True

    def refresh_flatpak(self, *, cached_if_empty: bool = False) -> int:
        backend = self.backends.get("flatpak")
        if backend is None:
            return 0
        if cached_if_empty:
            with self._connect() as connection:
                if connection.execute("SELECT 1 FROM packages WHERE backend_id = 'flatpak' LIMIT 1").fetchone():
                    return 0
        packages = backend.get_all_packages(cached=cached_if_empty, strict=not cached_if_empty)
        return self._store_packages(packages, backend_id="flatpak") if packages or not cached_if_empty else 0

    def refresh(self) -> int:
        """Index current local APT metadata and configured Flatpak remotes."""
        self.sync_backends()
        packages = self.backends["apt"].get_all_packages()
        if "flatpak" in self.backends:
            packages.extend(self.backends["flatpak"].get_all_packages())
        if not packages:
            raise RuntimeError(_('No packages were found. Refresh APT lists or configure a Flatpak remote, then try again.'))
        count = self._store_packages(packages)
        self.backends["apt"]._all_packages_cache = None
        return count

    def refresh_sources(self, progress_callback=None, *, reindex=True, background=False) -> int:
        """Refresh repository metadata and optionally rebuild the local package index."""
        apt = self.backends["apt"]
        if not apt.refresh_repositories(progress_callback=progress_callback, background=background):
            raise RuntimeError(apt.last_operation_output or _('APT repository refresh failed.'))
        flatpak = self.backends.get("flatpak")
        if flatpak and not flatpak.refresh_sources(progress_callback=progress_callback):
            raise RuntimeError(flatpak.last_operation_output or _('Flatpak metadata refresh failed.'))
        return self.refresh() if reindex else 0

    def check_updates(self) -> int:
        updates: dict[str, Package] = {}
        results = update_service.check_updates(self.backends["apt"], self.backends.get("flatpak"))
        remember(results)
        errors = [f"{result.source}: {result.error}" for result in results if result.error is not None]
        if errors:
            raise RuntimeError("\n".join(errors))
        # The catalog shows one row per application, preferring the system copy.
        for result in results:
            for package in result.packages:
                updates.setdefault(self._package_id(package), package)
        with self._connect() as connection:
            connection.execute(
                "DELETE FROM package_search WHERE package_id IN "
                "(SELECT package_id FROM packages WHERE update_only = 1)"
            )
            connection.execute("DELETE FROM packages WHERE update_only = 1")
            connection.execute("UPDATE packages SET update_available = 0 WHERE update_available = 1")
            connection.executemany(
                """INSERT INTO packages (
                    package_id, backend_id, name, version, available_version, installed_version,
                    summary, description, category, backend_data, installed, update_available, update_only
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, 1, 1)
                ON CONFLICT(package_id) DO UPDATE SET
                    update_available = 1, version = excluded.version,
                    available_version = excluded.available_version,
                    installed_version = COALESCE(NULLIF(excluded.installed_version, ''), packages.installed_version),
                    backend_data = CASE WHEN excluded.backend_id = 'apt'
                                        THEN packages.backend_data ELSE excluded.backend_data END""",
                [(package_id, package.backend_id, package.name, package.version,
                  package.available_version or package.version, package.installed_version,
                  package.short_description, package.description, package.category,
                  json.dumps(package.custom_data or {})) for package_id, package in updates.items()],
            )
            connection.execute(
                "INSERT INTO package_search(package_id, name, summary, description) "
                "SELECT package_id, name, summary, description FROM packages WHERE update_only = 1"
            )
        return len(updates)

    def page(
        self, offset: int, limit: int, query: str = "", category: str = "All", include_flatpak: bool = True
    ) -> tuple[list[list[str]], int]:
        clauses: list[str] = []
        parameters: list[object] = []
        if category != "Updates":
            clauses.append("update_only = 0")
        if category == "Installed":
            clauses.append("installed = 1")
        elif category == "Updates":
            clauses.append("update_available = 1")
        elif category == "Flatpak":
            clauses.append("backend_id = 'flatpak'")
        elif category in {"Internet", "Office", "Graphics", "Multimedia", "Games", "Development", "System", "Utilities"}:
            clauses.append("category = ?")
            parameters.append(category.lower())
        if not include_flatpak and category not in {"Flatpak", "Updates"}:
            clauses.append("backend_id != 'flatpak'")
        if query.strip():
            tokens = re.findall(r"[\w.+-]+", query.casefold(), flags=re.UNICODE)
            if tokens:
                match = " AND ".join(f'"{token}"*' for token in tokens)
                clauses.append("package_id IN (SELECT package_id FROM package_search WHERE package_search MATCH ?)")
                parameters.append(match)
            else:
                clauses.append("name LIKE ? COLLATE NOCASE")
                parameters.append(f"%{query.strip()}%")
        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        with self._connect() as connection:
            total = connection.execute(f"SELECT COUNT(*) FROM packages{where}", parameters).fetchone()[0]
            records = connection.execute(
                f"SELECT package_id, name, backend_id, version, installed, update_available, summary, category "
                f"FROM packages{where} ORDER BY name, package_id LIMIT ? OFFSET ?", [*parameters, limit, offset]
            ).fetchall()
        rows = []
        for row in records:
            state = _("Update available") if row["update_available"] else (_("Installed") if row["installed"] else _("Available"))
            rows.append([
                row["name"], row["version"], state, row["summary"],
                _("APT") if row["backend_id"] == "apt" else _("Flatpak"), row["category"],
            ])
        return rows, total

    def package(self, name: str, backend_id: str = "apt") -> Package | None:
        package_id = f"{backend_id}:{name}"
        with self._connect() as connection:
            row = connection.execute("SELECT * FROM packages WHERE package_id = ?", (package_id,)).fetchone()
        if row is None:
            return None
        state = (PackageState.UPDATE_AVAILABLE if row["update_available"] else
                 PackageState.INSTALLED if row["installed"] else PackageState.NOT_INSTALLED)
        return Package(name=row["name"], version=row["version"], description=row["description"],
                       short_description=row["summary"], category=row["category"], state=state,
                       installed_version=row["installed_version"], available_version=row["available_version"],
                       backend_id=row["backend_id"], custom_data=json.loads(row["backend_data"] or "{}"))

    def set_installed(self, name: str, installed: bool, backend_id: str = "apt") -> None:
        package_id = f"{backend_id}:{name}"
        with self._connect() as connection:
            removed = connection.execute(
                "DELETE FROM packages WHERE package_id = ? AND update_only = 1", (package_id,)
            )
            if removed.rowcount:
                connection.execute("DELETE FROM package_search WHERE package_id = ?", (package_id,))
            connection.execute(
                "UPDATE packages SET installed = ?, update_available = 0, "
                "installed_version = CASE WHEN ? THEN installed_version ELSE '' END WHERE package_id = ?",
                (int(installed), installed, package_id),
            )

    def reconcile_flatpak_removal(self, name, installations):
        for scope in ("system", "user"):
            info = installations.get((scope, name))
            if info is not None:
                package = self.package(name, "flatpak")
                if package is not None:
                    package.state = PackageState.INSTALLED
                    package.installed_version = info["version"]
                    package.version = info["version"] or package.version
                    package.custom_data = {"installation": scope, "remote": info["remote"]}
                    self._store_packages([package], upsert_only=True)
                return
        self.set_installed(name, False, "flatpak")
