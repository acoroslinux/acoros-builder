#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2023-2025 PeppermintOS Team
# (peppermintosteam@proton.me)
# SPDX-License-Identifier: GPL-3.0-or-later
#
# PeppermintOS Software Center - APT Backend

"""
APT Package Manager Backend for Debian and Ubuntu

This backend provides support for systems using APT (Advanced Package Tool),
the package manager for Debian, Ubuntu, and derivatives.

Uses command-line tools:
- apt-cache: Search and query packages
- apt-get: Install/remove/upgrade packages
- apt list: Check installed and upgradeable packages
"""

import subprocess
import logging
import os
import re
import glob
import builtins
import time
from typing import List, Optional, Dict, Set, Callable, Any
from .backend import PackageBackend, Package, PackageSource, PackageState, BackendCapabilities
from .process import run_process
from .privilege import run_privileged


logger = logging.getLogger(__name__)


def _(text: str) -> str:
    """Get translated text or return identity when gettext is not installed."""
    if hasattr(builtins, '_'):
        return builtins._(text)
    return text


# Category mappings for APT package sections
SECTION_TO_CATEGORY = {
    'admin': 'system',
    'base': 'system',
    'comm': 'utilities',
    'devel': 'development',
    'doc': 'office',
    'editors': 'development',
    'electronics': 'development',
    'embedded': 'development',
    'fonts': 'graphics',
    'games': 'games',
    'gnome': 'graphics',
    'graphics': 'graphics',
    'introspection': 'development',
    'java': 'development',
    'javascript': 'development',
    'kde': 'graphics',
    'kernel': 'system',
    'libdevel': 'development',
    'libs': 'system',
    'lisp': 'development',
    'localization': 'system',
    'mail': 'internet',
    'math': 'office',
    'metapackages': 'system',
    'misc': 'utilities',
    'net': 'internet',
    'news': 'internet',
    'ocaml': 'development',
    'office': 'office',
    'oldlibs': 'system',
    'perl': 'development',
    'python': 'development',
    'science': 'office',
    'shells': 'system',
    'sound': 'multimedia',
    'tasks': 'system',
    'tex': 'office',
    'text': 'office',
    'utils': 'utilities',
    'video': 'multimedia',
    'web': 'internet',
    'x11': 'graphics',
    'xfce': 'graphics',
}

PRIORITY_CATEGORIES = {'internet', 'office', 'graphics', 'multimedia', 'games', 'development', 'system', 'utilities'}


