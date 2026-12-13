"""Persist build output and highlight important lines in the terminal."""

import logging
import os
from pathlib import Path
import re
import selectors
import sys
import tempfile
import threading
import time
from collections import Counter
from datetime import datetime, timezone


_ANSI = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
_CREDENTIALS = re.compile(r"(://)[^/\s@]+@", re.IGNORECASE)
_SECRET = re.compile(
    r"(\b(?:proxy-authorization|authorization|password|passwd|(?:access[_-]?)?token|api[_-]?key)\s*[:=]\s*).+",
    re.IGNORECASE,
)
_ERROR = re.compile(
    r"^(?:❌|E:\s|(?:\S+:\s+)?(?:fatal|critical|error)\b|traceback\b)|"
    r"\b(?:permission denied|no space left on device|failed with exit (?:code|status))\b",
    re.IGNORECASE,
)
_WARNING = re.compile(r"^(?:⚠|W:\s|(?:\S+:\s+)?warn(?:ing)?\b)", re.IGNORECASE)
_PHASE = re.compile(r"^(?:[=]{4,}|\[?(?:build )?phase\b|⚓|🚀|🔍)|^\[[^]]+\]\s+🚀", re.IGNORECASE)
_SUCCESS = re.compile(r"^(?:✅|✓|🎉|success\b)", re.IGNORECASE)
_COLORS = {"ERROR": "1;31", "WARNING": "1;33", "PHASE": "1;36", "SUCCESS": "1;32"}


def _severity(line):
    line = line.lstrip()
    for level, pattern in (("ERROR", _ERROR), ("WARNING", _WARNING), ("PHASE", _PHASE), ("SUCCESS", _SUCCESS)):
        if pattern.search(line):
            return level
    return "INFO"


def _timestamp():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


class _BuildOutput:
    def __init__(self, path, stream):
        self.path = path
        self.stream = stream
        self.counts = Counter()
        self.stop = threading.Event()
        self.original = {}
        self.terminal = {}
        self.colors = {}
        self.readers = {}
        self.console_failed = set()
        self.log_failed = False

    def _console(self, channel, line, level):
        if channel in self.console_failed:
            return
        if level != "INFO":
            line = f"[{level}] {line}"
        if self.colors[channel] and level in _COLORS:
            line = f"\x1b[{_COLORS[level]}m{line}\x1b[0m"
        try:
            # APT can temporarily disable the terminal's LF-to-CRLF conversion.
            ending = "\r\n" if self.terminal[channel] else "\n"
            data = memoryview((line + ending).encode("utf-8", errors="backslashreplace"))
            while data:
                data = data[os.write(self.original[channel], data):]
        except OSError:
            self.console_failed.add(channel)

    def _record(self, channel, data):
        line = _ANSI.sub("", data.removesuffix(b"\r").decode("utf-8", errors="replace"))
        line = _SECRET.sub(r"\1[redacted]", _CREDENTIALS.sub(r"\1[redacted]@", line))
        level = _severity(line)
        if level in {"ERROR", "WARNING"}:
            self.counts[level] += 1
        self._console(channel, line, level)
        if not self.log_failed:
            source = "stderr" if channel == 2 else "stdout"
            try:
                self.stream.write(f"{_timestamp()} {level:<7} {source} | {line}\n")
            except OSError:
                self.log_failed = True
                self._console(2, "Could not continue writing the build log.", "WARNING")

    def _relay(self):
        buffers = {1: b"", 2: b""}
        drain_deadline = None
        with selectors.DefaultSelector() as selector:
            for channel, reader in self.readers.items():
                selector.register(reader, selectors.EVENT_READ, channel)
            while selector.get_map():
                events = selector.select(timeout=0.1)
                if self.stop.is_set():
                    # A child which outlives the build may still hold a writer.
                    if drain_deadline is None:
                        drain_deadline = time.monotonic() + 2
                    if not events or time.monotonic() >= drain_deadline:
                        break
                for key, _ in events:
                    channel = key.data
                    chunk = os.read(key.fd, 65536)
                    if not chunk:
                        selector.unregister(key.fd)
                        continue
                    data = buffers[channel] + chunk
                    # Preserve a trailing CR until we know if the next read begins with LF.
                    *lines, buffers[channel] = re.split(rb"\r\n|\n|\r(?!\Z)", data)
                    for line in lines:
                        self._record(channel, line)
                    if len(buffers[channel]) >= 65536:
                        self._record(channel, buffers[channel])
                        buffers[channel] = b""
            for channel, data in buffers.items():
                if data:
                    self._record(channel, data)

    def run(self, action):
        root = logging.getLogger()
        old_level = root.level
        handler = logging.StreamHandler(sys.stderr)
        handler.setFormatter(logging.Formatter("%(levelname)s [%(name)s] %(message)s"))
        relay = None
        result = 1
        try:
            for index, console in ((1, sys.stdout), (2, sys.stderr)):
                console.flush()
                console.reconfigure(line_buffering=True)
                self.original[index] = os.dup(index)
                self.terminal[index] = os.isatty(index)
                self.colors[index] = self.terminal[index] and "NO_COLOR" not in os.environ
                reader, writer = os.pipe()
                self.readers[index] = reader
                try:
                    os.dup2(writer, index)
                finally:
                    os.close(writer)
            relay = threading.Thread(target=self._relay, name="build-log-output")
            relay.start()
            root.addHandler(handler)
            root.setLevel(logging.INFO)
            print(f"Build log: {self.path}")
            try:
                result = action() or 0
            except SystemExit as error:
                result = error.code if isinstance(error.code, int) else 1 if error.code else 0
                if error.code and not isinstance(error.code, int):
                    print(error.code, file=sys.stderr)
            except KeyboardInterrupt:
                print("Warning: Build interrupted.", file=sys.stderr)
                result = 130
            except Exception:
                root.exception("Unhandled build error")
            print(f"Build command exited with status {result}.", file=sys.stderr if result else sys.stdout)
        finally:
            root.removeHandler(handler)
            root.setLevel(old_level)
            sys.stdout.flush()
            sys.stderr.flush()
            for channel, original in self.original.items():
                os.dup2(original, channel)
            self.stop.set()
            if relay is not None:
                relay.join()
                summary = (
                    f"Build log: {self.path} "
                    f"({self.counts['ERROR']} error lines, {self.counts['WARNING']} warning lines)"
                )
                self._console(2 if result else 1, summary, "ERROR" if result else "INFO")
            for fd in (*self.original.values(), *self.readers.values()):
                os.close(fd)
        return result


def run_with_build_log(action, output_directory: Path):
    directory = output_directory / "logs"
    try:
        directory.mkdir(parents=True, exist_ok=True)
        prefix = datetime.now(timezone.utc).strftime("build-%Y%m%d-%H%M%S-")
        fd, name = tempfile.mkstemp(prefix=prefix, suffix=".log", dir=directory)
    except OSError as error:
        print(f"Warning: Could not create the build log: {error}", file=sys.stderr)
        return action()
    with os.fdopen(fd, "w", encoding="utf-8", buffering=1) as stream:
        if os.geteuid() == 0:
            try:
                os.fchown(stream.fileno(), int(os.environ["SUDO_UID"]), int(os.environ["SUDO_GID"]))
            except (KeyError, ValueError, OSError):
                pass
        return _BuildOutput(Path(name), stream).run(action)
