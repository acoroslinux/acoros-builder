from importlib.machinery import SourceFileLoader
from importlib.util import module_from_spec, spec_from_loader
from pathlib import Path

import pytest


@pytest.fixture
def recovery():
    path = Path(__file__).resolve().parents[1] / "configs/custom_files/usr/libexec/acoros-snapshot-recovery"
    loader = SourceFileLoader("acoros_snapshot_recovery_test", str(path))
    module = module_from_spec(spec_from_loader(loader.name, loader))
    loader.exec_module(module)
    return module


def test_snapshot_menu_preserves_existing_entries(recovery):
    initial = "menuentry 'Previous system' {}\n"
    first = recovery.menu_config(initial, ["menuentry 'old snapshot' {}\n"])
    current = recovery.menu_config(first, ["menuentry 'new snapshot' {}\n"])
    assert current.count(recovery.MENU_START) == 1
    assert "Previous system" in current
    assert "new snapshot" in current
    assert "old snapshot" not in current
    assert recovery.menu_config(current, []) == initial


def test_cleanup_retains_manual_important_and_newest_automatic_entries(recovery, monkeypatch):
    monkeypatch.setattr(Path, "is_file", lambda path: True)
    calls = []

    def command(*args):
        calls.append(args)
        if "list" in args:
            automatic = "".join(f"{number},number,\n" for number in range(1, 10))
            return automatic + "10,,\n11,number,important=yes\n12-,number,\n"
        return ""

    monkeypatch.setattr(recovery, "command", command)
    assert recovery.prune_automatic(Path("/")) == 3
    assert calls[-1][-4:] == ("delete", "3", "2", "1")


def test_menu_caps_at_six_bootable_entries_and_removes_only_managed_clones(recovery, tmp_path, monkeypatch):
    root = tmp_path / "@"
    (root / "boot/grub").mkdir(parents=True)
    store = root / ".snapshots"
    store.mkdir()
    obsolete = tmp_path / "acoros-recovery-auto-500-1-501"
    obsolete.mkdir()
    preserved = tmp_path / "acoros-recovery-before-restore"
    preserved.mkdir()
    calls = []

    def command(*args):
        calls.append(args)
        if args[:3] == ("btrfs", "inspect-internal", "rootid"):
            return "500" if args[-1] == str(store) else str(500 + int(Path(args[-1]).parent.name))
        if args[:3] == ("btrfs", "subvolume", "snapshot"):
            Path(args[-1]).mkdir()
        if args[:3] == ("btrfs", "subvolume", "delete"):
            Path(args[-1]).rmdir()
        return ""

    def kernel(path, preferred=None):
        if path.parent.name == "9":
            raise RuntimeError("Kernel is missing")
        return "test-kernel"

    monkeypatch.setattr(recovery, "command", command)
    monkeypatch.setattr(recovery, "snapshot_records", lambda root: range(9, 0, -1))
    monkeypatch.setattr(recovery, "snapshot_source", lambda root, number: root / str(number) / "snapshot")
    monkeypatch.setattr(recovery, "boot_kernel", kernel)
    monkeypatch.setattr(recovery, "root_fstab", lambda *args, **kwargs: "")
    monkeypatch.setattr(recovery, "write_fstab", lambda *args: None)
    uuid = "00000000-0000-0000-0000-000000000001"
    assert recovery.sync_menu(uuid, "@", tmp_path, root, store, ["root=UUID=" + uuid]) == 6
    cfg = (root / "boot/grub/acoros-recovery.cfg").read_text()
    assert cfg.count("menuentry") == 6
    assert "snapshot 8" in cfg and "snapshot 3" in cfg
    assert "snapshot 9" not in cfg and "snapshot 2" not in cfg
    assert not obsolete.exists()
    assert preserved.exists()


def test_grub_rebuild_only_replaces_validated_config(recovery, tmp_path):
    grub = tmp_path / "boot/grub"
    grub.mkdir(parents=True)
    config = grub / "grub.cfg"
    config.write_text("original")

    def execute(program, *arguments):
        if program == "grub-mkconfig":
            (tmp_path / arguments[-1].lstrip("/")).write_text("candidate")
        else:
            raise RuntimeError("syntax error")

    with pytest.raises(RuntimeError, match="syntax error"):
        recovery.rebuild_grub(tmp_path, execute)
    assert config.read_text() == "original"
    assert list(grub.iterdir()) == [config]


def test_restore_preserves_home_and_snapshot_store(recovery, tmp_path):
    etc = tmp_path / "etc"
    etc.mkdir()
    (etc / "fstab").write_text(
        "UUID=test / btrfs defaults,subvol=/@ 0 0\n"
        "UUID=test /home btrfs defaults,subvol=/@home 0 0\n"
        "UUID=test /.snapshots btrfs defaults,compress=zstd,subvolid=400 0 0\n"
    )
    fstab = recovery.root_fstab("@", "@", "test", "500", tmp_path)
    assert "UUID=test /home btrfs defaults,subvol=/@home 0 0" in fstab
    assert "compress=zstd,subvolid=500" in fstab
    assert "subvolid=400" not in fstab


def test_bios_reinstall_rejects_a_disk_outside_the_target(recovery, tmp_path, monkeypatch):
    monkeypatch.setattr(recovery, "boot_filesystems", lambda root: (None, None))
    monkeypatch.setattr(recovery, "disk_ancestors", lambda device: ["/dev/vda"])
    monkeypatch.setattr(recovery, "rebuild_grub", lambda *args: pytest.fail("The menu was unexpectedly modified"))
    with pytest.raises(RuntimeError, match="whole disk"):
        recovery.grub_operation("repair-grub", tmp_path, "/dev/vda2", "/dev/vdb", "bios")


def test_efi_reinstall_uses_the_installed_partition_and_loader_id(recovery, tmp_path, monkeypatch):
    esp = ["UUID=abcd-1234", "/boot/efi", "vfat", "defaults"]
    monkeypatch.setattr(recovery, "boot_filesystems", lambda root: (None, esp))
    monkeypatch.setattr(recovery, "target_dir", lambda root, path: root / path.lstrip("/"))
    mount_calls = []
    monkeypatch.setattr(recovery, "mount_boot_filesystem", lambda root, row: mount_calls.append(row))
    monkeypatch.setattr(recovery, "secure_boot_enabled", lambda: False)
    monkeypatch.setattr(recovery, "firmware_target", lambda: "x86_64-efi")
    monkeypatch.setattr(recovery.os, "sync", lambda: None)
    is_dir = Path.is_dir
    monkeypatch.setattr(Path, "is_dir", lambda path: str(path) == "/sys/firmware/efi/efivars" or is_dir(path))
    install = tmp_path / "usr/sbin/grub-install"
    install.parent.mkdir(parents=True)
    install.touch()
    platform = tmp_path / "usr/lib/grub/x86_64-efi"
    platform.mkdir(parents=True)
    (platform / "modinfo.sh").touch()
    calls = []

    def command(*args):
        calls.append(args)
        return "efivarfs" if args[0] == "findmnt" else ""

    monkeypatch.setattr(recovery, "command", command)
    monkeypatch.setattr(recovery, "rebuild_grub", lambda root, execute: calls.append(("rebuild",)))
    assert "reinstalled" in recovery.grub_operation("repair-grub", tmp_path, "/dev/vda2", "", "uefi")
    assert mount_calls == [esp]
    assert calls[-2] == ("rebuild",)
    assert calls[-1] == (
        "chroot", str(tmp_path), "/usr/sbin/grub-install",
        "--target=x86_64-efi", "--efi-directory=/boot/efi", "--bootloader-id=debian",
    )