class AptBackend(PackageBackend):
    """
    APT package manager backend for Debian and Ubuntu systems.
    
    This backend uses subprocess to interact with apt-cache and apt-get
    commands, avoiding external dependencies like python-apt.
    """
    
    def __init__(self):
        """Initialize the APT backend"""
        super().__init__()
        self.name = "APT (Debian/Ubuntu)"
        self.version = self._get_version()
        self._installed_cache: Optional[Set[str]] = None
        self._all_packages_cache: Optional[List[Package]] = None
        self.last_operation_output = ""
    
    def _get_version(self) -> str:
        """Get APT version"""
        try:
            result = subprocess.run(
                ["apt", "--version"],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                timeout=5
            )
            if result.returncode == 0:
                # Extract version: "apt 2.7.12 (amd64)"
                match = re.search(r'apt\s+([\d.]+)', result.stdout)
                if match:
                    return match.group(1)
        except Exception as e:
            logger.warning(f"Could not get APT version: {e}")
        return "unknown"
    
    @classmethod
    def is_available(cls) -> bool:
        """Check if APT is available on the system"""
        try:
            result = subprocess.run(
                ["apt", "--version"],
                capture_output=True,
                timeout=5
            )
            return result.returncode == 0
        except Exception:
            return False
    
    @property
    def capabilities(self) -> BackendCapabilities:
        """Declare APT capabilities"""
        return BackendCapabilities(
            can_search=True,
            can_install=True,
            can_remove=True,
            can_update=True,
            can_update_all=True,        # APT supports full-upgrade
            can_get_installed=True,
            can_get_updates=True,
            max_search_results=None,    # No limit
        )
    
    def _run_command(self, *args, **kwargs) -> tuple[bool, str]:
        """
        Run a shell command and return success status and output.
        
        Returns:
            (success: bool, output: str)
        """
        cancel_event = kwargs.get('cancel_event')
        timeout = kwargs.get('timeout', 30)
        stdin_data = kwargs.get('stdin_data')
        output_callback = kwargs.get('output_callback')
        if output_callback is not None:
            return run_process(
                args,
                timeout=timeout,
                input_text=stdin_data,
                output_callback=output_callback,
                cancel_event=cancel_event,
            )
        try:
            if cancel_event is None:
                result = subprocess.run(
                    args,
                    capture_output=True,
                    text=True,
                    timeout=timeout,
                    input=stdin_data
                )
                output = result.stdout
                if result.returncode != 0 and result.stderr:
                    output = f"{output}\n{result.stderr}".strip()
                return result.returncode == 0, output

            process = subprocess.Popen(
                args,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                text=True,
                stdin=subprocess.PIPE if stdin_data is not None else None,
            )

            if stdin_data is not None and process.stdin is not None:
                try:
                    process.stdin.write(stdin_data)
                    process.stdin.flush()
                    process.stdin.close()
                except Exception:
                    pass

            deadline = time.time() + timeout if timeout else None

            while process.poll() is None:
                if cancel_event.is_set():
                    process.kill()
                    process.communicate()
                    return False, "Operation cancelled"
                if deadline and time.time() > deadline:
                    process.kill()
                    process.communicate()
                    logger.error(f"Command timed out: {args[0]}")
                    return False, ""
                time.sleep(0.05)

            _, stderr = process.communicate()
            returncode = process.returncode
            if returncode == 0:
                return True, ""
            return False, (stderr or "").strip()
        except subprocess.TimeoutExpired:
            logger.error(f"Command timed out: {args[0]}")
            return False, ""
        except Exception as e:
            logger.error(f"Command failed: {' '.join(args)}: {e}")
            return False, ""

    def _run_privileged(self, *args, **kwargs) -> tuple[bool, str]:
        """Run a system-changing APT command without handling credentials."""
        return run_privileged(
            args,
            timeout=kwargs.get("timeout", 600),
            output_callback=kwargs.get("output_callback"),
            cancel_event=kwargs.get("cancel_event"),
        )
    
    def _parse_package_show(self, output: str) -> Optional[Package]:
        """Parse single package from apt-cache show output"""
        if not output.strip():
            return None
        
        lines = output.strip().split('\n')
        info: Dict[str, str] = {}
        
        for line in lines:
            if ':' in line:
                key, value = line.split(':', 1)
                info[key.strip().lower()] = value.strip()
        
        if 'package' not in info:
            return None
        
        # Map APT fields to Package fields
        section = info.get('section', 'misc').lower()
        category = SECTION_TO_CATEGORY.get(section, 'utilities')
        
        installed_version, available_version = self._get_package_versions(info['package'])
        state = self._state_from_versions(installed_version, available_version)
        
        return Package(
            name=info['package'],
            version=info.get('version', ''),
            description=info.get('description', ''),
            short_description=info.get('summary', info.get('description', '').split('\n')[0]),
            homepage=info.get('homepage', ''),
            license=info.get('license', ''),
            maintainer=info.get('maintainer', ''),
            state=state,
            installed_version=installed_version,
            available_version=available_version,
            download_size=self._parse_size(info.get('size', '0')),
            installed_size=self._parse_size(info.get('installed-size', '0')),
            source=PackageSource.DISTRO,
            repository=info.get('source', ''),
            category=category,
            backend_id='apt',
            backend_name='APT (Debian/Ubuntu)',
            source_priority=10,  # APT has high priority
            custom_data={'apt_section': section}
        )
    
    def _parse_size(self, size_str: str) -> int:
        """Parse size string to bytes (e.g., '1.5 MB' -> 1500000)"""
        try:
            size_str = size_str.strip()
            multipliers = {
                'b': 1,
                'k': 1000,
                'kb': 1000,
                'm': 1000 * 1000,
                'mb': 1000 * 1000,
                'g': 1000 * 1000 * 1000,
                'gb': 1000 * 1000 * 1000,
            }
            for suffix, mult in multipliers.items():
                if size_str.lower().endswith(suffix):
                    num = float(size_str[:-len(suffix)].strip())
                    return int(num * mult)
            return int(float(size_str))
        except (ValueError, AttributeError):
            return 0
    
    def _get_package_state(self, package_name: str) -> PackageState:
        """Determine package installation state"""
        installed_version, available_version = self._get_package_versions(package_name)
        if installed_version or available_version:
            return self._state_from_versions(installed_version, available_version)

        installed_hint = False
        if self._installed_cache is not None:
            installed_hint = package_name in self._installed_cache
            return PackageState.INSTALLED if installed_hint else PackageState.NOT_INSTALLED
        
        # Fallback: check with apt list
        try:
            success, output = self._run_command("apt", "list", "--installed", package_name, timeout=5)
            if success and package_name in output:
                installed_hint = True
        except Exception as e:
            logger.debug(f"Could not determine state for {package_name}: {e}")
        
        return PackageState.INSTALLED if installed_hint else PackageState.NOT_INSTALLED

    @staticmethod
    def _normalize_policy_version(version: str) -> str:
        """Normalize apt-cache policy versions so '(none)' behaves like empty."""
        normalized = (version or "").strip()
        if normalized == "(none)":
            return ""
        return normalized

    @classmethod
    def _state_from_versions(cls, installed_version: str, candidate_version: str) -> PackageState:
        """Resolve package state from apt policy versions."""
        installed = cls._normalize_policy_version(installed_version)
        candidate = cls._normalize_policy_version(candidate_version)
        if installed:
            if candidate and candidate != installed:
                return PackageState.UPDATE_AVAILABLE
            return PackageState.INSTALLED
        return PackageState.NOT_INSTALLED

    def _get_package_versions(self, package_name: str) -> tuple[str, str]:
        """Read installed and candidate versions from apt-cache policy."""
        try:
            success, output = self._run_command("apt-cache", "policy", package_name, timeout=10)
            if not success or not output:
                return "", ""

            installed_version = ""
            candidate_version = ""
            for raw_line in output.splitlines():
                line = raw_line.strip()
                if line.startswith("Installed:"):
                    installed_version = line.split(":", 1)[1].strip()
                elif line.startswith("Candidate:"):
                    candidate_version = line.split(":", 1)[1].strip()

            return (
                self._normalize_policy_version(installed_version),
                self._normalize_policy_version(candidate_version),
            )
        except Exception as e:
            logger.debug(f"Could not determine versions for {package_name}: {e}")
            return "", ""
    
    def _build_installed_cache(self):
        """Build cache of installed packages"""
        if self._installed_cache is not None:
            return
        
        self._installed_cache = set()
        try:
            success, output = self._run_command("apt", "list", "--installed")
            if success:
                for line in output.split('\n'):
                    if line.strip():
                        # Format: "package-name/distro,now version status"
                        pkg_name = line.split('/')[0].strip()
                        if pkg_name:
                            self._installed_cache.add(pkg_name)
        except Exception as e:
            logger.error(f"Failed to build installed cache: {e}")
            self._installed_cache = set()
    
    def get_all_packages(self, limit: Optional[int] = None) -> List[Package]:
        """Get all available packages from APT - filtered smart list like Linux Mint"""
        # If cache is already built for all packages, return it
        if self._all_packages_cache is not None:
             return self._all_packages_cache[:limit] if limit else self._all_packages_cache

        logger.info("📦 APT: Fetching packages (smart filtered list)...")
        try:
            packages = []
            seen = set()
            
            # Get installed packages once for quick lookup
            logger.debug("   Building installed packages lookup...")
            success, installed_output = self._run_command("apt", "list", "--installed", "--quiet")
            installed_names = set(line.split('/')[0].strip() for line in installed_output.split('\n') if line.strip() and '/' in line)
            logger.debug(f"   Found {len(installed_names)} installed packages for reference")
            
            # Use grep-aptavail for MAXIMUM SPEED (sub-second for 150k+ packages)
            # This replaces dumpavail which is often incomplete on Debian
            logger.debug("   Strategy: Using grep-aptavail (blazing fast indexing)...")
            
            # Include Version so list rows can show real package versions without extra lookups.
            cmd = "grep-aptavail -r -F Package -s Package,Version,Section,Description,Origin '.' /var/lib/apt/lists/*_Packages"
            success, output = self._run_command("sh", "-c", cmd)
            
            if not success or not output:
                logger.warning("   ! grep-aptavail failed or empty, falling back to dumpavail")
                success, output = self._run_command("apt-cache", "dumpavail")
            
            if not success:
                logger.error("   ✗ All indexing strategies failed")
                return self.get_installed_packages()[:limit] if limit else self.get_installed_packages()
            
            # Parse packages from output
            current_pkg = {}
            installed_packages = []
            available_packages = []
            
            for line in output.split('\n'):
                line = line.rstrip()
                
                # Empty line = end of package entry
                if not line:
                    if current_pkg and 'Package' in current_pkg:
                        pkg = self._parse_fast_entry(current_pkg, installed_names)
                        if pkg and self._should_include_package(pkg, seen):
                            seen.add(pkg.name)
                            if pkg.state == PackageState.INSTALLED:
                                installed_packages.append(pkg)
                            else:
                                available_packages.append(pkg)
                    current_pkg = {}
                    continue
                
                if ': ' in line:
                    key, value = line.split(': ', 1)
                    current_pkg[key] = value
            
            # Combine: installed first, then available
            packages = installed_packages + available_packages
            self._all_packages_cache = packages # Build cache for subsequent calls
            
            logger.info(f"   ✓ APT: Loaded {len(packages)} packages (Total raw: {len(seen)})")
            return packages[:limit] if limit else packages
        
        except Exception as e:
            logger.error(f"   ✗ Failed to get packages: {e}")
            return []

    def _parse_fast_entry(self, entry: Dict[str, str], installed_names: Set[str]) -> Optional[Package]:
        """Parse a single package entry from grep-aptavail (minimalist)"""
        try:
            name = entry.get('Package', '').strip()
            if not name:
                return None
            
            version = entry.get('Version', '').strip() or ""
            description = entry.get('Description', '').strip() or ""
            
            # Get category from Section
            section = entry.get('Section', 'misc').strip()
            if '/' in section:
                section = section.split('/')[-1]
            category = SECTION_TO_CATEGORY.get(section, 'utilities')
            
            # Check if installed
            is_installed = name in installed_names
            
            # Use Origin as the repository name
            repo = entry.get('Origin', 'Debian').strip()
            
            pkg = Package(
                name=name,
                version=version,
                description=description,
                category=category,
                source=PackageSource.DISTRO,
                state=PackageState.INSTALLED if is_installed else PackageState.NOT_INSTALLED,
                repository=repo,
                backend_id="apt"
            )
            return pkg
        except Exception as e:
            logger.debug(f"Failed to parse fast entry: {e}")
            return None

    def get_package_info(self, package_name: str) -> Optional[Package]:
        """Get detailed information for a specific package."""
        try:
            success, output = self._run_command("apt-cache", "show", package_name)
            if not success or not output:
                return None
            
            # Parse the first entry
            info = {}
            for line in output.split('\n'):
                if not line.strip():
                    break # End of first entry
                if ': ' in line:
                    key, value = line.split(': ', 1)
                    info[key.lower()] = value.strip()
            
            installed_version, available_version = self._get_package_versions(package_name)
            state = self._state_from_versions(installed_version, available_version)
            
            # Build package object
            pkg = Package(
                name=info.get('package', package_name),
                version=info.get('version', ''),
                description=info.get('description', ''),
                short_description=info.get('description', '').split('\n')[0],
                homepage=info.get('homepage', ''),
                maintainer=info.get('maintainer', ''),
                architecture=info.get('architecture', ''),
                state=state,
                installed_version=installed_version,
                available_version=available_version,
                source=PackageSource.DISTRO,
                backend_id="apt",
                backend_name="APT (Debian/Ubuntu)",
                source_priority=10
            )
            
            # Add size info if available
            if 'size' in info:
                pkg.download_size = int(info['size']) if info['size'].isdigit() else 0
            if 'installed-size' in info:
                pkg.installed_size = int(info['installed-size']) * 1024 if info['installed-size'].isdigit() else 0
                
            return pkg
        except Exception as e:
            logger.error(f"Error getting info for {package_name}: {e}")
            return None
    
    def _parse_dumpavail_entry(self, entry: Dict[str, str], installed_names: Set[str]) -> Optional[Package]:
        """Parse a single package entry from apt-cache dumpavail"""
        try:
            name = entry.get('Package', '').strip()
            if not name:
                return None
            
            version = entry.get('Version', '').strip() or "unknown"
            description = entry.get('Description', '').strip() or ""
            
            # Get category from Section
            section = entry.get('Section', 'misc').strip()
            if '/' in section:
                section = section.split('/')[-1]
            category = SECTION_TO_CATEGORY.get(section, 'utilities')
            
            # Check if installed (using pre-built set)
            is_installed = name in installed_names
            
            pkg = Package(
                name=name,
                version=version,
                description=description[:100],  # Truncate for performance
                category=category,
                source=PackageSource.DISTRO,
                state=PackageState.INSTALLED if is_installed else PackageState.NOT_INSTALLED,
                backend_id="apt"
            )
            return pkg
        except Exception as e:
            logger.debug(f"Failed to parse dumpavail entry: {e}")
            return None
    
    def _should_include_package(self, pkg: Package, seen: Set[str]) -> bool:
        """Mint-like smart filtering: exclude irrelevant packages"""
        # Skip if already seen
        if pkg.name in seen:
            return False
        
        # DEFINITELY include if it's already installed (user wants to see their apps)
        if pkg.state == PackageState.INSTALLED:
            # But still skip libs/dev if it's not a common user app
            # (Users might have libs installed that they don't want to see in a store)
            pass

        # Skip library packages (except important ones like libreoffice)
        if pkg.name.startswith("lib") and not any(
            pkg.name.startswith(x) for x in [
                "libreoffice", "librecad", "libreoffice-", "librecad-",
                "libvips", "libvips-", "libkrita", "librecad"
            ]
        ):
            return False
        
        # Skip i386 architecture packages (except steam)
        if pkg.name.endswith(":i386") and pkg.name != "steam:i386":
            return False
        
        # Skip development packages
        if any(pkg.name.endswith(x) for x in ["-dev", "-dbg", "-doc", "-common", "-data"]):
            # Special case: some apps might end in -common but we want them? 
            # Usually not.
            return False
        
        # Skip localization packages
        if "-locale-" in pkg.name or "-l10n-" in pkg.name or pkg.name.endswith("-l10n"):
            return False
        
        # Skip kernel packages
        if pkg.category == "system" and any(x in pkg.name for x in ["linux-image-", "linux-headers-", "linux-modules-"]):
            return False
        
        # Skip compiler/build tools unless they are major ones
        if pkg.name in ["gcc", "g++", "make", "build-essential", "dpkg"]:
            return False

        return True
    
    def get_installed_packages(self) -> List[Package]:
        """Get installed packages - FAST version without apt-cache show for each"""
        try:
            packages = []
            self._build_installed_cache()
            
            # Get just the list of installed packages (FAST)
            success, output = self._run_command("apt", "list", "--installed")
            if not success:
                logger.error("apt list --installed failed")
                return []
            
            for line in output.split('\n'):
                if not line.strip():
                    continue
                
                # Format: "package-name/distro,now version status"
                # Example: "accountsservice/jammy,now 23.07.9-1 amd64"
                parts = line.split('/')
                if not parts:
                    continue
                
                pkg_name = parts[0].strip()
                if not pkg_name:
                    continue
                
                # Parse version from the apt list output directly
                rest_parts = line.split()
                version = rest_parts[1] if len(rest_parts) > 1 else "unknown"
                
                # Create package object with minimal info (NO apt-cache show call)
                pkg = Package(
                    name=pkg_name,
                    version=version,
                    description="(Installed)",
                    category="system",
                    source=PackageSource.DISTRO,
                    state=PackageState.INSTALLED,
                    backend_id="apt"
                )
                packages.append(pkg)
            
            logger.info(f"✓ Found {len(packages)} installed packages (fast mode)")
            return packages
        
        except Exception as e:
            logger.error(f"Failed to get installed packages: {e}")
            return []
    
    def search_packages(self, query: str, limit: Optional[int] = None) -> List[Package]:
        """Search for packages using high-speed cache or fast querying"""
        query = query.lower().strip()
        logger.info(f"🔍 APT: Searching for '{query}'...")
        
        try:
            # OPTION 1: Search in memory cache (ULTRA FAST)
            if self._all_packages_cache is not None:
                logger.debug("   Searching in memory cache...")
                results = []
                for pkg in self._all_packages_cache:
                    # Search in name (priority) and short description
                    if query in pkg.name.lower() or query in pkg.description.lower():
                        results.append(pkg)
                    
                    if limit and len(results) >= limit:
                        break
                
                # Sort results: exact name matches first, then starts with name, then others
                results.sort(key=lambda x: (
                    x.name.lower() != query,           # Exact match
                    not x.name.lower().startswith(query), # Starts with
                    len(x.name),                       # Shorter names first
                    x.name.lower()                     # Alphabetical
                ))
                
                logger.info(f"   ✓ Found {len(results)} packages in cache")
                return results

            # OPTION 2: Fallback to grep-aptavail (FAST, no shell interpolation)
            logger.debug("   Cache not ready, using grep-aptavail for search...")
            package_lists = glob.glob("/var/lib/apt/lists/*_Packages")
            success = False
            output = ""
            if package_lists:
                success, output = self._run_command(
                    "grep-aptavail",
                    "-i",
                    "-s",
                    "Package,Version,Section,Description",
                    "-e",
                    query,
                    *package_lists
                )
            
            if not success or not output:
                # OPTION 3: Last resort apt-cache search
                success, output = self._run_command("apt-cache", "search", "--names-only", query)
                if not success: return []
                
                packages = []
                seen = set()
                for line in output.strip().split('\n'):
                    parts = line.split(' - ', 1)
                    if parts:
                        pkg_name = parts[0].strip()
                        pkg = Package(name=pkg_name, description=parts[1] if len(parts) > 1 else "", backend_id="apt")
                        if self._should_include_package(pkg, seen):
                            seen.add(pkg.name)
                            packages.append(pkg)
                return packages[:limit] if limit else packages

            # Parse results from grep-aptavail
            packages = []
            seen = set()
            current_pkg = {}
            
            for line in output.split('\n'):
                line = line.rstrip()
                if not line:
                    if current_pkg and 'Package' in current_pkg:
                        pkg = self._parse_fast_entry(current_pkg, set())
                        # Apply smart filtering to search results too
                        if pkg and self._should_include_package(pkg, seen):
                            seen.add(pkg.name)
                            packages.append(pkg)
                    current_pkg = {}
                    continue
                if ': ' in line:
                    key, value = line.split(': ', 1)
                    current_pkg[key] = value
            
            logger.info(f"   ✓ Found {len(packages)} packages matching '{query}'")
            return packages[:limit] if limit else packages
            
        except Exception as e:
            logger.error(f"   ✗ Search failed: {e}")
            return []
    
    def get_packages_by_category(self, category: str, 
                                limit: Optional[int] = None) -> List[Package]:
        """Get packages by category - Uses cache if available"""
        # Optimized: If we already have the full cache, just filter it
        if self._all_packages_cache is not None:
            logger.debug(f"📂 APT: Filtering {len(self._all_packages_cache)} cached packages for category '{category}'")
            packages = [pkg for pkg in self._all_packages_cache if pkg.category == category]
            return packages[:limit] if limit else packages

        logger.info(f"📂 APT: Fetching packages for category '{category}'")
        
        # In APT, categories map to package sections
        target_sections = {s for s, cat in SECTION_TO_CATEGORY.items() if cat == category}
        # If no sections mapped, try using category as section (lowercase)
        if not target_sections:
            target_sections = {category.lower()}
            
        try:
            # If cache is not ready, we are better off building it now since 
            # building for one category takes almost as long as building for all
            # with grep-aptavail.
            self.get_all_packages()
            if self._all_packages_cache:
                 packages = [pkg for pkg in self._all_packages_cache if pkg.category == category]
                 return packages[:limit] if limit else packages
            
            return []
        except Exception as e:
            logger.error(f"Failed to get packages by category '{category}': {e}")
            return []
    
    def check_updates(self) -> List[Package]:
        """Read installed and candidate versions from one APT invocation."""
        success, output = self._run_command("env", "LC_ALL=C", "apt", "list", "--upgradable")
        if not success:
            raise RuntimeError(output.strip() or _("Could not list available APT updates."))

        packages = []
        for line in output.splitlines():
            match = re.match(r"^([^/]+)/\S+\s+(\S+)\s+\S+\s+\[upgradable from:\s+(\S+)\]$", line)
            if match:
                name, candidate, installed = match.groups()
                packages.append(Package(
                    name=name, version=candidate, installed_version=installed,
                    available_version=candidate, state=PackageState.UPDATE_AVAILABLE,
                    backend_id="apt",
                ))
        logger.info("Found %s packages with available updates", len(packages))
        return packages

    def install_package(self, package_name: str, progress_callback: Optional[Callable] = None, cancel_event=None) -> bool:
        """Install a package"""
        return self.install_packages([package_name], progress_callback, cancel_event=cancel_event)

    def configured_package_names(self) -> set[str]:
        """Read the fresh dpkg state after a partially completed installation."""
        success, output = self._run_command(
            "dpkg-query", "-W", "-f=${Package}\t${db:Status-Status}\n",
        )
        if not success:
            return set()
        return {line.split("\t", 1)[0] for line in output.splitlines() if line.endswith("\tinstalled")}

    def install_packages(self, package_names: List[str], progress_callback: Optional[Callable] = None, **kwargs) -> bool:
        """Install multiple packages via APT"""
        if not package_names: return True
        try:
            if progress_callback: progress_callback(0.1, _("Preparing APT installation..."))
            cancel_event = kwargs.get("cancel_event")
            no_remove = kwargs.get("no_remove", False)
            options = ("--no-remove",) if no_remove else ()
            
            success, output = self._run_privileged(
                "apt-get", "install", "-y", *options, *package_names,
                timeout=600, cancel_event=cancel_event,
                output_callback=lambda line: progress_callback(0.0, line) if progress_callback else None,
            )
            
            if not success and not no_remove and ("lock" in output.lower() or "dpkg error" in output.lower() or "could not get lock" in output.lower() or "dpkg --configure -a" in output.lower()):
                logger.warning("APT frontend is locked or interrupted. Attempting self-repair (dpkg --configure -a)...")
                self._run_privileged("dpkg", "--configure", "-a")
                logger.info("Retrying APT installation after repair attempt...")
                success, output = self._run_privileged(
                    "apt-get", "install", "-y", *package_names,
                    timeout=600, cancel_event=cancel_event,
                    output_callback=lambda line: progress_callback(0.0, line) if progress_callback else None,
                )
                
            self.last_operation_output = output
            
            if success:
                if progress_callback: progress_callback(1.0, _("Installation complete"))
                logger.info(f"Successfully installed packages via APT: {', '.join(package_names)}")
                # Invalidate cache
                self._installed_cache = None
                return True
            
            logger.error(f"Failed to install packages: {output}")
            return False
        
        except Exception as e:
            logger.error(f"Failed to install packages: {e}")
            return False
    
    def remove_package(self, package_name: str, progress_callback: Optional[Callable] = None, cancel_event=None) -> bool:
        """Remove a package"""
        try:
            if progress_callback: progress_callback(0.1, _("Removing APT package..."))
            
            success, output = self._run_privileged(
                "apt-get", "remove", "-y", package_name,
                timeout=300, cancel_event=cancel_event,
                output_callback=lambda line: progress_callback(0.0, line) if progress_callback else None,
            )
            
            if not success and ("lock" in output.lower() or "dpkg error" in output.lower() or "could not get lock" in output.lower()):
                logger.warning("APT frontend is locked or interrupted. Attempting self-repair (dpkg --configure -a)...")
                self._run_privileged("dpkg", "--configure", "-a")
                success, output = self._run_privileged(
                    "apt-get", "remove", "-y", package_name,
                    timeout=300, cancel_event=cancel_event,
                    output_callback=lambda line: progress_callback(0.0, line) if progress_callback else None,
                )
            
            self.last_operation_output = output
            
            if success:
                if progress_callback: progress_callback(1.0, _("Removal complete"))
                logger.info(f"Successfully removed '{package_name}' via APT")
                # Invalidate cache
                self._installed_cache = None
                return True
            
            logger.error(f"Failed to remove '{package_name}': {output}")
            return False
        
        except Exception as e:
            logger.error(f"Failed to remove '{package_name}': {e}")
            return False

    def remove_reviewed_packages(self, names, approved, progress_callback=None, *, autoremove=False) -> bool:
        """Apply a reviewed removal plan without automatic repairs or extra removals."""
        from .removal import APT_AUTOREMOVE_OPTIONS, APT_REMOVE_OPTIONS, PACKAGE_ARGUMENT

        if bool(names) == autoremove or any(not PACKAGE_ARGUMENT.fullmatch(name) for name in names):
            raise ValueError(_("The APT removal plan is invalid."))
        options = APT_AUTOREMOVE_OPTIONS if autoremove else APT_REMOVE_OPTIONS
        action = ("autoremove",) if autoremove else ("remove", "--", *names)
        success, self.last_operation_output = self._run_privileged(
            "/usr/bin/apt-get", "-y", *options,
            *self._removal_guard(approved),
            *action, timeout=600,
            output_callback=(lambda line: progress_callback(0, line)) if progress_callback else None,
        )
        self._installed_cache = None
        self._all_packages_cache = None
        return success

    def update_package(self, package_name: str, progress_callback: Optional[Callable] = None, cancel_event=None) -> bool:
        """Update an installed package."""
        return self.update(package_name, progress_callback=progress_callback, cancel_event=cancel_event)
    
    def update(self, package_name: str, progress_callback=None, cancel_event=None) -> bool:
        """Update a specific package"""
        try:
            success, output = self._run_privileged(
                "apt-get", "install", "--only-upgrade", "-y", package_name,
                timeout=600, cancel_event=cancel_event,
                output_callback=lambda line: progress_callback(0.0, line) if progress_callback else None,
            )
            
            self.last_operation_output = output
            
            if success:
                logger.info(f"Successfully updated '{package_name}'")
                return True
            
            logger.error(f"Failed to update '{package_name}': {output}")
            return False
        
        except Exception as e:
            logger.error(f"Failed to update '{package_name}': {e}")
            return False
    
    @staticmethod
    def _removal_guard(approved, *, upgrade=False):
        from ..i18n import get_current_language
        from .removal import PACKAGE_ARGUMENT

        if not approved or any(not PACKAGE_ARGUMENT.fullmatch(name) for name in approved):
            raise ValueError(_("The APT removal plan is invalid."))
        helper = "/usr/libexec/acoros-apt-remove-plan"
        if not os.access(helper, os.X_OK):
            raise RuntimeError(_("The APT removal plan verifier is unavailable."))
        flags = ["--dist-upgrade"] if upgrade else []
        hook = " ".join((helper, f"--language={get_current_language()}", *flags, *sorted(approved)))
        return ("-o", f"DPkg::Pre-Install-Pkgs::={hook}",
                "-o", f"DPkg::Tools::options::{helper}::Version=3")

    def update_all(self, cancel_event=None, *, progress_callback=None, approved=()) -> bool:
        """Allow dependency changes, but only remove explicitly reviewed packages."""
        from .removal import APT_REMOVE_OPTIONS

        guard = self._removal_guard(approved, upgrade=True) if approved else ("--no-remove",)
        try:
            if progress_callback:
                progress_callback(0, "$ apt-get dist-upgrade")
            success, output = self._run_privileged(
                "/usr/bin/apt-get", "-y", *APT_REMOVE_OPTIONS, *guard, "dist-upgrade",
                timeout=1800, cancel_event=cancel_event,
                output_callback=lambda line: progress_callback(0.0, line) if progress_callback else None,
            )
            
            self.last_operation_output = output
            
            if success:
                logger.info("Successfully updated all packages")
                return True
            
            logger.error(f"Failed to update all packages: {output}")
            return False
        
        except Exception as e:
            logger.error(f"Failed to update all packages: {e}")
            return False
    
    def refresh_cache(self) -> bool:
        """Refresh package cache"""
        logger.info("🔄 APT: Refreshing internal cache (skipping apt-get update)...")
        try:
            # Invalidate internal caches to force re-reading from APT
            self._installed_cache = None
            self._all_packages_cache = None
            logger.info("✓ APT internal cache invalidated")
            return True
        
        except Exception as e:
            logger.error(f"   ✗ Failed to refresh cache: {e}")
            return False

    def refresh_repositories(self, progress_callback=None, *, background=False) -> bool:
        """Download current APT repository indexes."""
        callback = (lambda line: progress_callback(0.0, line)) if progress_callback else None
        if os.path.isfile("/usr/share/dbus-1/system-services/org.acoros.Updates1.service"):
            from .refresh_client import request_refresh
            if background:
                state = request_refresh(scheduled=True)
            elif callback:
                callback("$ apt-get --error-on=any update")
                state = request_refresh(output_callback=callback)
            else:
                state = request_refresh()
            success = state == "succeeded"
            output = ""
            if not success:
                output = (_("Administrator authentication is required.") if state == "denied"
                          else _("APT repository refresh failed."))
                if callback:
                    callback(output)
        else:
            # Standalone builds without the system service keep their original helper.
            success, output = self._run_privileged(
                "apt-get", "update", timeout=900, output_callback=callback,
            )
        self.last_operation_output = output
        if success:
            self.refresh_cache()
        return success
    
    def clean_cache(self) -> bool:
        """Clean package cache"""
        try:
            success, output = self._run_privileged(
                "apt-get", "clean",
                timeout=60
            )
            
            if success:
                logger.info("Successfully cleaned APT cache")
                return True
            
            logger.error(f"Failed to clean cache: {output}")
            return False
        
        except Exception as e:
            logger.error(f"Failed to clean cache: {e}")
            return False

    def get_cached_data(self) -> Any:
        """Return the pre-parsed package list for disk caching."""
        return self._all_packages_cache

    def load_cached_data(self, data: Any) -> bool:
        """Restore the pre-parsed package list from disk cache."""
        if isinstance(data, list) and len(data) > 0:
            # Important: Update states to match current system reality
            self._build_installed_cache()
            for pkg in data:
                if pkg.name in self._installed_cache:
                    pkg.state = PackageState.INSTALLED
                else:
                    pkg.state = PackageState.NOT_INSTALLED
            self._all_packages_cache = data
            return True
        return False
