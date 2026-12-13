#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2023-2025 PeppermintOS Team
# (peppermintosteam@proton.me)
# SPDX-License-Identifier: GPL-3.0-or-later
#
# PeppermintOS Software Center - Abstract Package Backend

"""
Abstract Package Backend Interface

Defines the interface that all package managers (XBPS, APT, Flatpak, AppImage)
must implement to integrate with the Software Center.

This is a lightweight interface designed for simplicity and compatibility.
"""

from abc import ABC, abstractmethod
from typing import List, Optional, Dict, Any, Callable
from dataclasses import dataclass, field
from enum import Enum, auto


@dataclass
class BackendCapabilities:
    """
    Declares what capabilities a backend has.
    
    Used to avoid try/except hacks in UI - instead check capabilities first.
    Example:
        if backend.capabilities.can_update_all:
            backend.update_all(...)
    """
    can_search: bool = True              # Can search for packages
    can_install: bool = True             # Can install packages
    can_remove: bool = True              # Can remove/uninstall packages
    can_update: bool = True              # Can update individual packages
    can_update_all: bool = False         # Can update all packages at once
    can_get_installed: bool = True       # Can list installed packages
    can_get_updates: bool = True         # Can check for available updates
    max_search_results: Optional[int] = None  # Max search results (None = unlimited)
    
    def __repr__(self) -> str:
        """Human-readable representation"""
        capabilities = []
        if self.can_search:
            capabilities.append("search")
        if self.can_install:
            capabilities.append("install")
        if self.can_remove:
            capabilities.append("remove")
        if self.can_update:
            capabilities.append("update")
        if self.can_update_all:
            capabilities.append("update_all")
        if self.can_get_installed:
            capabilities.append("get_installed")
        if self.can_get_updates:
            capabilities.append("get_updates")
        return f"BackendCapabilities({', '.join(capabilities)})"


class PackageSource(Enum):
    """Source/origin of a package"""
    DISTRO = auto()      # Distro repository (APT, XBPS, etc.)
    FLATPAK = auto()     # Flatpak application
    APPIMAGE = auto()    # AppImage
    AUR = auto()         # Arch User Repository
    SNAP = auto()        # Snap package
    UNKNOWN = auto()


class PackageState(Enum):
    """Package installation state"""
    NOT_INSTALLED = auto()
    INSTALLED = auto()
    UPDATE_AVAILABLE = auto()
    INSTALLING = auto()
    REMOVING = auto()


@dataclass
class Package:
    """
    Unified package representation across all backends.
    
    This class is designed to be backend-agnostic and work with
    all package managers uniformly.
    """
    name: str                           # Package name/ID
    version: str = ""                   # Current/available version
    description: str = ""               # Long description
    short_description: str = ""         # Short description
    homepage: str = ""                  # Project homepage
    license: str = ""                   # License type
    maintainer: str = ""                # Maintainer info
    architecture: str = ""              # Package architecture (amd64, all, etc.)
    
    # Installation state
    state: PackageState = PackageState.NOT_INSTALLED
    installed_version: str = ""         # Version currently installed (if any)
    available_version: str = ""         # Version available for install/upgrade
    
    # Size information (in bytes)
    download_size: int = 0
    installed_size: int = 0
    
    # Source information
    source: PackageSource = PackageSource.DISTRO
    repository: str = ""                # Repository name (if applicable)
    
    # Categorization
    category: str = "utilities"         # Package category
    tags: Optional[List[str]] = None    # Additional tags
    icon_url: str = ""                  # Optional icon URL
    
    # Backend information (NEW)
    backend_id: str = "unknown"         # Which backend (apt, xbps, flatpak, appimage)
    backend_name: str = ""              # Human-readable backend name
    source_priority: int = 100          # Priority for merging (lower = higher priority)
    installable_from_backends: List[str] = field(default_factory=list)  # List of backend IDs that can install this
    
    # Metadata
    custom_data: Optional[Dict[str, Any]] = None  # Backend-specific data
    
    def __post_init__(self):
        if self.tags is None:
            self.tags = []
        if self.custom_data is None:
            self.custom_data = {}
        if not self.installable_from_backends and self.backend_id != "unknown":
            self.installable_from_backends = [self.backend_id]
    
    @property
    def is_installed(self) -> bool:
        """Check if package is installed"""
        return self.state in {PackageState.INSTALLED, PackageState.UPDATE_AVAILABLE}
    
    @property
    def has_update(self) -> bool:
        """Check if update is available.

        Some backends can occasionally report UPDATE_AVAILABLE with stale metadata.
        When both installed and available versions are known and equal, treat it as
        "no update" to avoid false positives in the UI.
        """
        if self.state != PackageState.UPDATE_AVAILABLE:
            return False

        installed = (self.installed_version or "").strip()
        available = (self.available_version or "").strip()
        if installed and available and installed == available:
            return False

        return True
    
    @property
    def display_name(self) -> str:
        """Get display name with version"""
        if self.version:
            return f"{self.name} ({self.version})"
        return self.name

    @property
    def installed_size_human(self) -> str:
        """Return human-readable installed size"""
        return self._human_size(self.installed_size)

    @property
    def download_size_human(self) -> str:
        """Return human-readable download size"""
        return self._human_size(self.download_size)

    @staticmethod
    def _human_size(size_bytes: int) -> str:
        """Convert bytes to human readable string"""
        if size_bytes == 0:
            return "0 B"
        s = float(size_bytes)
        for unit in ['B', 'KB', 'MB', 'GB']:
            if s < 1024:
                return f"{s:.1f} {unit}"
            s /= 1024
        return f"{s:.1f} TB"


