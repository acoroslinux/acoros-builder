"""Package inventories shared by the live filesystem and its installers."""
from pathlib import Path


def packages_for_image(config, runtime):
    """Do not carry live-session infrastructure into preinstalled disks."""
    packages = list(config.get('software', []))
    if config.get('output_format') not in runtime['build']['disk_formats']:
        return packages
    live_only = set(runtime['build']['packages']['live_only'])
    return [package for package in packages
            if package.split('=', 1)[0].split(':', 1)[0] not in live_only]


def installed_packages(root):
    status = Path(root) / "var/lib/dpkg/status"
    if not status.is_file():
        return {}
    result = {}
    for paragraph in status.read_text(errors="replace").split("\n\n"):
        fields = dict(line.split(": ", 1) for line in paragraph.splitlines()
                      if ": " in line and not line[0].isspace())
        if fields.get("Status") == "install ok installed" and fields.get("Package"):
            identity = fields["Package"] + ":" + fields.get("Architecture", "all")
            result[identity] = {key: fields.get(key, "") for key in ("Package", "Version", "Architecture", "Source")}
    return result


def live_removals(before, after, keep):
    """Version changes do not make an installed package live-only."""
    protected_names = {entry["Package"] for entry in before.values()} | set(keep)
    return sorted({entry["Package"] for key, entry in after.items()
                   if key not in before and entry["Package"] not in protected_names})


def resolve_live_removals(chroot, candidates, live_packages):
    """Keep live dependencies that are now needed by the installed system."""
    roots = set(candidates).intersection(live_packages)
    if not roots:
        return []

    def simulate(packages, *options):
        result = chroot.run_in_chroot(
            ["apt-get", "--simulate", *options, "remove", *sorted(packages)],
            check=False, env={"LC_ALL": "C"}, capture_output=True, text=True,
        )
        if result.returncode:
            raise RuntimeError(f"Could not simulate live package removal: {result.stderr.strip()}")
        return {line.split()[1].split(":", 1)[0] for line in result.stdout.splitlines()
                if line.startswith(("Remv ", "Purg "))}

    # Ask APT which dependencies become unused after removing the live packages.
    # A hook may have installed a system package that shares those dependencies.
    removable = sorted(set(candidates) & simulate(roots, "--autoremove"))
    if removable:
        unexpected = simulate(removable) - set(removable)
        if unexpected:
            raise RuntimeError("Live package removal would also remove: " + ", ".join(sorted(unexpected)))
    return removable
