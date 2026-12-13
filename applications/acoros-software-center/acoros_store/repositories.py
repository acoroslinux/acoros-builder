# SPDX-FileCopyrightText: 2026 Manuel Rosa
# SPDX-License-Identifier: GPL-3.0-or-later
"""Read APT sources and prepare repository changes for the privileged helper."""

from __future__ import annotations

import builtins
import base64
import hashlib
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit, urlunsplit

from .core.privilege import run_privileged
from .i18n import get_current_language


APT_ROOT = Path("/etc/apt")
SOURCE_HELPER = "/usr/libexec/acoros-apt-sources"
MAX_BYTES = 256 * 1024


def _(text):
    return getattr(builtins, "_", str)(text)


def _read_limited(path: Path) -> bytes:
    if not path.is_file():
        raise ValueError(_('Select a regular file.'))
    with path.open("rb") as stream:
        content = stream.read(MAX_BYTES + 1)
    if len(content) > MAX_BYTES:
        raise ValueError(_('The file is larger than 256 KiB.'))
    return content


def read_apt_source(name: str) -> tuple[str, str]:
    content = _read_limited(APT_ROOT / name)
    return content.decode("utf-8"), hashlib.sha256(content).hexdigest()


def _write_apt_configuration(request: dict) -> str:
    success, output = run_privileged(
        [SOURCE_HELPER, f"--language={get_current_language()}"], input_text=json.dumps(request), timeout=180,
    )
    if not success:
        raise RuntimeError(output or _('Could not save the APT configuration.'))
    return output.strip()


def save_apt_source(name: str, text: str, previous_digest: str | None) -> None:
    _write_apt_configuration({
        "operation": "save-source", "name": name, "text": text, "previous_digest": previous_digest,
    })


def inspect_signing_key(path: Path) -> tuple[str, bytes]:
    """Return one public key and its fingerprint from a user-selected file."""
    data = _read_limited(path)
    with TemporaryDirectory(prefix="acoros-key-") as home:
        def gpg(*args, input_data=None):
            return subprocess.run(
                ["/usr/bin/gpg", "--no-options", "--no-autostart", "--batch", "--homedir", home, *args],
                input=input_data, capture_output=True, check=True, timeout=15,
            ).stdout

        try:
            public_key = gpg("--import-options", "import-export", "--import", input_data=data)
            primary = False
            fingerprints = []
            listing = gpg("--with-colons", "--show-keys", input_data=public_key)
            for record in listing.decode("utf-8").splitlines():
                fields = record.split(":")
                if fields[0] == "pub":
                    primary = True
                elif fields[0] == "fpr" and primary:
                    fingerprints.append(fields[9])
                    primary = False
            if len(fingerprints) != 1:
                raise ValueError(_('Select a file containing exactly one OpenPGP public key.'))
            return fingerprints[0], public_key
        except subprocess.CalledProcessError as error:
            raise ValueError(_('The file could not be imported as an OpenPGP key.')) from error


def save_signing_key(key: bytes) -> str:
    _write_apt_configuration({"operation": "save-key", "key": base64.b64encode(key).decode("ascii")})
    return f"/etc/apt/keyrings/acoros-{hashlib.sha256(key).hexdigest()}.gpg"


def _safe_uri(value: str) -> str:
    parts = urlsplit(value)
    if not parts.scheme or not parts.netloc or "@" not in parts.netloc:
        return value
    host = parts.netloc.rsplit("@", 1)[1]
    return urlunsplit((parts.scheme, host, parts.path, parts.query, parts.fragment))


def list_apt_sources(root: Path = APT_ROOT) -> list[dict[str, str | bool]]:
    """Return active and disabled entries from classic and deb822 APT files."""
    files = [root / "sources.list"]
    sources_dir = root / "sources.list.d"
    if sources_dir.is_dir():
        files.extend(sorted((*sources_dir.glob("*.list"), *sources_dir.glob("*.sources"))))

    entries: list[dict[str, str | bool]] = []
    for path in files:
        try:
            contents = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        location = path.relative_to(root).as_posix()
        if path.suffix == ".sources":
            for stanza in contents.split("\n\n"):
                fields: dict[str, str] = {}
                for line in stanza.splitlines():
                    if line[:1].isspace() and fields:
                        fields[next(reversed(fields))] += " " + line.strip()
                    elif ":" in line and not line.lstrip().startswith("#"):
                        key, value = line.split(":", 1)
                        fields[key.casefold()] = value.strip()
                uris = " ".join(_safe_uri(uri) for uri in fields.get("uris", "").split())
                suites = fields.get("suites", "")
                if uris and suites:
                    entries.append({
                        "file": path.name,
                        "path": location,
                        "detail": f"{uris} · {suites}",
                        "enabled": fields.get("enabled", "yes").casefold() != "no",
                    })
        else:
            for line in contents.splitlines():
                stripped = line.strip()
                enabled = not stripped.startswith("#")
                if not enabled:
                    stripped = stripped[1:].lstrip()
                if stripped.startswith(("deb ", "deb-src ")):
                    tokens = stripped.split()
                    index = 1
                    if index < len(tokens) and tokens[index].startswith("["):
                        while index < len(tokens) and not tokens[index].endswith("]"):
                            index += 1
                        index += 1
                    if index + 1 < len(tokens):
                        detail = f"{_safe_uri(tokens[index])} · {tokens[index + 1]}"
                    else:
                        detail = path.name
                    entries.append({"file": path.name, "path": location, "detail": detail, "enabled": enabled})
    return entries