class PackageBackend(ABC):
    """
    Abstract base class for package manager backends.
    
    All backends must implement these methods to integrate with
    the Software Center. The interface is designed to be simple
    and pragmatic rather than feature-complete.
    """
    
    def __init__(self):
        """Initialize the backend"""
        self.name: str = "Unknown"
        self.version: str = ""
    
    # --- Availability Check ---
    
    @classmethod
    @abstractmethod
    def is_available(cls) -> bool:
        """
        Check if this backend is available on the current system.
        
        This is a classmethod so we can check availability without
        instantiating the backend.
        
        Returns:
            bool: True if the package manager is installed and accessible
        """
        pass
    
    @property
    @abstractmethod
    def capabilities(self) -> BackendCapabilities:
        """
        Declare what this backend can do.
        
        Returns:
            BackendCapabilities object with supported operations
        """
        pass
    
    # --- Package Retrieval ---
    
    @abstractmethod
    def get_all_packages(self, limit: Optional[int] = None) -> List[Package]:
        """
        Get all available packages from this backend.
        
        Args:
            limit: Maximum number of packages to return (None for all)
            
        Returns:
            List of Package objects
        """
        pass
    
    @abstractmethod
    def get_installed_packages(self) -> List[Package]:
        """
        Get all installed packages from this backend.
        
        Returns:
            List of installed Package objects
        """
        pass
    
    def search_packages(self, query: str, limit: Optional[int] = None) -> List[Package]:
        """
        Search for packages by name or description.
        
        Args:
            query: Search query string
            limit: Maximum number of results to return (None for all)
            
        Returns:
            List of matching Package objects
        """
        return []
    
    def get_packages_by_category(self, category: str, 
                                limit: Optional[int] = None) -> List[Package]:
        """
        Get packages in a specific category.
        
        Args:
            category: Category name (e.g., 'internet', 'games', 'office')
            limit: Maximum number of packages to return (None for all)
            
        Returns:
            List of Package objects in the category
        """
        return []
    
    # --- Package Information ---
    
    def get_package_info(self, package_name: str) -> Optional[Package]:
        """
        Get detailed information about a specific package.
        
        Args:
            package_name: Name of the package
            
        Returns:
            Package object or None if not found
        """
        pass
    
    def get_dependencies(self, package_name: str) -> List[str]:
        """
        Get list of package dependencies.
        
        Args:
            package_name: Name of the package
            
        Returns:
            List of dependency package names
        """
        return []
    
    # --- Package Actions ---
    
    @abstractmethod
    def install_package(self, package_name: str, progress_callback: Optional[Callable] = None) -> bool:
        """
        Install a package.
        
        Args:
            package_name: Name of the package to install
            progress_callback: Optional callable for progress updates
            
        Returns:
            bool: True if installation succeeded, False otherwise
        """
        pass

    def install_packages(self, package_names: List[str], progress_callback: Optional[Callable] = None, **kwargs) -> bool:
        """
        Install multiple packages. Default implementation loops over install_package.
        
        Args:
            package_names: List of package names to install
            progress_callback: Optional callable for progress updates
            **kwargs: Backend-specific arguments (e.g., sync_first)
            
        Returns:
            bool: True if all installations succeeded
        """
        success = True
        for pkg in package_names:
            if not self.install_package(pkg, progress_callback):
                success = False
        return success
    
    @abstractmethod
    def remove_package(self, package_name: str, progress_callback: Optional[Callable] = None) -> bool:
        """
        Remove an installed package.
        
        Args:
            package_name: Name of the package to remove
            progress_callback: Optional callable for progress updates
            
        Returns:
            bool: True if removal succeeded, False otherwise
        """
        pass
    
    def update_package(self, package_name: str, progress_callback: Optional[Callable] = None) -> bool:
        """
        Update a specific package to latest version.
        
        Args:
            package_name: Name of the package to update
            progress_callback: Optional callable for progress updates
            
        Returns:
            bool: True if update succeeded, False otherwise
        """
        return False
    
    # --- System Updates ---
    
    @abstractmethod
    def check_updates(self) -> List[Package]:
        """
        Check for available system updates.
        
        Returns:
            List of Package objects with updates available
        """
        pass
    
    def update_all(self) -> bool:
        """
        Update all installed packages.
        
        Returns:
            bool: True if update succeeded, False otherwise
        """
        return False
    
    # --- Repository Management ---
    
    def get_repositories(self) -> List[Dict[str, str]]:
        """
        Get list of configured repositories/sources.
        
        Returns:
            List of repository information dictionaries
        """
        return []
    
    def add_repository(self, repo_url: str) -> bool:
        """
        Add a new repository/source.
        
        Args:
            repo_url: Repository URL
            
        Returns:
            bool: True if successfully added
        """
        return False
    
    # --- Cleanup & Cache ---
    
    def clean_cache(self) -> bool:
        """
        Clean package cache/temporary files.
        
        Returns:
            bool: True if cleanup succeeded
        """
        return False
    
    def refresh_cache(self) -> bool:
        """
        Refresh package database/cache.
        
        Returns:
            bool: True if refresh succeeded
        """
        return False

    def get_cached_data(self) -> Any:
        """Return data for persistent disk cache"""
        return None

    def load_cached_data(self, data: Any) -> bool:
        """Load data from persistent disk cache"""
        return False
    
    # --- Utility Methods ---
    
    def get_categories(self) -> List[str]:
        """
        Get list of available package categories.
        
        Returns:
            List of category names
        """
        return [
            "all", "internet", "office", "graphics", "multimedia",
            "games", "development", "system", "utilities"
        ]
    
    def get_backend_name(self) -> str:
        """Get human-readable backend name"""
        return self.name
    
    def get_backend_version(self) -> str:
        """Get package manager version"""
        return self.version
