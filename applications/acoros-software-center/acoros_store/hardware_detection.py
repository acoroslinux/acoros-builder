# SPDX-License-Identifier: GPL-3.0-or-later
"""Match local hardware and kernel firmware requests to Debian packages."""

import os
import platform
import re
import subprocess
from collections import defaultdict
from dataclasses import dataclass, field
from fnmatch import fnmatchcase
from pathlib import Path


PHYSICAL_BUSES = {
    "pci", "usb", "sdio", "platform", "i2c", "spi", "acpi", "serio", "hid",
    "amba", "mdio_bus", "bcma", "ssb", "auxiliary", "pcmcia", "mhi", "soundwire",
    "scsi", "thunderbolt", "wmi", "firewire", "vio", "mmc", "mcb", "rpmsg", "slimbus",
}
DEBIAN_SUITES = {
    "bookworm": "bookworm", "daedalus": "bookworm",
    "trixie": "trixie", "excalibur": "trixie",
    "forky": "forky", "freia": "forky",
    "sid": "sid", "ceres": "sid", "unstable": "sid", "testing": "sid",
}
FIRMWARE_MODULES = {
    "firmware-iwlwifi": ("iwlwifi",),
    "firmware-amd-graphics": ("amdgpu", "radeon"),
    "firmware-realtek": ("r8169", "r8152", "rtl8xxxu", "rtl8192*", "rtl8723*", "rtl8821*", "rtw88*", "rtw89*"),
    "firmware-atheros": ("ath9k_htc", "ath10k*", "ath11k*", "ath12k*"),
    "firmware-brcm80211": ("brcmsmac", "brcmfmac"),
    "firmware-mediatek": ("mt76*", "mt79*"),
    "firmware-sof-signed": ("snd_sof_pci_intel_*",),
    "firmware-bnx2": ("bnx2",),
    "firmware-bnx2x": ("bnx2x",),
    "firmware-qlogic": ("qla2xxx",),
    "firmware-b43-installer": ("b43",),
    "firmware-b43legacy-installer": ("b43legacy",),
}
NVIDIA_DRIVER = re.compile(r"nvidia-(?:driver|open-driver|tesla(?:-[0-9]+)?-driver|legacy-[0-9]+xx-driver)")
PACKAGE_NAME = re.compile(r"[a-z0-9][a-z0-9+.-]+")
MODULE_NAME = re.compile(r"[a-zA-Z0-9_-]+")
FIRMWARE_NAME = re.compile(r"[a-zA-Z0-9_+./-]+")
SYSTEM_ENV = {**os.environ, "LC_ALL": "C"}


@dataclass
class HardwareReport:
    # Firmware requests, matching kernel modules, and packages matched by device IDs.
    missing: dict[str, set[str]] = field(default_factory=dict)
    modules: dict[str, set[str]] = field(default_factory=dict)
    aliases: set[str] = field(default_factory=set)
    microcode: set[str] = field(default_factory=set)
    nvidia: str | None = None
    nvidia_unresolved: bool = False

    def packages(self):
        names = self.missing.keys() | self.modules.keys() | self.aliases | self.microcode
        if self.nvidia:
            names.add(self.nvidia)
        return sorted(names)


def _read(path):
    try:
        return path.read_text(errors="replace").strip()
    except OSError:
        return ""


