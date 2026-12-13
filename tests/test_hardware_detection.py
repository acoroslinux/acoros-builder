from pathlib import Path

import pytest


@pytest.fixture
def detection(monkeypatch):
    applications = Path(__file__).resolve().parents[1] / "applications" / "acoros-software-center"
    monkeypatch.syspath_prepend(str(applications))
    from acoros_store import hardware_detection

    return hardware_detection


def test_firmware_mapping_uses_exact_files_and_prefers_kernel_requests(detection, tmp_path, monkeypatch):
    data = tmp_path / "Fw-Contents-all-trixie-non-free-firmware"
    data.write_text(
        "usr/lib/firmware/radio/current.bin.zst non-free-firmware/kernel/firmware-radio\n"
        "usr/lib/firmware/radio/legacy.bin non-free-firmware/kernel/firmware-old-radio\n"
        "usr/lib/firmware/radio/current.bin.extra non-free-firmware/kernel/firmware-other\n"
        "lib/firmware/storage/adapter.bin non-free-firmware/kernel/firmware-storage\n"
    )
    (tmp_path / "Fw-Contents-all-bookworm-main").write_text(
        "lib/firmware/radio/current.bin kernel/firmware-wrong-suite\n"
    )
    modinfo = tmp_path / "modinfo"
    modinfo.touch()
    declared = {"radio": "radio/current.bin\nradio/legacy.bin", "storage": "storage/adapter.bin"}
    monkeypatch.setattr(detection, "_output", lambda args, **kwargs: declared[args[-1]])
    report = detection.HardwareReport()
    detection._detect_firmware(
        report, {"radio", "storage"}, detection._firmware_map(tmp_path, "amd64", "trixie"),
        modinfo, lambda name: name == "radio/legacy.bin",
        "radio: Direct firmware load for radio/current.bin failed with error -2\n"
        "radio: Direct firmware load for radio/current.bin.extra failed with error -110\n",
        "trixie",
    )
    assert report.missing == {"firmware-radio": {"radio/current.bin"}}
    assert report.modules == {"firmware-storage": {"storage"}}


def test_unbound_device_and_ambiguous_kernel_aliases(detection, tmp_path, monkeypatch):
    for bus, alias in (
        ("spi", "spi:camera"), ("pci", "pci:ambiguous"), ("virtio", "virtio:v00000001d*"),
    ):
        device = tmp_path / bus / "devices" / "device"
        device.mkdir(parents=True)
        (device / "modalias").write_text(alias)
    modprobe = tmp_path / "modprobe"
    modprobe.touch()
    candidates = {"spi:camera": "camera_sensor\n", "pci:ambiguous": "first\nsecond\n"}
    monkeypatch.setattr(detection, "_output", lambda args, **kwargs: candidates[args[-1]])
    aliases, modules, nvidia_ids = detection._hardware_inventory(tmp_path, modprobe)
    assert aliases == {"spi:camera", "pci:ambiguous", "virtio:v00000001d*"}
    assert modules == {"camera_sensor"}
    assert nvidia_ids == set()


def test_device_metadata_preserves_dedicated_driver_checks(detection, tmp_path, monkeypatch):
    lookup = tmp_path / "isenkram-lookup"
    lookup.touch()
    monkeypatch.setattr(
        detection, "_output", lambda *args, **kwargs: (
            "printer-driver-device\nbluez-firmware\nraspi-firmware\nnvidia-kernel-dkms\n"
            "vendor-device-dkms\nphoto-app\n"
        ),
    )
    assert detection._lookup_hardware({"usb:device"}, lookup) == {
        "printer-driver-device", "bluez-firmware", "vendor-device-dkms",
    }


def test_nvidia_driver_must_match_every_gpu(detection, tmp_path, monkeypatch):
    detector = tmp_path / "nvidia-detect"
    detector.touch()
    packages = {"1111": "nvidia-driver", "2222": "nvidia-tesla-535-driver"}
    monkeypatch.setattr(
        detection, "_output", lambda args: (
            f"It is recommended to install the\n    {packages[args[1]]}\npackage.\n"
        ),
    )
    assert detection._nvidia_recommendation({"1111"}, detector) == "nvidia-driver"
    assert detection._nvidia_recommendation({"1111", "2222"}, detector) is None


def test_compressed_firmware_and_guest_microcode(detection, tmp_path):
    directory = tmp_path / "updates" / "running-kernel" / "adapter"
    directory.mkdir(parents=True)
    (directory / "firmware.bin.xz").touch()
    assert detection._firmware_present("adapter/firmware.bin", (tmp_path,), "running-kernel")
    assert detection._cpu_microcode("vendor_id : AuthenticAMD\nflags : avx vme\n") == {"amd64-microcode"}
    assert not detection._cpu_microcode("vendor_id : GenuineIntel\nflags : avx hypervisor\n")