def _command(args, timeout=5):
    try:
        return subprocess.run(
            args, capture_output=True, text=True, errors="replace", timeout=timeout,
            cwd="/", env=SYSTEM_ENV,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None


def _output(args, timeout=5):
    result = _command(args, timeout)
    return result.stdout if result is not None and result.returncode == 0 else ""


def _hardware_inventory(sys_bus, modprobe):
    aliases = set()
    unbound = set()
    modules = set()
    nvidia_ids = set()
    for devices in sys_bus.glob("*/devices"):
        bus = devices.parent.name
        for device in devices.glob("*"):
            alias = _read(device / "modalias")
            valid_alias = ":" in alias and "\n" not in alias and not alias.startswith("-")
            if valid_alias:
                aliases.add(alias)
            driver = device / "driver"
            try:
                module = (driver / "module").readlink().name if (driver / "module").is_symlink() else driver.readlink().name
            except OSError:
                module = ""
            if MODULE_NAME.fullmatch(module):
                modules.add(module.replace("-", "_"))
            elif not module and valid_alias and bus in PHYSICAL_BUSES:
                unbound.add(alias)
            if bus == "pci" and _read(device / "vendor") == "0x10de" and _read(device / "class").startswith("0x03"):
                device_id = _read(device / "device")
                if re.fullmatch(r"0x[0-9a-f]{4}", device_id):
                    nvidia_ids.add(device_id[2:])

    if modprobe.is_file():
        for alias in sorted(unbound):
            matches = _output([str(modprobe), "--resolve-alias", "--", alias], timeout=2).split()
            candidates = {match.replace("-", "_") for match in matches if MODULE_NAME.fullmatch(match)}
            if len(candidates) == 1:
                modules.update(candidates)
    return aliases, modules, nvidia_ids


def _firmware_name(path):
    for prefix in ("usr/lib/firmware/", "lib/firmware/"):
        if path.startswith(prefix):
            path = path.removeprefix(prefix)
            break
    if not FIRMWARE_NAME.fullmatch(path) or Path(path).is_absolute() or ".." in path.split("/"):
        return ""
    for suffix in (".zst", ".xz"):
        if path.endswith(suffix):
            return path.removesuffix(suffix)
    return path


def _firmware_map(data_dir, architecture, suite):
    paths = sorted({
        path for arch in {architecture, "all"} if arch
        for path in data_dir.glob(f"Fw-Contents-{arch}-{suite}-*")
    })
    mapping = defaultdict(set)
    for path in paths:
        for line in _read(path).splitlines():
            fields = line.split()
            if len(fields) != 2 or not fields[0].startswith(("usr/lib/firmware/", "lib/firmware/")):
                continue
            name = _firmware_name(fields[0])
            if name:
                packages = (entry.rsplit("/", 1)[-1] for entry in fields[1].split(","))
                mapping[name].update(package for package in packages if PACKAGE_NAME.fullmatch(package))
    return mapping


def _firmware_present(name, roots, release):
    return any(
        (root / directory / (name + suffix)).is_file()
        for root in roots for directory in (f"updates/{release}", "updates", release, "")
        for suffix in ("", ".zst", ".xz")
    )


def _firmware_files(module, modinfo):
    if not modinfo.is_file():
        return set()
    return {
        name for line in _output([str(modinfo), "-F", "firmware", "--", module], timeout=2).splitlines()
        if (name := _firmware_name(line.strip()))
    }


def _firmware_providers(name, mapping):
    if name.startswith("b43/"):
        return {"firmware-b43-installer"}
    if name.startswith("b43legacy/"):
        return {"firmware-b43legacy-installer"}
    return mapping.get(name, set())


def _firmware_requests(kernel_log):
    patterns = (
        r"\bDirect firmware load for (\S+) failed with error -2(?:\s|$)",
        r"\bfirmware: failed to load (\S+) \(-2\)",
    )
    return {name for pattern in patterns for path in re.findall(pattern, kernel_log) if (name := _firmware_name(path))}


def _detect_firmware(report, modules, firmware_map, modinfo, present, kernel_log, suite):
    for name in sorted(_firmware_requests(kernel_log)):
        packages = _firmware_providers(name, firmware_map)
        if len(packages) == 1 and not present(name):
            report.missing.setdefault(next(iter(packages)), set()).add(name)

    for module in sorted(modules):
        files = _firmware_files(module, modinfo)
        if any(present(name) for name in files):
            continue
        packages = {package for name in files for package in _firmware_providers(name, firmware_map)}
        if not packages:
            packages = {
                package for package, patterns in FIRMWARE_MODULES.items()
                if any(fnmatchcase(module, pattern) for pattern in patterns)
            }
            if suite == "bookworm" and packages == {"firmware-mediatek"}:
                packages = {"firmware-misc-nonfree"}
        # A driver may declare firmware for multiple hardware revisions. Only use
        # declarations as a suggestion when they identify a single package.
        if len(packages) == 1:
            report.modules.setdefault(next(iter(packages)), set()).add(module)


def _lookup_hardware(aliases, lookup):
    if not aliases or not lookup.is_file():
        return set()
    return {
        name for name in _output([str(lookup), *sorted(aliases)], timeout=25).splitlines()
        if PACKAGE_NAME.fullmatch(name)
        and name != "raspi-firmware"
        and (name.startswith(("firmware-", "printer-driver-")) or name.endswith(("-dkms", "-firmware")))
        and not (name.startswith("nvidia-") and name.endswith("-dkms"))
    }


def _nvidia_recommendation(device_ids, detector):
    if not detector.is_file():
        return "nvidia-detect"
    recommendations = set()
    for device_id in sorted(device_ids):
        result = _output([str(detector), device_id])
        recommendation = re.search(
            r"^It is recommended to install the\n[ \t]+([a-z0-9-]+)\npackage\.$",
            result, re.MULTILINE,
        )
        if not recommendation or not NVIDIA_DRIVER.fullmatch(recommendation[1]):
            return None
        recommendations.add(recommendation[1])
    return recommendations.pop() if len(recommendations) == 1 else None


def _cpu_microcode(cpu_info):
    if re.search(r"^flags\s*:.*\bhypervisor\b", cpu_info, re.MULTILINE):
        return set()
    vendors = set(re.findall(r"^vendor_id\s*:\s*(\w+)", cpu_info, re.MULTILINE))
    packages = {"GenuineIntel": "intel-microcode", "AuthenticAMD": "amd64-microcode"}
    return {packages[vendor] for vendor in vendors & packages.keys()}


def scan_hardware(
    sys_bus=Path("/sys/bus"), detector=Path("/usr/bin/nvidia-detect"),
    modprobe=Path("/sbin/modprobe"), modinfo=Path("/sbin/modinfo"),
    lookup=Path("/usr/bin/isenkram-lookup"), data_dir=Path("/usr/share/isenkram"),
    firmware_roots=(Path("/lib/firmware"),), cpu_info=Path("/proc/cpuinfo"),
):
    report = HardwareReport()
    aliases, modules, nvidia_ids = _hardware_inventory(sys_bus, modprobe)
    architecture = _output(["/usr/bin/dpkg", "--print-architecture"]).strip()
    try:
        os_release = platform.freedesktop_os_release()
    except OSError:
        os_release = {}
    codename = os_release.get("DEBIAN_CODENAME") or os_release.get("VERSION_CODENAME")
    suite = DEBIAN_SUITES.get(codename, "sid")
    firmware_map = _firmware_map(data_dir, architecture, suite)
    if not firmware_map and suite not in {"bookworm", "trixie", "sid"}:
        firmware_map = _firmware_map(data_dir, architecture, "sid")
    release = platform.release()

    def present(name):
        return _firmware_present(name, firmware_roots, release)

    _detect_firmware(
        report, modules, firmware_map, modinfo, present, _output(["/usr/bin/dmesg", "--color=never"]), suite,
    )
    report.aliases = _lookup_hardware(aliases, lookup)
    if architecture in {"i386", "amd64"}:
        report.microcode = _cpu_microcode(_read(cpu_info))
    if nvidia_ids:
        report.nvidia = _nvidia_recommendation(nvidia_ids, detector)
        report.nvidia_unresolved = report.nvidia is None
    return report
